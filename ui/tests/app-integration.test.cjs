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
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'app.js']) {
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
  for (const file of ['mock-data.js', 'music-timeline.js', 'player-session.js', 'components.js', 'neural-visual.js', 'app.js']) {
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
