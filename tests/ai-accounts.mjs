import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readdirSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { projectDashboard, syncDashboard } from '../scripts/ai-accounts.mjs';
import { addAccount } from '../scripts/ai-account-login.mjs';

const checkedAt = new Date().toISOString();
const resetsAt = new Date(Date.now() + 3600000).toISOString();
const makeAccount = (id, groupKey = 'shared') => ({
  instanceId: id, driver: 'codex', displayName: id, enabled: true, installed: true,
  auth: { status: 'authenticated', type: 'chatgpt', email: `${id}@example.test`, label: 'Plus', privateFixture: 'secret' },
  continuation: { groupKey }, models: [{ slug: 'test-model' }],
  usageLimits: { checkedAt, resetCredits: { availableCount: 0 }, windows: [
    { id: 'primary', kind: 'session', label: 'Session', windowDurationMins: 300, usedPercent: 0, resetsAt },
    { id: 'secondary', kind: 'weekly', label: 'Weekly', windowDurationMins: 10080, usedPercent: 100 },
  ] },
});
const config = { providers: [makeAccount('main'), makeAccount('backup'), makeAccount('isolated', 'separate')] };
config.providers[1].usageLimits.windows = [
  { id: 'primary', kind: 'weekly', label: 'Weekly', windowDurationMins: 10080, usedPercent: 42 },
  { id: 'monthly', kind: 'monthly', label: 'Monthly', windowDurationMins: 43200, usedPercent: 13 },
  { id: 'model', kind: 'session', label: 'Model limit', modelIds: ['test-model'], windowDurationMins: 300, usedPercent: 12 },
  { id: 'short', kind: 'session', label: '1-hour limit', windowDurationMins: 60, usedPercent: 28 },
];
delete config.providers[2].usageLimits.windows[0].windowDurationMins;
const selection = { instanceId: 'main', model: 'test-model', options: { reasoningEffort: 'high' } };
const thread = { id: 'work', title: 'Work', projectId: 'p', providerInstanceId: 'main', modelSelection: selection, status: 'idle' };
const spare = { ...thread, id: 'spare', title: 'Spare' };
const snapshot = { threads: [thread, spare, { ...thread, id: 'child', delegatedFrom: {} }], projects: [{ id: 'p', title: 'Project' }] };
let dashboard = projectDashboard(config, snapshot, '');
assert.equal(dashboard.threadId, '', 'Multiple candidates require an explicit selection');
assert.deepEqual(dashboard.threads.map(t => t.id), ['work', 'spare']);
assert.equal(dashboard.threads[0].project, 'Project');
assert.equal(dashboard.accounts[0].windows[0].usedPercent, 0);
assert.equal(dashboard.accounts[0].windows[1].resetsAt, null);
assert.deepEqual(dashboard.accounts[0].windows.map(w => w.period), ['session', 'weekly']);
assert.deepEqual(dashboard.accounts[1].windows.map(w => w.period), ['weekly', null, null, null]);
assert.equal(dashboard.accounts[2].windows[0].period, 'session');
assert.equal(dashboard.accounts[0].resetCredits, 0);
assert(!JSON.stringify(dashboard).includes('secret'));
assert.equal(dashboard.accounts[1].threadSwitchReasons.work, '');
assert.match(dashboard.accounts[2].threadSwitchReasons.work, /same Codex home/);
dashboard = projectDashboard(config, snapshot, 'work', Date.now() / 1000 + 700);
assert.equal(dashboard.accounts[0].status, 'stale');

const original = makeAccount('modesty_original');
original.auth.workspaceId = 'workspace';
const duplicate = { ...original, instanceId: 'modesty_duplicate' };
const different = { ...original, instanceId: 'modesty_different', auth: { ...original.auth, workspaceId: 'other-workspace' } };
const duplicateConfig = { providers: [original, duplicate, different], settings: {
  providerInstances: Object.fromEntries([original, duplicate, different].map(account => [account.instanceId, {
    driver: 'codex', config: { homePath: '/shared', shadowHomePath: `/accounts/${account.instanceId}` },
  }])),
} };
const rowIds = threads => projectDashboard(duplicateConfig, { threads }, '').accounts.map(account => account.id);
assert.deepEqual(rowIds([]), [original.instanceId, different.instanceId]);
duplicateConfig.settings.defaultModelSelection = { instanceId: duplicate.instanceId };
assert.deepEqual(rowIds([]), [duplicate.instanceId, different.instanceId]);
assert.deepEqual(rowIds([{ ...thread, providerInstanceId: original.instanceId }]),
  [original.instanceId, duplicate.instanceId, different.instanceId]);

