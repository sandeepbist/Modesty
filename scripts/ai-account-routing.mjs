// T3 keeps its environment default and per-thread selections independently.
import { randomUUID } from 'node:crypto';
import { setTimeout as wait } from 'node:timers/promises';

export const list = value => Array.isArray(value) ? value : [];
export const timestamp = value => {
  const millis = typeof value === 'string' ? Date.parse(value) : NaN;
  return Number.isFinite(millis) ? Math.floor(millis / 1000) : null;
};

export function codexProviders(config) {
  return list(config?.providers).filter(provider => provider?.driver === 'codex' && typeof provider.instanceId === 'string');
}

export function chatGptEmail(auth) {
  return auth?.type === 'chatgpt' && typeof auth.email === 'string' ? auth.email.trim().toLowerCase() : '';
}

export function isBusy(thread) {
  return Boolean(thread.activeRunId || thread.activityRunStatus || thread.pendingRuntimeRequest ||
    list(thread.pendingBackgroundTasks).length || ['preparing', 'starting', 'running', 'waiting', 'queued'].includes(thread.status));
}

export function selectable(thread) {
  return thread && !thread.archivedAt && !thread.deletedAt && !thread.delegatedFrom && !thread.workflowRun &&
    thread.lineage?.kind !== 'subagent';
}

export function activeThread(thread) {
  return selectable(thread) && thread.settledOverride !== 'settled' &&
    (!thread.settledAt || thread.settledOverride === 'active') &&
    !(Date.parse(thread.snoozedUntil) > Date.now());
}

export function quotaResumeRun(thread) {
  return activeThread(thread) && !isBusy(thread) && thread.status === 'failed' && thread.lastErrorClass === 'usage_limit'
    ? thread.latestRunId ?? '' : '';
}

export function threadRecency(thread) {
  return Math.max(timestamp(thread.lastVisitedAt) ?? 0, timestamp(thread.latestUserAuthoredMessageAt) ?? 0,
    timestamp(thread.latestRunRequestedAt) ?? 0) || (timestamp(thread.updatedAt) ?? 0);
}

function accountReason(target) {
  if (!target?.enabled || !target.installed || target.availability === 'unavailable' || target.auth?.status !== 'authenticated') {
    return 'Enable and sign in to this provider in T3 Code.';
  }
  if (target.auth.type !== 'chatgpt') return 'Choose a Codex provider signed in with ChatGPT.';
  return list(target.models).some(model => !model.isLegacy) ? '' : 'T3 Code has not reported a model for this account.';
}

function compatible(current, target) {
  return Boolean(current?.continuation?.groupKey && current.continuation.groupKey === target?.continuation?.groupKey);
}

function selectionFor(target, selection) {
  if (list(target.models).some(model => model.slug === selection?.model)) {
    return { ...selection, instanceId: target.instanceId };
  }
  const models = list(target.models).filter(model => !model.isLegacy);
  const model = models.find(model => model.isDefault) ?? models[0];
  return { instanceId: target.instanceId, model: model.slug };
}

export function compatibilityReason(thread, current, target, settings) {
  if (!thread) return 'Select a T3 Code thread first.';
  if (thread.providerInstanceId === target?.instanceId) return 'This thread already uses this account.';
  const reason = accountReason(target);
  if (reason) return reason;
  if (!compatible(current, target)) return 'Use the same Codex home in T3 Code for this thread to continue.';
  if (settings?.projectSettingsOverrides?.[thread.projectId]?.providerInstances?.[target.instanceId]?.enabled === false) {
    return 'This account is disabled for the thread’s project.';
  }
  if (!list(target.models).some(model => model.slug === thread.modelSelection?.model)) {
    return 'This account does not offer the thread’s current model.';
  }
  return '';
}

export function switchReason(thread, current, target, settings) {
  return compatibilityReason(thread, current, target, settings) ||
    (isBusy(thread) ? 'Wait for this thread to finish its current work.' : '');
}

export function globalReason(target, activeAccountId) {
  return accountReason(target) || (target.instanceId === activeAccountId ? 'This is the default account.' : '');
}

export function canReadQuota(provider) {
  return provider.enabled && provider.installed && provider.auth?.status === 'authenticated' &&
    !provider.auth.subscriptionSharing && !provider.usageLimits?.needsUsageAccess;
}

function quota(provider, model, threshold, now) {
  const limits = provider.usageLimits;
  const checked = timestamp(limits?.checkedAt);
  let windows = list(limits?.windows).filter(window =>
    (!window.modelIds || window.modelIds.includes(model)) &&
    (!window.providerIds || window.providerIds.includes(model.split('/')[0])));
  if (windows.some(window => window.id === 'primary' || window.id === 'secondary')) {
    windows = windows.filter(window => window.id !== 'individual');
  }
  if (!canReadQuota(provider) || limits?.unavailable || checked === null || now - checked > 300 ||
      !windows.length || windows.some(window => !Number.isFinite(window.usedPercent) ||
        (timestamp(window.resetsAt) ?? Infinity) <= now)) return { state: 'unknown' };
  const used = Math.max(...windows.map(window => window.usedPercent));
  if (used < threshold) return { state: 'ready', used };
  const resets = windows.filter(window => window.usedPercent >= threshold).map(window => timestamp(window.resetsAt));
  return { state: 'limit', reset: resets.every(value => value !== null) ? Math.max(...resets) : null };
}

