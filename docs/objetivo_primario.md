# Objetivo primário atual: a mosca toca Guitar Hero na tela

**DECISION (2026-11-27, pedido do usuário):** o objetivo primário agora é fazer a mosca **tocar Guitar Hero de fato**, e a tela já criada mostrar essa mosca **interagindo com o jogo**: notas, ação decidida pelo agente, julgamento, feedback e placar sincronizados. O trabalho científico (ConnectomeBench) continua, mas a demonstração visual **não** é resultado científico.

## Definições (para não confundir)

- **Agente:** quem decide qual canal (E1–E5) acionar e quando. A **mosca** é o agente em cena: a decisão aparece como a mão dela tocando. A mosca em si é uma ilustração animada; quem decide é o controlador ligado a ela: o teclado do jogador, um script de teste ou o agente reativo (não neural).
- **Controlador:** a implementação da decisão. Tipos hoje permitidos em `ui/action-source.js`: `human-keyboard`, `scripted-test` e `reactive-baseline`.
- **Modelo neural baseado no conectoma:** um controlador futuro. **Não existe** e **não** pode ser rotulado como tal até ter contrato próprio e os controles Dense, Random Sparse, Degree-Matched e FlyWire Sparse (AGENTS.md, regra 5).

## Estado verificado (2026-11-27, sobre o commit `6218831` mais as alterações locais deste passo)

- **FACT:** a tela tem a mosca animada, a sequência de notas em trilha horizontal, o painel neural demonstrativo, o placar e a avaliação (`PlayerSession`: HIT/WRONG/OUTSIDE/MISS, janela de ±150 ms). Teclado, script de teste e agente usam o mesmo caminho de avaliação.
- **FACT:** `?controller=reactive-baseline&seed=N` liga um agente **não neural** que decide sozinho (reação, erro de tempo, canal errado, nota pulada, semente fixa); com ele a mão da mosca segue só as ações dele. Testes de interface: 96 passam; Python: 77.
- **FACT** (2026-11-28, uma execução): com `python3 -m src.agents.live_server` no ar e `?controller=external`, a mosca jogou pelas decisões do processo Python (18 acertos, 2 errados, 0 perdidas, 20 notas), com ida e volta média de 11,6 ms no navegador (UNVERIFIED a estabilidade). A partida ao vivo não é reproduzível; o agente é a linha de base reativa, **não neural**.
- **FACT:** com `?controller=scripted-perfect` o script toca todas as notas (23 de 23 no navegador); isso prova a ligação, não um agente.
- **FACT** (`ui/README.md`, `ui/app.js`): **no modo teclado**, as patas da mosca seguem a coreografia das notas planejadas mesmo que ninguém acione nada; as ações avaliadas acrescentam reações. Ou seja, nesse modo ela "toca a partitura" por ilustração. Com um agente no comando (script ou reativo) a mão só segue as ações dele. A tela também ainda não mostra notas caindo até uma linha de acerto como no Guitar Hero.

## Etapas propostas (HYPOTHESIS de plano; cada uma só vale depois de testada)

1. **Tela de jogo.** Pistas E1–E5 com notas descendo até a linha de acerto; a mosca toca em resposta à **ação decidida** (não à nota planejada); feedback de acerto/erro e placar na mesma tela. Critério: testes automatizados mais observação no navegador de que nota, ação e julgamento coincidem no tempo.
2. **Agente com interface própria** (linha de base reativa e contrato formal de observação → ação implementados em 2026-11-27, `ui/agent-contract.js`; ponte ao vivo para um processo Python externo implementada em 2026-11-28 com a linha de base reativa portada; avaliação headless determinística implementada em 2026-11-28; falta o modelo em si e um gerador de sequências variadas). Observação (notas dentro de uma janela de antecipação) → ação (canal ou nada) em passos de tempo fixos. Primeiro controlador: uma linha de base **reativa e não neural**, com latência de reação e taxa de erro configuráveis e semente fixa, para a mosca jogar de forma imperfeita e visível. Rótulo próprio; nunca "neural".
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

## Limites que continuam valendo

- Conectividade estrutural FlyWire (`syn_count`) não é atividade neural dinâmica; efeitos da interface não são spikes nem medições fisiológicas.
- Um agente que toca bem não prova vantagem do conectoma: sem os controles e a medição de custo, não há conclusão.
- Resultados negativos são válidos e devem ser registrados.
