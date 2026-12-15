#!/usr/bin/env node
import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { realpathSync } from 'node:fs';
import { constants, access, readFile, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual, promisify } from 'node:util';
import { cliAccountId, cliLauncherInstalled, readCodexProviders, selectCliAccount } from './ai-account-codex.mjs';
import { addAccount } from './ai-account-login.mjs';
import {
  activeThread, autopilotDecision, chatGptEmail, codexProviders, compatibilityReason, confirmChange, globalReason, isBusy, list,
  quotaResumeRun, selectable, switchReason, switchThread, switchWholeAccount, threadRecency, timestamp,
} from './ai-account-routing.mjs';

const exec = promisify(execFile);
const protocol = '2';
const timeout = 12000;
const name = (value, fallback = '') => typeof value === 'string' && value.trim() ? value.trim().slice(0, 200) : fallback;

function accountWindowPeriod(window) {
  if (window.modelIds || window.providerIds) return null;
  if (window.windowDurationMins != null) {
    return { 300: 'session', 10080: 'weekly' }[window.windowDurationMins] ?? null;
  }
  return ['session', 'weekly'].includes(window.kind) ? window.kind : null;
}

function visibleProviders(providers, settings, threads) {
  const referenced = new Set([settings?.defaultModelSelection?.instanceId, ...threads.map(t => t.providerInstanceId)]);
  for (const project of Object.values(settings?.projectSettingsOverrides ?? {})) {
    for (const id of Object.keys(project.providerInstances ?? {})) referenced.add(id);
  }
  const presets = new Map();
  for (const p of providers) {
    const preset = settings?.providerInstances?.[p.instanceId];
    const email = chatGptEmail(p.auth);
    const workspace = p.auth?.workspaceId;
    const group = p.continuation?.groupKey;
    if (!p.instanceId.startsWith('modesty_') || !preset?.config?.shadowHomePath || !email || !workspace || !group || globalReason(p, '')) continue;
    const { shadowHomePath, ...config } = preset.config;
    presets.set(p.instanceId, { email, workspace, group, preset: { ...preset, config } });
  }
  return providers.filter((p, index) => referenced.has(p.instanceId) || !presets.has(p.instanceId) ||
    !providers.some((other, i) => other !== p && (i < index || referenced.has(other.instanceId)) &&
      isDeepStrictEqual(presets.get(p.instanceId), presets.get(other.instanceId))));
}

