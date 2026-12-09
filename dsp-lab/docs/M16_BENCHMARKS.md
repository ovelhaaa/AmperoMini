# M1.6 — Benchmarks de DSP

## 1. O que é medido e o que não é

O benchmark de host (`dsp-lab/tools/benchmark_m16.py`) mede:

- **instruções de convidado** por bloco, via Unicorn em modo `trace="full"`;
- tempo de parede no host x86, via `perf_counter`, com o guard nativo opcional.

Nenhum desses números é **ciclo de Cortex-M7**. O único ciclo que pode ser
reportado como desempenho de hardware é o DWT do firmware no STM32H743 físico,
que ainda não foi executado. As estimativas de utilização abaixo são
explicitamente rotuladas como estimativas.

## 2. Cobertura

- 55 modelos AMP, 52 em JIT e 3 (AMP:3, 10, 24) em instrução única por
  limitação do tradutor do Unicorn; o modo está marcado no JSON.
- 8 blocos nativos de 64 frames por modelo, sinal determinístico
  (seno/guitarra/ruído).
- init, process, update de parâmetros e troca de modelo.
- CAB: cópia corrigida host, IR de fábrica 0; portátil e FIR direto no benchmark
  separado `cab_fir_bench.py`.

## 3. Resultados de instruções (52 modelos JIT)

Arquivo: [`m16_benchmark.json`](../reports/m16_benchmark.json).

| Métrica | Mínimo | Mediana | p95 | Máximo |
|---|---:|---:|---:|---:|
| Instruções por bloco nativo (64 frames) | 7.100 | 54.986 | 98.066 | **106.130** |
| Instruções por amostra | 55,5 | 429,6 | 766,1 | 829,1 |

O p95 usa o método *nearest-rank* sobre os 52 modelos JIT:
`ceil(0,95 × 52) = 50`, ou seja, o 50º valor da lista ordenada
(98.065,5 instruções/bloco). O p99 é o 52º valor (106.130,5).
| Instruções de `init` | — | — | — | ver JSON |

- Modelo mais caro (default): **AMP:19**, 106.130 instruções/bloco.
- Modelo mais barato: **AMP:50**, 7.100 instruções/bloco.
- O caminho de pior caso descoberto pela continuidade é maior que o default:
  AMP:4 com Bass=55 chega a **~255.000 instruções/bloco** (≈4× o default de
  ~63.000). Ver [M16_PARAMETER_CONTINUITY](M16_PARAMETER_CONTINUITY.md).

### 3.1 Estimativa de ocupação (não medida)

Duração de um bloco de 64 frames a 44,1 kHz: **1,451 ms**.

Se o M7 sustentar 1 instrução/ciclo a 480 MHz, o pior default (106k) levaria
~0,221 ms, ou **~15%** do bloco. Com 0,5 IPC, ~30%. O caminho de 255k ficaria em
~0,531 ms (37%) a 1 IPC, ou ~73% a 0,5 IPC. A 400 MHz, multiplique por 1,2.

**Esses percentuais são estimativas de engenharia**, não medições. O M7 tem
caches, ITCM, wait states e instruções multi-ciclo; o número real só sai do DWT.

## 4. Update de parâmetros e troca de modelo

- `amp_set_params`/`update`: 500 iterações por modelo no host; mediana ~6,9 µs
  por update (host Python + escrita de 30 B). No firmware é uma cópia de 30 B,
  duas barreiras, um store de índice e um contador; o DWT mede o custo real no
  hardware (`DIAG.last_update_cycles`).
- Troca de modelo no host: ~8,2 ms por ciclo load+init+1 bloco (8 iterações),
  dominada pela validação SHA-256/CRC e pela emulação; não é o custo no M7.
- O update não reinicializa o modelo; o custo não inclui `init` nem limpeza dos
  6 KiB de estado.

## 5. Tamanhos de bloco

O ABI recuperado processa **64 frames estéreo (128 escalares) por chamada**.
Portanto:

| Bloco solicitado | Situação |
|---:|---|
| 32 frames | **não suportado** pelo ABI; exigiria mudança no overlay |
| 64 frames | nativo, medido |
| 128 frames | 2 chamadas nativas; agregação |
| 256 frames | 4 chamadas nativas; agregação |

O benchmark reporta o custo por chamada nativa e deixa claro que 128/256 são
agregados. Não foi assumido que o modelo seja independente do tamanho de bloco.

## 6. 48 kHz

Não validado. A convolução CAB é linear e aceitaria outra taxa, mas os filtros e
constantes do AMP/CAB recuperados assumem 44,1 kHz; trocar a taxa sem
re-derivar/testar violaria a regra de não alterar o comportamento recuperado.
O benchmark usa 44,1 kHz como taxa primária.

## 7. DWT no firmware

`bench.c` mantém um anel de amostras de `init` e `process` e calcula
min/median/p95/p99/max. `INFO` expõe os ciclos; `DIAG` expõe os últimos ciclos de
init/process/update. O `PROCESS` devolve os ciclos de cada bloco. Nada disso foi
executado em hardware. O firmware não fabrica ciclos se o DWT não contar: nesse
caso `INFO.status_flags.bit0=0` e o host avisa.

## 8. Como reproduzir

```powershell
$env:AMPERO_LAB_NATIVE_GUARD="1"
python -B dsp-lab/tools/benchmark_m16.py --models all --blocks 8 `
  --json dsp-lab/reports/m16_benchmark.json `
  --csv dsp-lab/reports/m16_benchmark.csv
python -B dsp-lab/tools/cab_fir_bench.py
```

O benchmark leva alguns minutos por causa dos 3 modelos em instrução única.
Os resultados são determinísticos em instruções; o tempo de host varia com a
máquina.
