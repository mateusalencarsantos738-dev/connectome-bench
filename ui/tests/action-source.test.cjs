const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js']) {
  runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), { window });
}
const { ActionSource, PlayerSession, MusicTimeline, MockData, SustainDemo } = window;
const demoSequence = () => MusicTimeline.fromChannels(MockData);
const sustainSequence = () => { const base = demoSequence(); return MusicTimeline.normalize([...base.events, ...SustainDemo], base.durationMs); };
const plain = value => JSON.parse(JSON.stringify(value));

test('only human and scripted-test controllers exist; a model label is rejected', () => {
  assert.deepEqual(Object.values(ActionSource.KINDS).sort(), ['human-keyboard', 'reactive-baseline', 'scripted-test']);
  const sequence = demoSequence(), snapshot = PlayerSession.create(sequence).snapshot();
  for (const kind of ['neural-model', 'connectome', '', undefined, null]) {
    assert.throws(() => ActionSource.summarize({ kind, label: 'x', sequence, snapshot }), /não permitido/);
  }
  assert.equal(ActionSource.createScripted([]).kind, 'scripted-test');
});

test('scripted actions are validated: channel, finite non-negative time, non-decreasing order', () => {
  for (const bad of [null, {}, [{ channel: 'E9', atMs: 1 }], [{ channel: 'E1', atMs: -1 }], [{ channel: 'E1', atMs: NaN }],
    [{ channel: 'E1', atMs: '5' }], [{ channel: 'E1', atMs: 200 }, { channel: 'E2', atMs: 100 }], [null]]) {
    assert.throws(() => ActionSource.createScripted(bad));
  }
  assert.doesNotThrow(() => ActionSource.createScripted([{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 100 }]));
  assert.throws(() => ActionSource.createScripted([]).due(NaN));
});

test('due() delivers each action once, in order, only when its own time is reached; reset replays', () => {
  const source = ActionSource.createScripted([{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 100 }, { channel: 'E3', atMs: 400 }]);
  assert.deepEqual(plain(source.due(99)), []);
  assert.deepEqual(plain(source.due(100)), [{ channel: 'E1', atMs: 100 }, { channel: 'E2', atMs: 100 }]);
  assert.deepEqual(plain(source.due(100)), []);
  assert.deepEqual(plain(source.due(5000)), [{ channel: 'E3', atMs: 400 }]);
  assert.deepEqual(plain(source.due(5000)), []);
  source.reset();
  assert.equal(source.due(5000).length, 3);
});

test('perfectReplay plays every planned note once at its own timestamp, in sequence order', () => {
  for (const sequence of [demoSequence(), sustainSequence()]) {
    const actions = ActionSource.perfectReplay(sequence);
    assert.equal(actions.length, sequence.events.length);
    const byTime = [...sequence.events].sort((a, b) => a.timestampMs - b.timestampMs);
    actions.forEach((action, i) => { assert.equal(action.channel, byTime[i].channel); assert.equal(action.atMs, byTime[i].timestampMs); });
  }
  assert.throws(() => ActionSource.perfectReplay({}));
});

test('a scripted source and a human using the same actions get identical judgments from PlayerSession', () => {
  const sequence = sustainSequence(), actions = ActionSource.perfectReplay(sequence);
  const viaScript = PlayerSession.create(sequence), source = ActionSource.createScripted(actions);
  for (const action of source.due(sequence.durationMs)) viaScript.attempt(action.channel, action.atMs);
  viaScript.advance(sequence.durationMs);
  const viaHuman = PlayerSession.create(sequence);
  for (const action of actions) viaHuman.attempt(action.channel, action.atMs);
  viaHuman.advance(sequence.durationMs);
  assert.equal(JSON.stringify(viaScript.snapshot()), JSON.stringify(viaHuman.snapshot()));
  const result = viaScript.snapshot();
  assert.equal(result.hits, sequence.events.length); assert.equal(result.score, 100 * sequence.events.length);
  assert.equal(result.wrong + result.outside + result.misses, 0); assert.equal(result.accuracy, 100);
});

