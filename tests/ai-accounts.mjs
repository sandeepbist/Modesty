import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, rmSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { projectDashboard, syncDashboard } from '../scripts/ai-accounts.mjs';

const checkedAt = new Date().toISOString();
const resetsAt = new Date(Date.now() + 3600000).toISOString();
const makeAccount = (id, groupKey = 'shared') => ({
  instanceId: id, driver: 'codex', displayName: id, enabled: true, installed: true,
  auth: { status: 'authenticated', type: 'chatgpt', email: `${id}@example.test`, label: 'Plus', privateFixture: 'secret' },
  continuation: { groupKey }, models: [{ slug: 'test-model' }],
  usageLimits: { checkedAt, resetCredits: { availableCount: 0 }, windows: [
    { id: 'session', label: '5 hours', usedPercent: 0, resetsAt },
    { id: 'weekly', label: 'Weekly', usedPercent: 100 },
  ] },
});
const config = { providers: [makeAccount('main'), makeAccount('backup'), makeAccount('isolated', 'separate')] };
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
assert.equal(dashboard.accounts[0].resetCredits, 0);
assert(!JSON.stringify(dashboard).includes('secret'));
assert.equal(dashboard.accounts[1].threadSwitchReasons.work, '');
assert.match(dashboard.accounts[2].threadSwitchReasons.work, /same Codex home/);
dashboard = projectDashboard(config, snapshot, 'work', Date.now() / 1000 + 700);
assert.equal(dashboard.accounts[0].status, 'stale');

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
  dashboard = await syncDashboard('switch', 'work', 'backup', rpc, shell);
  assert.match(dashboard.error, /finish its current turn/);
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
const temporary = mkdtempSync(join(tmpdir(), 'modesty-accounts-'));
try {
  const linked = join(temporary, 'ai-accounts.mjs');
  symlinkSync(fileURLToPath(new URL('../scripts/ai-accounts.mjs', import.meta.url)), linked);
  const output = execFileSync(process.execPath, [linked, 'invalid'], { encoding: 'utf8', timeout: 5000 });
  assert.equal(JSON.parse(output).error, 'Unknown account action.');
} finally {
  rmSync(temporary, { recursive: true });
}
console.log('PASS AI Accounts quota projection, switch guards, model preservation, and read-back');
