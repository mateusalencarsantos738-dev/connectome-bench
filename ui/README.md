# Estação visual — interação musical demonstrativa

Interface conceitual com agente animado, independente dos módulos de pesquisa. O repositório não possuía
frontend, framework, sistema de estilos ou rotas. Esta tela usa HTML, CSS e
JavaScript nativos, sem build, instalação, fontes externas ou serviços remotos.

## Abrir

Execute a partir da raiz do projeto:

```sh
python3 -m http.server 4173 --bind 127.0.0.1 --directory ui
```

Acesse `http://127.0.0.1:4173`. O servidor serve apenas a pasta da interface.
O SVG é incorporado como `object` da mesma origem, preservando um único arquivo
de arte. Abrir via `file://` pode bloquear o acesso ao SVG pelo controlador;
nesse caso a ilustração permanece estática e a interface orienta usar o servidor.

## Organização

- `index.html`: entrada e composição semântica da tela, cabeçalho e painéis.
- `styles.css`: identidade visual, layout e adaptação para telas menores.
- `assets/fly-agent.svg`: desenho original da mosca segurando a guitarra;
  grupos nomeados para asas, cabeça, corpo, patas, guitarra e contato.
- `mock-data.js`: canais, cores, notas com timestamps em segundos e duração visual demonstrativa.
- `components.js`: funções separadas para pista, cérebro, traços e canais.
- `app.js`: montagem, transporte, assinaturas de eventos e visibilidade de camadas.
- `music-timeline.js`: validação, ordenação, relógio monotônico e emissão de eventos.
- `fly-animation.js`: estados, poses coordenadas, pausa e ciclo de animação.
- `neural-visual.js`: resposta visual aos eventos recebidos, intensidade e curva complementar.
- `player-session.js`: avaliação determinística das ações do jogador e métricas da sessão.
- `tests/fly-animation.test.cjs`: transições, interrupções, pausa, suspensão e
  movimento reduzido; execute `node --test ui/tests/fly-animation.test.cjs`.

## Interação por teclado

DECISION (2026-10-22): usar as teclas iniciais **A, S, D, J, K** para E1–E5.
As cinco letras podem ser alteradas antes de iniciar; devem ser distintas.
Iniciar ativa a janela de quatro segundos. Apenas um `keydown` físico por tecla
pressionada registra uma tentativa; repetição automática é ignorada. Pausa não
aceita tentativas, Retomar preserva a posição e Reiniciar limpa resultados.
As notas em `mock-data.js` continuam sendo **expectativas**, não ações executadas.
O `NOTE_EVENT` do transporte atualiza o progresso, coreografa as patas da mosca
e, quando há `sustainMs > 0`, acende o anel tracejado no painel neural apenas como
indicador visual; `NOTE_END` solta a posição da nota sustentada e apaga o anel
correspondente. Isso não pontua nem gera pulso ou intensidade neural por conta própria.
As notas sustentadas opcionais avaliam apenas o início; esta etapa não julga a
duração de uma tecla segurada.

`PlayerSession` usa a posição monotônica do `MusicTimeline`. Para cada ação,
escolhe a nota ainda pendente mais próxima dentro da janela temporal inclusiva
de ±150 ms, ajustável entre 40 e 300 ms antes da execução. Empates seguem a
ordem estável da sequência. Canal correto gera `HIT`; canal diferente consome
a nota e gera `WRONG`. Uma ação sem nota na janela gera `OUTSIDE` e não consome
nenhuma nota. Nota não resolvida após o fim da janela gera `MISS` automaticamente.
Cada nota é resolvida no máximo uma vez. Os resultados contêm ID da nota
esperada, canal, instante previsto, instante da ação quando existe e diferença
temporal. Nenhuma tolerância depende do BPM ilustrativo da tela.

Pontuação: 100 por `HIT`, zero nos demais resultados. Combo conta acertos
consecutivos e zera em `WRONG`, `OUTSIDE` ou `MISS`. Precisão é
`HIT / (HIT + WRONG + OUTSIDE + MISS) × 100`; inicia em zero.
São métricas da tarefa demonstrativa, não medidas neurais ou de desempenho
científico. Um `EVALUATED_ACTION` alimenta mosca, painel e gráfico com o mesmo
relógio; a intensidade visual relativa é 1, 0,55, 0,35 e 0,20 para HIT,
WRONG, OUTSIDE e MISS. A linha fina do gráfico continua mostrando notas
planejadas; a linha grossa mostra apenas respostas a resultados avaliados.
Não há áudio, entrada de instrumento externo nem simulação biológica.

## Fontes de ação e resumo da sessão

DECISION (2026-11-27): toda ação do jogador vira `{ canal, atMs }` e só o `PlayerSession`
a julga; a origem da ação não altera a regra de avaliação. `action-source.js` define
três origens permitidas: `human-keyboard` (teclado), `scripted-test` (lista fixa de
ações) e `reactive-baseline` (agente reativo, abaixo). O tipo `neural-model` **não existe**: um controlador neural exigirá contrato,
controles (Dense, Random Sparse, Degree-Matched, FlyWire Sparse) e medições próprias
antes de ser aceito. Rótulos fora da lista são recusados.

- `?controller=scripted-perfect` ativa um script de teste que aciona cada nota prevista
  no próprio instante dela. Serve para verificar a ligação ação → avaliação → mosca →
  painel → placar, **não** é um modelo nem mostra capacidade de aprendizado. O teclado
  fica desativado nesse modo e a tela indica isso. Um parâmetro desconhecido é recusado.