let writes = [];
let current = snapshot;
let outcome = 'commit';
async function rpc(method, payload) {
  if (method === 'server.getConfig') return config;
  assert.equal(method, 'orchestration.dispatchCommand');
  assert.equal(payload.threadId, 'work');
  assert.equal(payload.type, 'provider.switch');
  assert.deepEqual(payload.modelSelection, { ...selection, instanceId: 'backup' });
  writes.push(payload);
  if (outcome !== 'reject') current = { ...snapshot, threads: [{ ...thread, providerInstanceId: 'backup' }, spare] };
  if (outcome !== 'commit') throw new Error('T3 rejected the request or its acknowledgement was lost');
  return { sequence: 1 };
}
const shell = async () => current;
dashboard = await syncDashboard('switch', 'work', 'backup', rpc, shell);
assert.match(dashboard.notice, /Next turn uses backup/);
assert.deepEqual(dashboard.threads.map(t => t.accountId), ['backup', 'main']);
assert.equal(writes.length, 1);

for (const status of ['running', 'preparing', 'waiting', 'queued']) {
  current = { ...snapshot, threads: [{ ...thread, status }, spare] };
  const running = projectDashboard(config, current, 'work');
  assert.equal(running.accounts.find(p => p.id === 'backup').threadSwitchReasons.work, '', 'Recheck busy snapshots on click');
  dashboard = await syncDashboard('switch', 'work', 'backup', rpc, shell);
  assert.match(dashboard.error, /finish its current work/);
}
current = snapshot;
dashboard = await syncDashboard('switch', 'work', 'isolated', rpc, shell);
assert.match(dashboard.error, /same Codex home/);
assert.equal(writes.length, 1);

outcome = 'reject';
dashboard = await syncDashboard('switch', 'work', 'backup', rpc, shell);
assert.match(dashboard.error, /has not confirmed/);
assert.equal(dashboard.threads[0].accountId, 'main');
assert.equal(writes.length, 2, 'Never resubmit a switch after a missing acknowledgement');

outcome = 'lost acknowledgement';
dashboard = await syncDashboard('switch', 'work', 'backup', rpc, shell);
assert.match(dashboard.notice, /Next turn uses backup/);
assert.equal(writes.length, 3);
current = snapshot;
outcome = 'commit';
dashboard = await syncDashboard('switch', 'work', 'backup', rpc, async full => full ? current : { threads: [spare] });
assert.equal(dashboard.threads.find(t => t.id === 'work').accountId, 'backup', 'Recover a selected thread omitted by the compact snapshot');

const routingConfig = structuredClone(config);
routingConfig.settings = { defaultModelSelection: selection, projectSettingsOverrides: {
  protected: { providerInstances: { backup: { enabled: false } } },
} };
routingConfig.providers.push(makeAccount('third'));
const usage = (id, used, reset = resetsAt) => {
  const provider = routingConfig.providers.find(provider => provider.instanceId === id);
  provider.usageLimits = { checkedAt, windows: [
    { id: 'primary', usedPercent: used, resetsAt: reset },
    { id: 'individual', usedPercent: 100 },
    { id: 'specific', modelIds: ['different-model'], usedPercent: 100 },
  ] };
};
usage('main', 85);
usage('backup', 10);
usage('third', 15);
usage('isolated', 0);
let routingThreads = [{ ...thread }, { ...spare, pendingBackgroundTasks: [{ taskId: 'job' }] },
  { ...thread, id: 'protected', projectId: 'protected' }, { ...thread, id: 'archived', archivedAt: checkedAt },
  { ...thread, id: 'workflow', workflowRun: {} }];
const routingWrites = [];
let allowDefaultWrite = true;
let failedProbe = '';
async function routingRpc(method, payload) {
  if (method === 'server.getConfig') return routingConfig;
  if (method === 'server.refreshProviders') {
    assert.equal(payload.instanceId, failedProbe);
    throw new Error('Could not refresh fixture quota');
  }
  routingWrites.push([method, payload]);
  if (method === 'server.updateSettings') {
    assert.deepEqual(Object.keys(payload.patch), ['defaultModelSelection']);
    if (allowDefaultWrite) Object.assign(routingConfig.settings, payload.patch);
  } else {
    assert.equal(method, 'orchestration.dispatchCommand');
    assert.equal(payload.type, 'provider.switch');
    routingThreads = routingThreads.map(t => t.id === payload.threadId ?
      { ...t, providerInstanceId: payload.modelSelection.instanceId, modelSelection: payload.modelSelection } : t);
  }
}
const routingShell = async full => ({ threads: full ? routingThreads : [], projects: [] });
const tick = (options = {}) => syncDashboard('tick', '', '', routingRpc, routingShell,
  { autopilot: true, threshold: 85, ...options });
