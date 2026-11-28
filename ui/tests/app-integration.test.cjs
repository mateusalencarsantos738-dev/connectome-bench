const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');

test('planned notes move the fly while only evaluated actions reach neural view and HUD', () => {
  let now = 0, frameId = 0; const frames = new Map(), elements = new Map(), documentListeners = new Map();
  const neuralEvents = [], flyEvents = [], plannedNotes = [], noteEnds = [];
  const element = () => ({ textContent: '', innerHTML: '', disabled: false, value: '', dataset: {},
    listeners: new Map(), addEventListener(type, fn) { this.listeners.set(type, fn); },
    setAttribute() {}, getAttribute() { return ''; }, classList: { toggle() {} } });
  const get = selector => { if (!elements.has(selector)) elements.set(selector, element()); return elements.get(selector); };
  const keys = ['A','S','D','J','K'].map((value, index) => Object.assign(element(), { value, dataset: { keyChannel: `E${index + 1}` }, tagName: 'INPUT' }));
  get('#hit-tolerance').value = '150';
  get('#fly-agent-view').contentDocument = { documentElement: { localName: 'svg' } };
  const document = { hidden: false, documentElement: { style: { setProperty() {} } },
    querySelector: get, querySelectorAll(selector) { return selector === '[data-key-channel]' ? keys : []; },
    addEventListener(type, fn) { documentListeners.set(type, fn); } };
  const media = { matches: false, addEventListener() {}, removeEventListener() {} };
  const fly = { resetTimeline() {}, noteEvent(event) { plannedNotes.push(event); }, noteEnd(event) { noteEnds.push(event); }, actionEvent(event) { flyEvents.push(event); }, renderTimeline() {},
    snapshot() { return { paused: false }; }, setPaused() {}, setVisible() {}, setState() {}, destroy() {} };
  const neural = { receiveEvaluated(event) { neuralEvents.push(event); }, hold() {}, release() {}, update() {}, reset() {}, setReducedMotion() {}, destroy() {} };
  const window = { location: { search: '?sustain=1', href: 'http://127.0.0.1/?sustain=1' }, matchMedia: () => media,
    requestAnimationFrame(fn) { frames.set(++frameId, fn); return frameId; }, cancelAnimationFrame(id) { frames.delete(id); },
    addEventListener() {}, FlyAnimation: { create: () => fly }, NeuralVisual: { create: () => neural },
    SimulationViews: { musicTrack: () => '', trackProgress: () => () => {}, connectomeView: () => '', activityGraph: () => '', actionChannels: () => '' } };
  const context = { window, document, performance: { now: () => now }, URL, URLSearchParams,
    IntersectionObserver: class { observe() {} disconnect() {} } };
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'agent-contract.js', 'app.js']) {
    runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), context);
  }
  get('#sequence-start').listeners.get('click')();
  now = 160; const due = [...frames.values()]; frames.clear(); due.forEach(fn => fn(now));
  assert.equal(neuralEvents.length, 0); assert.equal(flyEvents.length, 0);
  assert.equal(plannedNotes.length, 1); assert.equal(plannedNotes[0].channel, 'E4');
  documentListeners.get('keydown')({ key: 'j', repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
  assert.equal(neuralEvents.length, 1); assert.strictEqual(neuralEvents[0], flyEvents[0]);
  assert.equal(neuralEvents[0].result, 'HIT'); assert.equal(neuralEvents[0].expectedChannel, 'E4');
  assert.equal(get('#player-score').textContent, '100'); assert.equal(get('#player-hits').textContent, '1');
  documentListeners.get('keydown')({ key: 'j', repeat: true, target: { tagName: 'BODY' }, preventDefault() {} });
  assert.equal(neuralEvents.length, 1);
  get('#sequence-pause').listeners.get('click')();
  documentListeners.get('keydown')({ key: 'a', repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
  assert.equal(neuralEvents.length, 1);
  get('#sequence-reset').listeners.get('click')();
  assert.equal(get('#player-score').textContent, '0');
  get('#sequence-start').listeners.get('click')();
  now = 2800; const later = [...frames.values()]; frames.clear(); later.forEach(fn => fn(now));
  assert.ok(plannedNotes.some(event => event.eventId === 'demo-hold-1'));
  assert.ok(noteEnds.some(event => event.eventId === 'demo-hold-1'));
});

test('planned sustained note lights sustain ring without changing score or neural intensity; only evaluated actions do', () => {
  let now = 0, frameId = 0; const frames = new Map(), elements = new Map(), documentListeners = new Map();
  function makeElement() {
    const svgById = new Map();
    return {
      textContent: '', disabled: false, value: '', dataset: {}, attrs: {},
      listeners: new Map(), addEventListener(type, fn) { this.listeners.set(type, fn); },
      setAttribute(key, value) { this.attrs[key] = String(value); },
      getAttribute(key) { return this.attrs[key] || ''; },
      classList: { toggle() {} },
      set innerHTML(markup) {
        this._html = markup; svgById.clear();
        for (const match of String(markup).matchAll(/\bid="([^"]+)"/g)) {
          svgById.set(match[1], { attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); }, removeAttribute(k) { delete this.attrs[k]; } });
        }
      },
      get innerHTML() { return this._html || ''; },
      querySelector(selector) { return selector.startsWith('#') ? (svgById.get(selector.slice(1)) || null) : null; },
      svgById,
    };
  }
  const get = selector => { if (!elements.has(selector)) elements.set(selector, makeElement()); return elements.get(selector); };
  const keys = ['A','S','D','J','K'].map((value, index) => Object.assign(makeElement(), { value, dataset: { keyChannel: `E${index + 1}` }, tagName: 'INPUT' }));
  get('#hit-tolerance').value = '150';
  get('#fly-agent-view').contentDocument = { documentElement: { localName: 'svg' } };
  const document = { hidden: false, documentElement: { style: { setProperty() {} } },
    querySelector: get, querySelectorAll(selector) { return selector === '[data-key-channel]' ? keys : []; },
    addEventListener(type, fn) { documentListeners.set(type, fn); } };
  const media = { matches: false, addEventListener() {}, removeEventListener() {} };
  const fly = { resetTimeline() {}, noteEvent() {}, noteEnd() {}, actionEvent() {}, renderTimeline() {},
    snapshot() { return { paused: false }; }, setPaused() {}, setVisible() {}, setState() {}, destroy() {} };
  const window = { location: { search: '?sustain=1', href: 'http://127.0.0.1/?sustain=1' }, matchMedia: () => media,
    requestAnimationFrame(fn) { frames.set(++frameId, fn); return frameId; }, cancelAnimationFrame(id) { frames.delete(id); },
    addEventListener() {}, FlyAnimation: { create: () => fly } };
  const context = { window, document, performance: { now: () => now }, URL, URLSearchParams,
    IntersectionObserver: class { observe() {} disconnect() {} } };
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'agent-contract.js', 'components.js', 'neural-visual.js', 'app.js']) {
    runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), context);
  }
  const connectome = get('#connectome-view').svgById;
  const stepTo = targetMs => { now = targetMs; const due = [...frames.values()]; frames.clear(); due.forEach(fn => fn(now)); };

  get('#sequence-start').listeners.get('click')();
  stepTo(250);
  assert.equal(connectome.get('sustain-E1').attrs.opacity, '.8');
  assert.equal(connectome.get('visual-E1-node-0').attrs['data-intensity'], '0.0000');
  assert.equal(get('#player-score').textContent, '0');
  assert.equal(get('#player-hits').textContent, '0');

  documentListeners.get('keydown')({ key: 'a', repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
  stepTo(290);
  assert.equal(get('#player-score').textContent, '100');
  assert.equal(get('#player-hits').textContent, '1');
  assert.equal(connectome.get('visual-E1-node-0').attrs['data-intensity'], '1.0000');
  assert.equal(connectome.get('sustain-E1').attrs.opacity, '.8');

  stepTo(1250);
  assert.equal(connectome.get('sustain-E4').attrs.opacity, '.8');
  stepTo(3250);
  assert.equal(connectome.get('sustain-E4').attrs.opacity, '0');
});