test('a script that presses wrong channels is judged WRONG; planned notes alone never count as actions', () => {
  const sequence = demoSequence(), wrong = sequence.events.map(event => ({ channel: event.channel === 'E5' ? 'E1' : 'E5', atMs: event.timestampMs }));
  const session = PlayerSession.create(sequence);
  for (const action of wrong) session.attempt(action.channel, action.atMs);
  const result = session.snapshot();
  assert.equal(result.hits, 0); assert.equal(result.score, 0); assert.ok(result.wrong > 0);
  const idle = PlayerSession.create(sequence); idle.advance(sequence.durationMs);
  assert.equal(idle.snapshot().attempts, 0); assert.equal(idle.snapshot().misses, sequence.events.length);
});

test('summary is deterministic, labelled, task-only and says compute was not measured', () => {
  const run = () => {
    const sequence = sustainSequence(), session = PlayerSession.create(sequence);
    for (const action of ActionSource.perfectReplay(sequence)) session.attempt(action.channel, action.atMs);
    session.advance(sequence.durationMs);
    return ActionSource.summarize({ kind: 'scripted-test', label: 'script de teste', sequence, snapshot: session.snapshot() });
  };
  const first = run(), second = run();
  assert.equal(JSON.stringify(first), JSON.stringify(second));
  assert.equal(first.schema, 'mosca-run-summary/1');
  assert.deepEqual(plain(first.controller), { kind: 'scripted-test', label: 'script de teste', params: null });
  assert.match(first.disclaimer, /Não são atividade neural/);
  assert.equal(first.compute, null); assert.match(first.computeNote, /não foram medidos/);
  assert.equal(first.task.notesPlanned, 23); assert.equal(first.performance.hits, 23); assert.equal(first.performance.score, 2300);
  assert.equal(first.results.length, 23); assert.ok(first.results.every(item => item.result === 'HIT' && item.deltaMs === 0));
  assert.ok(Object.isFrozen(first) && Object.isFrozen(first.performance) && Object.isFrozen(first.results));
  assert.ok(!JSON.stringify(first).match(/timestamp|Date|\d{4}-\d{2}-\d{2}T/i));
});

// ---- Reactive baseline agent (non-neural) ----
const playThrough = (sequence, agent, step) => {
  const session = PlayerSession.create(sequence), actions = [];
  const deliver = t => { for (const action of agent.due(t)) { actions.push(action); session.attempt(action.channel, action.atMs); } };
  for (let t = 0; t <= sequence.durationMs; t += step) { deliver(t); session.advance(t); }
  deliver(sequence.durationMs); session.advance(sequence.durationMs);
  return { actions: plain(actions), snapshot: session.snapshot() };
};
const oneNote = (channel, timestampMs, durationMs = 4000) => MusicTimeline.normalize([{ type: 'NOTE_EVENT', eventId: 'n1', channel, timestampMs, durationMs: 180 }], durationMs);

test('reactive agent validates its parameters and is never a neural model', () => {
  const sequence = demoSequence();
  for (const bad of [{ seed: -1 }, { seed: 1.5 }, { seed: NaN }, { lookaheadMs: 50 }, { reactionMs: 5000 }, { tickMs: 0 }, { wrongRate: 2 },
    { wrongRate: 0.6, skipRate: 0.6 }, { unknown: 1 }]) assert.throws(() => ActionSource.createReactive(sequence, bad), undefined, JSON.stringify(bad));
  assert.throws(() => ActionSource.createReactive({}), /inválida/);
  const agent = ActionSource.createReactive(sequence, { seed: 5 });
  assert.equal(agent.kind, 'reactive-baseline'); assert.match(agent.label, /agente reativo \(linha de base\) · semente 5/);
  assert.doesNotMatch(agent.label, /neural|conectoma|mosca/i); assert.equal(agent.params.seed, 5); assert.ok(Object.isFrozen(agent.params));
});

