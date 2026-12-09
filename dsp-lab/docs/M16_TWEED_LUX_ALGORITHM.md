# M16 — Algoritmo do AMP:0 (Tweed Lux)

Análise do modelo de amplificador AMP:0 a partir do overlay original e da
execução no emulador. Todo número citado foi medido: os valores de estado vêm do
Unicorn depois de `init`, e a identificação das funções auxiliares vem de
comparação com referências de `float32`/`double` executadas pelo próprio
[probe](../tools/probe_overlay_math.py). Nenhum payload proprietário é
distribuído; o overlay é reconstruído localmente a partir do pacote instalado.

## Proveniência

| Item | Valor |
|---|---|
| Pacote `ADSP_Algor.c` (sha256) | `14f04b6c49a6b0cdfe6e6c93a2b7196cfd293a3ac16a9b61c94a7011f9b50431` |
| Overlay original (sha256) | `9e2616351739b79346812a1b197900f8c290373782d97e09a40de4426e1937a0` |
| Base / tamanho | `0x00030000` / `0x3460` (13.408 B) |
| Descritor | `name=0x000331C4` (`"TweedLux"`), `init=0x00031729`, `process=0x00031A91`, `magic=0x5555AAAA`, `next=0` |
| Estado DTCM | `0x2001B400`, 556 B usados de um slot de 6 KiB |
| Janela SDRAM | `0x81FC0000`, não exercitada por este modelo |

O descritor e os ponteiros Thumb são os mesmos documentados em
[M00 — ABI](M00_ALGORITHM_ABI.md); o manifesto de relocação do modelo está em
[AMP_0.json](../reports/relocation/manifests/AMP_0.json).

## Interface

```c
void init(const uint16_t *knob, uint16_t *tempo);
void process(float *audio, uint16_t scalars, const uint16_t *knob,
             uint8_t *bypass, uint8_t *enable, uint16_t *tempo,
             uint16_t *ext);
```

`init` consome somente `knob[0..2]`; `r1` (`tempo`) é sobrescrito no prólogo e
não influencia o estado. `process` recebe 128 valores intercalados LR, trata o
buffer de áudio como entrada e saída no mesmo endereço e ignora `ext`.

| Índice | Nome | Domínio | Padrão | Uso no estado |
|---:|---|---:|---:|---|
| 0 | Volume | 0–100 | 33 | `volume_gain = curva[Volume]` em `+0x0C` |
| 1 | Tone | 0–100 | 60 | `tone_gain = curva[Tone]` em `+0x14` |
| 2 | Output | 0–100 | 50 | `output_gain = Output/255` em `+0x1C` |

A curva é uma tabela de 256 `float` em `0x32D20`–`0x3311F`, monotônica de `0.0`
a `1.0`. Com os padrões: `curva[33] = 0.00535999984`,
`curva[60] = 0.0256699994`, `50/255 = 0.196078449`.

## Estado

Layout completo em [AMP_0_tweed_lux_state.h](../tools/ghidra/AMP_0_tweed_lux_state.h)
(`sizeof == 0x22C`, validado com `arm-none-eabi-gcc`).

| Offset | Campo | Origem |
|---:|---|---|
| `+0x00`, `+0x04` | `zero_00`, `zero_04` | `init` grava `0.0` |
| `+0x0C` | `volume_gain` | `curva[Volume]` |
| `+0x14` | `tone_gain` | `curva[Tone]` |
| `+0x1C` | `output_gain` | `Output/255` |
| `+0x20`–`+0x34` | `coef_20`…`coef_34` | constantes do pool `0x31A24`…`0x31A40`, `0x31A58`, `0x31A5C` |
| `+0x38`, `+0x3C` | `biquad1_a1`, `biquad1_a2` | calculados no `init` |
| `+0x40`, `+0x44` | `biquad2_a1`, `biquad2_a2` | calculados no `init` |
| `+0x48`–`+0x50` | `coef_48`…`coef_50` | constantes do pool `0x31A18`…`0x31A20` |
| `+0x54`–`+0x0E3` | opaco | 36 words zerados em 6 blocos de 6; constantes em `+0x68`, `+0xC0`, `+0xC4` |
| `+0xE4`–`+0xEF` | `biquad1_b[3]` | numerador da seção de tom |
| `+0x108`–`+0x113` | `biquad2_b[3]` | numerador do de-zipper (`b1 = b2 = 0`) |
| `+0x12C`–`+0x1CB` | opaco | `memset(state+0x12C, 0xA0)` |
| `+0x1CC`–`+0x22B` | opaco | zerado pelo `init` (os primeiros `0x22C` bytes são limpos) e também usado durante `process` |

