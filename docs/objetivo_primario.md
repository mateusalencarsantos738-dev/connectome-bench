# Objetivo primário atual: a mosca toca Guitar Hero na tela

**DECISION (2026-11-27, pedido do usuário):** o objetivo primário agora é fazer a mosca **tocar Guitar Hero de fato**, e a tela já criada mostrar essa mosca **interagindo com o jogo**: notas, ação decidida pelo agente, julgamento, feedback e placar sincronizados. O trabalho científico (ConnectomeBench) continua, mas a demonstração visual **não** é resultado científico.

## Definições (para não confundir)

- **Agente:** quem decide qual canal (E1–E5) acionar e quando. A **mosca** é o agente em cena: a decisão aparece como a mão dela tocando. Hoje a mosca é só uma ilustração animada; quem "decide" é o teclado do jogador ou um script de teste.
- **Controlador:** a implementação da decisão. Tipos hoje permitidos em `ui/action-source.js`: `human-keyboard` e `scripted-test`.
- **Modelo neural baseado no conectoma:** um controlador futuro. **Não existe** e **não** pode ser rotulado como tal até ter contrato próprio e os controles Dense, Random Sparse, Degree-Matched e FlyWire Sparse (AGENTS.md, regra 5).

## Estado verificado (2026-11-27, commit `b901835`)

- **FACT:** a tela tem a mosca animada, a sequência de notas em trilha horizontal, o painel neural demonstrativo, o placar e a avaliação (`PlayerSession`: HIT/WRONG/OUTSIDE/MISS, janela de ±150 ms). Teclado e script de teste usam o mesmo caminho de avaliação. Testes de interface: 71 passam.
- **FACT:** com `?controller=scripted-perfect` o script toca todas as notas (23 de 23 no navegador); isso prova a ligação, não um agente.
- **FACT** (`ui/README.md`, `ui/app.js`): as patas da mosca seguem a coreografia das notas **planejadas** mesmo que ninguém acione nada; as ações avaliadas acrescentam reações (acerto, combo, erro). Ou seja, ela hoje "toca a partitura" por ilustração, não porque decidiu. A tela também ainda não mostra notas caindo até uma linha de acerto como no Guitar Hero.

## Etapas propostas (HYPOTHESIS de plano; cada uma só vale depois de testada)

1. **Tela de jogo.** Pistas E1–E5 com notas descendo até a linha de acerto; a mosca toca em resposta à **ação decidida** (não à nota planejada); feedback de acerto/erro e placar na mesma tela. Critério: testes automatizados mais observação no navegador de que nota, ação e julgamento coincidem no tempo.
2. **Agente com interface própria.** Observação (notas dentro de uma janela de antecipação) → ação (canal ou nada) em passos de tempo fixos. Primeiro controlador: uma linha de base **reativa e não neural**, com latência de reação e taxa de erro configuráveis e semente fixa, para a mosca jogar de forma imperfeita e visível. Rótulo próprio; nunca "neural".
3. **Registro e comparação.** Resumo por sessão (já existe `mosca-run-summary/1`) mais métricas de tarefa e de custo em campos separados (latência de decisão, memória), medidos de verdade.
4. **Agente neural (ciência).** Modelo fundamentado em dados de conectoma controlando as ações, com contrato de observação e ação, os quatro controles com mesmo orçamento e hardware registrados. Só aqui aparece afirmação científica, e limitada à tarefa, ao modelo e ao hardware testados.

## Limites que continuam valendo

- Conectividade estrutural FlyWire (`syn_count`) não é atividade neural dinâmica; efeitos da interface não são spikes nem medições fisiológicas.
- Um agente que toca bem não prova vantagem do conectoma: sem os controles e a medição de custo, não há conclusão.
- Resultados negativos são válidos e devem ser registrados.