test('the same seed gives the same actions whatever the frame timing; another seed differs; reset replays', () => {
  const sequence = demoSequence();
  const make = seed => ActionSource.createReactive(sequence, { seed });
  const base = playThrough(sequence, make(1), 16).actions;
  assert.equal(JSON.stringify(playThrough(sequence, make(1), 33).actions), JSON.stringify(base));
  assert.equal(JSON.stringify(playThrough(sequence, make(1), 7).actions), JSON.stringify(base));
  assert.equal(JSON.stringify(playThrough(sequence, make(1), sequence.durationMs).actions), JSON.stringify(base));
  assert.notEqual(JSON.stringify(playThrough(sequence, make(2), 16).actions), JSON.stringify(base));
  const agent = make(1); playThrough(sequence, agent, 16); agent.reset();
  assert.equal(JSON.stringify(playThrough(sequence, agent, 16).actions), JSON.stringify(base));
  assert.ok(base.every((action, i) => i === 0 || action.atMs >= base[i - 1].atMs), 'actions are delivered in non-decreasing time');
});

test('the agent never acts on a note before it enters its lookahead window plus the minimum reaction time', () => {
  const lookaheadMs = 600, minReactionMs = 50;
  for (let seed = 0; seed < 60; seed++) {
    const agent = ActionSource.createReactive(oneNote('E1', 3000), { seed, lookaheadMs, minReactionMs, timingJitterMs: 300, skipRate: 0, wrongRate: 0 });
    const actions = agent.due(4000);
    assert.equal(actions.length, 1);
    assert.ok(actions[0].atMs >= 3000 - lookaheadMs + minReactionMs, `seed ${seed} acted at ${actions[0].atMs}`);
  }
});

test('extreme rates behave exactly: skip all, wrong on all, perfect when there is no noise', () => {
  const sequence = demoSequence();
  assert.equal(ActionSource.createReactive(sequence, { skipRate: 1, wrongRate: 0 }).due(4000).length, 0);
  const skipped = playThrough(sequence, ActionSource.createReactive(sequence, { skipRate: 1, wrongRate: 0 }), 16).snapshot;
  assert.equal(skipped.misses, sequence.events.length); assert.equal(skipped.score, 0);
  for (let seed = 0; seed < 20; seed++) {
    const [action] = ActionSource.createReactive(oneNote('E3', 2000), { seed, skipRate: 0, wrongRate: 1 }).due(4000);
    assert.notEqual(action.channel, 'E3'); assert.match(action.channel, /^E[1-5]$/);
  }
  const noNoise = ActionSource.createReactive(sequence, { skipRate: 0, wrongRate: 0, timingJitterMs: 0, reactionJitterMs: 0, reactionMs: 50 });
  const perfect = playThrough(sequence, noNoise, 16).snapshot;
  assert.equal(perfect.hits, sequence.events.length); assert.equal(perfect.wrong + perfect.outside + perfect.misses, 0);
});

test('default agent plays imperfectly but reproducibly (regression pin for seed 1) and its summary is labelled', () => {
  const sequence = demoSequence(), agent = ActionSource.createReactive(sequence, { seed: 1 });
  const { snapshot } = playThrough(sequence, agent, 16);
  assert.deepEqual([snapshot.hits, snapshot.wrong, snapshot.outside, snapshot.misses, snapshot.score], [18, 2, 0, 0, 1800]);
  assert.equal(snapshot.hits + snapshot.wrong + snapshot.outside + snapshot.misses, snapshot.resolved);
  const summary = ActionSource.summarize({ kind: agent.kind, label: agent.label, params: agent.params, sequence, snapshot });
  assert.equal(summary.controller.kind, 'reactive-baseline'); assert.equal(summary.controller.params.seed, 1);
  assert.equal(summary.compute, null); assert.match(summary.disclaimer, /Não são atividade neural/);
});
