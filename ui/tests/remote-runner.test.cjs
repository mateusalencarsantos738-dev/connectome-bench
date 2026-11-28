const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'action-source.js', 'agent-contract.js']) {
  runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), { window, performance, URL, AbortController, setTimeout, clearTimeout });
}
const { AgentContract, ActionSource, MusicTimeline, MockData } = window;
const sequence = MusicTimeline.fromChannels(MockData);
const plain = value => JSON.parse(JSON.stringify(value));
const flush = () => new Promise(resolve => setImmediate(resolve));
const clockWith = durations => { let i = 0, t = 0, start = true; return () => { if (start) { start = false; return t; } start = true; t += durations[i++ % durations.length]; return t; }; };
const KINDS = ['reactive-baseline', 'scripted-test'];
const HELLO = { schema: 'mosca-agent/1', kind: 'reactive-baseline', label: 'agente de teste', params: { seed: 1 }, observation: { lookaheadMs: 400, pastMs: 100 }, implementation: 'fake' };

// A fake local agent server. Decisions stay pending until the test answers them, so timing is fully controlled.
function fakeServer(options = {}) {
  const calls = [], pending = [], server = { calls, pending, hello: { ...HELLO, ...(options.hello || {}) }, holdReset: false, releaseReset: null };
  server.fetch = (url, init = {}) => new Promise((resolve, reject) => {
    const path = new URL(url).pathname, method = init.method || 'GET', body = init.body ? JSON.parse(init.body) : undefined;
    calls.push({ method, path, body });
    const reply = (status, json) => resolve({ ok: status < 400, status, json: async () => json });
    init.signal?.addEventListener('abort', () => { const error = new Error('aborted'); error.name = 'AbortError'; reject(error); });
    if (options.networkDown) return reject(new TypeError('Failed to fetch'));
    if (path === '/hello') return options.helloHangs ? undefined : reply(options.helloStatus || 200, server.hello);
    if (path === '/reset') {
      const answer = () => reply(options.resetStatus || 200, { ok: options.resetOk !== false, label: server.hello.label, params: server.hello.params });
      if (server.holdReset) { server.releaseReset = answer; return; }
      return answer();
    }
    if (path === '/decide') { pending.push({ observation: body, answer: (status, json) => reply(status, json) }); return; }
    reply(404, { error: 'x' });
  });
  return server;
}
const make = (server, extra = {}) => AgentContract.createRemoteRunner('http://127.0.0.1:8790', { sequence, allowedKinds: KINDS, fetch: server.fetch, now: clockWith([2]), ...extra });
const ready = async (server, extra) => { const runner = make(server, extra); await runner.ready; return runner; };
const answer = (entry, actions) => entry.answer(200, { schema: 'mosca-actions/1', actions });

test('handshake validates the agent, resets it with the requested seed and uses the window it announces', async () => {
  const server = fakeServer(), runner = make(server, { seed: 9 });
  assert.equal(runner.isReady, false); assert.match(runner.label, /conectando/); assert.equal(runner.kind, null);
  await runner.ready;
  assert.equal(runner.isReady, true); assert.equal(runner.kind, 'reactive-baseline'); assert.equal(runner.label, 'agente de teste');
  assert.deepEqual(plain(runner.params), { seed: 1 }); assert.equal(runner.transport, 'http-local'); assert.equal(runner.implementation, 'fake');
  assert.deepEqual(server.calls.map(c => `${c.method} ${c.path}`), ['GET /hello', 'POST /reset']);
  assert.deepEqual(server.calls[1].body, { seed: 9 });
  runner.due(0); await flush();
  assert.equal(server.pending.length, 1);
  assert.deepEqual(plain(server.pending[0].observation), plain(AgentContract.buildObservation(sequence, 0, { lookaheadMs: 400, pastMs: 100, tickMs: 20 })));
  assert.equal(server.pending[0].observation.lookaheadMs, 400);
  assert.deepEqual((await ready(fakeServer())).error, null);
});

