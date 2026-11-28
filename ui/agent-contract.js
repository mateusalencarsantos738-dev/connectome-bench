/* Observation -> action contract for agents that play the demonstrative music task.
   An agent receives ONLY an observation (notes inside a lookahead window, the run length and the tick)
   and returns intended actions. It never gets the full score, the judge or the clock, so it cannot peek.
   Decision latency is measured here, around agent.decide(), and reported apart from task performance.
   Nothing here is neural activity, a physiological measurement or a scientific result. */
window.AgentContract = (() => {
  const OBSERVATION_SCHEMA = 'mosca-observation/1';
  const COMPUTE_SCHEMA = 'mosca-compute/1';
  const CHANNEL = /^E[1-5]$/;
  const DEFAULT_SPEC = Object.freeze({ lookaheadMs: 600, pastMs: 200 });

  // Pure: what an agent may use at time `timeMs`. Notes appear when they are `lookaheadMs` away and stay
  // visible for `pastMs` after their time. Order is the sequence order (time, then source order).
  function buildObservation(sequence, timeMs, { lookaheadMs, pastMs, tickMs }) {
    const upcoming = [];
    for (const event of sequence.events) {
      const inMs = event.timestampMs - timeMs;
      if (inMs <= lookaheadMs && inMs >= -pastMs) {
        upcoming.push(Object.freeze({ id: event.eventId, channel: event.channel, inMs, holdMs: event.sustainMs > 0 ? event.sustainMs : 0 }));
      }
    }
    return Object.freeze({ schema: OBSERVATION_SCHEMA, timeMs, tickMs, durationMs: sequence.durationMs, lookaheadMs, pastMs,
      upcoming: Object.freeze(upcoming) });
  }

  // Wall-clock cost of decide() only (not rendering). It depends on hardware and browser load, so it is a
  // measurement of this run, never a property of the agent. Memory is not measured.
  function summarizeSamples(samples, { scope = 'Somente a chamada decide(); sem renderização. Depende de hardware e carga do navegador.', extra = {} } = {}) {
    const sorted = [...samples].sort((a, b) => a - b), total = samples.reduce((sum, value) => sum + value, 0);
    const pick = fraction => sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(fraction * sorted.length) - 1))];
    return Object.freeze({ schema: COMPUTE_SCHEMA, clock: 'performance.now', decisions: samples.length,
      meanDecisionMs: samples.length ? total / samples.length : null, p95DecisionMs: samples.length ? pick(0.95) : null,
      maxDecisionMs: samples.length ? sorted[sorted.length - 1] : null, totalDecisionMs: total,
      scope, memory: null, memoryNote: 'Memória não medida.', ...extra });
  }

  // Live bridge: the agent is an external process reached over local HTTP. Unlike the in-page runner the decision
  // is asynchronous, so real latency matters: at most one request is in flight (ticks that elapse meanwhile are
  // skipped and counted), and an action that arrives after its time is executed "now" (counted as late). The run
  // is therefore NOT reproducible; it is a live demonstration, and the measured round trip is part of what happens.
  const LOCAL_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);
  const AGENT_SCHEMA = 'mosca-agent/1', ACTIONS_SCHEMA = 'mosca-actions/1';
  function createRemoteRunner(baseUrl, { sequence, allowedKinds, seed, tickMs, timeoutMs = 2000, onTelemetry, fetch: fetchImpl, now = () => performance.now() } = {}) {
    const url = new URL(baseUrl);
    if (url.protocol !== 'http:' || !LOCAL_HOSTS.has(url.hostname)) throw new Error('Somente endereços http locais (127.0.0.1 ou localhost) são aceitos.');
    if (!Array.isArray(sequence?.events) || !Number.isFinite(sequence?.durationMs)) throw new Error('Sequência inválida.');
    if (!Array.isArray(allowedKinds) || !allowedKinds.length) throw new Error('allowedKinds ausente.');
    if (tickMs !== undefined && (!Number.isInteger(tickMs) || tickMs < 5 || tickMs > 200)) throw new Error('tickMs inválido.');
    if (onTelemetry !== undefined && typeof onTelemetry !== 'function') throw new Error('onTelemetry deve ser uma função.');
    const explicitTick = tickMs !== undefined;
    let tick = explicitTick ? tickMs : 20; // the agent may ask for another rhythm in its hello (unless the caller fixed one)
    const send = fetchImpl || ((...args) => window.fetch(...args));
    const origin = url.origin;
    let info = null, spec = { ...DEFAULT_SPEC }, error = null, generation = 0, readyFlag = false, resetting = false;
    let queue, cursor, samples, inFlight, lastSentTick, lastPosition, skipped, late;
    async function call(method, path, body) {
      const controller = new AbortController(), timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const response = await send(origin + path, { method, signal: controller.signal, cache: 'no-store',
          ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
        if (!response.ok) throw new Error(`O agente externo respondeu HTTP ${response.status}.`);
        return await response.json();
      } catch (cause) {
        throw new Error(cause?.name === 'AbortError' ? 'O agente externo não respondeu a tempo.' : (cause?.message || 'Falha ao falar com o agente externo.'));
      } finally { clearTimeout(timer); }
    }
    function state() { queue = []; cursor = 0; samples = []; inFlight = false; lastSentTick = -tick; lastPosition = 0; skipped = 0; late = 0; }
    async function handshake() {
      const hello = await call('GET', '/hello');
      if (hello?.schema !== AGENT_SCHEMA) throw new Error('O endereço não é um agente Mosca (esquema inesperado).');
      if (!allowedKinds.includes(hello.kind)) throw new Error(`Tipo de agente não permitido: ${String(hello.kind)}`);
      if (typeof hello.label !== 'string' || !hello.label || hello.label.length > 200) throw new Error('Rótulo do agente inválido.');
      const o = hello.observation;
      if (!o || !Number.isFinite(o.lookaheadMs) || o.lookaheadMs < 100 || o.lookaheadMs > 3000 || !Number.isFinite(o.pastMs) || o.pastMs < 0 || o.pastMs > 1000) throw new Error('Janela de observação inválida.');
      if (hello.params !== null && (typeof hello.params !== 'object' || Array.isArray(hello.params))) throw new Error('Parâmetros do agente inválidos.');
      info = { kind: hello.kind, label: hello.label, params: hello.params, implementation: String(hello.implementation || 'desconhecida') };
      spec = { lookaheadMs: o.lookaheadMs, pastMs: o.pastMs };
      if (hello.tickMs !== undefined) {
        if (!Number.isInteger(hello.tickMs) || hello.tickMs < 5 || hello.tickMs > 200) throw new Error('Ritmo de passos do agente inválido.');
        if (!explicitTick) { tick = hello.tickMs; lastSentTick = -tick; }
      }
      await resetRemote();
      readyFlag = true;
      return info;
    }
    async function resetRemote() {
      const reply = await call('POST', '/reset', seed === undefined ? {} : { seed });
      if (reply?.ok !== true) throw new Error('O agente externo recusou o reinício.');
      if (typeof reply.label === 'string' && reply.label) info = { ...info, label: reply.label, params: reply.params ?? info.params };
    }
    // Real quantities reported by the external model (readout scores, input-group activity, mean |activity|); optional.
    function checkTelemetry(value) {
      if (value === undefined || value === null) return null;
      const five = list => Array.isArray(list) && list.length === 5 && list.every(Number.isFinite);
      if (typeof value !== 'object' || !five(value.scores) || !five(value.activity) || !Number.isFinite(value.meanAbs) || value.meanAbs < 0 ||
          !(value.pressed === null || CHANNEL.test(value.pressed))) throw new Error('Telemetria do agente externo inválida.');
      return Object.freeze({ scores: Object.freeze([...value.scores]), activity: Object.freeze([...value.activity]), meanAbs: value.meanAbs, pressed: value.pressed });
    }
    function arrive(actions, tick) {
      if (!Array.isArray(actions)) throw new Error('O agente externo devolveu ações inválidas.');
      for (const action of actions) {
        if (!action || !CHANNEL.test(action.channel) || !Number.isFinite(action.atMs) || action.atMs < tick || action.atMs > sequence.durationMs) throw new Error('Ação inválida vinda do agente externo.');
        let at = action.atMs;
        if (at < lastPosition) { late++; at = lastPosition; }
        let i = queue.length;
        while (i > cursor && queue[i - 1].atMs > at) i--;
        queue.splice(i, 0, Object.freeze({ channel: action.channel, atMs: at }));
      }
    }
    function dispatch(atTick) {
      const observation = buildObservation(sequence, atTick, { lookaheadMs: spec.lookaheadMs, pastMs: spec.pastMs, tickMs: tick });
      skipped += Math.max(0, (atTick - lastSentTick) / tick - 1);
      lastSentTick = atTick; inFlight = true;
      const mine = generation, started = now();
      call('POST', '/decide', observation).then(reply => {
        if (mine !== generation) return; // answer to a previous run
        samples.push(now() - started);
        if (reply?.schema !== ACTIONS_SCHEMA) throw new Error('Resposta do agente externo com esquema inesperado.');
        const telemetry = checkTelemetry(reply.telemetry);
        arrive(reply.actions, atTick); inFlight = false;
        if (telemetry && onTelemetry) onTelemetry(telemetry);
      }).catch(cause => { if (mine === generation) { error = cause; inFlight = false; } });
    }
    function due(positionMs) {
      if (!Number.isFinite(positionMs)) throw new Error('Posição inválida.');
      lastPosition = positionMs;
      const atTick = Math.floor(positionMs / tick) * tick;
      if (!error && readyFlag && !resetting && !inFlight && atTick > lastSentTick) dispatch(atTick);
      const out = [];
      while (cursor < queue.length && queue[cursor].atMs <= positionMs) out.push(queue[cursor++]);
      return out;
    }
    function reset() {
      generation++; error = null; state();
      if (!readyFlag) return;
      // No decision is sent until the external agent confirmed the restart (separate connections can race).
      const mine = generation; resetting = true;
      resetRemote().catch(cause => { if (mine === generation) error = cause; }).finally(() => { if (mine === generation) resetting = false; });
    }
    state();
    const ready = handshake().catch(cause => { error = cause; throw cause; });
    ready.catch(() => {}); // the caller handles it; avoids an unhandled rejection
    return Object.freeze({ get kind() { return info?.kind ?? null; }, get label() { return info?.label ?? 'agente externo (conectando…)'; },
      get params() { return info?.params ?? null; }, transport: 'http-local', ready, get isReady() { return readyFlag && !error; }, get error() { return error; },
      get implementation() { return info?.implementation ?? null; }, due, reset,
      metrics: () => summarizeSamples(samples, { scope: 'Ida e volta HTTP local até o processo externo (inclui o decide() dele); tempo de parede, depende de hardware e carga. Partida ao vivo, não reproduzível.',
        extra: { transport: 'http-local', tickMs: tick, skippedTicks: skipped, lateActions: late } }) });
  }

  // Runs an agent on fixed ticks. Same delivery contract as before: each action once, in order, when its own time is reached.
  function createRunner(agent, { sequence, tickMs = 10, now = () => performance.now() } = {}) {
    if (typeof agent?.decide !== 'function' || typeof agent.reset !== 'function') throw new Error('Agente deve ter decide() e reset().');
    if (!Array.isArray(sequence?.events) || !Number.isFinite(sequence?.durationMs)) throw new Error('Sequência inválida.');
    if (!Number.isInteger(tickMs) || tickMs < 5 || tickMs > 50) throw new Error('tickMs inválido.');
    const spec = { ...DEFAULT_SPEC, ...(agent.observation || {}) };
    let queue, cursor, nextTick, samples;
    function reset() { agent.reset(); queue = []; cursor = 0; nextTick = 0; samples = []; }
    function accept(actions, timeMs) {
      if (!Array.isArray(actions)) throw new Error('decide() deve devolver uma lista de ações.');
      for (const action of actions) {
        if (!action || !CHANNEL.test(action.channel)) throw new Error('Canal de ação inválido.');
        if (!Number.isFinite(action.atMs) || action.atMs < timeMs || action.atMs > sequence.durationMs) throw new Error('Instante de ação fora do intervalo permitido.');
        let i = queue.length; // stable insertion keeps ties in decision order
        while (i > cursor && queue[i - 1].atMs > action.atMs) i--;
        queue.splice(i, 0, Object.freeze({ channel: action.channel, atMs: action.atMs }));
      }
    }
    function due(positionMs) {
      if (!Number.isFinite(positionMs)) throw new Error('Posição inválida.');
      while (nextTick <= positionMs) {
        const observation = buildObservation(sequence, nextTick, { lookaheadMs: spec.lookaheadMs, pastMs: spec.pastMs, tickMs });
        const started = now();
        const actions = agent.decide(observation);
        samples.push(now() - started);
        accept(actions, nextTick);
        nextTick += tickMs;
      }
      const out = [];
      while (cursor < queue.length && queue[cursor].atMs <= positionMs) out.push(queue[cursor++]);
      return out;
    }
    reset();
    return Object.freeze({ kind: agent.kind, label: agent.label, params: agent.params ?? null, due, reset, metrics: () => summarizeSamples(samples) });
  }

  return Object.freeze({ OBSERVATION_SCHEMA, COMPUTE_SCHEMA, DEFAULT_SPEC, buildObservation, createRunner, createRemoteRunner });
})();