export function autopilotDecision(config, threshold, now = Date.now() / 1000) {
  const selection = config.settings?.defaultModelSelection;
  const providers = codexProviders(config);
  const active = providers.find(provider => provider.instanceId === selection?.instanceId);
  if (!active || accountReason(active)) return { state: 'Choose a Codex default to start Autopilot.' };
  const reading = quota(active, selection.model, threshold, now);
  if (reading.state === 'unknown') return { state: 'Waiting for fresh quota' };
  if (reading.state === 'ready') return { state: 'Watching quota' };

  const candidates = providers.filter(provider => provider !== active && canReadQuota(provider) && !accountReason(provider) &&
    compatible(active, provider) && provider.models.some(model => model.slug === selection.model))
    .map(provider => ({ id: provider.instanceId, ...quota(provider, selection.model, threshold, now) }));
  const next = candidates.filter(candidate => candidate.state === 'ready').sort((a, b) => a.used - b.used)[0];
  if (next) return { state: 'Switching accounts', target: next.id };
  if (candidates.some(candidate => candidate.state === 'unknown')) return { state: 'Waiting for fresh quota' };
  const resets = [reading, ...candidates].map(candidate => candidate.reset).filter(Number.isFinite);
  return { state: 'Waiting for quota reset', reset: resets.length ? Math.min(...resets) : null };
}

function planMoves(config, snapshot, target, pending) {
  const providers = new Map(codexProviders(config).map(provider => [provider.instanceId, provider]));
  const waiting = pending && new Map(Object.entries(pending.threads));
  const ready = [], deferred = [];
  let skipped = 0;
  for (const thread of list(snapshot.threads)) {
    const current = providers.get(thread?.providerInstanceId);
    if (!current || !activeThread(thread) || thread.providerInstanceId === target.instanceId) continue;
    if (waiting && waiting.get(thread.id) !== thread.providerInstanceId) continue;
    const reason = compatibilityReason(thread, current, target, config.settings);
    if (reason) { skipped++; continue; }
    (isBusy(thread) ? deferred : ready).push(thread);
  }
  return { ready, deferred, skipped };
}

export async function switchThread(thread, target, call) {
  try {
    await call('orchestration.dispatchCommand', { type: 'provider.switch', commandId: randomUUID(),
      threadId: thread.id, modelSelection: { ...thread.modelSelection, instanceId: target.instanceId } });
  } catch {
    // A lost response can arrive after commit. The caller checks T3’s snapshot.
  }
}

// A successful write may reach the read snapshot a frame later. Never replay it.
export async function confirmChange(read, confirmed) {
  let value = await read();
  for (const delay of [75, 200, 400]) {
    if (confirmed(value)) break;
    await wait(delay);
    value = await read();
  }
  return value;
}

export async function switchWholeAccount(config, snapshot, targetId, pending, call, shell, selectedId) {
  const target = codexProviders(config).find(provider => provider.instanceId === targetId);
  const problem = accountReason(target);
  if (problem) return { config, snapshot, error: problem, pending: null };
  if (pending && config.settings?.defaultModelSelection?.instanceId !== targetId) {
    return { config, snapshot, pending: null, warning: 'Deferred switches cleared after T3 Code’s default changed.' };
  }
  if (!pending && config.settings?.defaultModelSelection?.instanceId !== targetId) {
    const defaultModelSelection = selectionFor(target, config.settings?.defaultModelSelection);
    try {
      await call('server.updateSettings', { patch: { defaultModelSelection } });
    } catch {
      // Verify the default before touching any thread, including on acknowledgement loss.
    }
    config = await confirmChange(() => call('server.getConfig'), c => c.settings?.defaultModelSelection?.instanceId === targetId);
    if (config.settings?.defaultModelSelection?.instanceId !== targetId) {
      return { config, snapshot, pending: null, error: 'T3 Code did not confirm the new default account.' };
    }
    snapshot = await shell(true);
  }

  const { ready, deferred, skipped } = planMoves(config, snapshot, target, pending);
  ready.sort((a, b) => Number(b.id === selectedId) - Number(a.id === selectedId) || threadRecency(b) - threadRecency(a));
  const deadline = performance.now() + 8000;
  let attempted = 0;
  while (attempted < ready.length && performance.now() < deadline) {
    const batch = ready.slice(attempted, attempted + 12);
    await Promise.all(batch.map(thread => switchThread(thread, target, call)));
    attempted += batch.length;
  }
  const attemptedThreads = ready.slice(0, attempted);
  if (attempted) snapshot = await confirmChange(() => shell(true), current => {
    const moved = new Set(list(current.threads).filter(t => t.providerInstanceId === targetId).map(t => t.id));
    return attemptedThreads.every(thread => moved.has(thread.id));
  });
  const byId = new Map(list(snapshot.threads).map(thread => [thread.id, thread]));
  const moved = attemptedThreads.filter(thread => byId.get(thread.id)?.providerInstanceId === targetId).length;
  const blocked = attemptedThreads.filter(thread => {
    const current = byId.get(thread.id);
    return current?.providerInstanceId === thread.providerInstanceId && isBusy(current);
  });
  const remaining = [...deferred, ...ready.slice(attempted), ...blocked];
  const failed = attempted - moved - blocked.length;
  const notices = [];
  if (!pending) notices.push('Default account updated');
  if (moved) notices.push(`${moved} ${moved === 1 ? 'thread' : 'threads'} switched`);
  const warnings = [];
  if (skipped) warnings.push(`${skipped} incompatible ${skipped === 1 ? 'thread' : 'threads'}`);
  if (failed) warnings.push(`${failed} unconfirmed ${failed === 1 ? 'switch' : 'switches'}`);
  return { config, snapshot, notice: notices.join(' · '), warning: warnings.join(' · '),
    pending: remaining.length ? { target: targetId, threads: Object.fromEntries(remaining.map(thread =>
      [thread.id, thread.providerInstanceId])) } : null };
}