test('a bad, foreign or unreachable agent is refused with a clear error and never becomes ready', async () => {
  const cases = [
    [{ hello: { schema: 'other/1' } }, /não é um agente Mosca/], [{ hello: { kind: 'neural-model' } }, /não permitido/], [{ hello: { kind: undefined } }, /não permitido/],
    [{ hello: { label: '' } }, /Rótulo/], [{ hello: { label: 'x'.repeat(201) } }, /Rótulo/], [{ hello: { observation: { lookaheadMs: 5, pastMs: 100 } } }, /Janela/],
    [{ hello: { observation: null } }, /Janela/], [{ hello: { params: [1] } }, /Parâmetros/], [{ helloStatus: 500 }, /HTTP 500/],
    [{ networkDown: true }, /Failed to fetch/], [{ resetOk: false }, /recusou/], [{ resetStatus: 400 }, /HTTP 400/],
  ];
  for (const [options, pattern] of cases) {
    const runner = make(fakeServer(options));
    await assert.rejects(runner.ready, pattern, JSON.stringify(options));
    assert.equal(runner.isReady, false); assert.match(runner.error.message, pattern);
    assert.deepEqual(plain(runner.due(100)), []);
  }
  const silent = make(fakeServer({ helloHangs: true }), { timeoutMs: 30 });
  await assert.rejects(silent.ready, /não respondeu a tempo/);
  for (const url of ['http://evil.example:80', 'https://127.0.0.1:8790', 'http://127.0.0.1.evil.example', 'ftp://127.0.0.1', 'nope']) {
    assert.throws(() => AgentContract.createRemoteRunner(url, { sequence, allowedKinds: KINDS, fetch: fakeServer().fetch }), /locais|Invalid URL/, url);
  }
  assert.throws(() => AgentContract.createRemoteRunner('http://localhost:1', { sequence, allowedKinds: [], fetch: fakeServer().fetch }), /allowedKinds/);
  assert.doesNotThrow(() => AgentContract.createRemoteRunner('http://localhost:1', { sequence, allowedKinds: KINDS, fetch: fakeServer().fetch }).ready.catch(() => {}));
});

test('only one decision is in flight; ticks that pass meanwhile are skipped and counted', async () => {
  const server = fakeServer(), runner = await ready(server);
  runner.due(0); runner.due(25); runner.due(45); await flush();
  assert.equal(server.pending.length, 1, 'a request is still pending, nothing else is sent');
  answer(server.pending[0], []); await flush();
  runner.due(65); await flush();
  assert.equal(server.pending.length, 2);
  assert.equal(server.pending[1].observation.timeMs, 60);
  assert.equal(runner.metrics().skippedTicks, 2, 'ticks 20 and 40 were never sent');
  answer(server.pending[1], []); await flush();
  runner.due(65); await flush(); assert.equal(server.pending.length, 2, 'the same tick is never sent twice');
});

test('an action that arrives after its time runs now and is counted late; future ones wait; order is kept', async () => {
  const server = fakeServer(), runner = await ready(server);
  runner.due(0); await flush();
  runner.due(200); // the position moved on while the agent was thinking
  answer(server.pending[0], [{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 150 }, { channel: 'E3', atMs: 500 }, { channel: 'E4', atMs: 300 }]); await flush();
  assert.deepEqual(plain(runner.due(200)), [{ channel: 'E1', atMs: 200 }, { channel: 'E2', atMs: 200 }]);
  assert.deepEqual(plain(runner.due(299)), []);
  assert.deepEqual(plain(runner.due(300)), [{ channel: 'E4', atMs: 300 }]);
  assert.deepEqual(plain(runner.due(4000)), [{ channel: 'E3', atMs: 500 }]);
  assert.equal(runner.metrics().lateActions, 2);
  assert.deepEqual(plain(runner.due(4000)), [], 'each action is delivered once');
});

