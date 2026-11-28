// Regenerates tests/data/reactive_golden.json from the JavaScript reactive agent.
// Run from the repository root:  node ui/tests/golden/make-reactive-golden.cjs
// The Python port (src/agents/reactive.py) must reproduce these actions exactly (tests/test_agents_reactive.py);
// ui/tests/agent-contract.test.cjs fails if the JavaScript agent drifts from this file.
const { readFileSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');
const ui = join(__dirname, '..', '..');
const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'action-source.js', 'agent-contract.js']) {
  runInNewContext(readFileSync(join(ui, file), 'utf8'), { window, performance });
}
const { ActionSource, AgentContract, MusicTimeline, MockData, SustainDemo } = window;
const base = MusicTimeline.fromChannels(MockData);
const sequences = { demo20: base, demo23: MusicTimeline.normalize([...base.events, ...SustainDemo], base.durationMs) };
const cases = [
  ['demo20', { seed: 1 }], ['demo20', { seed: 2 }], ['demo20', { seed: 7 }], ['demo20', { seed: 42 }],
  ['demo23', { seed: 1 }], ['demo23', { seed: 123456789 }],
  ['demo20', { seed: 9, skipRate: 0.3, wrongRate: 0.3, timingJitterMs: 100, reactionMs: 200, lookaheadMs: 900 }],
];
const compact = sequence => ({ durationMs: sequence.durationMs, events: sequence.events.map(e => ({ eventId: e.eventId, channel: e.channel, timestampMs: e.timestampMs, ...(e.sustainMs > 0 ? { sustainMs: e.sustainMs } : {}) })) });
const golden = { schema: 'mosca-reactive-golden/1', tickMs: 10, sequences: Object.fromEntries(Object.entries(sequences).map(([k, v]) => [k, compact(v)])),
  cases: cases.map(([name, options]) => {
    const agent = ActionSource.createReactive(options), runner = AgentContract.createRunner(agent, { sequence: sequences[name], now: () => 0 });
    return { sequence: name, options, params: agent.params, actions: JSON.parse(JSON.stringify(runner.due(sequences[name].durationMs))) };
  }) };
writeFileSync(join(ui, '..', 'tests', 'data', 'reactive_golden.json'), JSON.stringify(golden, null, 1) + '\n');
console.log(`golden written: ${golden.cases.length} cases`);