export function projectDashboard(config, snapshot, selectedId, now = Date.now() / 1000) {
  if (!Array.isArray(config?.providers) || !Array.isArray(snapshot?.threads)) {
    throw new Error('T3 Code returned an unsupported account or thread response.');
  }
  const providers = codexProviders(config);
  const byId = new Map(providers.map(p => [p.instanceId, p]));
  const activeAccountId = byId.get(config.settings?.defaultModelSelection?.instanceId)?.instanceId ?? '';
  const projects = new Map(list(snapshot.projects).map(p => [p.id, p.title]));
  const recent = snapshot.threads.filter(t => selectable(t) && byId.has(t.providerInstanceId));
  recent.sort((a, b) => Number(activeThread(b)) - Number(activeThread(a)) || threadRecency(b) - threadRecency(a));
  const thread = recent.find(t => t.id === selectedId) ?? (recent.length === 1 ? recent[0] : null);
  const visibleThreads = recent.slice(0, 30);
  if (thread && !visibleThreads.includes(thread)) visibleThreads[visibleThreads.length - 1] = thread;
  return {
    activeAccountId,
    threadId: thread?.id ?? '',
    threads: visibleThreads.map(t => ({ id: t.id, title: name(t.title, 'Untitled thread'),
      project: name(projects.get(t.projectId)), accountId: t.providerInstanceId, busy: isBusy(t), resumeRunId: quotaResumeRun(t) })),
    accounts: visibleProviders(providers, config.settings, snapshot.threads).map(p => {
      const limits = p.usageLimits;
      const signedOut = p.auth?.status === 'unauthenticated';
      const updatedAt = signedOut ? null : timestamp(limits?.checkedAt);
      const windows = signedOut ? [] : list(limits?.windows).filter(w => Number.isFinite(w?.usedPercent)).map(w => ({
        id: w.id, label: name(w.label, 'Quota'), period: accountWindowPeriod(w),
        usedPercent: Math.max(0, Math.min(100, w.usedPercent)), resetsAt: timestamp(w.resetsAt),
      }));
      const stale = windows.length && (limits.unavailable || updatedAt === null || now - updatedAt > 600 ||
        windows.some(w => w.resetsAt !== null && w.resetsAt <= now));
      const status = signedOut ? 'signed-out' : stale ? 'stale' : windows.length ? 'ready' : 'unavailable';
      const selectReason = globalReason(p, '');
      const threadSwitchReasons = Object.fromEntries(visibleThreads.map(t =>
        [t.id, compatibilityReason(t, byId.get(t.providerInstanceId), p, config.settings)]));
      return { id: p.instanceId, label: name(p.displayName, 'Codex'), email: name(p.auth?.email),
        plan: name(p.auth?.label).replace(/^ChatGPT\b\s*/i, '').replace(/\s*Subscription$/i, ''),
        status, updatedAt, windows, available: p.availability !== 'unavailable', canSelect: !selectReason, selectReason,
        canQueueSwitch: p.auth?.status === 'authenticated' && p.auth.type === 'chatgpt' && p.enabled !== false,
        quotaHint: p.quotaHint || (limits?.needsUsageAccess ? 'Allow usage access for this provider in T3 Code.'
          : p.auth?.subscriptionSharing ? 'See limits in this account’s ChatGPT usage settings.'
          : p.availability === 'unavailable' ? 'T3 Code could not load this account.' : ''),
        resetCredits: signedOut ? null : limits?.resetCredits?.availableCount ?? null,
        resetCreditExpiresAt: signedOut ? null : timestamp(limits?.resetCredits?.nextExpiresAt),
        threadSwitchReasons };
    }),
  };
}

async function connect(base, scopes) {
  let port, host;
  try {
    const file = join(base, 'userdata', 'server-runtime.json');
    const record = JSON.parse(await readFile(file, 'utf8'));
    if (!Number.isInteger(record.pid) || record.pid < 1) throw new Error();
    const proc = `/proc/${record.pid}`;
    const [owner, metadata, cmd] = await Promise.all([stat(proc), stat(file), readFile(join(proc, 'cmdline'), 'utf8')]);
    const t3Process = cmd.split('\0').some(arg => /(?:^|\/)(?:t3|t3code)(?:$|[.-][^/]*)/.test(arg) ||
      /(?:^|\/)apps\/server\/dist\/bin\.mjs$/.test(arg));
    if (owner.uid !== process.getuid() || metadata.uid !== process.getuid() || !t3Process ||
        !Number.isInteger(record.port) || record.port < 1 || record.port > 65535) throw new Error();
    port = record.port;
    host = ['::', '::1', '[::1]'].includes(record.host) ? '[::1]' : '127.0.0.1';
  } catch {
    throw Object.assign(new Error('Open T3 Code on this machine, then refresh.'), { code: 'T3_OFFLINE' });
  }
  const installed = join(homedir(), '.t3', 'bin', 't3');
  const t3 = await access(installed, constants.X_OK).then(() => installed, () => 't3');
  let token;
  try {
    const args = ['auth', 'session', 'issue', '--base-dir', base, '--scope', 'orchestration:read',
      '--ttl', '1m', '--label', 'Modesty AI Accounts', '--token-only'];
    for (const scope of scopes) args.push('--scope', scope);
    token = (await exec(t3, args, { timeout, maxBuffer: 64 * 1024 })).stdout.trim();
    if (!token || /\s/.test(token)) throw new Error();
  } catch (error) {
    if (error.code === 'ENOENT') throw new Error('Install the T3 CLI from T3 Code, then refresh.');
    throw new Error('Could not start a local Modesty session with T3 Code.');
  }
  const headers = { Authorization: `Bearer ${token}`, 'x-t3-orchestration-protocol': protocol };
  async function http(path, method = 'GET') {
    const reply = await fetch(`http://${host}:${port}${path}`, { method, headers, redirect: 'error', signal: AbortSignal.timeout(timeout) });
    if (!reply.ok) throw new Error(reply.status === 426 ? 'This T3 Code version uses a different protocol.' : 'T3 Code rejected the local session.');
    return reply.json();
  }
  const { ticket } = await http('/api/auth/websocket-ticket/rpc', 'POST');
  if (typeof ticket !== 'string' || !ticket) throw new Error('T3 Code did not issue a socket ticket.');
  const socket = new WebSocket(`ws://${host}:${port}/ws?orchestrationProtocol=${protocol}&wsTicket=${encodeURIComponent(ticket)}`);
  return { socket, http };
}