test('invalid answers stop the run with an error instead of corrupting the game', async () => {
  const bad = [
    [200, { schema: 'x', actions: [] }, /esquema/], [200, { schema: 'mosca-actions/1', actions: 'no' }, /inválidas/],
    [200, { schema: 'mosca-actions/1', actions: [{ channel: 'E9', atMs: 50 }] }, /Ação inválida/], [200, { schema: 'mosca-actions/1', actions: [{ channel: 'E1', atMs: -5 }] }, /Ação inválida/],
    [200, { schema: 'mosca-actions/1', actions: [{ channel: 'E1', atMs: sequence.durationMs + 1 }] }, /Ação inválida/], [200, { schema: 'mosca-actions/1', actions: [null] }, /Ação inválida/],
    [500, { error: 'boom' }, /HTTP 500/],
  ];
  for (const [status, body, pattern] of bad) {
    const server = fakeServer(), runner = await ready(server);
    runner.due(0); await flush(); server.pending[0].answer(status, body); await flush();
    assert.match(runner.error.message, pattern); assert.equal(runner.isReady, false);
    const before = server.calls.length; runner.due(1000); await flush();
    assert.equal(server.calls.length, before, 'no more requests after an error'); assert.deepEqual(plain(runner.due(1000)), []);
  }
  const silent = fakeServer(), runner = await ready(silent, { timeoutMs: 30 });
  runner.due(0); await new Promise(resolve => setTimeout(resolve, 90));
  assert.match(runner.error.message, /não respondeu a tempo/);
});

test('reset ignores the previous run\'s late answer, waits for the agent to confirm the restart, and clears the measurement', async () => {
  const server = fakeServer(), runner = await ready(server);
  runner.due(0); await flush();
  const stale = server.pending[0];
  server.holdReset = true; runner.reset(); await flush();
  assert.equal(server.calls.at(-1).path, '/reset');
  answer(stale, [{ channel: 'E1', atMs: 50 }]); await flush();
  assert.deepEqual(plain(runner.due(100)), [], 'answer from the previous run is ignored');
  runner.due(100); await flush();
  assert.equal(server.pending.length, 1, 'no new decision before the restart is confirmed');
  server.releaseReset(); await flush(); await flush();
  runner.due(100); await flush();
  assert.equal(server.pending.length, 2); assert.equal(runner.metrics().decisions, 0);
  assert.equal(runner.metrics().skippedTicks, 5);
  assert.equal(runner.error, null);
});

test('round trip time is measured as compute, in its own fields, with transport and late/skipped counters', async () => {
  const server = fakeServer(), runner = await ready(server, { now: clockWith([5, 7]) });
  for (let t = 0, i = 0; i < 4; i++, t += 20) { runner.due(t); await flush(); answer(server.pending[i], []); await flush(); }
  const m = runner.metrics();
  assert.equal(m.schema, 'mosca-compute/1'); assert.equal(m.transport, 'http-local'); assert.equal(m.decisions, 4); assert.equal(m.totalDecisionMs, 24);
  assert.equal(m.meanDecisionMs, 6); assert.equal(m.maxDecisionMs, 7); assert.equal(m.skippedTicks, 0); assert.equal(m.lateActions, 0); assert.equal(m.tickMs, 20);
  assert.match(m.scope, /Ida e volta HTTP local/); assert.match(m.scope, /não reproduzível/); assert.equal(m.memory, null);
});

