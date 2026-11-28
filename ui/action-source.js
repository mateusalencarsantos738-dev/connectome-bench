/* Action sources and run summary for the demonstrative music task.
   An agent proposes { channel, atMs } through AgentContract (observation -> actions); PlayerSession alone judges it.
   Nothing here is neural activity, a physiological measurement or a scientific result. */
window.ActionSource = (() => {
  const KINDS = Object.freeze({ HUMAN: 'human-keyboard', SCRIPTED: 'scripted-test', REACTIVE: 'reactive-baseline', CONNECTOME: 'connectome-reservoir' });
  // 'connectome-reservoir' is a recurrent network wired like the FlyWire v783 connectome with a trained readout (src/agents/brain_agent.py).
  // It is NOT the real fly. A generic 'neural-model' is deliberately absent: it would claim more than we can show.
  const ALLOWED = new Set(Object.values(KINDS));
  const CHANNEL = /^E[1-5]$/;
  const DISCLAIMER = 'Métricas da tarefa musical demonstrativa. Não são atividade neural, medição fisiológica nem resultado científico do ConnectomeBench.';

  function assertKind(kind) {
    if (!ALLOWED.has(kind)) throw new Error(`Tipo de controlador não permitido: ${String(kind)}`);
  }

  // Test fixture, not a decision maker: it ignores the observation and replays a fixed list of actions.
  function createScripted(actions, { label = 'script de teste' } = {}) {
    if (!Array.isArray(actions)) throw new Error('Ações roteirizadas devem ser uma lista.');
    let previous = 0;
    const list = actions.map((action, index) => {
      if (!action || !CHANNEL.test(action.channel)) throw new Error(`Canal inválido na ação ${index}.`);
      if (!Number.isFinite(action.atMs) || action.atMs < 0) throw new Error(`Instante inválido na ação ${index}.`);
      if (action.atMs < previous) throw new Error(`Ações fora de ordem na posição ${index}.`);
      previous = action.atMs;
      return Object.freeze({ channel: action.channel, atMs: action.atMs });
    });
    let cursor = 0;
    // Returns the actions whose own time falls before the next tick, so each is judged at its own timestamp.
    function decide(observation) {
      const out = [];
      while (cursor < list.length && list[cursor].atMs < observation.timeMs + observation.tickMs) out.push(list[cursor++]);
      return out;
    }
    function reset() { cursor = 0; }
    return Object.freeze({ kind: KINDS.SCRIPTED, label: String(label), size: list.length, decide, reset });
  }

  // Test controller: presses every expected note's channel at that note's own timestamp.
  // Same order as the sequence, so ties resolve exactly as PlayerSession resolves them.
  function perfectReplay(sequence) {
    if (!Array.isArray(sequence?.events)) throw new Error('Sequência inválida.');
    return sequence.events.map((event, index) => ({ event, index }))
      .sort((a, b) => a.event.timestampMs - b.event.timestampMs || a.index - b.index)
      .map(({ event }) => ({ channel: event.channel, atMs: event.timestampMs }));
  }

  function mulberry32(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  const REACTIVE_DEFAULTS = Object.freeze({ seed: 1, lookaheadMs: 600, reactionMs: 130, reactionJitterMs: 30, timingJitterMs: 45,
    wrongRate: 0.08, skipRate: 0.05, minReactionMs: 50 });
  const RANGES = Object.freeze({ lookaheadMs: [100, 3000], reactionMs: [50, 1000], reactionJitterMs: [0, 300], timingJitterMs: [0, 300],
    wrongRate: [0, 1], skipRate: [0, 1], minReactionMs: [10, 500] });

  // Non-neural baseline agent. It only uses the observation: notes inside its lookahead window. It notices a note
  // after a reaction delay, aims with timing jitter, and sometimes presses the wrong channel or skips the note.
  // Draws come from a seeded PRNG, 6 per note, so the same seed gives the same run whatever the frame timing.
  // It is a computational baseline, not a model of the fly and not connectome-based.
  function createReactive(options = {}) {
    const unknown = Object.keys(options).filter(key => !Object.hasOwn(REACTIVE_DEFAULTS, key));
    if (unknown.length) throw new Error(`Parâmetro desconhecido: ${unknown.join(', ')}`);
    const params = { ...REACTIVE_DEFAULTS, ...options };
    if (!Number.isInteger(params.seed) || params.seed < 0 || params.seed > 4294967295) throw new Error('Semente inválida.');
    for (const [key, [min, max]] of Object.entries(RANGES)) {
      if (!Number.isFinite(params[key]) || params[key] < min || params[key] > max) throw new Error(`Parâmetro fora da faixa: ${key}`);
    }
    if (params.wrongRate + params.skipRate > 1) throw new Error('wrongRate + skipRate não pode passar de 1.');
    const channels = ['E1', 'E2', 'E3', 'E4', 'E5'];
    let rng, seen;
    function reset() { rng = mulberry32(params.seed); seen = new Set(); }
    // Bounded Gaussian (Box-Muller, clipped at 2 sigma) so no draw can be extreme.
    const gauss = () => Math.max(-2, Math.min(2, Math.sqrt(-2 * Math.log(1 - rng())) * Math.cos(2 * Math.PI * rng())));
    function decide(observation) {
      const out = [];
      for (const note of observation.upcoming) {
        if (seen.has(note.id)) continue;
        seen.add(note.id);
        const draw = rng();
        // Every note consumes exactly 6 random draws, so skipping one never shifts the others' randomness.
        if (draw < params.skipRate) { rng(); gauss(); gauss(); continue; }
        let channel = note.channel;
        if (draw < params.skipRate + params.wrongRate) {
          const others = channels.filter(id => id !== note.channel);
          channel = others[Math.min(others.length - 1, Math.floor(rng() * others.length))];
        } else rng();
        const noticed = observation.timeMs + Math.max(params.minReactionMs, params.reactionMs + params.reactionJitterMs * gauss());
        const aimed = observation.timeMs + note.inMs + params.timingJitterMs * gauss();
        out.push({ channel, atMs: Math.min(observation.durationMs, Math.max(0, Math.round(Math.max(aimed, noticed)))) });
      }
      return out;
    }
    reset();
    return Object.freeze({ kind: KINDS.REACTIVE, label: `agente reativo (linha de base) · semente ${params.seed}`,
      params: Object.freeze({ ...params }), observation: Object.freeze({ lookaheadMs: params.lookaheadMs, pastMs: 200 }), decide, reset });
  }

  // Task performance is deterministic (no wall-clock time, no random values). `compute` is a separate wall-clock
  // measurement of this run (see AgentContract) or null when nothing was measured (human player, or no runner).
  function summarize({ kind, label, params = null, transport = 'in-page', implementation = 'javascript', compute = null, sequence, snapshot }) {
    assertKind(kind);
    if (!Array.isArray(sequence?.events) || !Array.isArray(snapshot?.results)) throw new Error('Dados de resumo inválidos.');
    return Object.freeze({
      schema: 'mosca-run-summary/1',
      controller: Object.freeze({ kind, label: String(label), params: params ? Object.freeze({ ...params }) : null, transport, implementation }),
      disclaimer: DISCLAIMER,
      task: Object.freeze({ notesPlanned: sequence.events.length, durationMs: sequence.durationMs, toleranceMs: snapshot.toleranceMs }),
      performance: Object.freeze({ score: snapshot.score, bestCombo: snapshot.bestCombo, accuracyPercent: snapshot.accuracy,
        hits: snapshot.hits, wrong: snapshot.wrong, outside: snapshot.outside, misses: snapshot.misses,
        resolved: snapshot.resolved, pending: snapshot.pending }),
      results: Object.freeze(snapshot.results.map(item => Object.freeze({ result: item.result, channel: item.channel,
        expectedEventId: item.expectedEventId, expectedChannel: item.expectedChannel, atMs: item.actualAtMs, deltaMs: item.deltaMs }))),
      compute,
      computeNote: compute
        ? 'Latência de decisão medida nesta execução (tempo de parede da chamada decide(); depende de hardware e carga). Memória não medida. Não faz parte do desempenho da tarefa.'
        : 'Latência de decisão, memória e custo computacional não foram medidos (jogador humano ou execução sem medição).',
    });
  }

  return Object.freeze({ KINDS, REACTIVE_DEFAULTS, createScripted, createReactive, perfectReplay, summarize });
})();
