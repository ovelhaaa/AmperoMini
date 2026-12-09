# Ghidra — tipos e fluxo de análise dos overlays

Artefatos para deixar o decompilado dos overlays AMP legível. O header não
contém código nem dados do firmware: apenas nomes de campo e offsets
descobertos localmente (ver [M16 — Algoritmo do AMP:0](../../docs/M16_TWEED_LUX_ALGORITHM.md)).

## Importar o overlay

`File → Import File`, formato **Raw Binary**, linguagem `ARM:LE:32:Cortex`,
compiler `default`, e a base correspondente à variante exportada:

| Arquivo | Base | init | process | Nome |
|---|---:|---:|---:|---:|
| `AMP_0_original.bin` | `0x00030000` | `0x00031728` | `0x00031A90` | `0x000331C4` |
| `AMP_0_itcm.bin` | `0x00008000` | `0x00009728` | `0x00009A90` | `0x0000B1C4` |
| `AMP_0_axi.bin` | `0x24000000` | `0x24001728` | `0x24001A90` | `0x240031C4` |

No diálogo de opções: `File Offset = 0`, deixe a `Length` no valor do arquivo e
**desmarque** "Apply Processor Defined Labels" (a base `0` ou um bloco começando
em `0` faz o Ghidra rotular os 20 bytes do descritor como tabela de vetores
Cortex-M: `MasterStackPointer`, `Reset`, `NMI`...).

Conferência: o dword de nome em `+0x0` deve resolver para a string em
`0x331C4`. Se aparecer como dword cru, `Create Data` → `pointer`.

## Analisar

`Analysis → Auto Analyze`. O que importa para este alvo:

| Analisador | Papel |
|---|---|
| ARM Aggressive Instruction Finder | acha funções Thumb fora do descritor (`blx rX` via pool) |
| ARM Constant Reference Analyzer | resolve `ldr rX, [pc, #imm]` para o pool |
| Scalar Operand References | transforma dwords de endereço em referências |
| Decompiler Parameter ID | melhora assinaturas |

Efeito colateral esperado: o Aggressive Instruction Finder também desmonta
pools e tabelas como código. Ao tentar aplicar tipo em `0x31A00` o Ghidra
responde *Instruction exists* — selecione a faixa do pool e use
`Clear Code Bytes` antes.

## Tipos

O estado fica em `0x2001B400`, endereço absoluto herdado do RT1052 e válido
também para as variantes `itcm` e `axi`.

1. `File → Parse C Source...` (a ação **não** fica no menu do Data Type
   Manager). Adicione `AMP_0_tweed_lux_state.h`, apague os headers que vierem do
   profile (ex.: `MacOSX_10.5.prf`), limpe os `-D` e clique em
   **Parse to Program**. "Use Open Archives" é inofensivo: o header não depende
   de `generic_clib`.
2. Crie o bloco de memória do DTCM: `Window → Memory Map → Add Memory Block`,
   `0x2001B400`, tamanho `0x1800`, não inicializado, r/w, **sem** X.
3. Em `0x2001B400`: `T` → `amp_state_tweed_lux`.
4. Em `0x31A00` (imagem original, base `0x30000`): `T` →
   `amp_state_tweed_lux *` (o ponteiro, 4 bytes — o struct inteiro não cabe no
   pool e bate no `process` em `0x31A90`).
   
   Os endereços do pool são **relativos à base da variante importada**, não
   fixos. Subtraia a diferença de base:
   - original (base `0x30000`): `0x31A00`, `0x31A0C`, ...
   - ITCM (base `0x8000`): `0x9A00`, `0x9A0C`, ... (delta `-0x28000`)
   - AXI (base `0x24000000`): `0x24001A00`, `0x24001A0C`, ... (delta
     `+0x23FD0000`)
   
   O bloco de memória e o estado `0x2001B400` não mudam entre variantes.

Opcional, para o resto do pool: `0x31A0C` e `0x31A10` como `float *`; `0x31A08`,
`0x31A14`, `0x31A30`, `0x31A44`, `0x31A4C`, `0x31A60`, `0x31A6C`, `0x31A70`,
`0x31A88`, `0x31A8C` como `float *`; e as constantes `0x31A04`, `0x31A18`–`0x31A2C`,
`0x31A34`–`0x31A40`, `0x31A48`, `0x31A50`–`0x31A5C`, `0x31A64`, `0x31A68`
como `float`. Sem isso o decompilado mostra `undefined4` e `_DAT_`.

Não use `Set Image Base` depois do import: se o bloco já começa em `0x30000`,
rebaseda o programa inteiro.

## Resultado esperado

Em `FUN_00031728`:

```c
g_amp_state->volume_gain = g_gain_curve[*param_1];
g_amp_state->tone_gain   = g_gain_curve[param_1[1]];
g_amp_state->output_gain = (float)param_1[2] * *g_out_scale;
```

Os blocos de coeficientes continuam via ponteiros interiores
(`_DAT_00031a44[0..3]` = `+0x20`…`+0x2C`), porque o código carrega o endereço
do meio do estado; renomear os símbolos (`g_gain_curve`, `g_out_scale`,
`g_filter_state`, `g_scratch`) já resolve a leitura.

## Projeto Ghidra

O projeto de análise (`.gpr`/`.rep`) é separado do código da extensão. Este
header é lido pelo parser por caminho de arquivo, então não precisa ser copiado
para dentro do projeto.
