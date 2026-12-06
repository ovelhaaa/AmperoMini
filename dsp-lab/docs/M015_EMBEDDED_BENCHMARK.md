# M015 — Benchmark embarcado (preparação)

Este documento descreve o que está preparado para medir no STM32H743. **Nenhum
ciclo foi medido em hardware nesta etapa.** Os números de orçamento abaixo são
teóricos; os de M1 são tempo de parede do emulador, não ciclos Cortex-M7.

## Orçamento a 480 MHz

| Grandeza | Valor |
|---|---:|
| Clock assumido | 480.000.000 Hz |
| Taxa de amostragem | 44.100 Hz |
| Frames por bloco | 64 |
| Ciclos por frame estéreo | **10.884,35** |
| Ciclos por bloco (`64 × 10.884,35`) | **696.599** |
| Duração do bloco | **1,451247 ms** |
| Meta de ocupação sustentada da cadeia completa | **< 70–75 %** |
| Orçamento correspondente a 75 % | ~522.449 ciclos/bloco |

O clock efetivo depende de VOS0 e da revisão do silício; a 400 MHz o orçamento
cai para 580.498 ciclos/bloco. O firmware lê e reporta o clock configurado; a
comparação nunca assume 480 MHz sem leitura.

## Medição preparada

- `DWT_CYCCNT` habilitado em `system.c`, com `DWT->CTRL |= 1`.
- `bench.c` mede `init`, cada bloco `process`, mínimo, mediana, p95, p99,
  máximo, ciclos por frame, ciclos por bloco e ocupação percentual.
- O protocolo devolve o contador e o clock configurado em cada resposta de
  `PROCESS`, para que a comparação host × hardware use ciclos reais.
- O mesmo vetor de teste é usado no Unicorn e no hardware; a comparação
  começa por igualdade bit a bit e, se houver divergência, por erro absoluto
  máximo/RMSE e localização do primeiro bloco divergente.
- O firmware pode carregar o mesmo payload em ITCM; a comparação ITCM × AXI
  fica para a M2, quando houver hardware.

## O que não foi medido

- Ciclos reais de `init` e `process`.
- Efeito de I-cache/D-cache, wait states da flash, contenção de barramento,
  latência de DMA e jitter.
- Diferenças entre modelos no silício.
- Ocupação da cadeia completa (AMP + CAB + delay + reverb + USB + SAI).

## Como medir na M2

1. Compilar o firmware, gravar e confirmar o clock lido por `INFO`.
2. Enviar `LOAD`/`INIT` e vários `PROCESS` com o mesmo vetor do Unicorn.
3. Comparar saída bit a bit e registrar ciclos por bloco.
4. Repetir com o overlay em SRAM AXI para medir o efeito de cache.
5. Medir os seis modelos prioritários e, depois, os 55.
6. Só então decidir se a cadeia completa cabe em 70–75 % do orçamento.

Os resultados devem ser publicados como medições com data, clock, revisão do
chip e configuração de cache — nunca como estimativa.
