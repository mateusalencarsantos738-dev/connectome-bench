const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

const window = {};
for (const file of ['player-session.js', 'music-timeline.js']) runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), { window });
const sequence = { durationMs: 1000, events: [
  { type: 'NOTE_EVENT', eventId: 'one', channel: 'E1', timestampMs: 100, durationMs: 180 },
  { type: 'NOTE_EVENT', eventId: 'two', channel: 'E2', timestampMs: 300, durationMs: 180 },
  { type: 'NOTE_EVENT', eventId: 'three', channel: 'E3', timestampMs: 500, durationMs: 180 },
] };

test('hits, wrong channel, outside action and miss have stable references and computed score', () => {
  const game = window.PlayerSession.create(sequence, { toleranceMs: 100 });
  const hit = game.attempt('E1', 120)[0];
  assert.equal(hit.result, 'HIT'); assert.equal(hit.expectedEventId, 'one'); assert.equal(hit.deltaMs, 20);
  assert.equal(game.attempt('E1', 121)[0].result, 'OUTSIDE');
  const wrong = game.attempt('E4', 295)[0];
  assert.equal(wrong.result, 'WRONG'); assert.equal(wrong.expectedEventId, 'two');
  assert.equal(game.attempt('E2', 300)[0].result, 'OUTSIDE');
  const missed = game.advance(610)[0];
  assert.equal(missed.result, 'MISS'); assert.equal(missed.expectedEventId, 'three');
  const state = game.snapshot();
  assert.equal(state.score, 100); assert.equal(state.combo, 0); assert.equal(state.bestCombo, 1);
  assert.equal(state.hits, 1); assert.equal(state.wrong, 1); assert.equal(state.outside, 2); assert.equal(state.misses, 1);
  assert.equal(state.accuracy, 20); assert.equal(state.pending, 0);
  assert.equal(game.advance(1000).length, 0);
});

test('nearest unresolved note wins; each note resolves at most once; combo resets on error', () => {
  const overlapping = { durationMs: 500, events: [sequence.events[0], { ...sequence.events[1], timestampMs: 130 }] };
  const game = window.PlayerSession.create(overlapping, { toleranceMs: 150 });
  assert.equal(game.attempt('E2', 125)[0].expectedEventId, 'two');
  assert.equal(game.attempt('E1', 126)[0].result, 'HIT');
  assert.equal(game.snapshot().combo, 2);
  assert.equal(game.attempt('E1', 127)[0].result, 'OUTSIDE');
  assert.equal(game.snapshot().combo, 0);
});

test('ordered attempts, time tolerance and reset are deterministic', () => {
  const game = window.PlayerSession.create(sequence);
  game.setToleranceMs(40);
  assert.equal(game.attempt('E1', 140)[0].result, 'HIT');
  const late = game.attempt('E2', 341);
  assert.equal(late[0].result, 'MISS');
  assert.equal(late[1].result, 'OUTSIDE');
  assert.throws(() => game.attempt('E3', 300), /Tempo/);
  assert.throws(() => game.setToleranceMs(100), /Reinicie/);
  game.reset(); game.setToleranceMs(100);
  assert.equal(game.snapshot().score, 0);
  assert.equal(game.attempt('E1', 100)[0].result, 'HIT');
});

test('planned notes never count as player actions; pause freezes action time and restart clears outcomes', () => {
  let now = 0, id = 0; const frames = new Map();
  const timeline = window.MusicTimeline.create(sequence, { now: () => now, requestFrame: fn => { frames.set(++id, fn); return id; }, cancelFrame: key => frames.delete(key) });
  const game = window.PlayerSession.create(sequence);
  let expected = 0;
  timeline.on('NOTE_EVENT', () => expected++);
  timeline.on('RESET', () => game.reset());
  timeline.on('TIME_UPDATE', info => game.advance(info.positionMs));
  const step = time => { now = time; const callbacks = [...frames.values()]; frames.clear(); callbacks.forEach(fn => fn(now)); };
  timeline.start(); step(110);
  assert.equal(expected, 1); assert.equal(game.snapshot().resolved, 0);
  assert.equal(game.attempt('E1', timeline.positionNow())[0].result, 'HIT');
  timeline.pause(); const frozen = timeline.positionNow(); step(500);
  assert.equal(timeline.positionNow(), frozen); assert.equal(game.snapshot().resolved, 1);
  timeline.resume(); step(1100);
  assert.equal(game.snapshot().misses, 2);
  timeline.reset(); assert.equal(game.snapshot().resolved, 0);
  timeline.start(); step(1810); assert.equal(game.snapshot().misses, 3);
  timeline.destroy();
});

test('invalid IDs, channels, times and tolerance are rejected', () => {
  assert.throws(() => window.PlayerSession.create({ ...sequence, events: [sequence.events[0], sequence.events[0]] }), /duplicados/);
  const game = window.PlayerSession.create(sequence);
  for (const value of [0, 301, NaN, 41.5]) assert.throws(() => game.setToleranceMs(value), /Tolerância/);
  assert.throws(() => game.attempt('E9', 100), /Canal/);
  assert.throws(() => game.advance(1001), /Tempo/);
});