- `?controller=reactive-baseline&seed=N` (ou o seletor "Controlador" na tela) liga o
  **agente reativo**, uma linha de base **não neural**: a cada passo fixo de 10 ms ele
  só enxerga as notas que entraram na sua janela de antecipação (600 ms), nota-as após
  um tempo de reação (130 ± 30 ms), mira com erro de tempo (± 45 ms) e às vezes toca o
  canal errado (8 %) ou pula a nota (5 %). Os sorteios vêm de um gerador com semente
  e consomem sempre 6 valores por nota, então a mesma semente dá a mesma partida
  qualquer que seja a taxa de quadros (coberto por teste). Os parâmetros ficam no
  resumo (`controller.params`). Com um agente no comando, a mão da mosca segue **só as
  ações dele**, nunca a partitura. Não é um modelo da mosca nem baseado no conectoma:
  é o ponto de comparação e o encaixe para o agente neural futuro.
- **Contrato de agente** (`agent-contract.js`): todo agente não humano implementa
  `decide(observação) → ações` e `reset()`. A **observação** (`mosca-observation/1`) traz
  só o tempo atual, o passo (10 ms), a duração da sessão e as notas dentro de uma janela
  (`inMs` até o acerto, de −200 a +janela de antecipação ms, com `id`, `channel` e
  `holdMs`). Não traz a partitura completa, o julgamento nem o relógio, então o agente
  não consegue espiar o futuro. Cada ação é `{ channel, atMs }` com `atMs` ≥ agora e ≤ fim.
  O executor chama `decide` em passos fixos, valida as ações e as entrega uma vez, em
  ordem, no instante delas. O script de teste é só uma fixture que ignora a observação.
- **Medição de latência:** o executor mede em volta de `decide()` com `performance.now()`
  e o resumo traz `compute` (`mosca-compute/1`: decisões, média, p95, máximo, total).
  É o **tempo de parede desta execução**, depende de hardware e carga, e **não** entra no
  desempenho da tarefa. Para um agente trivial como o reativo os valores ficam abaixo da
  resolução do relógio do navegador (média ≈ 0,002 ms, máximo 0,2 ms na verificação;
  a resolução exata do relógio é UNVERIFIED). Memória **não é medida**. Jogador humano:
  `compute` é `null`.
- As ações roteirizadas são avaliadas nos seus próprios instantes, antes do avanço do
  quadro, de modo que o resultado é idêntico ao de um jogador que tocasse as mesmas ações
  (coberto por teste).
- `window.MoscaSession.summary()` devolve um resumo determinístico
  (`mosca-run-summary/1`): tipo de controlador, parâmetros da tarefa, desempenho
  (pontos, acertos, erros, perdas, precisão) e cada resultado com o desvio em ms. Não
  contém data nem valores aleatórios. O campo `compute` é `null`: latência de decisão,
  memória e custo computacional **não foram medidos** nesta etapa.
- Isto é métrica da tarefa demonstrativa, não atividade neural nem resultado científico.

## Demo ao vivo com agente externo (Python)

DECISION (2026-11-28): para a demonstração ao vivo, um processo Python separado decide e a mosca na
tela toca pelas decisões dele. O jogo continua sendo uma fonte única das regras (relógio, avaliação,
placar); o Python só vê a observação e devolve ações.

```sh
python3 -m src.agents.live_server --port 8790 --seed 1      # agente externo (só biblioteca padrão)
python3 -m http.server 8000 --bind 127.0.0.1 --directory ui   # a tela
# abra http://127.0.0.1:8000/index.html?controller=external   (ou escolha "Agente externo" no seletor)
```

- **O que roda hoje no Python:** a mesma linha de base reativa do JavaScript (**não neural**), portada
  para provar o protocolo. Um teste dourado (`tests/test_agents_reactive.py`, com
  `tests/data/reactive_golden.json` gerado por `ui/tests/golden/make-reactive-golden.cjs`) exige que a
  versão Python reproduza **exatamente** as ações da versão JavaScript em 7 casos (sementes e
  parâmetros diferentes). Um modelo neural futuro entraria no lugar dela com o mesmo protocolo.
- **Protocolo** (JSON sobre HTTP, só loopback): `GET /hello` (`mosca-agent/1`: tipo, rótulo, parâmetros,
  janela de observação), `POST /reset` (início de cada partida, semente opcional) e `POST /decide`
  (corpo `mosca-observation/1`, resposta `mosca-actions/1` com `{ channel, atMs }`).
- **Tempo real de verdade:** no máximo **uma** decisão em voo; os passos que passam enquanto o agente
  pensa são **pulados e contados** (`skippedTicks`); uma ação que chega depois do próprio instante é
  executada "agora" e contada (`lateActions`). Por isso a partida ao vivo **não é reproduzível**: ela
  é demonstração, e o resumo marca `transport: "http-local"` e `implementation`. Para comparações
  rigorosas será preciso a avaliação headless (relógio que espera o agente), ainda não implementada.
- **Medição:** `compute` é o tempo de ida e volta (inclui o `decide()` do Python), em campo separado
  do desempenho. Medido aqui: **41 ms de mediana** num primeiro servidor (efeito de Nagle + ACK
  atrasado, por enviar cabeçalho e corpo em pacotes separados), **0,30 ms** no servidor corrigido
  (cliente Python em loopback) e, no navegador, **média 11,6 ms, p95 27 ms, máx 42 ms, 16 passos
  pulados de ≈200 e 0 ações atrasadas** numa partida (valores de uma execução, com o painel
  possivelmente em segundo plano; a estabilidade é UNVERIFIED). Memória não é medida.