function rpc(socket) {
  let id = 0;
  const waiting = new Map();
  const opened = new Promise((resolve, reject) => {
    const deadline = setTimeout(() => reject(new Error('T3 Code took too long to connect.')), timeout);
    socket.addEventListener('open', () => { clearTimeout(deadline); resolve(); }, { once: true });
    socket.addEventListener('error', () => { clearTimeout(deadline); reject(new Error('Could not connect to T3 Code.')); }, { once: true });
  });
  socket.addEventListener('message', event => {
    let frame;
    try { frame = JSON.parse(event.data); } catch { return; }
    if (frame._tag === 'Ping') { socket.send(JSON.stringify({ _tag: 'Pong' })); return; }
    if (frame._tag !== 'Exit') return;
    const request = waiting.get(String(frame.requestId));
    if (!request) return;
    if (frame.exit?._tag === 'Success') request.resolve(frame.exit.value);
    else request.reject(new Error('T3 Code rejected the request.'));
  });
  socket.addEventListener('close', () => {
    for (const request of waiting.values()) request.reject(new Error('T3 Code disconnected.'));
  });
  return async (tag, payload = {}) => {
    await opened;
    const requestId = String(++id);
    try {
      return await new Promise((resolve, reject) => {
        const stop = setTimeout(() => reject(new Error('T3 Code did not reply in time.')), timeout);
        const finish = fn => value => { clearTimeout(stop); fn(value); };
        waiting.set(requestId, { resolve: finish(resolve), reject: finish(reject) });
        try { socket.send(JSON.stringify({ _tag: 'Request', id: requestId, tag, payload, headers: [] })); }
        catch { finish(reject)(new Error('T3 Code disconnected.')); }
      });
    } finally { waiting.delete(requestId); }
  };
}

