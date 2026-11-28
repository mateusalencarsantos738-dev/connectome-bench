/* Musical demonstration only: no audio, neural dynamics or biological measurements. */
(() => {
  const data = window.MockData, views = window.SimulationViews;
  const $ = selector => document.querySelector(selector);
  const start = $("#sequence-start"), pause = $("#sequence-pause"), reset = $("#sequence-reset");
  const agentView = $("#fly-agent-view"), stateSelect = $("#fly-state"), pauseButton = $("#fly-pause");
  let animation = null, observer = null, loadedSvg = null, timeline = null, sequenceMode = false;
  let sequence, selectedId, neural, player, agent = null, agentFailed = false;
  const DEFAULT_AGENT_URL = "http://127.0.0.1:8790";
  let source = { kind: window.ActionSource.KINDS.HUMAN, label: "teclado (humano)" };
  const sustainToggle = $("#sustain-demo");
  sustainToggle.checked = new URLSearchParams(window.location.search).get("sustain") === "1";
  sustainToggle.addEventListener("change", () => {
    const url = new URL(window.location.href);
    if (sustainToggle.checked) url.searchParams.set("sustain", "1"); else url.searchParams.delete("sustain");
    window.location.href = url.href;
  });
  function reportError(message) {
    start.disabled = pause.disabled = reset.disabled = true;
    $("#agent-motion-status").textContent = "Erro na demonstração";
    $("#transport-note").textContent = message;
  }
  try {
    sequence = window.MusicTimeline.fromChannels(data);
    if (sustainToggle.checked) sequence = window.MusicTimeline.normalize([...sequence.events, ...window.SustainDemo], sequence.durationMs);
    timeline = window.MusicTimeline.create(sequence);
    player = window.PlayerSession.create(sequence);
    const query = new URLSearchParams(window.location.search), requested = query.get("controller");
    // Every non-human controller is an agent behind AgentContract: it sees an observation and returns actions.
    let chosen = null;
    if (requested === "scripted-perfect") {
      chosen = window.ActionSource.createScripted(window.ActionSource.perfectReplay(sequence), { label: "script de teste: toca cada nota prevista" });
    } else if (requested === "reactive-baseline") {
      const seed = query.get("seed") === null ? window.ActionSource.REACTIVE_DEFAULTS.seed : Number(query.get("seed"));
      chosen = window.ActionSource.createReactive({ seed });
    } else if (requested === "external") {
      // Live bridge: a separate local process (src/agents/live_server.py) decides; latency is real and the run is not reproducible.
      const seedText = query.get("seed");
      agent = window.AgentContract.createRemoteRunner(query.get("agent_url") || DEFAULT_AGENT_URL, {
        sequence, allowedKinds: [window.ActionSource.KINDS.REACTIVE, window.ActionSource.KINDS.CONNECTOME], onTelemetry: showModelActivity,
        ...(seedText === null ? {} : { seed: Number(seedText) }) });
      source = agent;
    } else if (requested) throw new Error(`Controlador desconhecido: ${requested}`);
    if (chosen) { agent = window.AgentContract.createRunner(chosen, { sequence }); source = agent; }
  }
  catch (error) { reportError(error.message); return; }
  // One summary per run; a test script or baseline agent is never presented as a neural model.
  window.MoscaSession = Object.freeze({ summary: () => window.ActionSource.summarize({ kind: source.kind, label: source.label, params: source.params,
    transport: agent?.transport ?? "in-page", implementation: agent?.implementation ?? "javascript",
    compute: agent ? agent.metrics() : null, sequence, snapshot: player.snapshot() }) });
  // Real quantities of the external model drive the neural panel: each group shows the readout's score for its key.
  function showModelActivity(telemetry) {
    if (!neural) return;
    neural.setLive(telemetry.scores.map(value => Math.max(0, Math.min(1, value))));
    $("#neural-frame-state").textContent = `REDE FLYWIRE · ATIVIDADE MÉDIA ${telemetry.meanAbs.toFixed(3)}`;
    $(".intensity-legend span").textContent = "PONTUAÇÃO DO LEITOR POR TECLA (MODELO)";
  }
  function controllerText() {
    if (!agent) return "Controlador: teclado (humano).";
    const live = agent.transport === "http-local";
    const nature = source.kind === window.ActionSource.KINDS.CONNECTOME ? "rede com a fiação do cérebro da mosca e leitor treinado; não é a mosca real"
      : source.kind === window.ActionSource.KINDS.REACTIVE ? "linha de base, não é modelo neural" : "controlador de teste, não é modelo neural";
    return `Controlador: ${source.label} (${nature}; teclado desativado; a mosca toca só quando o agente age${live ? "; ao vivo: a latência real afeta o jogo e a partida não é reproduzível" : ""}).`;
  }
  $("#controller-label").textContent = agent && agent.ready ? "Controlador: agente externo (conectando…)." : controllerText();
  const controllerSelect = $("#controller-select"), controllerSeed = $("#controller-seed"), controllerUrl = $("#controller-url");
  const queryNow = new URLSearchParams(window.location.search);
  controllerSelect.value = queryNow.get("controller") || "keyboard";
  controllerSeed.value = queryNow.get("seed") || String(window.ActionSource.REACTIVE_DEFAULTS.seed);
  controllerUrl.value = queryNow.get("agent_url") || DEFAULT_AGENT_URL;
  function applyController() {
    const url = new URL(window.location.href);
    for (const key of ["controller", "seed", "agent_url"]) url.searchParams.delete(key);
    if (controllerSelect.value !== "keyboard") url.searchParams.set("controller", controllerSelect.value);
    if (controllerSelect.value === "reactive-baseline" || controllerSelect.value === "external") url.searchParams.set("seed", controllerSeed.value);
    if (controllerSelect.value === "external" && controllerUrl.value !== DEFAULT_AGENT_URL) url.searchParams.set("agent_url", controllerUrl.value);
    window.location.href = url.href;
  }
  controllerSelect.addEventListener("change", applyController);
  controllerSeed.addEventListener("change", () => { if (["reactive-baseline", "external"].includes(controllerSelect.value)) applyController(); });
  controllerUrl.addEventListener("change", () => { if (controllerSelect.value === "external") applyController(); });
  if (agent && agent.ready) {
    // The run cannot start until the external agent answered the handshake.
    agent.ready.then(() => { $("#controller-label").textContent = controllerText(); updateControls(timeline.snapshot()); },
      error => reportError(`Agente externo indisponível: ${error.message} Inicie com: python3 -m src.agents.live_server`));
  }
  $("#music-track").innerHTML = views.musicTrack(data, sequence);
  const updateTrack = views.trackProgress($("#music-track"), sequence);
  $("#connectome-view").innerHTML = views.connectomeView(data);
  $("#activity-graph").innerHTML = views.activityGraph(data, sequence);
  $("#action-channels").innerHTML = views.actionChannels(data);

  const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
  try {
    neural = window.NeuralVisual.create($("#connectome-view"), $("#activity-graph"), {
      durationMs: sequence.durationMs, reducedMotion: motionPreference.matches,
    });
  } catch (error) { reportError(`Painel neural: ${error.message}`); return; }
  const changeNeuralMotion = event => neural.setReducedMotion(event.matches);
  motionPreference.addEventListener("change", changeNeuralMotion);

  const keyInputs = [...document.querySelectorAll('[data-key-channel]')];
  const keyMap = Object.fromEntries(keyInputs.map(input => [input.dataset.keyChannel, input.value.toLowerCase()]));
  const heldKeys = new Set();
  const toleranceInput = $('#hit-tolerance');
  function updateScore() {
    const result = player.snapshot();
    $('#player-score').textContent = String(result.score);
    $('#player-combo').textContent = String(result.combo);
    $('#player-accuracy').textContent = `${result.accuracy.toFixed(1)}%`;
    $('#player-hits').textContent = String(result.hits);
    $('#player-errors').textContent = String(result.wrong + result.outside);
    $('#player-misses').textContent = String(result.misses);
  }
  function publish(outcomes, positionMs) {
    for (const outcome of outcomes) {
      neural.receiveEvaluated(outcome);
      animation?.actionEvent(outcome);
      selectChannel(outcome.channel);
      const label = { HIT: 'Acerto', WRONG: 'Canal incorreto', OUTSIDE: 'Fora da janela', MISS: 'Nota perdida' }[outcome.result];
      $('#player-feedback').textContent = `${label} · ${outcome.channel} · ${outcome.expectedEventId || 'sem nota esperada'}`;
    }
    if (outcomes.length) {
      updateScore();
      const info = { ...timeline.snapshot(), positionMs };
      neural.update(info);
      animation?.renderTimeline(info);
    }
  }
  // Every action source (keyboard or script) proposes { channel, atMs }; only PlayerSession judges it.
  function submit(channel, atMs) { publish(player.attempt(channel, atMs), atMs); }
  keyInputs.forEach(input => input.addEventListener('change', () => {
    const channel = input.dataset.keyChannel, next = input.value.toLowerCase();
    if (!/^[a-z]$/.test(next) || Object.entries(keyMap).some(([id, key]) => id !== channel && key === next)) {
      input.value = keyMap[channel].toUpperCase();
      $('#player-feedback').textContent = 'Escolha uma letra diferente para cada canal.';
      return;
    }
    keyMap[channel] = next; input.value = next.toUpperCase();
  }));
  toleranceInput.addEventListener('change', () => {
    try { player.setToleranceMs(Number(toleranceInput.value)); }
    catch (error) { toleranceInput.value = String(player.snapshot().toleranceMs); $('#player-feedback').textContent = error.message; }
  });
  document.addEventListener('keydown', event => {
    if (event.repeat || event.altKey || event.ctrlKey || event.metaKey || /^(INPUT|SELECT|TEXTAREA)$/.test(event.target?.tagName || '') || event.target?.isContentEditable) return;
    const key = event.key.toLowerCase();
    const channel = Object.keys(keyMap).find(id => keyMap[id] === key);
    if (agent || !channel || timeline.snapshot().status !== 'running' || heldKeys.has(key)) return;
    event.preventDefault(); heldKeys.add(key);
    submit(channel, timeline.positionNow());
  });
  document.addEventListener('keyup', event => heldKeys.delete(event.key.toLowerCase()));
  window.addEventListener('blur', () => heldKeys.clear());

  function selectChannel(id) {
    id = id || null;
    if (selectedId === id) return;
    selectedId = id;
    const channel = data.channels.find(item => item.id === id);
    if (channel) document.documentElement.style.setProperty("--selected", channel.color);
    document.querySelectorAll("[data-select-channel]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.selectChannel === id)));
    document.querySelectorAll("[data-channel]").forEach(element => element.classList.toggle("is-selected", element.dataset.channel === id));
    document.querySelectorAll("[data-selected-channel]").forEach(element => { element.textContent = id || "—"; });
    $("#channel-description").textContent = channel?.description || "Nenhum evento ativo · repouso entre notas.";
  }
  $("#action-channels").addEventListener("click", event => {
    const button = event.target.closest("[data-select-channel]");
    if (button && !["running", "paused"].includes(timeline.snapshot().status)) selectChannel(button.dataset.selectChannel);
  });
  $("#show-structure").addEventListener("change", event => $(".brain-structure").classList.toggle("is-hidden", !event.target.checked));
  $("#show-activity").addEventListener("change", event => $(".brain-activity").classList.toggle("is-hidden", !event.target.checked));
  function showState(info) {
    stateSelect.value = info.state;
    $("#fly-state-label").textContent = info.state;
    $("#fly-pose-description").textContent = info.label;
    if (!sequenceMode) {
      $("#agent-motion-status").textContent = info.paused ? "Animação pausada" : "Animação visual";
      pauseButton.textContent = info.paused ? "▶" : "Ⅱ";
      pauseButton.setAttribute("aria-label", info.paused ? "Retomar animação" : "Pausar animação");
      pauseButton.setAttribute("aria-pressed", String(info.paused));
      pauseButton.title = pauseButton.getAttribute("aria-label");
    }
    $("#fly-motion-note").textContent = info.reducedMotion ? "Movimento reduzido: poses fixas por evento · sem áudio." : "Movimentos demonstrativos · sem áudio ou atividade neural validada.";
  }
  function updateTime(info) {
    if (agent?.error && !agentFailed) {
      agentFailed = true;
      Promise.resolve().then(() => timeline.pause()); // never pause from inside the timeline's own frame callback
      $("#transport-note").textContent = `Agente externo falhou: ${agent.error.message} A partida foi pausada.`;
      $("#player-feedback").textContent = "O agente externo parou de responder.";
    }
    // Agent actions are judged at their own timestamps, before the frame-time advance.
    if (agent) for (const action of agent.due(info.positionMs)) submit(action.channel, action.atMs);
    publish(player.advance(info.positionMs), info.positionMs);
    neural.update(info);
    updateTrack(info);
    animation && sequenceMode && animation.renderTimeline(info);
    const ms = Math.floor(info.positionMs);
    $("#sequence-time").textContent = `${String(Math.floor(ms / 60000)).padStart(2, "0")}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${String(ms % 1000).padStart(3, "0")}`;
    $("#sequence-progress").textContent = `${info.processed} / ${info.total}`;
    const x = 42 + (info.durationMs ? info.positionMs / info.durationMs : 0) * 568;
    document.querySelectorAll("[data-playhead]").forEach(element => element.setAttribute("transform", `translate(${x} 0)`));
  }
  function updateControls(info) {
    neural.update(info);
    $("#neural-frame-state").textContent = info.status === "ended" ? "QUADRO FINAL CONGELADO" : "VISTA DORSAL";
    const busy = ["running", "paused"].includes(info.status);
    start.disabled = !animation || busy || info.status === "empty" || info.status === "error" || Boolean(agent?.ready && !agent.isReady);
    sustainToggle.disabled = busy;
    pause.disabled = !busy; reset.disabled = !animation;
    pause.textContent = info.status === "paused" ? "Retomar" : "Pausar";
    stateSelect.disabled = !animation || busy;
    toleranceInput.disabled = busy; controllerSelect.disabled = busy; controllerSeed.disabled = busy; controllerUrl.disabled = busy;
    keyInputs.forEach(input => { input.disabled = busy; });
    document.querySelectorAll("[data-select-channel]").forEach(button => { button.disabled = busy; });
    if (sequenceMode) {
      animation?.renderTimeline(info);
      $("#agent-motion-status").textContent = ({ ready: "Pronta para iniciar", running: "Sequência em execução", paused: "Sequência pausada", ended: "Sequência concluída", empty: "Sequência vazia", error: "Erro na demonstração" })[info.status];
      pauseButton.disabled = !busy;
      pauseButton.textContent = info.status === "paused" ? "▶" : "Ⅱ";
      pauseButton.setAttribute("aria-label", info.status === "paused" ? "Retomar sequência" : "Pausar sequência");
      pauseButton.setAttribute("aria-pressed", String(info.status === "paused"));
      pauseButton.title = pauseButton.getAttribute("aria-label");
    }
  }
  timeline.on("RESET", () => { sequenceMode = true; heldKeys.clear(); agentFailed = false; agent?.reset(); player.reset(); neural.reset(); animation?.resetTimeline(); selectChannel(null); updateScore(); $('#player-feedback').textContent = 'Aguardando entrada do jogador.'; });
  // The score and neural response use evaluated actions; scheduled notes
  // still choreograph the fly's illustrative hands and sustained frets,
  // and mark planned sustain rings without triggering neural pulses.
  // With an agent in control the fly's hand follows only the agent's actions (see publish), never the score.
  timeline.on("NOTE_EVENT", event => { neural.hold(event); if (!agent) animation?.noteEvent(event); });
  timeline.on("NOTE_END", event => { neural.release(event); if (!agent) animation?.noteEnd(event); });
  timeline.on("TIME_UPDATE", updateTime);
  timeline.on("STATE", updateControls);
  timeline.on("ERROR", info => { updateTrack(info); neural.reset(); animation?.renderTimeline(info); selectChannel(null); updateControls(info); reportError(info.error); reset.disabled = !animation; });
  function togglePause() { timeline.snapshot().status === "paused" ? timeline.resume() : timeline.pause(); }
  start.addEventListener("click", () => timeline.start());
  pause.addEventListener("click", togglePause);
  reset.addEventListener("click", () => { $("#transport-note").textContent = "Sequência demonstrativa · sem áudio."; timeline.reset(); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) timeline.pause(); });
  function unavailable() {
    timeline.reset(); animation?.destroy(); animation = null;
    stateSelect.disabled = pauseButton.disabled = true;
    reportError("Agente indisponível. Abra pelo servidor local indicado no README.");
  }
  function mountAgent() {
    let svg;
    try { svg = agentView.contentDocument?.documentElement; } catch { unavailable(); return; }
    if (!svg || svg.localName !== "svg") { unavailable(); return; }
    if (svg === loadedSvg) return;
    if (animation) timeline.reset();
    animation?.destroy(); observer?.disconnect(); loadedSvg = svg;
    try { animation = window.FlyAnimation.create(svg, showState); } catch { unavailable(); return; }
    window.flyAgent = animation;
    stateSelect.disabled = pauseButton.disabled = false;
    if (sequenceMode) animation.resetTimeline();
    observer = new IntersectionObserver(entries => animation.setVisible(entries[0].isIntersecting));
    observer.observe(agentView); updateControls(timeline.snapshot());
  }
  agentView.addEventListener("load", mountAgent);
  agentView.addEventListener("error", unavailable);
  if (agentView.contentDocument?.documentElement?.localName === "svg") mountAgent();
  stateSelect.addEventListener("change", () => { const next = stateSelect.value; sequenceMode = false; pauseButton.disabled = false; animation?.setPaused(false); animation?.setState(next); });
  pauseButton.addEventListener("click", () => sequenceMode ? togglePause() : animation?.setPaused(!animation.snapshot().paused));
  window.addEventListener("pagehide", event => {
    if (event.persisted) { timeline.pause(); return; }
    timeline.destroy(); neural.destroy(); animation?.destroy(); observer?.disconnect();
    motionPreference.removeEventListener("change", changeNeuralMotion);
  }, { once: false });
  updateTime(timeline.snapshot()); selectChannel(data.selectedChannel);
})();