- **Segurança:** o servidor escuta só em `127.0.0.1`, recusa `Host` e origens que não sejam locais,
  limita o corpo a 64 KB, valida a observação e nunca grava arquivos. O navegador só aceita
  endereços `http` locais, confere o esquema e o tipo do agente (`neural-model` continua recusado) e
  valida cada ação recebida. Sem o agente no ar, a tela mostra como iniciá-lo e não deixa começar;
  se ele falhar no meio, a partida é pausada com o motivo.
- Isto é demonstração e protocolo, não atividade neural nem resultado científico.

## Avaliação headless determinística

DECISION (2026-11-28): para comparar agentes com rigor, a partida roda **sem navegador e sem relógio real**.
`ui/headless/engine.cjs` (Node) reutiliza os mesmos módulos da tela (`MusicTimeline`, `PlayerSession`,
`ActionSource`, `AgentContract`), então as regras têm uma fonte só. O relógio é simulado e **espera o
agente a cada passo**: o resultado depende só da sequência e das decisões do agente, nunca da velocidade da
máquina. Um agente lento joga exatamente como um rápido (coberto por teste); o custo dele aparece só no
campo `compute`, medido à parte.

```sh
python3 -m src.agents.headless reactive --sequence demo20 --seeds 1-20   # JSON com média, desvio, mín e máx
```

```python
from src.agents.headless import run_episode, run_batch, aggregate
summary = run_episode(agent, "demo20")                  # um episódio -> mosca-run-summary/1
summaries = run_batch(lambda seed: MeuAgente(seed), range(1, 21))
aggregate(summaries)                                    # média / desvio amostral / mín / máx por métrica
```

- **Protocolo** (linhas JSON no stdin/stdout do motor; stdout só carrega protocolo): `start` → `ready` →
  (`observation` ⇄ `actions`) a cada passo → `finished` → `summary_request` → `summary`. O agente Python
  precisa de `kind`, `label`, `params`, `reset()` e `decide(observação) → ações`, o mesmo contrato da tela.
- **Sequências:** `"demo20"`, `"demo23"` (com 3 notas sustentadas) ou um objeto `{durationMs, events}`.
- **Medição:** `compute` mede só `agent.decide()` em Python (`time.perf_counter`), sem IPC nem motor. Memória
  **não** é medida.
- **Segurança e robustez:** o motor só lê stdin e escreve stdout, não abre arquivos nem rede; recusa tipos de
  agente fora da lista (`neural-model` continua recusado), valida ações e sequências, e sai em silêncio se o
  host desaparecer. O harness mata o motor no prazo (`timeout_s`), que é checado a cada decisão; um único
  `decide()` que nunca retorna não pode ser interrompido por fora (roda na thread de quem chamou).
- Os resultados batem com os da tela e dos testes em JavaScript (semente 1: 18 acertos, 2 errados, 1800
  pontos; 23 notas: 20/2/1/1, 2000 pontos). É instrumento de medida, não resultado científico.

## Gerador de sequências e benchmark

DECISION (2026-11-28): a demonstração tem uma única sequência (4 s, 20 notas), e quase qualquer agente a satura.
`src/agents/sequences.py` gera sequências reproduzíveis com níveis de dificuldade, e
`src/agents/benchmark.py` roda um agente sobre vários níveis, sementes de sequência e sementes de agente no
motor headless.

```sh
python3 -m src.agents.benchmark reactive --presets easy,medium,hard,motif --sequence-seeds 1-5 --agent-seeds 1-5
```

```python
from src.agents.sequences import generate_sequence
sequence = generate_sequence("hard", seed=3)    # {"durationMs", "events", "meta"} -> run_episode(agent, sequence)
```

- **Níveis** (HYPOTHESIS, não calibrados contra nenhum modelo; 30 s cada): `easy` (3 canais, intervalos de 600 a
  1000 ms, sem repetir canal em seguida), `medium` (5 canais, 300 a 600 ms), `hard` (5 canais, 140 a 300 ms, as
  janelas de acerto se sobrepõem) e `motif` (um motivo de 6 notas repetido com ±15 ms de variação de tempo).
  Também há notas sustentadas opcionais (`sustainRate`) e um dicionário de parâmetros no lugar do nome.
- **Reprodutibilidade:** todo sorteio vem do mesmo `mulberry32` dos agentes, nunca do `random` do Python, então
  (nível, semente) dá a mesma sequência em qualquer máquina e versão. `meta.sha256` identifica a sequência e
  testes fixam o valor dos quatro níveis: uma mudança acidental do gerador falha os testes.
- **Âncoras da escala:** `ceiling` (sem nenhum ruído: toca cada nota visível no instante exato) e `floor` (sempre
  o canal errado), além da linha de base `reactive`. Um modelo só é informativo se ficar estritamente entre as
  âncoras e diferente da linha de base. As métricas de tarefa são agregadas sobre sequências × sementes; o custo
  (`compute`) não é misturado.
