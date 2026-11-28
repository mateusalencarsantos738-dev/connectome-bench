const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'action-source.js', 'agent-contract.js']) {
  runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), { window, performance });
}
const { AgentContract, ActionSource, MusicTimeline, MockData } = window;
const demoSequence = () => MusicTimeline.fromChannels(MockData);
const plain = value => JSON.parse(JSON.stringify(value));
const notes = (...items) => MusicTimeline.normalize(items.map(([channel, timestampMs, sustainMs], i) => ({ type: 'NOTE_EVENT', eventId: `n${i}`, channel, timestampMs, durationMs: 180, ...(sustainMs ? { sustainMs } : {}) })), 4000);
// A clock whose consecutive (start, end) readings differ by the given durations, so measurements are exact.
const clockWith = durations => { let i = 0, t = 0, start = true; return () => { if (start) { start = false; return t; } start = true; t += durations[i++ % durations.length]; return t; }; };
const idle = (extra = {}) => ({ kind: 'scripted-test', label: 'idle', decide: () => [], reset() {}, ...extra });

test('observation shows only notes inside [-pastMs, +lookaheadMs], in sequence order, with the fields an agent may use', () => {
  const sequence = notes(['E1', 100], ['E2', 700], ['E3', 705], ['E4', 900, 1500], ['E5', 3000]);
  const obs = AgentContract.buildObservation(sequence, 100, { lookaheadMs: 600, pastMs: 200, tickMs: 10 });
  assert.equal(obs.schema, 'mosca-observation/1'); assert.equal(obs.timeMs, 100); assert.equal(obs.tickMs, 10); assert.equal(obs.durationMs, 4000);
  assert.deepEqual(plain(obs.upcoming), [{ id: 'n0', channel: 'E1', inMs: 0, holdMs: 0 }, { id: 'n1', channel: 'E2', inMs: 600, holdMs: 0 }]);
  const later = AgentContract.buildObservation(sequence, 905, { lookaheadMs: 600, pastMs: 200, tickMs: 10 });
  assert.deepEqual(plain(later.upcoming.map(item => item.id)), ['n2', 'n3'], 'n1 is 205 ms past (beyond pastMs, dropped); n2 is exactly 200 ms past (kept); n3 is 5 ms past');
  assert.equal(later.upcoming.find(item => item.id === 'n3').holdMs, 1500);
  assert.ok(!AgentContract.buildObservation(sequence, 0, { lookaheadMs: 600, pastMs: 200, tickMs: 10 }).upcoming.some(item => item.id === 'n4'), 'never shows beyond the lookahead');
  assert.ok(Object.isFrozen(obs) && Object.isFrozen(obs.upcoming) && Object.isFrozen(obs.upcoming[0]));
  assert.ok(!('eventId' in obs.upcoming[0]) && !('timestampMs' in obs.upcoming[0]), 'only inMs is exposed, not absolute score times');
});

test('an agent can never see a note before it is lookaheadMs away, whatever the frame pattern', () => {
  const sequence = demoSequence(), seenFirstAt = new Map();
  const spy = idle({ observation: { lookaheadMs: 400, pastMs: 100 }, decide(obs) {
    assert.ok(obs.upcoming.every(item => item.inMs <= 400 && item.inMs >= -100));
    for (const item of obs.upcoming) if (!seenFirstAt.has(item.id)) seenFirstAt.set(item.id, obs.timeMs);
    return [];
  } });
  const runner = AgentContract.createRunner(spy, { sequence });
  for (let t = 0; t <= 4000; t += 33) runner.due(t);
  for (const event of sequence.events) {
    const first = seenFirstAt.get(event.eventId);
    // First seen on the first fixed tick (a multiple of 10 ms, never negative) at which it is within 400 ms.
    assert.equal(first, Math.max(0, Math.ceil((event.timestampMs - 400) / 10) * 10), `${event.eventId} first seen at ${first}`);
  }
});

test('runner rejects invalid agents and invalid actions', () => {
  const sequence = demoSequence();
  for (const bad of [null, {}, { decide() {} }, { reset() {} }]) assert.throws(() => AgentContract.createRunner(bad, { sequence }), /decide\(\) e reset\(\)/);
  assert.throws(() => AgentContract.createRunner(idle(), {}), /Sequência inválida/);
  for (const tickMs of [0, 4, 51, 10.5]) assert.throws(() => AgentContract.createRunner(idle(), { sequence, tickMs }), /tickMs/);
  const run = actions => AgentContract.createRunner(idle({ decide: () => actions }), { sequence }).due(0);
  assert.throws(() => run(null), /lista/);
  assert.throws(() => run([{ channel: 'E9', atMs: 5 }]), /Canal/);
  assert.throws(() => run([null]), /Canal/);
  assert.throws(() => run([{ channel: 'E1', atMs: NaN }]), /intervalo/);
  assert.throws(() => run([{ channel: 'E1', atMs: -5 }]), /intervalo/, 'an action cannot be in the past');
  assert.throws(() => run([{ channel: 'E1', atMs: sequence.durationMs + 1 }]), /intervalo/);
  assert.throws(() => AgentContract.createRunner(idle(), { sequence }).due(Infinity), /Posição/);
  assert.deepEqual(plain(run([{ channel: 'E1', atMs: 0 }])), [{ channel: 'E1', atMs: 0 }]);
});