dashboard = await tick({ autopilot: false });
assert.equal(dashboard.activeAccountId, 'main');
assert.equal(routingWrites.length, 0, 'Opt-in is required to rotate');
dashboard = await tick({ threshold: 90 });
assert.equal(dashboard.activeAccountId, 'main', 'Current reading below threshold');
dashboard = await tick();
assert.equal(dashboard.activeAccountId, 'backup', 'Choose the compatible account with the most headroom');
assert.equal(dashboard.warning, '1 incompatible thread');
assert.deepEqual(routingConfig.settings.defaultModelSelection, { ...selection, instanceId: 'backup' });
assert.deepEqual(dashboard.pending, { target: 'backup', threads: { spare: 'main' }, automatic: true });
assert.equal(routingThreads[0].providerInstanceId, 'backup');
assert.equal(routingThreads[1].providerInstanceId, 'main');
assert(routingThreads.slice(2).every(t => t.providerInstanceId === 'main'));
routingThreads[1].pendingBackgroundTasks = [];
const queued = dashboard.pending;
dashboard = await tick({ pending: queued, autopilot: false });
assert.equal(dashboard.pending, null);
assert.equal(routingThreads[1].providerInstanceId, 'main', 'Turning off Autopilot cancels deferred automatic switches');
usage('backup', 90);
usage('third', 90);
dashboard = await tick({ pending: queued });
assert.deepEqual(dashboard.pending, queued, 'Wait for headroom before applying deferred automatic switches');
assert.equal(routingThreads[1].providerInstanceId, 'main');
usage('backup', 10);
usage('third', 15);
dashboard = await tick({ pending: queued });
assert.equal(dashboard.pending, null);
assert.equal(routingThreads[1].providerInstanceId, 'backup', 'Move the deferred thread once idle');

usage('backup', 95);
dashboard = await tick();
assert.equal(dashboard.activeAccountId, 'third');
usage('third', 91);
const atLimit = routingWrites.length;
dashboard = await tick();
assert.equal(dashboard.autopilotState, 'Waiting for quota reset');
assert.equal(dashboard.autopilotResetAt, Math.floor(Date.parse(resetsAt) / 1000));
assert.equal(routingWrites.length, atLimit);
usage('main', 0, new Date(Date.now() - 1000).toISOString());
dashboard = await tick();
assert.equal(dashboard.autopilotState, 'Waiting for fresh quota');
assert.equal(routingWrites.length, atLimit, 'Elapsed reset time alone does not qualify an account');
usage('main', 0);
failedProbe = 'main';
routingConfig.providers.find(p => p.instanceId === failedProbe).usageLimits.checkedAt = new Date(Date.now() - 90000).toISOString();
dashboard = await tick();
assert.equal(dashboard.activeAccountId, 'third', 'A failed refresh prevents using a cached candidate');
assert.equal(dashboard.accounts.find(p => p.id === failedProbe).status, 'stale');
usage('main', 0);
dashboard = await tick();
assert.equal(dashboard.activeAccountId, 'main', 'Resume once T3 reports headroom after reset');

allowDefaultWrite = false;
const rejected = routingWrites.length;
dashboard = await syncDashboard('switch-global', '', 'backup', routingRpc, routingShell);
assert.match(dashboard.error, /did not confirm the new default/);
assert.equal(routingWrites.length, rejected + 1, 'Never move threads before the default is confirmed');
allowDefaultWrite = true;
dashboard = await syncDashboard('switch-global', '', 'isolated', routingRpc, routingShell);
assert.equal(dashboard.activeAccountId, 'isolated');
assert(routingThreads.every(t => t.providerInstanceId !== 'isolated'), 'Leave incompatible histories on their original providers');
routingThreads = Array.from({ length: 30 }, (_, index) => ({ ...thread, id: `batch-${index}`,
  updatedAt: new Date(1000 * index).toISOString() }));
