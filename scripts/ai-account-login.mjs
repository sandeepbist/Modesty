import { randomUUID } from 'node:crypto';
import { chmod, mkdir, mkdtemp, rename, rm } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { codexBinary, withCodex } from './ai-account-codex.mjs';
import { chatGptEmail, codexProviders } from './ai-account-routing.mjs';

async function signIn(binary, shadowHomePath, openBrowser, signal) {
  return withCodex(binary, { directory: shadowHomePath, fileAuth: true }, signal, async ({ request, receive }) => {
    const { result: login } = await request('account/login/start', { type: 'chatgpt' });
    if (login?.type !== 'chatgpt' || !login.loginId || !login.authUrl) throw new Error('Codex could not start browser sign-in.');
    const url = new URL(login.authUrl);
    if (url.origin !== 'https://auth.openai.com' || url.username || url.password) {
      throw new Error('Codex returned an unexpected sign-in address.');
    }
    openBrowser(url.href);
    const { params } = await receive(frame => frame.method === 'account/login/completed' && frame.params?.loginId === login.loginId);
    if (!params.success) throw new Error('Sign-in did not finish. Try Add account again.');
    const { result } = await request('account/read', { refreshToken: false });
    if (result?.account?.type !== 'chatgpt') throw new Error('Codex did not confirm the ChatGPT login.');
    await chmod(join(shadowHomePath, 'auth.json'), 0o600);
    const { result: limits } = await request('account/rateLimits/read', {});
    return { ...result.account, workspaceId: limits?.accountId };
  }).catch(error => {
    if (error.code === 'ENOENT') throw new Error('Install Codex CLI to add an account.');
    throw error;
  });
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
  const binaryPath = await codexBinary(settings);

  const instanceId = `modesty_${randomUUID()}`;
  const directory = join(base, 'modesty-codex-accounts');
  const shadowHomePath = join(directory, instanceId);
  await mkdir(directory, { recursive: true, mode: 0o700 });
  const loginHome = await mkdtemp(join(directory, '.login-'));
  let createdShadow = false;
  let keepHome = false;
  try {
    const account = await signIn(binaryPath, loginHome, openBrowser, signal);
    await withT3(scopes, async call => {
      const current = await call('server.getConfig');
      const email = chatGptEmail(account);
      const matches = codexProviders(current).filter(p => p.auth?.status === 'authenticated' && email &&
        chatGptEmail(p.auth) === email);
      if (account.workspaceId && matches.some(p => p.auth.workspaceId === account.workspaceId)) {
        throw new Error('This ChatGPT account is already connected.');
      }
      if (matches.some(p => !p.auth.workspaceId || !account.workspaceId)) {
        throw new Error('This email is already connected. Codex could not verify a different workspace.');
      }
      signal.throwIfAborted();
      // Codex creates local state during login. T3 needs a clean home for its shared links.
      await mkdir(shadowHomePath, { mode: 0o700 });
      createdShadow = true;
      await rename(join(loginHome, 'auth.json'), join(shadowHomePath, 'auth.json'));
      const instance = {
        driver: 'codex', enabled: true, usageAccess: 'allowed', displayName: account.email || 'ChatGPT',
        environment: [{ name: 'CODEX_SQLITE_HOME', value: homePath, sensitive: false }],
        config: { setupMode: 'existing', binaryPath, homePath, shadowHomePath },
      };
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
      const confirmed = await call('server.getConfig').catch(() => null);
      if (confirmed?.settings?.providerInstances?.[instanceId]) return;
      if (rejected && confirmed?.settings?.providerInstances) keepHome = false;
      throw new Error('T3 Code could not confirm the new account. Refresh before retrying.');
    });
    return instanceId;
  } finally {
    await rm(loginHome, { recursive: true, force: true });
    if (createdShadow && !keepHome) await rm(shadowHomePath, { recursive: true, force: true });
  }
}
