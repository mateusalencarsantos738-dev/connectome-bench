const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'agent-contract.js']) {
  runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), { window, performance });
}
const { ActionSource, AgentContract, PlayerSession, MusicTimeline, MockData, SustainDemo } = window;
const demoSequence = () => MusicTimeline.fromChannels(MockData);
const sustainSequence = () => { const base = demoSequence(); return MusicTimeline.normalize([...base.events, ...SustainDemo], base.durationMs); };
const plain = value => JSON.parse(JSON.stringify(value));
const runnerFor = (sequence, agent) => AgentContract.createRunner(agent, { sequence, now: () => 0 });
const oneNote = (channel, timestampMs, durationMs = 4000) => MusicTimeline.normalize([{ type: 'NOTE_EVENT', eventId: 'n1', channel, timestampMs, durationMs: 180 }], durationMs);
// Plays a whole run through a runner and PlayerSession, like the app does on every frame.
const playThrough = (sequence, runner, step) => {
  const session = PlayerSession.create(sequence), actions = [];
  const deliver = t => { for (const action of runner.due(t)) { actions.push(action); session.attempt(action.channel, action.atMs); } };
  for (let t = 0; t <= sequence.durationMs; t += step) { deliver(t); session.advance(t); }
  deliver(sequence.durationMs); session.advance(sequence.durationMs);
  return { actions: plain(actions), snapshot: session.snapshot() };
};