routingThreads.push({ ...thread, id: 'still-running', status: 'running' });
const beforeBatch = routingWrites.length;
dashboard = await syncDashboard('switch-global', 'batch-0', 'backup', routingRpc, routingShell);
const batchOrder = routingWrites.slice(beforeBatch + 1).map(([, payload]) => payload.threadId);
assert.deepEqual(batchOrder.slice(0, 3), ['batch-0', 'batch-29', 'batch-28'], 'Prioritize the selected and most recent threads');
assert.equal(batchOrder.length, 30, 'Switch all idle threads within the request when possible');
assert.match(dashboard.notice, /30 threads switched/);
assert.deepEqual(dashboard.pending, { target: 'backup', threads: { 'still-running': 'main' }, automatic: false });
const temporary = mkdtempSync(join(tmpdir(), 'modesty-accounts-'));
try {
  const linked = join(temporary, 'ai-accounts.mjs');
  symlinkSync(fileURLToPath(new URL('../scripts/ai-accounts.mjs', import.meta.url)), linked);
  const output = execFileSync(process.execPath, [linked, 'invalid'], { encoding: 'utf8', timeout: 5000 });
  assert.equal(JSON.parse(output).error, 'Unknown account action.');

  const codex = join(temporary, 'codex');
  writeFileSync(codex, `#!${process.execPath}
const { createInterface } = require('node:readline');
const { mkdirSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const send = frame => console.log(JSON.stringify(frame));
createInterface({ input: process.stdin }).on('line', line => {
  const { id, method } = JSON.parse(line);
  if (method === 'initialize') send({ id, result: {} });
  if (method === 'account/login/start') {
    mkdirSync(join(process.env.CODEX_HOME, 'skills'));
    writeFileSync(join(process.env.CODEX_HOME, 'state_5.sqlite'), 'login runtime state');
    send({ id, result: { type: 'chatgpt', loginId: 'fixture', authUrl: 'https://auth.openai.com/oauth/authorize' } });
    writeFileSync(join(process.env.CODEX_HOME, 'auth.json'), '{}');
    send({ method: 'account/login/completed', params: { loginId: 'fixture', success: true } });
  }
  if (method === 'account/read') send({ id, result: { account: { type: 'chatgpt', email: 'new@example.test' } } });
  if (method === 'account/rateLimits/read') send({ id, result: { accountId: 'new-workspace' } });
});
`, { mode: 0o700 });
  const providerInstances = { main: { config: { binaryPath: codex } } };
  const sharedHome = join(temporary, 'shared-codex');
  const main = makeAccount('main', `codex:home:${sharedHome}`);
  Object.assign(main.auth, { email: 'New@example.test', workspaceId: 'other-workspace' });
  const enrollmentConfig = { providers: [main],
    settings: { providerInstances } };
  const withT3 = async (scopes, work) => {
    assert.deepEqual(scopes, ['providers:manage']);
    return work(async (method, payload) => {
      if (method === 'server.getConfig') return structuredClone(enrollmentConfig);
      assert.equal(method, 'server.updateSettings');
      assert.deepEqual(payload.patch, {});
      const { operation, instanceId, instance } = payload.providerInstanceMutation;
      assert.equal(operation, 'create');
      assert.deepEqual(readdirSync(instance.config.shadowHomePath), ['auth.json']);
      providerInstances[instanceId] = instance;
      return { providerInstances };
    });
  };
  const checkUrl = url => assert.equal(new URL(url).origin, 'https://auth.openai.com');
  const id = await addAccount(temporary, withT3, checkUrl, AbortSignal.timeout(10000));
  const enrolled = providerInstances[id];
  assert.equal(enrolled.displayName, 'new@example.test');
  assert.equal(enrolled.config.homePath, sharedHome);
  assert.equal(statSync(join(enrolled.config.shadowHomePath, 'auth.json')).mode & 0o777, 0o600);
  const connected = makeAccount(id);
  Object.assign(connected.auth, { email: 'NEW@example.test', workspaceId: 'new-workspace' });
  await assert.rejects(addAccount(temporary, withT3, url => {
    checkUrl(url);
    enrollmentConfig.providers.push(connected);
  }, AbortSignal.timeout(10000)), /This ChatGPT account is already connected/);
  delete connected.auth.workspaceId;
  await assert.rejects(addAccount(temporary, withT3, checkUrl, AbortSignal.timeout(10000)), /could not verify a different workspace/);
  const cancel = new AbortController();
  await assert.rejects(addAccount(temporary, withT3, url => {
    checkUrl(url);
    cancel.abort(new Error('Sign-in cancelled.'));
  }, AbortSignal.any([cancel.signal, AbortSignal.timeout(10000)])), /Sign-in cancelled/);
  assert.deepEqual(Object.keys(providerInstances), ['main', id]);
  assert.deepEqual(readdirSync(join(temporary, 'modesty-codex-accounts')), [id]);
} finally {
  rmSync(temporary, { recursive: true });
}
console.log('PASS AI Accounts quotas, switching, Autopilot rotation, and browser enrollment');
