#!/usr/bin/env node
'use strict';
/* Headless, deterministic game engine for evaluating agents (lockstep).
   It reuses the SAME modules as the page (MusicTimeline, PlayerSession, ActionSource, AgentContract), so the
   rules have one source. The clock is simulated and waits for the agent at every tick: the result depends only
   on the sequence and on the agent's decisions, never on the speed of the machine.

   Protocol (JSON lines; stdout carries protocol lines ONLY):
     host -> engine  {"type":"start","sequence":"demo20"|"demo23"|{durationMs,events:[...]},"agent":{kind,label,params,observation,implementation},"tickMs":10,"toleranceMs":150}
     engine -> host  {"type":"ready","notes":N,"durationMs":D}
     engine -> host  {"type":"observation","observation":{...mosca-observation/1}}      (once per tick)
     host -> engine  {"type":"actions","actions":[{"channel":"E1","atMs":123}]}
     engine -> host  {"type":"finished"}
     host -> engine  {"type":"summary_request","compute":{...}|null}
     engine -> host  {"type":"summary","summary":{...mosca-run-summary/1}}
   On any problem the engine sends {"type":"error","message":...} and exits with code 1.
   Not neural activity and not a scientific result by itself. */
const fs = require('node:fs');
const path = require('node:path');
const { StringDecoder } = require('node:string_decoder');
const { runInNewContext } = require('node:vm');

const ui = path.join(__dirname, '..');
const window = {};
for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'agent-contract.js']) {
  runInNewContext(fs.readFileSync(path.join(ui, file), 'utf8'), { window, performance });
}
const { MockData, SustainDemo, MusicTimeline, PlayerSession, ActionSource, AgentContract } = window;

const sleep = ms => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
function writeAll(text) {
  const buffer = Buffer.from(text, 'utf8');
  let offset = 0;
  while (offset < buffer.length) {
    try { offset += fs.writeSync(1, buffer, offset, buffer.length - offset); }
    catch (error) { if (error.code === 'EAGAIN') { sleep(2); continue; } throw error; }
  }
}
const send = message => writeAll(JSON.stringify(message) + '\n');

const decoder = new StringDecoder('utf8'), chunk = Buffer.alloc(65536);
let pending = '';
function readLine() {
  for (;;) {
    const newline = pending.indexOf('\n');
    if (newline >= 0) { const line = pending.slice(0, newline); pending = pending.slice(newline + 1); return line; }
    if (pending.length > 1e6) throw new Error('Linha longa demais.');
    let count;
    try { count = fs.readSync(0, chunk, 0, chunk.length, null); }
    catch (error) { if (error.code === 'EAGAIN') { sleep(2); continue; } if (error.code === 'EOF') return null; throw error; }
    if (count === 0) return null;
    pending += decoder.write(chunk.subarray(0, count));
  }
}
function receive(expected) {
  const line = readLine();
  if (line === null) { process.exit(2); } // the host went away
  let message;
  try { message = JSON.parse(line); } catch { throw new Error('Mensagem do host não é JSON.'); }
  if (!message || message.type !== expected) throw new Error(`Esperava "${expected}", recebi "${message?.type}".`);
  return message;
}

function buildSequence(input) {
  const base = MusicTimeline.fromChannels(MockData);
  if (input === 'demo20') return base;
  if (input === 'demo23') return MusicTimeline.normalize([...base.events, ...SustainDemo], base.durationMs);
  if (!input || typeof input !== 'object' || !Array.isArray(input.events)) throw new Error('Sequência inválida (use "demo20", "demo23" ou um objeto).');
  const events = input.events.map(event => ({ type: 'NOTE_EVENT', durationMs: MockData.noteDurationMs, ...event }));
  return MusicTimeline.normalize(events, input.durationMs);
}

function run() {
  const start = receive('start');
  const sequence = buildSequence(start.sequence);
  const info = start.agent;
  const allowed = [ActionSource.KINDS.SCRIPTED, ActionSource.KINDS.REACTIVE, ActionSource.KINDS.CONNECTOME];
  if (!info || !allowed.includes(info.kind)) throw new Error(`Tipo de agente não permitido: ${String(info?.kind)}`);
  if (typeof info.label !== 'string' || !info.label || info.label.length > 200) throw new Error('Rótulo do agente inválido.');
  if (info.params !== null && info.params !== undefined && (typeof info.params !== 'object' || Array.isArray(info.params))) throw new Error('Parâmetros do agente inválidos.');
  const tickMs = start.tickMs ?? 10, toleranceMs = start.toleranceMs ?? 150;
  const proxy = { kind: info.kind, label: info.label, params: info.params ?? null, observation: info.observation || undefined, reset() {},
    decide(observation) { send({ type: 'observation', observation }); return receive('actions').actions; } };
  // now: () => 0 because the engine does not measure time; the host measures decide() itself.
  const runner = AgentContract.createRunner(proxy, { sequence, tickMs, now: () => 0 });
  const player = PlayerSession.create(sequence, { toleranceMs });
  send({ type: 'ready', notes: sequence.events.length, durationMs: sequence.durationMs });
  for (let t = 0; t <= sequence.durationMs; t += tickMs) {
    for (const action of runner.due(t)) player.attempt(action.channel, action.atMs);
    player.advance(t);
  }
  for (const action of runner.due(sequence.durationMs)) player.attempt(action.channel, action.atMs);
  player.advance(sequence.durationMs);
  send({ type: 'finished' });
  const request = receive('summary_request');
  if (request.compute !== null && (typeof request.compute !== 'object' || Array.isArray(request.compute))) throw new Error('Medição inválida.');
  const summary = ActionSource.summarize({ kind: info.kind, label: info.label, params: info.params ?? null, transport: 'headless-lockstep',
    implementation: String(info.implementation || 'python'), compute: request.compute ?? null, sequence, snapshot: player.snapshot() });
  send({ type: 'summary', summary });
}

try { run(); }
catch (error) { try { send({ type: 'error', message: String(error?.message || error) }); } catch { /* nothing else to do */ } process.exit(1); }