test('only human, scripted-test, reactive-baseline and connectome-reservoir controllers exist; a generic model label is rejected', () => {
  assert.deepEqual(Object.values(ActionSource.KINDS).sort(), ['connectome-reservoir', 'human-keyboard', 'reactive-baseline', 'scripted-test']);
  const sequence = demoSequence(), snapshot = PlayerSession.create(sequence).snapshot();
  for (const kind of ['neural-model', 'connectome', 'fly-brain', '', undefined, null]) {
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

test('a scripted agent through the runner and a human using the same actions get identical judgments', () => {
  const sequence = sustainSequence(), actions = ActionSource.perfectReplay(sequence);
  const viaRunner = playThrough(sequence, runnerFor(sequence, ActionSource.createScripted(actions)), 16).snapshot;
  const viaHuman = PlayerSession.create(sequence);
  for (const action of actions) viaHuman.attempt(action.channel, action.atMs);
  viaHuman.advance(sequence.durationMs);
  assert.equal(JSON.stringify(viaRunner), JSON.stringify(viaHuman.snapshot()));
  assert.equal(viaRunner.hits, sequence.events.length); assert.equal(viaRunner.score, 100 * sequence.events.length);
  assert.equal(viaRunner.wrong + viaRunner.outside + viaRunner.misses, 0); assert.equal(viaRunner.accuracy, 100);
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

test('summary: task result is deterministic and labelled; compute is a separate measurement, null when not measured', () => {
  const run = () => {
    const sequence = sustainSequence(), runner = runnerFor(sequence, ActionSource.createScripted(ActionSource.perfectReplay(sequence), { label: 'script de teste' }));
    const { snapshot } = playThrough(sequence, runner, 16);
    return { sequence, snapshot, runner };
  };
  const a = run(), b = run();
  const noCompute = ActionSource.summarize({ kind: 'scripted-test', label: 'script de teste', sequence: a.sequence, snapshot: a.snapshot });
  assert.equal(JSON.stringify(noCompute), JSON.stringify(ActionSource.summarize({ kind: 'scripted-test', label: 'script de teste', sequence: b.sequence, snapshot: b.snapshot })));
  assert.equal(noCompute.schema, 'mosca-run-summary/1');
  assert.deepEqual(plain(noCompute.controller), { kind: 'scripted-test', label: 'script de teste', params: null, transport: 'in-page', implementation: 'javascript' });
  assert.match(noCompute.disclaimer, /Não são atividade neural/);
  assert.equal(noCompute.compute, null); assert.match(noCompute.computeNote, /não foram medidos/);
  assert.equal(noCompute.task.notesPlanned, 23); assert.equal(noCompute.performance.hits, 23); assert.equal(noCompute.performance.score, 2300);
  assert.equal(noCompute.results.length, 23); assert.ok(noCompute.results.every(item => item.result === 'HIT' && item.deltaMs === 0));
  assert.ok(Object.isFrozen(noCompute) && Object.isFrozen(noCompute.performance) && Object.isFrozen(noCompute.results));
  assert.ok(!JSON.stringify(noCompute).match(/timestamp|Date|\d{4}-\d{2}-\d{2}T/i));
  const withCompute = ActionSource.summarize({ kind: 'scripted-test', label: 'x', compute: a.runner.metrics(), sequence: a.sequence, snapshot: a.snapshot });
  assert.equal(withCompute.compute.schema, 'mosca-compute/1'); assert.ok(withCompute.compute.decisions > 0); assert.match(withCompute.computeNote, /medida nesta execução/);
  assert.equal(JSON.stringify(withCompute.performance), JSON.stringify(noCompute.performance), 'measurement must not change the task result');
});

// ---- Reactive baseline agent (non-neural) ----
test('reactive agent validates its parameters and is never labelled neural', () => {
  for (const bad of [{ seed: -1 }, { seed: 1.5 }, { seed: NaN }, { lookaheadMs: 50 }, { reactionMs: 5000 }, { wrongRate: 2 },
    { wrongRate: 0.6, skipRate: 0.6 }, { unknown: 1 }, { tickMs: 10 }]) assert.throws(() => ActionSource.createReactive(bad), undefined, JSON.stringify(bad));
  const agent = ActionSource.createReactive({ seed: 5 });
  assert.equal(agent.kind, 'reactive-baseline'); assert.match(agent.label, /agente reativo \(linha de base\) · semente 5/);
  assert.doesNotMatch(agent.label, /neural|conectoma|mosca/i); assert.equal(agent.params.seed, 5); assert.ok(Object.isFrozen(agent.params));
  assert.equal(agent.observation.lookaheadMs, 600);
  assert.equal(ActionSource.createReactive({ lookaheadMs: 800 }).observation.lookaheadMs, 800);
});

test('the same seed gives the same actions whatever the frame timing; another seed differs; reset replays', () => {
  const sequence = demoSequence(), make = seed => runnerFor(sequence, ActionSource.createReactive({ seed }));
  const base = playThrough(sequence, make(1), 16).actions;
  for (const step of [7, 33, sequence.durationMs]) assert.equal(JSON.stringify(playThrough(sequence, make(1), step).actions), JSON.stringify(base), `step ${step}`);
  assert.notEqual(JSON.stringify(playThrough(sequence, make(2), 16).actions), JSON.stringify(base));
  const runner = make(1); playThrough(sequence, runner, 16); runner.reset();
  assert.equal(JSON.stringify(playThrough(sequence, runner, 16).actions), JSON.stringify(base));
  assert.ok(base.every((action, i) => i === 0 || action.atMs >= base[i - 1].atMs), 'actions are delivered in non-decreasing time');
});

test('the agent never acts on a note before it enters its lookahead window plus the minimum reaction time', () => {
  const lookaheadMs = 600, minReactionMs = 50;
  for (let seed = 0; seed < 60; seed++) {
    const runner = runnerFor(oneNote('E1', 3000), ActionSource.createReactive({ seed, lookaheadMs, minReactionMs, timingJitterMs: 300, skipRate: 0, wrongRate: 0 }));
    const actions = runner.due(4000);
    assert.equal(actions.length, 1);
    assert.ok(actions[0].atMs >= 3000 - lookaheadMs + minReactionMs, `seed ${seed} acted at ${actions[0].atMs}`);
  }
});

test('extreme rates behave exactly: skip all, wrong on all, perfect when there is no noise', () => {
  const sequence = demoSequence();
  assert.equal(runnerFor(sequence, ActionSource.createReactive({ skipRate: 1, wrongRate: 0 })).due(4000).length, 0);
  const skipped = playThrough(sequence, runnerFor(sequence, ActionSource.createReactive({ skipRate: 1, wrongRate: 0 })), 16).snapshot;
  assert.equal(skipped.misses, sequence.events.length); assert.equal(skipped.score, 0);
  for (let seed = 0; seed < 20; seed++) {
    const [action] = runnerFor(oneNote('E3', 2000), ActionSource.createReactive({ seed, skipRate: 0, wrongRate: 1 })).due(4000);
    assert.notEqual(action.channel, 'E3'); assert.match(action.channel, /^E[1-5]$/);
  }
  const noNoise = runnerFor(sequence, ActionSource.createReactive({ skipRate: 0, wrongRate: 0, timingJitterMs: 0, reactionJitterMs: 0, reactionMs: 50 }));
  const perfect = playThrough(sequence, noNoise, 16).snapshot;
  assert.equal(perfect.hits, sequence.events.length); assert.equal(perfect.wrong + perfect.outside + perfect.misses, 0);
});

test('default agent plays imperfectly but reproducibly (regression pin for seed 1, unchanged by the contract) and its summary is labelled', () => {
  const sequence = demoSequence(), agent = ActionSource.createReactive({ seed: 1 }), runner = runnerFor(sequence, agent);
  const { snapshot } = playThrough(sequence, runner, 16);
  assert.deepEqual([snapshot.hits, snapshot.wrong, snapshot.outside, snapshot.misses, snapshot.score], [18, 2, 0, 0, 1800]);
  assert.equal(snapshot.hits + snapshot.wrong + snapshot.outside + snapshot.misses, snapshot.resolved);
  const summary = ActionSource.summarize({ kind: runner.kind, label: runner.label, params: runner.params, compute: runner.metrics(), sequence, snapshot });
  assert.equal(summary.controller.kind, 'reactive-baseline'); assert.equal(summary.controller.params.seed, 1);
  assert.equal(summary.compute.decisions, 401); assert.match(summary.disclaimer, /Não são atividade neural/);
});