export async function syncDashboard(action, selectedId, accountId, call, shell, options = {}, selectCli) {
  const autopilot = options.autopilot === true;
  const threshold = Number.isInteger(options.threshold) && options.threshold >= 1 && options.threshold <= 100
    ? options.threshold : 90;
  let pending = options.pending ?? null;
  if (pending?.automatic && !autopilot) pending = null;
  let [config, snapshot] = await Promise.all([call('server.getConfig'), shell(action === 'switch-global' || (action === 'tick' && !!pending))]);
  let error = '', notice = '', warning = '';
  if (action === 'switch' || action === 'resume') {
    const needsFullSnapshot = !list(snapshot.threads).some(t => t.id === selectedId);
    if (needsFullSnapshot && selectedId) snapshot = await shell(true);
    const thread = list(snapshot.threads).find(t => selectable(t) && t.id === selectedId);
    const find = id => codexProviders(config).find(p => p.instanceId === id);
    const current = find(thread?.providerInstanceId);
    const target = find(accountId);
    if (action === 'switch') {
      error = current ? switchReason(thread, current, target, config.settings) : 'Choose a local Codex thread.';
    }
    if (action === 'resume') {
      if (!current || thread.modelSelection?.instanceId !== accountId || thread.providerInstanceId !== accountId ||
          !options.resumeRunId || quotaResumeRun(thread) !== options.resumeRunId) {
        error = 'This thread changed. Refresh before resuming.';
      } else {
        try {
          await call('orchestration.dispatchCommand', {
            type: 'message.dispatch', commandId: randomUUID(), threadId: thread.id, messageId: randomUUID(),
            text: '', attachments: [], modelSelection: thread.modelSelection,
            manualContinuationOfRunId: options.resumeRunId, dispatchMode: { type: 'start_immediately' },
            createdBy: 'user', creationSource: 'web',
          });
          notice = 'Resume requested';
        } catch {
          error = 'T3 Code did not confirm the resume. Check the thread before retrying.';
        }
        snapshot = await shell(needsFullSnapshot);
      }
    } else if (!error) {
      await switchThread(thread, target, call);
      snapshot = await confirmChange(() => shell(needsFullSnapshot),
        current => list(current.threads).some(t => t.id === thread.id && t.providerInstanceId === target.instanceId));
      const updated = list(snapshot.threads).find(t => t.id === thread.id);
      if (updated?.providerInstanceId === target.instanceId) {
        notice = `Thread switched to ${name(target.displayName, 'the selected account')}.`;
        if (pending?.threads[thread.id]) {
          const threads = { ...pending.threads };
          delete threads[thread.id];
          pending = Object.keys(threads).length ? { ...pending, threads } : null;
        }
      } else error = (updated && switchReason(updated, find(updated.providerInstanceId), target, config.settings))
        || 'T3 Code has not confirmed the switch. Refresh before trying again.';
    }
  }
  const currentDecision = () => autopilot ? autopilotDecision(config, threshold) : {};
  let decision = currentDecision();
  const canContinue = pending && (!pending.automatic || decision.state === 'Watching quota' ||
    pending.target !== config.settings?.defaultModelSelection?.instanceId);
  const targetId = action === 'switch-global' ? accountId : action === 'tick'
    ? decision.target || (canContinue ? pending.target : '') : '';
  if (targetId) {
    const continuing = action === 'tick' && !decision.target;
    const automatic = continuing ? pending.automatic === true : action === 'tick';
    const result = await switchWholeAccount(config, snapshot, targetId, continuing ? pending : null, call, shell, selectedId);
    ({ config, snapshot } = result);
    if (!result.error || continuing) pending = result.pending ? { ...result.pending, automatic } : null;
    error = result.error || error;
    notice = result.notice || notice;
    warning = result.warning || '';
    if (selectCli && !error && !continuing && config.settings?.defaultModelSelection?.instanceId === targetId) {
      try { await selectCli(targetId, config); }
      catch { warning = [warning, 'T3 switched. Select again to retry the terminal switch.'].filter(Boolean).join(' · '); }
    }
    decision = currentDecision();
  }
  const dashboard = projectDashboard(config, snapshot, selectedId);
  return { ...dashboard, error, notice, warning, pending,
    autopilotState: decision.target ? 'Ready to switch' : decision.state ?? '', autopilotResetAt: decision.reset ?? null };
}

async function withT3(base, scopes, work) {
  const { socket, http } = await connect(base, scopes);
  const shell = full => http('/api/orchestration/shell?omitIdleSubagents=1' + (full ? '' : '&omitOlderSettled=1'));
  try {
    return await work(rpc(socket), shell);
  } finally {
    if (socket.readyState < WebSocket.CLOSING) socket.close();
  }
}

function withCodexQuotas(base, call, onReading, reuseFresh = false) {
  let readings;
  return async (method, payload) => {
    const config = await call(method, payload);
    if (method !== 'server.getConfig') return config;
    if (reuseFresh && codexProviders(config).every(p => {
      const limits = p.usageLimits;
      return !p.enabled || limits?.needsUsageAccess || p.auth?.subscriptionSharing ||
        (!limits?.unavailable && timestamp(limits?.checkedAt) > Date.now() / 1000 - 300 &&
          limits.windows?.length && limits.windows.every(w => !w.resetsAt || Date.parse(w.resetsAt) > Date.now()));
    })) return config;
    readings ??= readCodexProviders(base, config, onReading).then(({ providers }) =>
      new Map(providers.map(provider => [provider.instanceId, provider])));
    const byId = await readings;
    const providers = config.providers.map(provider => {
      if (provider.driver !== 'codex') return provider;
      const reading = byId.get(provider.instanceId);
      return { ...provider, usageLimits: reading?.usageLimits, quotaHint: reading?.quotaHint,
        auth: { ...provider.auth, workspaceId: provider.auth?.workspaceId ?? reading?.auth?.workspaceId } };
    });
    return { ...config, providers };
  };
}