- **Achado importante (INFERENCE, 25 episódios por nível):** variar só a sequência **não** cria dificuldade para
  estes agentes. O `ceiling` acerta 100 % em todos os níveis e a linha de base fica em torno de 87 a 89 % em todos
  (ver `docs/objetivo_primario.md`), porque os erros dela vêm dos próprios parâmetros, não da densidade.
  A dificuldade tem de vir de restrições sobre o que o agente **observa**, ainda não implementadas.

## O cérebro da mosca tocando (rede com a fiação FlyWire)

DECISION (2026-11-28, pedido do usuário): o agente "cérebro" é uma **rede recorrente com a fiação do conectoma FlyWire
v783**, mais um leitor treinado. Tipo `connectome-reservoir`. **Não é a mosca real** e o rótulo na tela diz isso.

**Em palavras simples.** O conectoma é um mapa de ligações: quem está conectado a quem e com quantas sinapses (**FACT**:
138.584 neurônios, 3.732.460 pares dirigidos, 50.666.648 sinapses). Ele **não** diz como o cérebro pensa. Então:
1. cada nota que vai ser tocada "acende" alguns neurônios (um grupo por canal e por tempo até o acerto); **quais** neurônios
   é uma escolha arbitrária minha, sorteada com semente, **não** biologia;
2. o sinal corre pelas ligações reais (cada neurônio faz a média dos que chegam nele, ponderada por sinapses, menos uma
   inibição global);
3. lemos a atividade de outros 2.000 neurônios, também escolhidos de forma arbitrária;
4. uma pecinha final (o leitor) aprende a traduzir isso em "aperte E3 agora". **Só o leitor aprende; a fiação é fixa.**

**Escolhas que são minhas** (HYPOTHESIS, documentadas em `src/brain/reservoir.py`): todas as conexões são tratadas como
excitatórias (os neurotransmissores no arquivo são predições e não foram usados), sem disparos, sem atrasos, sem constantes
de tempo biológicas. O núcleo usado é o maior conjunto fortemente conectado: **127.536 neurônios (92,0%)**, 3.667.720 pares
(97,4% das sinapses); os demais ficam de fora.

```sh
venv/bin/python -m src.agents.train_brain train    --out data/processed/brain_v1.npz --meta data/metadata/brain_v1.json
venv/bin/python -m src.agents.train_brain evaluate --model data/processed/brain_v1.npz
```

Precisa do Python do projeto (`numpy`, `scipy`, `pandas`); com o Python do sistema os testes do cérebro são pulados. O
carregador confere o SHA-256 do CSV contra o manifesto auditado antes de usar qualquer dado, nunca escreve em `data/raw/` e
guarda o núcleo em `data/processed/` (ignorado pelo git). O arquivo de pesos também fica lá; se for regenerado, os últimos
dígitos podem variar (álgebra linear), então o hash em `data/metadata/brain_v1*.json` identifica o arquivo usado aqui.

**RESULT** (execução de 2026-11-28; ganho 1,0, vazamento 0,5, 8 músicas de treino, 4 de validação, 20 s cada; o limiar de
disparo foi escolhido só na validação; avaliação em 6 músicas **que o modelo nunca viu**: as duas demos e 4 geradas, `easy`,
`medium`, `hard` e `motif`; semente de rede = 1):

| fiação | demo20 | demo23 | easy | medium | hard | motif | custo médio por decisão |
|---|---|---|---|---|---|---|---|
| **FlyWire (real)** | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 6,34 ms |
| aleatória (mesmos tamanho e pesos) | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 5,46 ms |
| mesmo grau de entrada e saída, alvos embaralhados | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % | 6,16 ms |
| linha de base reativa (sem rede) | 90,0 % | 83,3 % | 100 % | 97,5 % | 96,6 % | 97,7 % | 0,002 ms |

Percentuais = acertos entre notas resolvidas; **0 erros e 0 perdidas** nas três redes. O ganho 1,1 falha por completo
(0 %): a atividade fica presa e o leitor não separa as notas; 0,9 e 1,0 empatam na validação (escolhido 1,0).

**INFERENCE (o que isso significa e o que não):** uma rede com a fiação do cérebro da mosca aprende a tocar com 100 %, **mas
uma rede com ligações aleatórias faz exatamente o mesmo**. Para esta tarefa a fiação real **não é o que faz funcionar**. Isso
era esperado, porque (a) a tarefa é fácil, (b) a entrada já codifica o tempo até o acerto e a rede só mistura esse sinal, e
(c) só o leitor aprende. **Limites:** uma semente de rede por fiação; não há controle denso (127.536² ≈ 16 bilhões de pesos);
o resultado vale para esta tarefa, este leitor e estas escolhas arbitrárias. Para dizer algo sobre o conectoma seria
preciso uma tarefa em que as redes não empatem no teto (ver `docs/objetivo_primario.md`).

### Cérebro ao vivo na tela

```sh
venv/bin/python -m src.agents.live_server --agent brain --model data/processed/brain_v1.npz --port 8790
python3 -m http.server 8000 --bind 127.0.0.1 --directory ui
# abra http://127.0.0.1:8000/index.html?controller=external&seed=1 e clique em "Iniciar sequência"
```

- O servidor serve o agente-cérebro no mesmo protocolo de antes, com duas adições: o `GET /hello` pode trazer `tickMs`
  (o ritmo de passos que a rede espera: 10 ms) e o `POST /decide` pode devolver `telemetry` (**números reais do modelo**:
  pontuação do leitor para cada tecla, atividade média dos neurônios de entrada de cada canal e a atividade média absoluta da
  rede). A tela valida os dois campos; telemetria inválida pausa a partida com o motivo.