test('runner delivers each action once, in order, at its own time, independent of frame pattern; reset replays', () => {
  const sequence = demoSequence(), script = () => ActionSource.createScripted([{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 100 }, { channel: 'E3', atMs: 405 }]);
  const collect = step => { const runner = AgentContract.createRunner(script(), { sequence }), out = [];
    for (let t = 0; t <= 4000; t += step) out.push(...runner.due(t)); out.push(...runner.due(4000)); return plain(out); };
  const expected = [{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 100 }, { channel: 'E3', atMs: 405 }];
  for (const step of [1, 7, 16, 33, 4000]) assert.deepEqual(collect(step), expected, `step ${step}`);
  const runner = AgentContract.createRunner(script(), { sequence });
  assert.deepEqual(plain(runner.due(99)), []);
  assert.equal(runner.due(100).length, 2); assert.equal(runner.due(100).length, 0); assert.equal(runner.due(4000).length, 1); assert.equal(runner.due(4000).length, 0);
  runner.reset(); assert.equal(runner.due(4000).length, 3);
});

test('actions do not depend on the clock used for measurement', () => {
  const sequence = demoSequence(), run = now => { const runner = AgentContract.createRunner(ActionSource.createReactive({ seed: 3 }), { sequence, now }), out = [];
    for (let t = 0; t <= 4000; t += 16) out.push(...runner.due(t)); return JSON.stringify(out); };
  assert.equal(run(clockWith([1])), run(clockWith([5, 0.25, 9])));
  assert.equal(run(clockWith([1])), run(() => 0));
});

test('decision latency is measured around decide() only, reported in its own schema, and cleared by reset', () => {
  const sequence = MusicTimeline.normalize([], 100), runner = AgentContract.createRunner(idle(), { sequence, now: clockWith([1, 2, 3, 4]) });
  assert.equal(runner.metrics().decisions, 0); assert.equal(runner.metrics().meanDecisionMs, null); assert.equal(runner.metrics().p95DecisionMs, null);
  runner.due(100); // ticks 0,10,...,100 -> 11 decisions with durations 1,2,3,4,1,2,3,4,1,2,3
  const m = runner.metrics();
  assert.equal(m.schema, 'mosca-compute/1'); assert.equal(m.decisions, 11); assert.equal(m.totalDecisionMs, 26);
  assert.equal(m.maxDecisionMs, 4); assert.equal(m.p95DecisionMs, 4); assert.ok(Math.abs(m.meanDecisionMs - 26 / 11) < 1e-12);
  assert.equal(m.memory, null); assert.match(m.memoryNote, /não medida/i); assert.match(m.scope, /Somente a chamada decide\(\)/);
  assert.ok(Object.isFrozen(m));
  runner.due(100); assert.equal(runner.metrics().decisions, 11, 'ticks are not repeated');
  runner.reset(); assert.equal(runner.metrics().decisions, 0);
});

test('a slow agent is visible in the measurement and the measurement never enters the task result', () => {
  const sequence = demoSequence(), fast = AgentContract.createRunner(idle(), { sequence, now: clockWith([0.5]) }), slow = AgentContract.createRunner(idle(), { sequence, now: clockWith([0.5, 20]) });
  fast.due(4000); slow.due(4000);
  assert.equal(fast.metrics().maxDecisionMs, 0.5); assert.equal(slow.metrics().maxDecisionMs, 20); assert.ok(slow.metrics().meanDecisionMs > fast.metrics().meanDecisionMs);
  assert.equal(fast.metrics().decisions, 401);
});

test('the JavaScript reactive agent still matches the golden file the Python port is tested against', () => {
  const golden = JSON.parse(readFileSync(join(__dirname, '..', '..', 'tests', 'data', 'reactive_golden.json'), 'utf8'));
  assert.equal(golden.schema, 'mosca-reactive-golden/1');
  const base = demoSequence(), sequences = { demo20: base, demo23: MusicTimeline.normalize([...base.events, ...window.SustainDemo], base.durationMs) };
  for (const [index, item] of golden.cases.entries()) {
    const agent = ActionSource.createReactive(item.options), runner = AgentContract.createRunner(agent, { sequence: sequences[item.sequence], now: () => 0 });
    assert.deepEqual(plain(agent.params), item.params, `case ${index} params`);
    assert.deepEqual(plain(runner.due(sequences[item.sequence].durationMs)), item.actions, `case ${index} actions (run: node ui/tests/golden/make-reactive-golden.cjs if the change is intended)`);
  }
});
