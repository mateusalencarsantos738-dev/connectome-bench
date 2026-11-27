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
  assert.deepEqual(Object.values(ActionSource.KINDS).sort(), ['human-keyboard', 'scripted-test']);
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
  assert.deepEqual(plain(first.controller), { kind: 'scripted-test', label: 'script de teste' });
  assert.match(first.disclaimer, /Não são atividade neural/);
  assert.equal(first.compute, null); assert.match(first.computeNote, /não foram medidos/);
  assert.equal(first.task.notesPlanned, 23); assert.equal(first.performance.hits, 23); assert.equal(first.performance.score, 2300);
  assert.equal(first.results.length, 23); assert.ok(first.results.every(item => item.result === 'HIT' && item.deltaMs === 0));
  assert.ok(Object.isFrozen(first) && Object.isFrozen(first.performance) && Object.isFrozen(first.results));
  assert.ok(!JSON.stringify(first).match(/timestamp|Date|\d{4}-\d{2}-\d{2}T/i));
});
