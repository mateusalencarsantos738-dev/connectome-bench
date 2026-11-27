/* Action sources and run summary for the demonstrative music task.
   A source only proposes { channel, atMs }; PlayerSession alone judges it.
   Nothing here is neural activity, a physiological measurement or a scientific result. */
window.ActionSource = (() => {
  const KINDS = Object.freeze({ HUMAN: 'human-keyboard', SCRIPTED: 'scripted-test' });
  // 'neural-model' is deliberately absent: a model controller needs its own contract and controls first.
  const ALLOWED = new Set(Object.values(KINDS));
  const CHANNEL = /^E[1-5]$/;
  const DISCLAIMER = 'Métricas da tarefa musical demonstrativa. Não são atividade neural, medição fisiológica nem resultado científico do ConnectomeBench.';

  function assertKind(kind) {
    if (!ALLOWED.has(kind)) throw new Error(`Tipo de controlador não permitido: ${String(kind)}`);
  }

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
    // Each action is delivered exactly once, in order, once the position reaches its own atMs.
    function due(positionMs) {
      if (!Number.isFinite(positionMs)) throw new Error('Posição inválida.');
      const out = [];
      while (cursor < list.length && list[cursor].atMs <= positionMs) out.push(list[cursor++]);
      return out;
    }
    function reset() { cursor = 0; }
    return Object.freeze({ kind: KINDS.SCRIPTED, label: String(label), size: list.length, due, reset });
  }

  // Test controller: presses every expected note's channel at that note's own timestamp.
  // Same order as the sequence, so ties resolve exactly as PlayerSession resolves them.
  function perfectReplay(sequence) {
    if (!Array.isArray(sequence?.events)) throw new Error('Sequência inválida.');
    return sequence.events.map((event, index) => ({ event, index }))
      .sort((a, b) => a.event.timestampMs - b.event.timestampMs || a.index - b.index)
      .map(({ event }) => ({ channel: event.channel, atMs: event.timestampMs }));
  }

  // Deterministic: no wall-clock time, no random values. Task performance only; compute is reported as not measured.
  function summarize({ kind, label, sequence, snapshot }) {
    assertKind(kind);
    if (!Array.isArray(sequence?.events) || !Array.isArray(snapshot?.results)) throw new Error('Dados de resumo inválidos.');
    return Object.freeze({
      schema: 'mosca-run-summary/1',
      controller: Object.freeze({ kind, label: String(label) }),
      disclaimer: DISCLAIMER,
      task: Object.freeze({ notesPlanned: sequence.events.length, durationMs: sequence.durationMs, toleranceMs: snapshot.toleranceMs }),
      performance: Object.freeze({ score: snapshot.score, bestCombo: snapshot.bestCombo, accuracyPercent: snapshot.accuracy,
        hits: snapshot.hits, wrong: snapshot.wrong, outside: snapshot.outside, misses: snapshot.misses,
        resolved: snapshot.resolved, pending: snapshot.pending }),
      results: Object.freeze(snapshot.results.map(item => Object.freeze({ result: item.result, channel: item.channel,
        expectedEventId: item.expectedEventId, expectedChannel: item.expectedChannel, atMs: item.actualAtMs, deltaMs: item.deltaMs }))),
      compute: null,
      computeNote: 'Latência de decisão, memória e custo computacional não foram medidos nesta etapa.',
    });
  }

  return Object.freeze({ KINDS, createScripted, perfectReplay, summarize });
})();