O slot reservado é de 6 KiB, mas 556 B cobrem todo o estado que este modelo lê e
escreve; a sobra é herança do layout do RT1052, não requisito de memória.

## Sequência do `init`

```mermaid
flowchart TD
    A["knob[0], knob[1] -> curva[0x32D20]"] --> B["volume_gain +0x0C, tone_gain +0x14"]
    B --> C["knob[2]/255 -> output_gain +0x1C"]
    C --> D["zera 36 words (6x6) + memset(+0x12C, 0xA0)"]
    D --> E["copia coeficientes constantes do pool"]
    E --> F["powf/tanf -> biquad1_b +0xE4, biquad1_a1/a2 +0x38"]
    F --> G["double -> g -> biquad2_b +0x108, biquad2_a1/a2 +0x40"]
```

1. Ganhos dos três parâmetros, como na tabela acima.
2. Limpeza: 36 words em seis blocos de seis (`+0x54`, `+0x78`, `+0xB0`,
   `+0xD4`, `+0xF4`, `+0x11C`) e `memset(+0x12C, 0xA0)`; o `init` limpa os
   primeiros `0x22C` bytes, incluindo `+0x1CC`–`+0x22B`. Os blocos pulam os
   slots de coeficientes preenchidos no passo 3.
3. Cópia de coeficientes constantes do literal pool (`0x31A18`…`0x31A5C`).
4. Seção de tom (abaixo), com `powf` e `tanf`.
5. De-zipper de parâmetros (abaixo), cujo `g` vem de uma expressão em `double`.

## Seção de tom: shelf de agudos em 4 kHz, +13 dB

Constantes do modelo: `A = powf(10, 0.65) = 4.4668359` (+13,0 dB) e
`x0 = 0.284951717 rad`, com `K = tanf(x0) = 0.2929232`. Como o `init` aplica
`tanf` diretamente e o mapeamento bilinear usa meia-ângulo,
`f0 = 2·atan(K)·44100/(2π) = 4000.0 Hz` — exatamente 4 kHz.

Coeficientes gravados com os parâmetros padrão:

| Coeficiente | Offset | Valor |
|---|---:|---|
| `b0` | `+0xE4` | `−1.5997896` |
| `b1` | `+0xE8` | `4.0387325` |
| `b2` | `+0xEC` | `−2.0359812` |
| `a1` | `+0x38` | `−0.6575730` |
| `a2` | `+0x3C` | `0.0605348` |

Conferência independente, calculada a partir desses valores:

```
DC      = (b0+b1+b2)/(1+a1+a2) = 1.0000     (ganho unitário em DC)
Nyquist = (b0−b1+b2)/(1−a1+a2) = −4.4668    (= −A)
polos    = 0.547 e 0.111                     (reais; não é filtro ressonante)
```

Ou seja, ganho unitário em graves e +13 dB em agudos: um shelf, não um pico. O
`+0xE4`/`+0x38` também explicam por que a estrutura tem `biquad1_b` separado de
`biquad1_a1/a2` — o código grava o numerador e o denominador por ponteiros
distintos, ambos no estado.

## De-zipper de parâmetros

Segunda seção, montada como `H(z) = (1−g)² / (1−g·z⁻¹)²` (dois one-pole em
cascata, ganho DC unitário), com `g = 0.999004` medido no estado:

