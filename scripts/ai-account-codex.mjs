import { spawn } from 'node:child_process';
import { access, constants, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { chatGptEmail, codexProviders } from './ai-account-routing.mjs';

function homePath(path) {
  return typeof path === 'string' ? path.trim().replace(/^~(?=\/|$)/, homedir()) : '';
}

export async function readCodexProviders(base, live, onReading) {
  let settings = live?.settings ?? {};
  let standaloneHome;
  if (!live) {
    try {
      settings = JSON.parse(await readFile(join(base, 'userdata', 'settings.json'), 'utf8'));
    } catch (error) {
      if (error.code !== 'ENOENT') throw new Error('Could not read saved Codex account settings.');
      standaloneHome = homePath(process.env.CODEX_HOME);
    }
  }
  const presets = { codex: { driver: 'codex' }, ...settings.providerInstances };
  const entries = live ? codexProviders(live) : Object.entries(presets)
    .filter(([, preset]) => preset?.driver === 'codex' && preset.enabled !== false)
    .map(([instanceId, preset]) => ({ instanceId, driver: 'codex', displayName: preset.displayName }));
  async function probe(provider) {
    const preset = presets[provider.instanceId];
    if (preset?.usageAccess === 'denied' || provider.usageLimits?.needsUsageAccess) {
      return { ...provider, usageLimits: { needsUsageAccess: true } };
    }
    if (provider.enabled === false || provider.auth?.subscriptionSharing) return { ...provider, usageLimits: null };
    const config = preset?.config;
    const shadow = homePath(provider.runtimePaths?.shadowHomePath ?? config?.shadowHomePath);
    const group = provider.continuation?.groupKey;
    const shared = group?.startsWith('codex:home:') ? group.slice('codex:home:'.length) : '';
    const directory = shadow || homePath(provider.runtimePaths?.homePath ?? config?.homePath)
      || shared || standaloneHome || join(homedir(), '.codex');
    const unavailable = { ...provider, usageLimits: null };
    try {
      const binary = await codexBinary(config);
      return await withCodex(binary, directory, !!shadow, AbortSignal.timeout(10000), async ({ requestAll }) => {
        const [{ result }, { result: quota }] = await requestAll([
          ['account/read', { refreshToken: false }],
          ['account/rateLimits/read', {}],
        ]);
        if (!result || !Object.hasOwn(result, 'account')) throw new Error('Could not read Codex login.');
        const account = result.account;
        if (account?.type !== 'chatgpt') {
          return { ...unavailable, auth: provider.auth ?? { status: 'unauthenticated' },
            quotaHint: 'Sign in to Codex with ChatGPT to see quotas.' };
        }
        const email = chatGptEmail(provider.auth);
        if (email && email !== chatGptEmail(account)) {
          return { ...unavailable, quotaHint: 'The Codex login differs from this T3 Code account.' };
        }
        const plan = account.planType;
        const auth = provider.auth ?? { ...account, status: 'authenticated', label: plan && plan !== 'unknown'
          ? ({ team: 'Business', edu: 'Edu' })[plan] || plan[0].toUpperCase() + plan.slice(1).replaceAll('_', ' ') : '' };
        if (!quota) return { ...unavailable, auth, quotaHint: 'Codex could not refresh this account’s quota.' };
        if (auth.workspaceId && quota.accountId && auth.workspaceId !== quota.accountId) {
          return { ...unavailable, quotaHint: 'The Codex workspace differs from this T3 Code account.' };
        }
        const limits = quota.rateLimitsByLimitId?.codex ?? quota.rateLimits;
        const windows = ['primary', 'secondary'].flatMap(id => {
          const window = limits?.[id];
          return Number.isFinite(window?.usedPercent) ? [{ ...window, id, resetsAt: isoTime(window.resetsAt) }] : [];
        });
        const credits = quota.rateLimitResetCredits;
        const nextExpiry = Math.min(...(credits?.credits ?? [])
          .filter(credit => credit.status === 'available' && Number.isFinite(credit.expiresAt)).map(credit => credit.expiresAt));
        return { ...provider, auth: { ...auth, workspaceId: auth.workspaceId ?? quota.accountId }, usageLimits: {
          checkedAt: new Date().toISOString(),
          windows,
          resetCredits: { availableCount: credits?.availableCount, nextExpiresAt: isoTime(nextExpiry) },
        } };
      });
    } catch (error) {
      return { ...unavailable, quotaHint: error.code === 'ENOENT'
        ? 'Install Codex CLI to read quotas.' : 'Codex could not read this account.' };
    }
  }
  const providers = await Promise.all(entries.map(async provider => {
    const reading = await probe(provider);
    onReading?.(reading, settings);
    return reading;
  }));
  return { providers, settings };
}

function isoTime(seconds) {
  return Number.isFinite(seconds) ? new Date(seconds * 1000).toISOString() : null;
}

export async function codexBinary(config) {
  const configured = config?.setupMode !== 'managed' && homePath(config?.binaryPath);
  if (configured && configured !== 'codex') return configured;
  const local = join(homedir(), '.local', 'bin', 'codex');
  return access(local, constants.X_OK).then(() => local, () => 'codex');
}

export async function withCodex(binary, directory, fileAuth, signal, work) {
  const env = { ...process.env, CODEX_HOME: directory };
  delete env.OPENAI_API_KEY;
  delete env.CODEX_API_KEY;
  delete env.CODEX_ACCESS_TOKEN;
  const args = ['app-server'];
  if (fileAuth) args.push('-c', 'cli_auth_credentials_store="file"');
  const child = spawn(binary, args, { cwd: homedir(), env, signal, killSignal: 'SIGKILL', stdio: ['pipe', 'pipe', 'ignore'] });
  let startError;
  child.on('error', error => { startError = error; });
  child.stdin.on('error', () => {});
  const exited = new Promise(resolve => child.once('close', resolve));
  const lines = createInterface({ input: child.stdout });
  const frames = lines[Symbol.asyncIterator]();
  const send = (method, params, id) => child.stdin.write(JSON.stringify({ method, params, id }) + '\n');
  async function receive(matches) {
    for (;;) {
      const { done, value } = await frames.next();
      if (done) {
        signal.throwIfAborted();
        throw startError ?? new Error('Codex closed before replying.');
      }
      let frame;
      try { frame = JSON.parse(value); } catch { continue; }
      if (matches(frame)) return frame;
    }
  }
  let id = 0;
  async function requestAll(requests) {
    const pending = new Map(requests.map(([method, params], index) => {
      const requestId = ++id;
      send(method, params, requestId);
      return [requestId, index];
    }));
    const replies = [];
    while (pending.size) {
      const frame = await receive(reply => pending.has(reply.id));
      replies[pending.get(frame.id)] = frame;
      pending.delete(frame.id);
    }
    return replies;
  }
  async function request(method, params) {
    return (await requestAll([[method, params]]))[0];
  }
  try {
    const { error } = await request('initialize', { clientInfo: { name: 'modesty', title: 'Modesty', version: '1.0.0' } });
    if (error) throw new Error('Could not initialize Codex CLI.');
    send('initialized');
    return await work({ request, receive, requestAll });
  } finally {
    lines.close();
    child.kill();
    await exited;
  }
}