async function run(action, selectedId, accountId, options, base, cliLinked) {
  if (action === 'add') {
    const cancel = new AbortController();
    const stop = () => cancel.abort(new Error('Sign-in cancelled.'));
    process.once('SIGTERM', stop);
    try {
      const id = await addAccount(base, (scopes, work) => withT3(base, scopes, work),
        signInUrl => console.log(JSON.stringify({ signInUrl })),
        AbortSignal.any([cancel.signal, AbortSignal.timeout(600000)]));
      return await withT3(base, [], async (call, shell) => {
        await call('server.refreshProviders', { instanceId: id, fresh: true }).catch(() => {});
        const dashboard = await syncDashboard('status', selectedId, '', withCodexQuotas(base, call), shell, options);
        const added = dashboard.accounts.find(account => account.id === id);
        if (!added?.available) {
          dashboard.warning = 'Signed in, but T3 Code could not load the new account.';
        }
        return dashboard;
      }).catch(() => ({ error: 'Account added. Refresh when T3 Code is ready.' }));
    } finally {
      process.off('SIGTERM', stop);
    }
  }
  const selectCli = cliLinked && !options.applyQueued ? (id, config) => selectCliAccount(base, id, config) : undefined;
  const scopes = [];
  if (['switch', 'switch-global', 'resume', 'tick'].includes(action)) scopes.push('orchestration:operate');
  if (action === 'switch-global' || (action === 'tick' && options.autopilot === true)) scopes.push('settings:write');
  const refreshing = action === 'status' || action === 'refresh';
  const onReading = refreshing && options.progress === true ? (provider, settings) => {
    if (!provider.usageLimits?.windows?.length) return;
    const { accounts } = projectDashboard({ providers: [provider], settings }, { threads: [] }, '');
    console.log(JSON.stringify({ quotaReading: accounts[0], activeAccountId: settings.defaultModelSelection?.instanceId ?? '' }));
  } : undefined;
  try {
    return await withT3(base, scopes, async (call, shell) => {
      let standalone = false;
      // A manual switch needs provider readiness, not a network quota check for every login.
      const readQuotas = refreshing || (action === 'tick' && options.autopilot);
      const dashboard = await syncDashboard(action, selectedId, accountId,
        readQuotas ? withCodexQuotas(base, call, onReading, action === 'status') : call,
        refreshing ? full => shell(full).catch(() => { standalone = true; return { threads: [] }; }) : shell, options, selectCli);
      return standalone ? { ...dashboard, standalone: true } : dashboard;
    });
  } catch (error) {
    if (action === 'switch-global' && accountId && error.code === 'T3_OFFLINE') {
      await selectCli?.(accountId);
      return { waitingForT3: true };
    }
    if (!refreshing) throw error;
    const dashboard = projectDashboard(await readCodexProviders(base, undefined, onReading), { threads: [] }, '');
    const warning = dashboard.accounts.every(account => account.status === 'unavailable')
      ? dashboard.accounts[0]?.quotaHint || 'Codex CLI reported no accounts.' : '';
    return { ...dashboard, standalone: true, warning, pending: options.pending ?? null };
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  const [action, threadId = '', accountId = '', state = '{}'] = process.argv.slice(2);
  let cliLinked = false;
  const selectedCliAccount = () => cliLinked ? cliAccountId() : '';
  try {
    if (!['status', 'refresh', 'switch', 'switch-global', 'resume', 'tick', 'add'].includes(action)) throw new Error('Unknown account action.');
    const base = resolve(process.env.T3CODE_HOME || join(homedir(), '.t3'));
    const options = JSON.parse(state);
    cliLinked = await cliLauncherInstalled(action === 'switch-global' && !!accountId && !options.applyQueued);
    const result = await run(action, threadId, accountId, options, base, cliLinked);
    console.log(JSON.stringify({ ...result, cliAccountId: await selectedCliAccount() }));
  } catch (error) {
    const message = error.name === 'TimeoutError' && action === 'add' ? 'Sign-in timed out. Use Add account to try again.'
      : error instanceof TypeError || error.name === 'TimeoutError' ? 'The local T3 Code server did not respond.' : error.message;
    console.log(JSON.stringify({ error: message, cliAccountId: await selectedCliAccount() }));
  }
}
