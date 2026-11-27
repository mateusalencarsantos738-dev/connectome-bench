/* Deterministic musical evaluation. No audio or biological interpretation. */
window.PlayerSession = (() => {
  const RESULTS = Object.freeze({ HIT: 'HIT', WRONG: 'WRONG', OUTSIDE: 'OUTSIDE', MISS: 'MISS' });
  function create(sequence, { toleranceMs = 150 } = {}) {
    if (!Array.isArray(sequence?.events) || !Number.isFinite(sequence?.durationMs)) throw new Error('Sequência de avaliação inválida.');
    const notes = sequence.events.map(note => {
      if (!note || typeof note.eventId !== 'string' || !/^E[1-5]$/.test(note.channel) || !Number.isFinite(note.timestampMs)) throw new Error('Nota esperada inválida.');
      return note;
    });
    if (new Set(notes.map(note => note.eventId)).size !== notes.length) throw new Error('IDs de notas duplicados.');
    let tolerance, pending, attempts, results, combo, bestCombo, score, serial, lastTime;
    function setToleranceMs(value) {
      if (!Number.isInteger(value) || value < 40 || value > 300) throw new Error('Tolerância deve estar entre 40 e 300 ms.');
      if (results.length) throw new Error('Reinicie antes de mudar a tolerância.');
      tolerance = value;
    }
    function reset() {
      pending = new Set(notes.map(note => note.eventId));
      attempts = []; results = []; combo = bestCombo = score = serial = lastTime = 0;
    }
    function checkTime(atMs) {
      if (!Number.isFinite(atMs) || atMs < lastTime || atMs < 0 || atMs > sequence.durationMs) throw new Error('Tempo de ação inválido.');
      lastTime = atMs;
    }
    function record(kind, channel, atMs, note = null) {
      if (note) pending.delete(note.eventId);
      if (kind === RESULTS.HIT) { score += 100; combo++; bestCombo = Math.max(bestCombo, combo); }
      else combo = 0;
      const outcome = Object.freeze({ type: 'EVALUATED_ACTION', result: kind,
        eventId: kind === RESULTS.MISS ? `miss-${note.eventId}` : `action-${++serial}`,
        expectedEventId: note?.eventId || null, expectedChannel: note?.channel || null,
        channel: channel || note?.channel || null, expectedAtMs: note?.timestampMs ?? null,
        actualAtMs: kind === RESULTS.MISS ? null : atMs,
        timestampMs: atMs, deltaMs: note && kind !== RESULTS.MISS ? atMs - note.timestampMs : null,
        score, combo });
      results.push(outcome);
      if (kind !== RESULTS.MISS) attempts.push(outcome);
      return outcome;
    }
    function advance(atMs) {
      checkTime(atMs);
      const due = [];
      for (const note of notes) {
        if (pending.has(note.eventId) && (atMs > note.timestampMs + tolerance || atMs === sequence.durationMs)) {
          due.push(record(RESULTS.MISS, note.channel, atMs, note));
        }
      }
      return due;
    }
    function attempt(channel, atMs) {
      if (!/^E[1-5]$/.test(channel)) throw new Error('Canal de ação inválido.');
      const due = advance(atMs);
      let nearest = null;
      for (const note of notes) {
        if (!pending.has(note.eventId) || Math.abs(atMs - note.timestampMs) > tolerance) continue;
        if (!nearest || Math.abs(atMs - note.timestampMs) < Math.abs(atMs - nearest.timestampMs)) nearest = note;
      }
      due.push(record(nearest ? channel === nearest.channel ? RESULTS.HIT : RESULTS.WRONG : RESULTS.OUTSIDE, channel, atMs, nearest));
      return due;
    }
    function snapshot() {
      const hits = results.filter(item => item.result === RESULTS.HIT).length;
      return Object.freeze({ score, combo, bestCombo, hits,
        wrong: results.filter(item => item.result === RESULTS.WRONG).length,
        outside: results.filter(item => item.result === RESULTS.OUTSIDE).length,
        misses: results.filter(item => item.result === RESULTS.MISS).length,
        accuracy: results.length ? hits / results.length * 100 : 0,
        attempts: attempts.length, resolved: results.length, pending: pending.size,
        toleranceMs: tolerance, results: Object.freeze([...results]) });
    }
    reset(); setToleranceMs(toleranceMs);
    return Object.freeze({ attempt, advance, reset, snapshot, setToleranceMs });
  }
  return Object.freeze({ RESULTS, create });
})();