| Coeficiente | Offset | Valor | Fórmula |
|---|---:|---|---|
| `b0` | `+0x108` | `9.92003e−07` | `(1−g)²` |
| `b1`, `b2` | `+0x10C`, `+0x110` | `0.0` | — |
| `a1` | `+0x40` | `−1.998008` | `−2g` |
| `a2` | `+0x44` | `0.998009` | `g²` |

A constante de tempo é `1/(1−g) ≈ 1004` amostras, ou 22,8 ms a 44,1 kHz. É
suavização de parâmetro, não filtro de áudio: o filtro tem ganho unitário em DC
e atenua as componentes de alta frequência da própria trajetória do parâmetro;
`b1 = b2 = 0` remove os zeros do numerador, não o sinal de entrada. A seção
atua sobre valores de parâmetro/ganho, não sobre as amostras de áudio.

## Auxiliares identificados

| Endereço | Identificação | Evidência |
|---:|---|---|
| `0x3012C` | `memset` | `memset(buf, 24)` zera 24 B e preserva o resto |
| `0x30BFC` | `powf(base, x)` | bit-exato com `np.float32(10**x)` em 9 valores |
| `0x31260` | `tanf(x)` | bit-exato em 4 valores; 1 ULP de diferença em `x = 1.0` |
| `0x322A8` | `__aeabi_dneg` | `eor r1, #0x80000000; bx lr`; nega `double` em `r0:r1` |
| `0x3248C` | `__aeabi_ddiv` | `6/2=3`, `1/3=0.3333333333333333`, `2/7=0.2857142857142857` |
| `0x322C0` | `__aeabi_d2f` | converte `double` em `float` com clamp de expoente |

O `probe` roda em modo single-step: os mesmos pontos de entrada disparam
`UC_ERR_INSN_INVALID` no tradutor QEMU que afeta AMP:3, AMP:10 e AMP:24.

## Não identificado

- `0x30838` e `0x302F8` — fragmentos de aritmética `double` que leem argumentos
  da pilha (`ldrd [sp, #0x40]`) e não respondem como `dmul`/`dadd` quando
  chamados com `r0:r3`. São a origem do `g` do de-zipper, junto com a constante
  `double 2205.0` em `0x31A78`. Sem isso, `g` é medido (0.999004), não derivado.
- `0x3213C` — rotina chamada após a cópia de coeficientes; carrega cerca de 17
  constantes em `s3`–`s19` e faz `vmul`/`vmla` a partir de `[state+0x14]`. O
  efeito no estado ainda não foi mapeado.

## Reprodução

```bash
python dsp-lab/tools/export_overlay.py --group AMP --id 0 --variant original
python dsp-lab/tools/probe_overlay_math.py
python dsp-lab/tools/probe_overlay_math.py --json
```

O `export_overlay.py` grava `dsp-lab/build/exports/AMP_0_original.bin` e o
sidecar com os patches; o `probe_overlay_math.py` reconstrói o overlay pelo
`Store`, executa cada auxiliar e imprime `27/27 checks passed`.

## Limites

- Tudo aqui foi obtido por análise estática e emulação; nada foi executado em
  hardware. O comportamento em RT1052/H743 com o codec real continua não
  verificado.
- O domínio dos knobs é `0–100` no catálogo, mas a curva tem 256 entradas
  normalizadas até `1.0`. Se o firmware do MCU enviar `0–255` ao DSP, a faixa de
  entrada difere por um fator de 2,55 (255/100); isso não significa que o ganho
  de saída seja 2,55× maior. A razão de ganho depende da curva e do valor do
  knob: com os padrões documentados, os índices 33 e 60 diferem por ~1,82 na
  entrada da curva, mas seus ganhos (`curva[33]` e `curva[60]`) diferem por
  ~4,79. A escala exata enviada pelo MCU continua não resolvida.
- Os offsets marcados como opacos no header não foram decodificados; qualquer
  conclusão sobre eles seria especulação.
- A identificação de `g` depende dos dois fragmentos de `double` acima.