- **Painel neural:** com o cérebro ao vivo, o desenho do painel passa a mostrar a **pontuação do leitor por tecla** (cada grupo E1–E5
  acende conforme a nota que o modelo dá àquela tecla, limitada a 0 a 1), com a legenda "PONTUAÇÃO DO LEITOR POR TECLA (MODELO)" e a
  atividade média da rede no canto. **O desenho dos neurônios continua ilustrativo e a associação grupo-tecla é conceitual**; o que muda
  é que a intensidade deixa de ser um pulso desenhado e passa a ser uma grandeza real do modelo, que não é do cérebro da mosca real.
- **Passos pulados:** se a ligação demora, a tela pula passos (contados) e o agente **refaz os passos perdidos** com as posições
  anteriores das notas (até 50 passos), para a rede manter o próprio passo de tempo. Uma observação repetida não avança a rede e um
  tempo que volta é recusado (HTTP 400).
- **Medição ao vivo** (simulação em Node em tempo real, quadros de 16 ms, contra o servidor vivo; 2 execuções de 4 s na demo de 20 notas):
  **20 de 20 notas em ambas, sem erros nem perdidas**; ida e volta média de 24 a 26 ms (p95 30 a 39 ms, máx 32 a 48 ms) com cerca de 120
  decisões, ≈ 280 passos pulados e 20 ações atrasadas (todas executadas "agora", dentro da janela de acerto). Direto no servidor, com
  passos consecutivos: 7,2 ms por decisão. Valores de execuções isoladas.
- **UNVERIFIED:** a partida completa **dentro do navegador** com o cérebro não foi observada: o painel estava oculto e a página
  pausa sozinha quando fica oculta. O comportamento da página com o cérebro está coberto por testes de integração com um servidor simulado e
  pela simulação em Node, não por uma gravação da tela.

Verificação automatizada desta etapa:

```sh
node ui/tests/player-session.test.cjs
node ui/tests/app-integration.test.cjs
node ui/tests/action-source.test.cjs
node ui/tests/agent-contract.test.cjs
node ui/tests/remote-runner.test.cjs
python3 -m unittest discover -s tests   # inclui o agente Python, o servidor local e a avaliação headless (precisa de Node)
node ui/tests/music-timeline.test.cjs
node ui/tests/fly-animation.test.cjs
node ui/tests/neural-visual.test.cjs
```

As seções históricas a seguir descrevem como as etapas visuais anteriores
foram construídas. O envio de `NOTE_EVENT` à mosca serve apenas à coreografia;
o painel e as métricas recebem os resultados avaliados descritos acima.

## Limites do mockup

Toda a geometria neural é artística. Os destaques E1–E5 são associações de
interface, não populações celulares ou correspondências biológicas. Os traços
são desenhos determinísticos associados às mesmas notas estáticas da pista;
não são spikes calculados, medições, taxas em Hz nem resultados experimentais.
O tempo acompanha a execução. BPM e compasso continuam referências visuais e não determinam os timestamps. Nenhum dataset é carregado.

Selecionar um canal destaca sua nota, região ilustrativa e traço. Isso não toca
áudio nem troca o estado do agente. As caixas de seleção apenas mostram/ocultam camadas.
Durante a sequência, os canais são controlados pelos eventos; a seleção manual fica temporariamente desabilitada.

## Animação visual — Etapa 2

Fora da reprodução musical, use o seletor no canto superior direito do painel da mosca. O botão ao lado
pausa/retoma a animação, inclusive as transições temporárias.

| Estado | Comportamento visual | Retorno |
| --- | --- | --- |
| IDLE | Microajustes lentos de corpo, cabeça, asas, patas e guitarra | Permanece |
| PREPARANDO | Inclinação e reposicionamento da guitarra e patas | TOCANDO após 0,85 s |
| TOCANDO | Palhetada, deslizamento no braço, resposta de corpo e guitarra | Permanece |
| ACERTO | Reação curta com destaque verde na guitarra | TOCANDO após 0,55 s |
| ERRO | Interrupção da palhetada, correção postural e destaque coral | TOCANDO após 0,95 s |
| COMBO | Execução um pouco mais intensa e destaque dourado | TOCANDO após 1,8 s |

Os tempos são de reprodução ativa; pausa, aba oculta e agente fora da área
visível suspendem a animação. Mudanças de estado interrompem a reação anterior.
Há um único `requestAnimationFrame`, sem redesenhar os painéis neural/musical.

A pose principal move o corpo; movimentos secundários usam a mesma fase visual.
As extremidades das patas são calculadas no espaço da guitarra e seguem suas
transformações. As patas de apoio compensam o movimento do corpo para manter
contato com o piso. São poses artísticas, sem física, cinemática biológica ou
simulação de cordas. A cadência visual não deriva do BPM e não toca as notas
estáticas da pista. O destaque das cordas é apenas feedback visual.

`prefers-reduced-motion` usa poses fixas, sem laço de animação; apenas um timer
por reação efetua o retorno a TOCANDO. A preferência também é acompanhada se
mudar durante a sessão.

Após carregar o SVG, controles futuros podem usar a API local:

```js
window.flyAgent.setState("PREPARANDO");
window.flyAgent.setState("ACERTO");
window.flyAgent.setPaused(true);
window.flyAgent.snapshot();
```

