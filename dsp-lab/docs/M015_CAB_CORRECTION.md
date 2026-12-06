# M015 — Correção experimental do CAB

O arquivo original `Components/Effects/cabinet_ir.c` **não foi modificado**.
O laboratório gera uma cópia de trabalho em `dsp-lab/cab/cabinet_ir_host.c`
(script [`cab_generate.py`](../tools/cab_generate.py)) com duas correções
independentes e selecionáveis, cada uma documentada como patch separado.

## Patch 1 — contagem de amostras complexas

```c
/* antes */
arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS);
/* depois — CAB_PATCH_COMPLEX_COUNT */
arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS / 2);
```

Os três buffers têm 256 floats = 128 amostras complexas. O valor 256 mandava a
rotina percorrer 512 floats por vetor. A violação foi reproduzida com o objeto
CMSIS original sob Unicorn: com 256 a primeira leitura fora do segundo buffer
ocorre em `0x21001400`; com 128 o resultado é idêntico ao controle. O membro do
arquivo CMSIS tem SHA-256 `84f5f39850f7464a4156bfea5c63e16b6d6852db772fba9113ab85bb2e1ef376`;
o arquivo `arm_cortexM7lfsp_math.lib` tem
`51e3dfd1bb9a6c7e0d21c844b25ede36a345635da5ec409e639a5f606a15be74`.

## Patch 2 — caminho desativado

```c
/* antes */
for (size_t i = 0; i < frameSize; i++) {
    data[2*i] = data[2*i];
    data[2*i+1] = data[2*i+1];
}
/* depois — CAB_PATCH_DISABLE_BOUNDS */
for (size_t i = 0; i < frameSize; i++) {
    data[i] = data[i];
}
```

`frameSize` conta escalares (128), não frames; o laço original indexava até
`2*127+1 = 255`, fora do bloco de 128. O caminho corrigido é um no-op dentro dos
limites. Em ambos os casos a cópia preserva a matemática do caminho ativo.

## Variantes

| Variante | Patch 1 | Patch 2 |
|---|---|---|
| `p00` | não | não |
| `p10` | sim | não |
| `p01` | não | sim |
| `p11` | sim | sim |

Compilação local: `python -B dsp-lab/tools/cab_build.py` gera
`dsp-lab/cab/build/cab_p00.dll`…`cab_p11.dll` e `portable_cab.dll` (nada é
versionado). O renderizador usa a variante `p11` no backend `original`.

## Testes de limites

32 buffers estáticos são cercados por canais de 32 palavras e uma área de
folga. Resultados (`m015_cab.json`):

| Variante | Caminho ativo | Caminho desativado |
|---|---|---|
| `p00` | `tmp_mul_add` corrompido em 128 bytes | falta de página na primeira leitura além de 128 |
| `p10` | intacto | falta de página (patch 2 ausente) |
| `p01` | `tmp_mul_add` corrompido em 128 bytes | intacto |
| `p11` | intacto | intacto |

Os canais de memória não detectam a escrita além do buffer lógico quando ela
cai em área mapeada; por isso o teste usa uma página de guarda e canais nos
dois lados.

## Convolução particionada

A seção de convolução foi isolada dos filtros de microfone, posição, corte,
ganho e limitador com knobs neutros (mic 0, bass/middle/treble 0, LowCut 0,
HiCut 65535, gain 255), restando o ganho fixo de 0,27 e o limitador de 2,7549.
Comparação com convolução direta em `float64`:

| Sinal | Erro máximo absoluto | RMSE |
|---|---:|---:|
| impulso | 5,36e-9 | 3,33e-10 |
| degrau | 5,26e-10 | 3,27e-10 |
| multitom | 1,03e-9 | 3,31e-10 |
| ruído | 4,34e-9 | 1,04e-9 |
| silêncio | 0 | 0 |

60 IRs de fábrica (`Tools/Bin/SysWavIR.bin`): todos finitos, L/R idênticos,
erro máximo absoluto máximo **1,39e-8**, média 4,24e-9, RMSE máximo 3,73e-9.
A escala Q23 foi validada com um LSB: esperado 3,2186508e-8, medido
3,2186509e-8 (erro relativo 4,0e-8).

Latência medida por impulso: o pico de saída cai no índice do tap da IR
(tap 0 → amostra 0; tap 64 → amostra 64; tap 1023 → amostra 1023) no harness
isolado. Não há atraso adicional de bloco nessa medição; a latência do caminho
completo depende do roteamento e será medida em hardware.

## Alternativa portátil

`dsp-lab/cab/portable_cab.c` é uma implementação **independente** de convolução
particionada: 1024 taps, blocos de 64 frames, FFT de 128 pontos, 16 partições,
buffers pré-alocados pelo host (43.284 bytes de estado), sem alocação durante o
processamento, troca de IR na fronteira do bloco e saída mono duplicada em L/R.
Validada contra convolução direta: erro máximo absoluto 1,54e-8, RMSE 3,47e-9;
canários intactos; impulso em 0,5 no índice 0; rejeita bloco parcial e memória
insuficiente.

Ela **não** é o gabinete da Hotone: não tem microfone, posição, cortes, ganho
musical nem limitador. Serve como referência matemática e como base para IRs
próprios/licenciados.

## Cadeia AMP + CAB renderizada

Entrada determinística de 44.100 frames (1,000 s), 690 blocos, sem
normalização. Backend `original` = variante corrigida `p11`; `portable` =
convolução independente. Ganho de entrada/saída 1,0; CAB com knobs crus
`[mic=0, gain=200, bass=0, mid=0, treble=0, lowcut=0, hicut=65535]`; IR de
fábrica 0 "Super Zep 1x6".

| Cadeia | Pico | RMS | SHA-256 da saída | Repetição |
|---|---:|---:|---|---|
| AMP isolado | 0,049583 | 0,011935 | `c68c24af18b04cc9…` | idêntica |
| CAB isolado (original) | 0,795164 | 0,181037 | `bfd8ef80b66edb30…` | idêntica |
| CAB isolado (portátil) | 3,754940 | 0,854898 | `eea304ca7efad63a…` | idêntica |
| AMP + CAB | 0,101233 | 0,025148 | `6e988b369aa71adc…` | idêntica |
| NR + AMP + CAB | 0,094986 | 0,024981 | `7b686a426c8c219f…` | idêntica |

O pico maior do CAB portátil é esperado: ele não aplica o ganho fixo de 0,27
nem o estágio de ganho do original. Os hashes completos, parâmetros e duração
estão em [`m015_render.json`](../reports/m015_render.json).

## Limitações

- A cópia host é uma compilação do código gerado, não a imagem do firmware. O
  caminho ativo foi comparado à convolução direta, não ao gabinete comercial.
- A FFT de referência não é bit-idêntica à CMSIS do fabricante; o erro
  end-to-end é medido em relação à convolução direta.
- Os resultados de limites valem para a memória do host x86-64, não para o mapa
  ARM/cache/MPU.
- O renderizador usa knobs crus documentados (mic, gain, bass, mid, treble,
  lowcut, hicut); a conversão dos valores de exibição do editor para o domínio
  do C não foi validada.
- Nenhuma validação em hardware foi feita.
