import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { access, chmod, constants, mkdir, mkdtemp, rename, rm } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { codexProviders } from './ai-account-routing.mjs';

async function signIn(binary, shadowHomePath, openBrowser, signal) {
  const env = { ...process.env, CODEX_HOME: shadowHomePath };
  delete env.OPENAI_API_KEY;
  delete env.CODEX_API_KEY;
  const child = spawn(binary, ['app-server', '-c', 'cli_auth_credentials_store="file"'], {
    cwd: shadowHomePath, env, signal, stdio: ['pipe', 'pipe', 'ignore'],
  });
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
        if (signal.aborted) throw signal.reason;
        if (startError?.code === 'ENOENT') throw new Error('Install Codex CLI to add an account.');
        throw new Error('Codex closed before sign-in finished.');
      }
      let frame;
      try { frame = JSON.parse(value); } catch { continue; }
      if (matches(frame)) return frame;
    }
  }

  try {
    send('initialize', { clientInfo: { name: 'modesty', title: 'Modesty', version: '1.0.0' } }, 1);
    if ((await receive(frame => frame.id === 1)).error) throw new Error('Could not start Codex sign-in.');
    send('initialized', {});
    send('account/login/start', { type: 'chatgpt' }, 2);
    const { result: login } = await receive(frame => frame.id === 2);
    if (login?.type !== 'chatgpt' || !login.loginId || !login.authUrl) throw new Error('Codex could not start browser sign-in.');
    const url = new URL(login.authUrl);
    if (url.origin !== 'https://auth.openai.com' || url.username || url.password) {
      throw new Error('Codex returned an unexpected sign-in address.');
    }
    openBrowser(url.href);
    const { params } = await receive(frame => frame.method === 'account/login/completed' && frame.params?.loginId === login.loginId);
    if (!params.success) throw new Error('Sign-in did not finish. Try Add account again.');
    send('account/read', { refreshToken: false }, 3);
    const { result } = await receive(frame => frame.id === 3);
    if (result?.account?.type !== 'chatgpt') throw new Error('Codex did not confirm the ChatGPT login.');
    await chmod(join(shadowHomePath, 'auth.json'), 0o600);
    return result.account;
  } finally {
    lines.close();
    child.kill();
    await exited;
  }
}

export async function addAccount(base, withT3, openBrowser, signal) {
  const scopes = ['providers:manage'];
  const config = await withT3(scopes, call => call('server.getConfig'));
  const providers = codexProviders(config);
  const active = providers.find(provider => provider.instanceId === config.settings?.defaultModelSelection?.instanceId);
  const source = active ?? providers.find(provider => provider.enabled && provider.installed) ?? providers[0];
  const settings = config.settings?.providerInstances?.[source?.instanceId]?.config;
  const group = source?.continuation?.groupKey;
  const groupHome = group?.startsWith('codex:home:') ? group.slice('codex:home:'.length) : '';
  const homePath = source?.runtimePaths?.homePath || groupHome || settings?.homePath || join(homedir(), '.codex');
  const localCodex = join(homedir(), '.local', 'bin', 'codex');
  const executable = settings?.setupMode !== 'managed' && settings?.binaryPath;
  const binaryPath = executable && executable !== 'codex' ? executable.replace(/^~(?=\/)/, homedir())
    : await access(localCodex, constants.X_OK).then(() => localCodex, () => 'codex');

  const instanceId = `modesty_${randomUUID()}`;
  const directory = join(base, 'modesty-codex-accounts');
  const shadowHomePath = join(directory, instanceId);
  await mkdir(directory, { recursive: true, mode: 0o700 });
  const loginHome = await mkdtemp(join(directory, '.login-'));
  let createdShadow = false;
  let keepHome = false;
  try {
    const account = await signIn(binaryPath, loginHome, openBrowser, signal);
    signal.throwIfAborted();
    // Codex creates local state during login. T3 needs a clean home for its shared links.
    await mkdir(shadowHomePath, { mode: 0o700 });
    createdShadow = true;
    await rename(join(loginHome, 'auth.json'), join(shadowHomePath, 'auth.json'));
    const instance = {
      driver: 'codex', enabled: true, usageAccess: 'allowed', displayName: account.email || 'ChatGPT',
      config: { setupMode: 'existing', binaryPath, homePath, shadowHomePath },
    };
    await withT3(scopes, async call => {
      signal.throwIfAborted();
      keepHome = true;
      let rejected = false;
      try {
        const updated = await call('server.updateSettings', {
          patch: {}, providerInstanceMutation: { operation: 'create', instanceId, instance },
        });
        if (updated?.providerInstances?.[instanceId]) return;
      } catch (error) {
        rejected = error.message === 'T3 Code rejected the request.';
      }
      const current = await call('server.getConfig').catch(() => null);
      if (current?.settings?.providerInstances?.[instanceId]) return;
      if (rejected && current?.settings?.providerInstances) keepHome = false;
      throw new Error('T3 Code could not confirm the new account. Refresh before retrying.');
    });
    return instanceId;
  } finally {
    await rm(loginHome, { recursive: true, force: true });
    if (createdShadow && !keepHome) await rm(shadowHomePath, { recursive: true, force: true });
  }
}