Estados inválidos retornam `false`. Essa API controla somente a apresentação.
A API manual permanece disponível fora do transporte. Não há áudio, atividade neural real ou integração FlyWire.

A composição prioriza desktop, com dois painéis lado a lado. Abaixo de 800 px,
os painéis passam a uma coluna e as ações permanecem próximas da mosca.


## Sequência demonstrativa — Etapa 3

DECISION (2026-10-09): preservar os 20 tempos originais de `channels[].times`
(em segundos). `fromChannels` converte uma única vez para `timestampMs`, gera
IDs estáveis e valida `NOTE_EVENT`, canal E1–E5, ID único, timestamp finito e
não negativo, duração positiva e limite da sequência. Ordenação cronológica
estável; a ordem original dos canais não possui significado temporal. Empates
preservam a ordem de entrada. Sequência vazia fica inativa; dados inválidos
exibem erro e não iniciam execução.

A duração visual de cada palhetada é 180 ms, uma escolha artística ajustável em
`mock-data.js`; não é duração de áudio nem medida biológica. A janela é de 4 s.
O mapeamento artístico de canal para posição no braço fica em `fretByChannel`.
Pista e gráfico são gerados da mesma sequência normalizada. Os traços completos continuam ilustrativos; na Etapa 3, somente o cursor
acompanhava a execução. A curva complementar e os destaques temporais da
Etapa 4 são descritos abaixo, sem reconstruir o cérebro nem simular propagação neural.

`MusicTimeline` emite `NOTE_EVENT`, `TIME_UPDATE`, `STATE`, `RESET` e `ERROR`.
Os consumidores assinam com `on`, que retorna uma função de cancelamento.
Um único requestAnimationFrame usa tempo monotônico (`performance.now`),
sem limitar o delta ou contar frames. O cursor de eventos avança uma vez por
nota. Durante a reprodução, o controlador da mosca cancela seu relógio manual:
poses são calculadas pela idade dos eventos recebidos, com envelopes suaves,
sobreposição limitada e repouso nas lacunas. Movimento reduzido usa poses fixas
por evento, mantendo o relógio compartilhado para transporte e indicadores.

Iniciar começa em zero; cliques adicionais em execução são ignorados. Pausar
congela a posição e Retomar preserva os eventos processados. Reiniciar interrompe
a execução, limpa eventos e prepara o início (é necessário clicar Iniciar).
Após 4 s, o transporte termina e a mosca fica em repouso. Uma nova execução
limpa a anterior. Ocultar a aba pausa a sequência; ao voltar, use Retomar.
Falhas em consumidores interrompem o relógio e apresentam erro; Reiniciar
permite tentar novamente. Os estados manuais ACERTO/ERRO/COMBO não são inferidos
da sequência, pois não existe avaliação de desempenho musical.

### Precisão e limites

Cada evento é entregue no primeiro frame após seu timestamp. A tolerância
esperada é um intervalo de renderização (aproximadamente 17 ms em 60 Hz), não
uma garantia em tempo real. O teste com frames de 16 ms verifica atraso menor
que 16 ms. Frames atrasados entregam todos os eventos vencidos, uma única vez,
em ordem. Palhetadas cujo intervalo visual já terminou não são reproduzidas
tardiamente: a pose corresponde ao tempo atual, evitando acumular atraso.
Nenhuma latência de hardware ou métrica científica é inventada/exibida.

### Validação

```sh
node ui/tests/music-timeline.test.cjs
node ui/tests/fly-animation.test.cjs
node --check ui/music-timeline.js
node --check ui/app.js
node --check ui/components.js
node --check ui/fly-animation.js
```

Os testes usam o runner nativo do Node, relógio e RAF controlados: fronteira de
entrada, ordenação e empates, disparo único, tolerância por frame, atraso longo,
pausa/retomada repetidas, reset, replay, término, falhas e cancelamento; também
preservam os testes geométricos anteriores e verificam poses musicais e ausência
de timers/loops locais durante a sequência. Validação manual: iniciar, pausar,
retomar, reiniciar durante execução, replay, seleção manual e camadas.

A Etapa 4 usa esse contrato para a resposta visual descrita abaixo. Integração científica FlyWire/dinâmica neural exige especificação, dados e validação próprios; não faz parte desta implementação.


## Visualização neural dinâmica demonstrativa — Etapa 4

DECISION (2026-10-09): ativar os grupos artísticos existentes sem adicionar nós,
sem adjacência científica e sem simular propagação entre eles. Cada E1–E5 tem
25 círculos e 24 conexões já presentes no desenho; são elementos gráficos,
não contagens de neurônios. `NeuralVisual.channelMap` referencia seus IDs
`visual-E*-node-*` e `visual-E*-edge-*`. O mapeamento é configurável via opção
`map` e independente da música e da mosca. Todos os alvos são conferidos na
inicialização. Alvos compartilhados somam as contribuições dos canais com teto 1.
A seleção manual sublinha o rótulo do grupo; não fabrica atividade.

`app.js` encaminha o contrato original `{type: "NOTE_EVENT", channel,
timestampMs, durationMs, eventId}` a `receive`. `TIME_UPDATE` e `STATE` chamam
`update({positionMs, status})`; `RESET` chama `reset`. O módulo não lê a sequência
musical, não consulta `performance.now` e não cria RAF, timer ou listener próprio.
`durationMs` da nota é validado, mas a duração da resposta visual é um parâmetro
artístico separado. O relógio e a animação da mosca da Etapa 3 não foram alterados.