function bootScripted(search, { fetch } = {}) {
  let now = 0, frameId = 0; const frames = new Map(), elements = new Map(), documentListeners = new Map(), neuralEvents = [];
  const element = () => ({ textContent: '', innerHTML: '', disabled: false, value: '', dataset: {},
    listeners: new Map(), addEventListener(type, fn) { this.listeners.set(type, fn); },
    setAttribute() {}, getAttribute() { return ''; }, classList: { toggle() {} } });
  const get = selector => { if (!elements.has(selector)) elements.set(selector, element()); return elements.get(selector); };
  const keys = ['A','S','D','J','K'].map((value, index) => Object.assign(element(), { value, dataset: { keyChannel: `E${index + 1}` }, tagName: 'INPUT' }));
  get('#hit-tolerance').value = '150';
  get('#fly-agent-view').contentDocument = { documentElement: { localName: 'svg' } };
  const document = { hidden: false, documentElement: { style: { setProperty() {} } },
    querySelector: get, querySelectorAll(selector) { return selector === '[data-key-channel]' ? keys : []; },
    addEventListener(type, fn) { documentListeners.set(type, fn); } };
  const media = { matches: false, addEventListener() {}, removeEventListener() {} };
  const flyPlanned = [], flyActions = [], liveCalls = [];
  const fly = { resetTimeline() {}, noteEvent(event) { flyPlanned.push(event); }, noteEnd() {}, actionEvent(event) { flyActions.push(event); }, renderTimeline() {},
    snapshot() { return { paused: false }; }, setPaused() {}, setVisible() {}, setState() {}, destroy() {} };
  const neural = { receiveEvaluated(event) { neuralEvents.push(event); }, hold() {}, release() {}, update() {}, reset() {}, setLive(levels) { liveCalls.push(levels); }, setReducedMotion() {}, destroy() {} };
  const window = { location: { search, href: `http://127.0.0.1/${search}` }, matchMedia: () => media,
    requestAnimationFrame(fn) { frames.set(++frameId, fn); return frameId; }, cancelAnimationFrame(id) { frames.delete(id); },
    fetch, addEventListener() {}, FlyAnimation: { create: () => fly }, NeuralVisual: { create: () => neural },
    SimulationViews: { musicTrack: () => '', trackProgress: () => () => {}, connectomeView: () => '', activityGraph: () => '', actionChannels: () => '' } };
  const context = { window, document, performance: { now: () => now }, URL, URLSearchParams,
    IntersectionObserver: class { observe() {} disconnect() {} }, AbortController, setTimeout, clearTimeout };
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'agent-contract.js', 'app.js']) {
    runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), context);
  }
  const stepTo = target => { now = target; const due = [...frames.values()]; frames.clear(); due.forEach(fn => fn(now)); };
  const press = key => documentListeners.get('keydown')({ key, repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
  return { window, get, neuralEvents, flyPlanned, flyActions, liveCalls, stepTo, press, start: () => get('#sequence-start').listeners.get('click')() };
}

test('scripted controller plays the whole sequence through PlayerSession, ignores the keyboard and is never labelled neural', () => {
  const app = bootScripted('?controller=scripted-perfect');
  assert.match(app.get('#controller-label').textContent, /não é modelo neural; teclado desativado/);
  app.start(); app.stepTo(160);
  assert.equal(app.neuralEvents.length, 1); assert.equal(app.neuralEvents[0].result, 'HIT'); assert.equal(app.neuralEvents[0].timestampMs, app.neuralEvents[0].expectedAtMs);
  app.press('a'); app.press('j');
  assert.equal(app.neuralEvents.length, 1, 'keyboard must be ignored while a script drives the run');
  for (let t = 320; t <= 4000; t += 160) app.stepTo(t);
  assert.equal(app.get('#player-hits').textContent, '20'); assert.equal(app.get('#player-score').textContent, '2000');
  assert.equal(app.get('#player-misses').textContent, '0'); assert.equal(app.get('#player-errors').textContent, '0');
  assert.ok(app.neuralEvents.every(event => event.result === 'HIT'));
  const summary = app.window.MoscaSession.summary();
  assert.equal(summary.controller.kind, 'scripted-test'); assert.equal(summary.performance.hits, 20);
  assert.equal(summary.compute.schema, 'mosca-compute/1'); assert.ok(summary.compute.decisions > 0, 'agent runs are measured, apart from the task result');
  assert.doesNotMatch(JSON.stringify(summary.controller), /neural/i);
  // Restart replays the same script from the beginning.
  app.get('#sequence-reset').listeners.get('click')();
  assert.equal(app.get('#player-score').textContent, '0');
  app.start(); app.stepTo(4160); // the simulated clock keeps moving forward after the restart
  assert.equal(app.window.MoscaSession.summary().performance.hits, 1);
});

test('without a controller parameter the human keyboard drives the run and the summary says so; an unknown controller is refused', () => {
  const app = bootScripted('');
  assert.match(app.get('#controller-label').textContent, /teclado \(humano\)/);
  app.start(); app.stepTo(160); app.press('j'); app.stepTo(4000);
  const summary = app.window.MoscaSession.summary();
  assert.equal(summary.controller.kind, 'human-keyboard'); assert.equal(summary.performance.hits, 1); assert.equal(summary.performance.misses, 19);
  assert.equal(summary.compute, null, 'a human player has no decision latency to report');
  const refused = bootScripted('?controller=neural-model');
  assert.match(refused.get('#transport-note').textContent, /Controlador desconhecido: neural-model/);
  assert.equal(refused.window.MoscaSession, undefined);
});

test('reactive agent drives the fly through its own actions only, ignores the keyboard, is reproducible and labelled non-neural', () => {
  const play = () => {
    const app = bootScripted('?controller=reactive-baseline&seed=1');
    assert.match(app.get('#controller-label').textContent, /agente reativo \(linha de base\) · semente 1 \(linha de base, não é modelo neural; teclado desativado/);
    assert.equal(app.get('#controller-select').value, 'reactive-baseline'); assert.equal(app.get('#controller-seed').value, '1');
    app.start(); app.stepTo(200); app.press('a'); app.press('j');
    for (let t = 360; t <= 4000; t += 160) app.stepTo(t);
    return app;
  };
  const app = play(), summary = app.window.MoscaSession.summary();
  assert.equal(summary.controller.kind, 'reactive-baseline'); assert.equal(summary.controller.params.seed, 1);
  assert.deepEqual([summary.performance.hits, summary.performance.wrong, summary.performance.outside, summary.performance.misses], [18, 2, 0, 0]);
  assert.equal(app.flyPlanned.length, 0, 'planned notes must not move the fly while an agent is in control');
  assert.equal(app.flyActions.length, summary.results.length, 'every evaluated action reaches the fly');
  assert.equal(app.neuralEvents.length, summary.results.length);
  assert.doesNotMatch(JSON.stringify(summary.controller), /neural|conectoma/i);
  assert.equal(JSON.stringify(play().window.MoscaSession.summary()), JSON.stringify(summary), 'same seed, same run');
  const other = bootScripted('?controller=reactive-baseline&seed=7'); other.start();
  for (let t = 160; t <= 4000; t += 160) other.stepTo(t);
  assert.notEqual(JSON.stringify(other.window.MoscaSession.summary().results), JSON.stringify(summary.results));
});

test('keyboard mode still lets planned notes move the fly; a bad agent seed is refused', () => {
  const keyboard = bootScripted(''); keyboard.start(); keyboard.stepTo(160);
  assert.equal(keyboard.flyPlanned.length, 1);
  const bad = bootScripted('?controller=reactive-baseline&seed=abc');
  assert.match(bad.get('#transport-note').textContent, /Semente inválida/); assert.equal(bad.window.MoscaSession, undefined);
});

// ---- live bridge (external agent over local HTTP), with a fake server answering immediately ----
const flushAsync = () => new Promise(resolve => setImmediate(resolve));
const fakeAgentWindow = {}; runInNewContext(readFileSync(join(__dirname, '..', 'action-source.js'), 'utf8'), { window: fakeAgentWindow });
function liveFetch({ fail } = {}) {
  const agent = fakeAgentWindow.ActionSource.createReactive({ seed: 1 }), calls = [];
  const reply = (status, json) => ({ ok: status < 400, status, json: async () => json });
  const fetch = async (url, init = {}) => {
    const path = new URL(url).pathname, body = init.body ? JSON.parse(init.body) : undefined; calls.push(path);
    if (fail === 'down') throw new TypeError('Failed to fetch');
    if (path === '/hello') return reply(200, { schema: 'mosca-agent/1', kind: agent.kind, label: agent.label, params: agent.params, observation: agent.observation, implementation: 'fake-python' });
    if (path === '/reset') { agent.reset(); return reply(200, { ok: true, label: agent.label, params: agent.params }); }
    if (fail === 'decide-500') return reply(500, { error: 'boom' });
    return reply(200, { schema: 'mosca-actions/1', actions: agent.decide(body).map(a => ({ channel: a.channel, atMs: a.atMs })) });
  };
  return { fetch, calls };
}

test('live external agent: start waits for the handshake, the fly follows its actions, the summary says it was live and measured', async () => {
  const server = liveFetch(), app = bootScripted('?controller=external&seed=1', { fetch: server.fetch });
  assert.equal(app.get('#sequence-start').disabled, true, 'start is blocked until the handshake answers');
  await flushAsync(); await flushAsync();
  assert.equal(app.get('#sequence-start').disabled, false, 'start is released after the handshake');
  assert.match(app.get('#controller-label').textContent, /agente reativo \(linha de base\) · semente 1 \(linha de base, não é modelo neural; teclado desativado.*ao vivo.*não é reproduzível/);
  assert.equal(app.get('#controller-select').value, 'external'); assert.equal(app.get('#controller-url').value, 'http://127.0.0.1:8790');
  app.start();
  for (let t = 20; t <= 4000; t += 20) { app.stepTo(t); await flushAsync(); }
  app.press('a'); app.press('j');
  const summary = app.window.MoscaSession.summary();
  assert.equal(summary.controller.kind, 'reactive-baseline'); assert.equal(summary.controller.transport, 'http-local'); assert.equal(summary.controller.implementation, 'fake-python');
  assert.equal(summary.compute.transport, 'http-local'); assert.ok(summary.compute.decisions > 100); assert.match(summary.compute.scope, /não reproduzível/);
  assert.equal(app.flyPlanned.length, 0, 'planned notes never move the fly with an external agent');
  assert.equal(app.flyActions.length, summary.results.length); assert.ok(summary.performance.hits >= 14, `hits ${summary.performance.hits}`);
  assert.ok(app.get('#player-hits').textContent === String(summary.performance.hits));
  assert.ok(server.calls.includes('/hello') && server.calls.includes('/decide'));
});

test('live external agent: an unreachable or foreign agent blocks the run with instructions', async () => {
  const app = bootScripted('?controller=external', { fetch: liveFetch({ fail: 'down' }).fetch });
  await flushAsync(); await flushAsync();
  assert.match(app.get('#transport-note').textContent, /Agente externo indisponível: Failed to fetch.*python3 -m src\.agents\.live_server/);
  assert.equal(app.get('#sequence-start').disabled, true);
  const foreign = bootScripted('?controller=external&agent_url=http://evil.example:8790', { fetch: liveFetch().fetch });
  assert.match(foreign.get('#transport-note').textContent, /locais/); assert.equal(foreign.window.MoscaSession, undefined);
});

test('live external agent: if it fails in the middle of the run the run is paused and the failure is shown', async () => {
  const app = bootScripted('?controller=external&seed=1', { fetch: liveFetch({ fail: 'decide-500' }).fetch });
  await flushAsync(); await flushAsync();
  app.start(); app.stepTo(40); await flushAsync(); app.stepTo(60); await flushAsync(); app.stepTo(80); await flushAsync(); await flushAsync();
  assert.match(app.get('#transport-note').textContent, /Agente externo falhou: O agente externo respondeu HTTP 500\. A partida foi pausada\./);
  assert.equal(app.get('#agent-motion-status').textContent, 'Sequência pausada');
});

test('live connectome-wired agent: its real readout scores drive the neural panel and the page says it is not the real fly', async () => {
  const agent = fakeAgentWindow.ActionSource.createReactive({ seed: 1 });
  const hello = { schema: 'mosca-agent/1', kind: 'connectome-reservoir', label: 'rede com a fiação do cérebro da mosca (FlyWire v783, 127.536 neurônios) + leitor treinado · semente 1',
    params: { trainedReadoutOnly: true }, observation: agent.observation, implementation: 'fake-numpy', tickMs: 10 };
  const reply = (status, json) => ({ ok: status < 400, status, json: async () => json });
  let n = 0;
  const fetch = async (url, init = {}) => {
    const path = new URL(url).pathname, body = init.body ? JSON.parse(init.body) : undefined;
    if (path === '/hello') return reply(200, hello);
    if (path === '/reset') { agent.reset(); return reply(200, { ok: true, label: hello.label, params: hello.params }); }
    n++;
    return reply(200, { schema: 'mosca-actions/1', actions: agent.decide(body).map(a => ({ channel: a.channel, atMs: a.atMs })),
      telemetry: { scores: [0.1 * (n % 10), 0.5, 1.7, -0.3, 0], activity: [0, 0, 0, 0, 0], meanAbs: 0.0825, pressed: null } });
  };
  const app = bootScripted('?controller=external', { fetch });
  await flushAsync(); await flushAsync();
  assert.match(app.get('#controller-label').textContent, /rede com a fiação do cérebro da mosca e leitor treinado; não é a mosca real; teclado desativado.*ao vivo/);
  app.start();
  for (let t = 10; t <= 600; t += 10) { app.stepTo(t); await flushAsync(); }
  assert.ok(app.liveCalls.length > 10, 'the panel received live levels');
  assert.ok(app.liveCalls.every(levels => levels.length === 5 && levels.every(v => v >= 0 && v <= 1)), 'scores are clipped to 0..1 for the panel');
  assert.equal(app.liveCalls.at(-1)[2], 1, '1.7 clipped to 1'); assert.equal(app.liveCalls.at(-1)[3], 0, '-0.3 clipped to 0');
  assert.match(app.get('#neural-frame-state').textContent, /REDE FLYWIRE · ATIVIDADE MÉDIA 0\.083/);
  assert.match(app.get('.intensity-legend span').textContent, /PONTUAÇÃO DO LEITOR POR TECLA \(MODELO\)/);
  const summary = app.window.MoscaSession.summary();
  assert.equal(summary.controller.kind, 'connectome-reservoir'); assert.equal(summary.controller.transport, 'http-local'); assert.equal(summary.compute.tickMs, 10);
  assert.doesNotMatch(app.get('#controller-label').textContent, /reativo|linha de base/);
});
