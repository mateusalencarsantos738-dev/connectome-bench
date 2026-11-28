# Objetivo primário atual: a mosca toca Guitar Hero na tela

**DECISION (2026-11-27, pedido do usuário):** o objetivo primário agora é fazer a mosca **tocar Guitar Hero de fato**, e a tela já criada mostrar essa mosca **interagindo com o jogo**: notas, ação decidida pelo agente, julgamento, feedback e placar sincronizados. O trabalho científico (ConnectomeBench) continua, mas a demonstração visual **não** é resultado científico.

## Definições (para não confundir)

- **Agente:** quem decide qual canal (E1–E5) acionar e quando. A **mosca** é o agente em cena: a decisão aparece como a mão dela tocando. A mosca em si é uma ilustração animada; quem decide é o controlador ligado a ela: o teclado do jogador, um script de teste ou o agente reativo (não neural).
- **Controlador:** a implementação da decisão. Tipos hoje permitidos em `ui/action-source.js`: `human-keyboard`, `scripted-test` e `reactive-baseline`.
- **Modelo neural baseado no conectoma:** um controlador futuro. **Não existe** e **não** pode ser rotulado como tal até ter contrato próprio e os controles Dense, Random Sparse, Degree-Matched e FlyWire Sparse (AGENTS.md, regra 5).

## Estado verificado (2026-11-27, sobre o commit `6218831` mais as alterações locais deste passo)

- **FACT:** a tela tem a mosca animada, a sequência de notas em trilha horizontal, o painel neural demonstrativo, o placar e a avaliação (`PlayerSession`: HIT/WRONG/OUTSIDE/MISS, janela de ±150 ms). Teclado, script de teste e agente usam o mesmo caminho de avaliação.
- **FACT:** `?controller=reactive-baseline&seed=N` liga um agente **não neural** que decide sozinho (reação, erro de tempo, canal errado, nota pulada, semente fixa); com ele a mão da mosca segue só as ações dele. Testes de interface: 101 passam; Python: 122 (31 exigem `numpy`: rode com `venv/bin/python`).
- **FACT** (2026-11-28, uma execução): com `python3 -m src.agents.live_server` no ar e `?controller=external`, a mosca jogou pelas decisões do processo Python (18 acertos, 2 errados, 0 perdidas, 20 notas), com ida e volta média de 11,6 ms no navegador (UNVERIFIED a estabilidade). A partida ao vivo não é reproduzível; o agente é a linha de base reativa, **não neural**.
- **FACT:** com `?controller=scripted-perfect` o script toca todas as notas (23 de 23 no navegador); isso prova a ligação, não um agente.
- **FACT** (`ui/README.md`, `ui/app.js`): **no modo teclado**, as patas da mosca seguem a coreografia das notas planejadas mesmo que ninguém acione nada; as ações avaliadas acrescentam reações. Ou seja, nesse modo ela "toca a partitura" por ilustração. Com um agente no comando (script ou reativo) a mão só segue as ações dele. A tela também ainda não mostra notas caindo até uma linha de acerto como no Guitar Hero.

## Etapas propostas (HYPOTHESIS de plano; cada uma só vale depois de testada)

1. **Tela de jogo.** Pistas E1–E5 com notas descendo até a linha de acerto; a mosca toca em resposta à **ação decidida** (não à nota planejada); feedback de acerto/erro e placar na mesma tela. Critério: testes automatizados mais observação no navegador de que nota, ação e julgamento coincidem no tempo.
2. **Agente com interface própria** (linha de base reativa e contrato formal de observação → ação implementados em 2026-11-27, `ui/agent-contract.js`; ponte ao vivo para um processo Python externo implementada em 2026-11-28 com a linha de base reativa portada; avaliação headless determinística implementada em 2026-11-28; gerador de sequências implementado em 2026-11-28, mas sozinho não cria dificuldade, ver abaixo; falta restringir a observação e o modelo em si). Observação (notas dentro de uma janela de antecipação) → ação (canal ou nada) em passos de tempo fixos. Primeiro controlador: uma linha de base **reativa e não neural**, com latência de reação e taxa de erro configuráveis e semente fixa, para a mosca jogar de forma imperfeita e visível. Rótulo próprio; nunca "neural".
3. **Registro e comparação.** Resumo por sessão (`mosca-run-summary/1`) com métricas de tarefa e de custo em campos separados. Feito: latência de decisão medida por execução (`mosca-compute/1`). Falta: memória e uma medição com resolução útil para modelos mais pesados.
4. **Agente neural (ciência).** Modelo fundamentado em dados de conectoma controlando as ações, com contrato de observação e ação, os quatro controles com mesmo orçamento e hardware registrados. Só aqui aparece afirmação científica, e limitada à tarefa, ao modelo e ao hardware testados.

## Avaliação headless e linha de base (2026-11-28)

- **FACT:** existe avaliação determinística sem navegador (`python3 -m src.agents.headless`, ver `ui/README.md`). O relógio espera o agente, então um agente lento joga como um rápido; o custo (`compute`) é medido à parte. Os resultados reproduzem os da tela.
- **RESULT** (linha de base reativa, não neural; parâmetros padrão: janela de antecipação 600 ms, reação 130 ± 30 ms, erro de tempo ± 45 ms, `wrongRate` 0,08, `skipRate` 0,05; passo 10 ms, janela de acerto ± 150 ms; sementes 1 a 20; execução determinística, sem dependência de hardware):