### Regra de intensidade

Para idade `a = posição − timestamp`, a resposta é zero fora de `[0, 600)` ms.
Nos primeiros 40 ms, sobe com `3p² − 2p³`, sendo `p=a/40`. Depois decai como
`((600−a)/560)²`. As respostas recebidas somam, com saturação em 1. Não há sorteio,
flashes aleatórios, deslocamento de nós ou atribuição anatômica.

Uma série fixa de 401 amostras por canal (10 ms na janela atual de 4 s) alimenta
**tanto** a intensidade dos elementos quanto a curva grossa do gráfico.
A posição entre amostras usa interpolação linear; é uma aproximação gráfica,
não uma resolução experimental. IDs já recebidos são ignorados até o reset.
O armazenamento das séries é fixo e os IDs ocupam espaço proporcional ao número
de eventos distintos recebidos na execução. Lotes atrasados atualizam as séries
uma vez por evento; cada curva é redesenhada no máximo uma vez por atualização,
apenas se recebeu eventos. As referências DOM são obtidas na inicialização.

A linha fina original continua representando as notas. A linha grossa representa
intensidade visual 0–1, sem unidade física, e só aparece até a posição atual.
Não há taxas em Hz, spikes ou medições. Ocultar a camada de destaques esconde os
elementos, mas mantém seu estado temporal e a curva complementar coerentes.

Pausa mantém exatamente a mesma intensidade e recorte; não há transições CSS
que continuem por conta própria. Retomar continua do mesmo instante. Reiniciar
zera as séries, os IDs recebidos e o recorte do gráfico. No término, o painel
**congela o quadro de 4 s**, incluindo respostas ainda incompletas; o rótulo
“QUADRO FINAL CONGELADO” explicita essa regra. Não existe relógio de cauda.
Em erro, o estado transitório é limpo e o transporte apresenta a falha.

Com movimento reduzido, os elementos recebem realce fixo e moderado enquanto
há resposta positiva; não há variação contínua de brilho. A curva quantitativa
da demonstração continua acessível. A preferência é acompanhada via matchMedia.
Ao sair da página, o listener é removido e os componentes são destruídos; no
cache de navegação, a execução é apenas pausada para permitir retorno.

### Verificação da Etapa 4

```sh
node ui/tests/neural-visual.test.cjs
node ui/tests/music-timeline.test.cjs
node ui/tests/fly-animation.test.cjs
node --check ui/neural-visual.js
node --check ui/components.js
node --check ui/app.js
```

RESULT (2026-10-09, ambiente local Node): 14 testes novos e os 20 testes da Etapa 3
passaram. Cobrem IDs reais do SVG gerado, cinco canais, entradas inválidas,
mapa incompleto, subida/decaimento, compartilhamento, simultaneidade, lote de
1.000 eventos, duplicação, pausa/retomada, reset, quadro final, reprodução
idêntica, movimento reduzido, sequência vazia e integração com o relógio original.
Não são testes de atividade biológica nem medições de desempenho de hardware.

No navegador local foram conferidos ativação dos grupos, curva complementar,
pausa/retomada e reinício durante execução. O instante pausado de 691,8 ms e
os valores de intensidade permaneceram iguais entre observações; ambos os
painéis terminaram em 4 s com 20/20 notas. Reiniciar deixou intensidade zero
e recorte zero. Casos de entradas inválidas e movimento reduzido foram
verificados nos testes automatizados, não por alteração de dados no navegador.

Próxima etapa científica: definir a pergunta e o modelo computacional, validar
proveniência/materialização e mapeamentos dos dados, especificar parâmetros e
unidades, estabelecer controles e validação experimental. Uma animação baseada
em eventos musicais não substitui nenhuma dessas evidências.


## Notas sustentadas — Etapa 4.5

DECISION (2026-10-09): manter `durationMs` como duração visual da palhetada
(180 ms nos dados originais) e adicionar `sustainMs` como duração musical
**demonstrativa explícita**. Isso evita converter as vinte notas curtas em
notas longas apenas porque já tinham uma duração de animação.

- `sustainMs` ausente ou zero: nota curta, comportamento anterior.
- `sustainMs > 0`: sustentada até `timestampMs + sustainMs`.
- Valores negativos, não finitos, nulos ou textuais são rejeitados; não há
  duração sustentada padrão. `durationMs` continua obrigatório e positivo.
- O término lógico precisa caber na janela da sequência. Se a sustentação
  for menor que a palhetada, o movimento inicial cabe nesse intervalo menor.

Exemplo demonstrativo:

```js
{ type: "NOTE_EVENT", eventId: "demo-hold-1", channel: "E1",
  timestampMs: 200, durationMs: 180, sustainMs: 2400 }
// O agendador deriva, sem exigir outro registro nos dados:
{ type: "NOTE_END", eventId: "demo-hold-1", channel: "E1",
  timestampMs: 2600, startTimestampMs: 200 }
```

A fila do mesmo relógio monotônico contém inícios e términos. Em empates,
términos vêm antes dos inícios; eventos do mesmo tipo mantêm a ordem original.
O contador de eventos continua contando somente inícios. Pausa conserva a
posição da fila; reset zera os dois cursores. Um frame atrasado processa todas
as fronteiras vencidas na ordem, e os consumidores reconciliam seu estado com
a posição atual. Não existem timers por nota. Um NOTE_END nunca é repassado
como nova palhetada nem como novo pulso neural.

