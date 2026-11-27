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
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'app.js']) {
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
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'components.js', 'neural-visual.js', 'app.js']) {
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

function bootScripted(search) {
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
  const fly = { resetTimeline() {}, noteEvent() {}, noteEnd() {}, actionEvent() {}, renderTimeline() {},
    snapshot() { return { paused: false }; }, setPaused() {}, setVisible() {}, setState() {}, destroy() {} };
  const neural = { receiveEvaluated(event) { neuralEvents.push(event); }, hold() {}, release() {}, update() {}, reset() {}, setReducedMotion() {}, destroy() {} };
  const window = { location: { search, href: `http://127.0.0.1/${search}` }, matchMedia: () => media,
    requestAnimationFrame(fn) { frames.set(++frameId, fn); return frameId; }, cancelAnimationFrame(id) { frames.delete(id); },
    addEventListener() {}, FlyAnimation: { create: () => fly }, NeuralVisual: { create: () => neural },
    SimulationViews: { musicTrack: () => '', trackProgress: () => () => {}, connectomeView: () => '', activityGraph: () => '', actionChannels: () => '' } };
  const context = { window, document, performance: { now: () => now }, URL, URLSearchParams,
    IntersectionObserver: class { observe() {} disconnect() {} } };
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'action-source.js', 'app.js']) {
    runInNewContext(readFileSync(join(__dirname, '..', file), 'utf8'), context);
  }
  const stepTo = target => { now = target; const due = [...frames.values()]; frames.clear(); due.forEach(fn => fn(now)); };
  const press = key => documentListeners.get('keydown')({ key, repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
  return { window, get, neuralEvents, stepTo, press, start: () => get('#sequence-start').listeners.get('click')() };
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
  assert.equal(summary.controller.kind, 'scripted-test'); assert.equal(summary.performance.hits, 20); assert.equal(summary.compute, null);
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
  const refused = bootScripted('?controller=neural-model');
  assert.match(refused.get('#transport-note').textContent, /Controlador desconhecido: neural-model/);
  assert.equal(refused.window.MoscaSession, undefined);
});
