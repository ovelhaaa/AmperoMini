# M1.6 — Validação do motor de gabinete (CAB)

## 1. Classificação da evidência

| Comportamento | Nível |
|---|---|
| Orientação da IR / latência por tap | **VERIFICADO** contra referência direta |
| Ordem dos coeficientes Q23 | **VERIFICADO** (IR de fábrica e sintética) |
| Escala Q23 (1 LSB) | **VERIFICADO** |
| Normalização de ganho do caminho ativo | **VERIFICADO** para a cópia host; não é o ganho comercial |
| Histórico FIR entre blocos | **VERIFICADO** no portátil (1024 taps) |
| Continuidade na fronteira de bloco | **VERIFICADO** no portátil |
| Bypass preserva estado | **VERIFICADO** na cópia host e no portátil |
| Troca de IR na fronteira | **VERIFICADO** no portátil |
| Parâmetros de microfone/tona | **RECONSTRUÍDO** por engenharia reversa; mapeamento de display não validado |
| Patch de contagem complexa | **VERIFICADO** com o objeto CMSIS original sob Unicorn |
| Patch do caminho desativado | **VERIFICADO** com guard page |
| Gabinete comercial bit a bit | **NÃO ENTENDIDO / NÃO VERIFICADO** |
| Sample rate diferente de 44,1 kHz | **NÃO SUPORTADO/VERIFICADO** |
| Execução no STM32H743 | **PENDENTE** |

O arquivo original `Components/Effects/cabinet_ir.c` **não foi modificado**. A
cópia host com dois patches está documentada em
[M015_CAB_CORRECTION](M015_CAB_CORRECTION.md); ela é experimental.

## 2. Orientação, ordem e escala

- A IR de fábrica é lida de `Tools/Bin/SysWavIR.bin` (60 registros de 4128 B,
  1024 taps Q23 + metadados). O teste `test_factory_ir_bank` compara a saída de
  cada IR com convolução direta em float64.
- Um impulso unitário produz o pico no índice do tap 0; taps 1, 63, 64, 65,
  1000 e 1023 aparecem exatamente no índice correspondente (sem atraso de
  bloco). Ver `latency_samples_by_ir_tap` em
  [`m015_cab.json`](../reports/m015_cab.json).
- 1 LSB Q23: esperado `3,218650817871094e-8`, medido `3,218650945768786e-8`,
  erro relativo `3,97e-8`. A escala é `2^-23`.
- A cópia corrigida aplica um ganho fixo de 0,27 e um limitador de 2,7549 no
  caminho isolado; isso é **parte da variante experimental**, não uma
  normalização universal. O portátil não aplica esses estágios (por isso o pico
  maior).

## 3. Convolução e histórico

- Cópia corrigida: erro absoluto máximo de `1,39e-8` contra convolução direta
  nos 60 IRs; RMSE máximo `3,73e-9`; todos finitos; L/R idênticos.
- Alternativa portátil: 1024 taps, 16 partições de 64, FFT de 128, estado de
  43.284 B; erro máximo `1,54e-8`, RMSE `3,47e-9`; canários intactos.
- Novos testes M1.6:
  - `test_portable_cab_history_across_blocks`: impulso no início, 16 blocos de
    silêncio; a cauda inteira de 1024 taps aparece no lugar, provando que o
    histórico FIR sobrevive às fronteiras.
  - `test_portable_cab_block_boundary_continuity`: seno de 220 Hz por 16 blocos;
    a diferença na fronteira não excede 2× o percentil 99,9 das diferenças
    internas, ou seja, não há descontinuidade de bloco.
- A twiddle table do portátil foi substituída por constantes geradas
  deterministicamente (`portable_cab_twiddle.h`), removendo `libm` para o
  firmware; os 19 testes de CAB continuam passando.

## 4. Bypass, troca de IR e controles

- `module_switch=0` deixa o bloco intacto e **não altera** o estado; após 50
  blocos em bypass, um impulso produz a mesma saída de um motor recém-iniciado.
- Troca de IR no portátil é aplicada na próxima fronteira de bloco; a
  convolução do bloco seguinte usa a nova IR e o histórico correto.
- Ganho, microfone, bass/middle/treble, low/high cut: a cópia host é finita e
  a continuidade limitada por um seguidor de ganho (448 blocos para 95% em um
  degrau). O mapeamento dos valores do editor para o domínio C **não** foi
  validado.
- O `CabStage` do renderizador usa knobs crus documentados; não há
  normalização/equalização não documentada.

## 5. Sample rate

O ABI e o código recuperados assumem 44,1 kHz. O portátil recebe
`sample_rate=44100` e não re-projeta coeficientes. **48 kHz não é declarado
compatível**: a convolução em si é linear e aceitaria outra taxa, mas os filtros
de microfone/tona e as constantes do caminho original seriam reescalados sem
evidência. Qualquer suporte a 48 kHz exige re-derivação e teste, não uma troca
de constante.

## 6. Alternativa CMSIS-DSP FIR

O SDK contém `arm_cortexM7lfsp_math.lib` com `arm_fir_f32.o` e
`arm_fir_init_f32.o` para Cortex-M7. A viabilidade é alta, mas:

- o benchmark de host `cab/fir_bench.c` compara FIR direto de 1024 taps com a
  convolução particionada de 128 pontos:
  - FIR direto: ~51,5 µs/bloco de 64 frames;
  - particionado: ~4,5 µs/bloco;
  - speedup ~11,4× no host x86 (não é ciclo de Cortex-M7).
- um FIR direto de 1024 taps a 44,1 kHz exige ~45 M MAC/s por canal; o M7 tem
  FPU single-precision, mas o custo real depende de memória, unrolling e
  wait states. A forma particionada reduz o custo assintótico.
- **Decisão M1.6:** manter o portátil particionado como referência
  independente e a cópia corrigida como backend experimental; **não** substituir
  o default por CMSIS-DSP sem medir no H743 com a IR real e o mapa de memória.
  Ver [`m16_cab_fir_bench.json`](../reports/m16_cab_fir_bench.json).

## 7. O que continua desconhecido

- Igualdade com o gabinete comercial: não há imagem de referência nem captura
  do firmware original em hardware.
- Mapeamento perceptual dos parâmetros de microfone/posição.
- Comportamento em 48 kHz e em outros sample rates.
- Custo real, cache e latência no STM32H743.
- IRs de fábrica são dados restritos: não são redistribuídos; os testes os leem
  do checkout local e não publicam os bytes.