test('a live run against a local agent plays the whole sequence through PlayerSession-compatible actions', async () => {
  const agent = ActionSource.createReactive({ seed: 1 }), server = fakeServer({ hello: { params: agent.params, observation: agent.observation } });
  const runner = await ready(server, { tickMs: 20 });
  const delivered = [];
  for (let t = 0; t <= sequence.durationMs; t += 16) {
    delivered.push(...runner.due(t)); await flush();
    for (const entry of server.pending.splice(0)) answer(entry, agent.decide(entry.observation).map(action => ({ ...action, atMs: Math.max(action.atMs, entry.observation.timeMs) })));
    await flush();
  }
  assert.ok(delivered.length >= 15, `agent produced ${delivered.length} actions`);
  assert.ok(delivered.every((a, i) => i === 0 || a.atMs >= delivered[i - 1].atMs), 'delivery is time-ordered');
  assert.ok(delivered.every(a => /^E[1-5]$/.test(a.channel) && a.atMs >= 0 && a.atMs <= sequence.durationMs));
  assert.equal(runner.error, null);
});

test('the agent may ask for its own tick rhythm; an explicit option wins; invalid rhythms are refused', async () => {
  const server = fakeServer({ hello: { tickMs: 10 } }), runner = await ready(server, { tickMs: undefined });
  runner.due(0); await flush(); runner.due(7); await flush();
  assert.equal(server.pending[0].observation.tickMs, 10);
  answer(server.pending[0], []); await flush();
  runner.due(25); await flush();
  assert.equal(server.pending[1].observation.timeMs, 20, 'ticks follow the 10 ms rhythm the agent asked for');
  assert.equal(runner.metrics().tickMs, 10);
  const fixed = await ready(fakeServer({ hello: { tickMs: 10 } }), { tickMs: 40 });
  assert.equal(fixed.metrics().tickMs, 40);
  for (const bad of [3, 1.5, 500, '10', null]) {
    const refused = make(fakeServer({ hello: { tickMs: bad } }), { tickMs: undefined });
    await assert.rejects(refused.ready, /Ritmo de passos/, String(bad));
  }
});

test('telemetry from the model is validated, delivered once per answer and ignored when stale or absent', async () => {
  const got = [], good = { scores: [0.1, 0.2, 0.9, 0, 0], activity: [0, 0, 0.3, 0, 0], meanAbs: 0.08, pressed: 'E3' };
  const server = fakeServer(), runner = await ready(server, { onTelemetry: t => got.push(t) });
  runner.due(0); await flush();
  server.pending[0].answer(200, { schema: 'mosca-actions/1', actions: [], telemetry: good }); await flush();
  assert.equal(got.length, 1); assert.deepEqual(plain(got[0]), good); assert.ok(Object.isFrozen(got[0]) && Object.isFrozen(got[0].scores));
  runner.due(25); await flush(); answer(server.pending[1], []); await flush();
  assert.equal(got.length, 1, 'no telemetry field: nothing to show');
  runner.due(45); await flush();
  const stale = server.pending[2]; runner.reset(); await flush(); await flush();
  stale.answer(200, { schema: 'mosca-actions/1', actions: [], telemetry: good }); await flush();
  assert.equal(got.length, 1, 'an answer from the previous run is ignored');
  assert.equal(runner.error, null);
  assert.throws(() => AgentContract.createRemoteRunner('http://127.0.0.1:1', { sequence, allowedKinds: KINDS, fetch: fakeServer().fetch, onTelemetry: 5 }), /onTelemetry/);
  for (const bad of [{ ...good, scores: [1, 2, 3, 4] }, { ...good, scores: [1, 2, 3, 4, NaN] }, { ...good, activity: 'x' }, { ...good, meanAbs: -1 }, { ...good, pressed: 'E9' },
    { ...good, meanAbs: 'x' }, 'not an object', 7]) {
    const s = fakeServer(), r = await ready(s, { onTelemetry: t => got.push(t) });
    r.due(0); await flush(); s.pending[0].answer(200, { schema: 'mosca-actions/1', actions: [], telemetry: bad }); await flush();
    assert.match(r.error.message, /Telemetria/, JSON.stringify(bad));
  }
  assert.equal(got.length, 1, 'invalid telemetry is never delivered');
});