| sequência | acertos (média ± dp) | errados | perdidas | precisão % (média ± dp) | pontos (mín–máx) |
|---|---|---|---|---|---|
| `demo20` (20 notas) | 16,80 ± 2,28 | 2,25 | 0,95 | 83,5 ± 12,1 | 1000–2000 |
| `demo23` (23 notas, 3 sustentadas) | 17,10 ± 3,26 | 4,30 | 1,60 | 72,8 ± 15,4 | 1000–2200 |

  dp = desvio amostral entre as 20 sementes. **Limites:** a taxa de erro desta linha de base vem em grande parte dos parâmetros que **eu escolhi** (`wrongRate`, `skipRate`, jitter), então a precisão dela é uma escala de referência, não uma descoberta; só existem duas sequências curtas (4 s); nada aqui mede o conectoma. É o número que um modelo futuro terá de ser comparado, nas mesmas sequências e sementes.

## Gerador de sequências e benchmark (2026-11-28)

- **FACT:** `src/agents/sequences.py` gera sequências reproduzíveis (`easy`, `medium`, `hard`, `motif`; 30 s) e `src/agents/benchmark.py` roda um agente sobre elas no motor headless. Os níveis são uma HYPOTHESIS de dificuldade, não calibrados.
- **RESULT** (execução determinística; sequências 1 a 5 × sementes de agente 1 a 5 = 25 episódios por linha; passo 10 ms; janela de acerto ± 150 ms; agentes = a linha de base reativa não neural com parâmetros diferentes):

| agente | nível | notas | precisão % (média ± dp) | acertos | errados+fora | perdidas |
|---|---|---|---|---|---|---|
| ceiling | easy / medium / hard / motif | 35 / 63 / 129 / 73 | 100 ± 0 em todos | 35,6 / 63,2 / 128,6 / 73,0 | 0 | 0 |
| reactive | easy | 35 a 36 | 89,3 ± 4,9 | 31,8 | 1,4 | 2,4 |
| reactive | medium | 62 a 65 | 88,5 ± 5,4 | 56,0 | 3,5 | 3,7 |
| reactive | hard | 125 a 133 | 86,8 ± 3,9 | 112,0 | 10,4 | 6,6 |
| reactive | motif | 68 a 77 | 89,4 ± 5,1 | 65,2 | 4,0 | 3,8 |
| floor | todos | — | 0,0 a 0,2 | ≈ 0 | quase todas | ≈ 0 |

- **INFERENCE:** só aumentar a densidade ou repetir motivos **não** separa os agentes. O `ceiling` satura todos os níveis e a precisão da linha de base não cai de forma distinguível do ruído entre `easy` e `hard` (89,3 ± 4,9 contra 86,8 ± 3,9, com 25 episódios cada). Isso é esperado: o agente enxerga a janela de notas e o erro dele vem dos próprios parâmetros (`wrongRate`, `skipRate`, jitter), por nota. **Consequência:** com estas sequências, qualquer modelo razoável empata no teto e o benchmark não responde à pergunta do projeto.
- **HYPOTHESIS (próximo passo, não implementado):** criar dificuldade restringindo a **observação**, por exemplo (a) ruído por passo na observação (canal trocado com probabilidade q, `inMs` com erro), de modo que só um agente que integra várias observações da mesma nota ao longo do tempo consiga se aproximar do teto; (b) janela de antecipação curta; (c) notas que somem. A opção (a) testa justamente integração temporal e memória, a capacidade que a hipótese do reservatório afirma ter. Cada opção precisa de semente própria no motor, para continuar determinística.

## Cérebro da mosca (rede FlyWire) tocando (2026-11-28)

- **FACT:** existe um agente `connectome-reservoir`: rede recorrente com a fiação do conectoma FlyWire v783 (núcleo de 127.536 neurônios) e um leitor treinado (`src/brain/`, `src/agents/brain_agent.py`, `src/agents/train_brain.py`). Ele toca **100 % das notas em 6 músicas inéditas** (as demos e 4 geradas) no motor headless, a cerca de 6 ms por decisão. Detalhes, escolhas arbitrárias e tabela em `ui/README.md`.
- **RESULT (controle):** uma rede com **ligações aleatórias** e uma com o **mesmo grau de entrada e saída** (alvos embaralhados) também chegam a **100 %** nas mesmas músicas, com o mesmo treino. **INFERENCE:** a fiação real da mosca não é o que faz esta tarefa funcionar; ela é fácil demais para separar as redes.
- **O que dá para dizer no vídeo, com honestidade:** "uma rede com a fiação do cérebro de uma mosca (FlyWire) aprende a tocar Guitar Hero; uma rede com ligações aleatórias também aprende, porque a tarefa é fácil. Simulação ilustrativa." **Não dizer:** que a mosca real tocou, que o cérebro dela "sabe" tocar, ou que a fiação real é melhor.
- **FACT (ao vivo):** o servidor serve o cérebro à tela (`--agent brain`), o painel neural mostra a **pontuação real do leitor por tecla** e a tela tolera passos pulados. Em simulação em tempo real contra o servidor vivo, o cérebro tocou **20 de 20 notas** (2 execuções, ida e volta média de 24 a 26 ms). **UNVERIFIED:** a partida dentro do navegador (painel oculto na verificação; veja `ui/README.md`).
- **UNVERIFIED:** o que acontece em uma tarefa mais difícil (por exemplo, com ruído na observação, onde só quem integra informação ao longo do tempo se aproxima do teto) e com outras sementes de rede.

## Limites que continuam valendo

- Conectividade estrutural FlyWire (`syn_count`) não é atividade neural dinâmica; efeitos da interface não são spikes nem medições fisiológicas.
- Um agente que toca bem não prova vantagem do conectoma: sem os controles e a medição de custo, não há conclusão.
- Resultados negativos são válidos e devem ser registrados.
