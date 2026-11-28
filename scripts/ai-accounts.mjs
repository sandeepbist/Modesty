#!/usr/bin/env node
// T3 owns the account credentials, provider health, and thread mutations.
import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { realpathSync } from 'node:fs';
import { constants, access, readFile, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const protocol = '2';
const timeout = 12000;
const busyStatuses = new Set(['preparing', 'starting', 'running', 'waiting', 'queued']);
const list = value => Array.isArray(value) ? value : [];
const name = (value, fallback = '') => typeof value === 'string' && value.trim() ? value.trim().slice(0, 200) : fallback;
const timestamp = value => {
  const millis = typeof value === 'string' ? Date.parse(value) : NaN;
  return Number.isFinite(millis) ? Math.floor(millis / 1000) : null;
};

export function isBusy(thread) {
  return Boolean(thread.activeRunId || thread.pendingRuntimeRequest || busyStatuses.has(thread.status));
}

export function switchReason(thread, current, target) {
  if (!thread) return 'Select a T3 Code thread first.';
  if (isBusy(thread)) return 'Wait for this thread to finish its current turn.';
  if (!target?.enabled || !target.installed || target.auth?.status !== 'authenticated') {
    return 'Enable and sign in to this provider in T3 Code.';
  }
  if (target.auth.type !== 'chatgpt') return 'Choose a Codex provider signed in with ChatGPT.';
  if (thread.providerInstanceId === target.instanceId) return 'This thread already uses this account.';
  const group = current?.continuation?.groupKey;
  if (!group || group !== target.continuation?.groupKey) {
    return 'Use the same Codex home in T3 Code for this thread to continue.';
  }
  if (!list(target.models).some(model => model.slug === thread.modelSelection?.model)) {
    return 'This account does not offer the thread’s current model.';
  }
  return '';
}

function selectable(thread) {
  return thread && !thread.archivedAt && !thread.deletedAt && !thread.delegatedFrom && thread.lineage?.kind !== 'subagent';
}

export function projectDashboard(config, snapshot, selectedId, now = Date.now() / 1000) {
  if (!Array.isArray(config?.providers) || !Array.isArray(snapshot?.threads)) {
    throw new Error('T3 Code returned an unsupported account or thread response.');
  }
  const providers = config.providers.filter(p => p?.driver === 'codex' && typeof p.instanceId === 'string');
  const byId = new Map(providers.map(p => [p.instanceId, p]));
  const projects = new Map(list(snapshot.projects).map(p => [p.id, p.title]));
  const recent = snapshot.threads.filter(t => selectable(t) && byId.has(t.providerInstanceId));
  recent.sort((a, b) => (timestamp(b.lastVisitedAt ?? b.updatedAt) ?? 0) - (timestamp(a.lastVisitedAt ?? a.updatedAt) ?? 0));
  const thread = recent.find(t => t.id === selectedId) ?? (recent.length === 1 ? recent[0] : null);
  const visibleThreads = recent.slice(0, 30);
  if (thread && !visibleThreads.includes(thread)) visibleThreads[visibleThreads.length - 1] = thread;
  return {
    threadId: thread?.id ?? '',
    threads: visibleThreads.map(t => ({ id: t.id, title: name(t.title, 'Untitled thread'),
      project: name(projects.get(t.projectId)), accountId: t.providerInstanceId, busy: isBusy(t) })),
    accounts: providers.map(p => {
      const limits = p.usageLimits;
      const signedOut = p.auth?.status === 'unauthenticated';
      const updatedAt = signedOut ? null : timestamp(limits?.checkedAt);
      const windows = signedOut ? [] : list(limits?.windows).filter(w => Number.isFinite(w?.usedPercent)).map(w => ({
        id: w.id, label: name(w.label, 'Quota'), usedPercent: Math.max(0, Math.min(100, w.usedPercent)), resetsAt: timestamp(w.resetsAt),
      }));
      const stale = windows.length && (limits.unavailable || updatedAt === null || now - updatedAt > 600 ||
        windows.some(w => w.resetsAt !== null && w.resetsAt <= now));
      const status = signedOut ? 'signed-out' : stale ? 'stale' : windows.length ? 'ready' : 'unavailable';
      const threadSwitchReasons = Object.fromEntries(visibleThreads.map(t =>
        [t.id, switchReason(t, byId.get(t.providerInstanceId), p)]));
      return { id: p.instanceId, label: name(p.displayName, 'Codex'), email: name(p.auth?.email),
        plan: name(p.auth?.label), status, updatedAt, windows,
        quotaHint: limits?.needsUsageAccess ? 'Allow usage access for this provider in T3 Code.'
          : p.auth?.subscriptionSharing ? 'See limits in this account’s ChatGPT usage settings.' : '',
        resetCredits: signedOut ? null : limits?.resetCredits?.availableCount ?? null,
        resetCreditExpiresAt: signedOut ? null : timestamp(limits?.resetCredits?.nextExpiresAt),
        threadSwitchReasons };
    }),
  };
}

async function connect(base, write) {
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
    throw new Error('Open T3 Code on this machine, then refresh.');
  }
  const installed = join(homedir(), '.t3', 'bin', 't3');
  const t3 = await access(installed, constants.X_OK).then(() => installed, () => 't3');
  let token;
  try {
    const args = ['auth', 'session', 'issue', '--base-dir', base, '--scope', 'orchestration:read',
      '--ttl', '1m', '--label', 'Modesty AI Accounts', '--token-only'];
    if (write) args.push('--scope', 'orchestration:operate');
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

export async function syncDashboard(action, selectedId, accountId, call, shell) {
  let [config, snapshot] = await Promise.all([call('server.getConfig'), shell()]);
  let refreshError = '';
  if (action !== 'switch') {
    const ids = list(config.providers).filter(p => p.driver === 'codex' && p.enabled && p.installed &&
      p.auth?.status === 'authenticated' && !p.auth.subscriptionSharing && !p.usageLimits?.needsUsageAccess &&
      (action === 'refresh' || Date.now() / 1000 - (timestamp(p.usageLimits?.checkedAt) ?? 0) > 300)).map(p => p.instanceId);
    if (ids.length) {
      const refreshed = await Promise.allSettled(ids.map(instanceId => call('server.refreshProviders', { instanceId, limitsOnly: true })));
      config = await call('server.getConfig');
      if (refreshed.some(result => result.status === 'rejected')) {
        refreshError = 'Some quotas could not refresh. Showing T3 Code’s last readings.';
      }
    }
  }
  if (action === 'switch') {
    const thread = list(snapshot.threads).find(t => selectable(t) && t.id === selectedId);
    const find = id => list(config.providers).find(p => p.driver === 'codex' && p.instanceId === id);
    const current = find(thread?.providerInstanceId);
    const target = find(accountId);
    const reason = current ? switchReason(thread, current, target) : 'Choose a local Codex thread.';
    if (reason) return { ...projectDashboard(config, snapshot, selectedId), error: reason };
    try {
      await call('orchestration.dispatchCommand', { type: 'provider.switch', commandId: randomUUID(),
        threadId: thread.id, modelSelection: { ...thread.modelSelection, instanceId: target.instanceId } });
    } catch {
      // A lost response can arrive after T3 accepts the command. Check before reporting failure.
    }
    snapshot = await shell();
    const switched = list(snapshot.threads).some(t => t.id === thread.id && t.providerInstanceId === target.instanceId);
    return { ...projectDashboard(config, snapshot, selectedId), ...(switched ?
      { notice: `Next turn uses ${name(target.displayName, 'the selected account')}.` } :
      { error: 'T3 Code has not confirmed the switch. Refresh before trying again.' }) };
  }
  return { ...projectDashboard(config, snapshot, selectedId), error: refreshError };
}

async function run(action, selectedId, accountId, base) {
  const { socket, http } = await connect(base, action === 'switch');
  const shell = () => http('/api/orchestration/shell?omitIdleSubagents=1&omitOlderSettled=1');
  try {
    return await syncDashboard(action, selectedId, accountId, rpc(socket), shell);
  } finally {
    if (socket.readyState < WebSocket.CLOSING) socket.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  const [action, threadId = '', accountId = ''] = process.argv.slice(2);
  try {
    if (!['status', 'refresh', 'switch'].includes(action)) throw new Error('Unknown account action.');
    const base = resolve(process.env.T3CODE_HOME || join(homedir(), '.t3'));
    console.log(JSON.stringify(await run(action, threadId, accountId, base)));
  } catch (error) {
    const message = error instanceof TypeError || error.name === 'TimeoutError' ? 'The local T3 Code server did not respond.' : error.message;
    console.log(JSON.stringify({ error: message }));
  }
}
