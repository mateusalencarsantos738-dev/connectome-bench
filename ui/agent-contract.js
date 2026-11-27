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
  function summarizeSamples(samples) {
    const sorted = [...samples].sort((a, b) => a - b), total = samples.reduce((sum, value) => sum + value, 0);
    const pick = fraction => sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(fraction * sorted.length) - 1))];
    return Object.freeze({ schema: COMPUTE_SCHEMA, clock: 'performance.now', decisions: samples.length,
      meanDecisionMs: samples.length ? total / samples.length : null, p95DecisionMs: samples.length ? pick(0.95) : null,
      maxDecisionMs: samples.length ? sorted[sorted.length - 1] : null, totalDecisionMs: total,
      scope: 'Somente a chamada decide(); sem renderização. Depende de hardware e carga do navegador.',
      memory: null, memoryNote: 'Memória não medida.' });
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

  return Object.freeze({ OBSERVATION_SCHEMA, COMPUTE_SCHEMA, DEFAULT_SPEC, buildObservation, createRunner });
})();