### Demonstração e pista

A sequência padrão mantém exatamente as vinte notas e timestamps anteriores.
A opção **Acrescentar 3 notas sustentadas demonstrativas** acrescenta os
exemplos inventados de `SustainDemo`: E1 de 200–2600 ms, E4 de 1200–3200 ms e
E1 de 2600–4000 ms. Não são transcrições de música ou medidas biológicas.
A opção fica indisponível em execução/pausa. Trocar de opção recarrega a página
local no início; `?sustain=1` identifica a variante com 23 notas.

A pista permanece horizontal. A cabeça fica no timestamp inicial; a barra
mede `568 × sustainMs / duraçãoDaSequência` unidades do SVG. O preenchimento
usa a fração transcorrida, sem relógio CSS. Cada nota possui seu próprio grupo
com estado pendente, ativo ou terminado; o fim deixa a barra esmaecida.
As coordenadas do viewBox preservam a proporção em telas estreitas.

### Pose e conflitos visuais

A nota sustentada faz uma única palhetada inicial, mantém a posição de traste
e libera a pose nos últimos até 80 ms do intervalo. A fase visual é `pluck`,
`hold` ou `idle`; os estados manuais anteriores continuam disponíveis. O
retorno ao repouso ocorre somente quando não há outra ação ativa.

O personagem tem uma mão no braço da guitarra: a **nota ativa mais recente**
tem prioridade visual; empates seguem a ordem de emissão. Uma nota curta
pode ocupar temporariamente a mão, que depois volta à sustentação ainda
ativa. Duas sustentações não são representadas como dois trastes simultâneos;
as barras e os anéis continuam indicando ambas. O fim de uma nota remove
somente seu ID/canal/término correspondente. A posição temporal também remove
notas vencidas, mesmo após perda de frames. Movimento reduzido mantém poses
fixas durante as fases sem repetir a palhetada.

### Painel neural

No aplicativo atual, o pulso e a intensidade neural (subida de 40 ms e decaimento
até 600 ms, independentes de `sustainMs`) continuam sendo gerados exclusivamente
por ações avaliadas (`receiveEvaluated`). O **anel tracejado** no grupo é
alimentado pelos eventos planejados (`NOTE_EVENT` via `hold` e `NOTE_END` via
`release`) apenas como indicador visual demonstrativo da nota sustentada; ele não
gera pulso, não altera `data-intensity` nem a curva neural visual e não pontua.
O módulo mantém os IDs ativos e remove somente a nota correspondente ao término.
A presença de outra sustentação no mesmo canal mantém o anel visível. Pausa
congela ambos; reset limpa ambos.

Em 4 s, todos os términos são processados: a mosca volta ao repouso, as barras
terminam e os anéis desaparecem. A intensidade transitória do painel continua
congelada conforme a regra da Etapa 4. Não há cauda temporal independente.

### Validação e precisão

```sh
node ui/tests/music-timeline.test.cjs
node ui/tests/fly-animation.test.cjs
node ui/tests/neural-visual.test.cjs
node --check ui/music-timeline.js
node --check ui/fly-animation.js
node --check ui/neural-visual.js
node --check ui/components.js
node --check ui/app.js
node --check ui/mock-data.js
git diff --check -- ui
```

A entrega acontece no primeiro frame disponível após cada início/término.
O teste com frames sintéticos de 16 ms verifica atraso inferior a 16 ms para
ambas as fronteiras. Isso não mede latência física no navegador: sob carga,
frames podem atrasar e a pose é reconciliada com o tempo corrente, sem tentar
reproduzir movimentos já vencidos. Os exemplos têm precisão visual, não
sincronização de áudio nem validação científica.

Os testes cobrem dados inválidos, preservação das notas curtas, términos por
ID, empates, sobreposição no mesmo canal e em canais distintos, troca de
prioridade, pausa/retomada, reset/replay, término na borda da janela, frames
atrasados, anéis independentes do pulso e geometria/progresso das barras.

RESULT (2026-10-09, Node local): 48 testes passaram — 15 da linha do tempo,
14 da animação e 19 da visualização/integração. Sintaxe dos seis módulos
JavaScript alterados e `git diff --check -- ui` sem erros.

Validação no navegador local: sequência original com 20 notas curtas e nenhuma
barra; seleção da variante com 23 notas; cabeça/barra, preenchimento e pose
“Sustentando E1”; pausa/retomada; reinício durante sustentação e término natural.
Em uma pausa a 909,3 ms, a primeira barra tinha 100,7206 unidades preenchidas,
coerentes com `(909,3 − 200) × 568 / 4000`. O final apresentou 23/23, 4 s, três
barras terminadas, cinco anéis apagados e mosca em repouso. Reset retornou a zero,
barras pendentes e anéis apagados. No viewport solicitado de 390×844, a área
útil e a largura do documento eram ambas 375 px, sem transbordamento horizontal.
Nenhum erro/aviso no console da página. A precisão de disparo e a ausência de
palhetadas duplicadas foram verificadas pelo relógio controlado dos testes;
a inspeção do navegador não foi uma medição instrumental de latência.

Antes da Etapa 5, é necessário definir a fonte real de dados/execuções e seu
contrato de integração, mantendo a origem demonstrativa explícita. Qualquer
modelo neural científico requer parâmetros, unidades, controles e validação
próprios. Áudio, pontuação, desempenho de jogador e integração FlyWire continuam
fora desta etapa.
