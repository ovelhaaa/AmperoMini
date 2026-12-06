# M015 — Análise de relocação dos overlays ARM

Análise estática com Capstone combinada com instrumentação Unicorn. Não trata
palavras de 32 bits como ponteiros por coincidência numérica: cada referência
tem classe, evidência e confiança registradas no manifesto. Os 55
amplificadores convencionais (AMP:0…AMP:54) foram analisados; nenhum ficou com
referência crítica não resolvida.

## Formato original

O pacote `Components/Effects/ADSP_Algor.c` tem SHA-256
`14f04b6c49a6b0cdfe6e6c93a2b7196cfd293a3ac16a9b61c94a7011f9b50431` e
1.969.244 bytes. Cada bloco AMP começa com cinco palavras little-endian
`name, init, process, crc, next` (20 bytes). `init` e `process` são endereços
absolutos com bit Thumb. No RT1052 o slot é copiado para `0x00030000`; o estado
DSP fica em `0x2001B400` (6 KiB) e a janela SDRAM do tipo AMP em `0x81FC0000`
(256 KiB). O slot AMP reserva 32 KiB.

Os 55 overlays convencionais medem entre **4.512 e 18.060 bytes** (média
11.665). Todos cabem na metade superior da ITCM do STM32H743
(`0x00008000…0x00010000`, 32 KiB) e nos 512 KiB da SRAM AXI.

## Método

1. Traversal por função a partir de `init`, `process` e do *startup* embutido
   (`base + 20`), decodificando linearmente com Capstone para preservar o estado
   `IT`. Alvos de `bl`/`b` viram novas raízes; palavras de pool encerram o fluxo.
2. Instrumentação Unicorn do `init` e de blocos determinísticos: registra
   endereços lidos/escritos e blocos executados. Endereços executados são
   reancorados como raízes, o que recupera funções alcançadas apenas por
   ponteiro de função observado.
3. Classificação local de uso: `vldr`/`vldm` é constante FP; `add rX, pc`
   resolve tabelas de deslocamento PC-relativas; base de acesso à memória ou
   alvo de `bx`/`blx` é endereço; `vmov dN, rX, rY` indica metade de constante
   de 64 bits.
4. Detecção estrutural da tabela *scatter-load*: registros
   `(src, dst, len, helper)` com `dst` dentro do slot DTCM e `src`/`helper`
   dentro do overlay, terminados por zeros.
5. Só entra no manifesto como relocável o que tem evidência; o resto permanece
   `unresolved` e bloqueia a geração.

A ferramenta é [`analyze_relocation.py`](../tools/analyze_relocation.py).

## Taxonomia observada

Contagem sobre os 55 manifestos (referências por palavra):

| Classe | Ocorrências | Ação | Evidência típica |
|---|---:|---|---|
| `descriptor_name` / `descriptor_init` / `descriptor_process` | 165 | relocar | descritor validado pelo parser |
| `scatter_source` | 158 | relocar | tabela scatter, `src` dentro do bloco |
| `scatter_function` | 158 | relocar | helper `memcpy`/`memset` do próprio bloco |
| `self_pointer_literal` | 310 | relocar | pool carregado por `ldr` e usado como base/alvo; 128 confirmados por uso dinâmico |
| `state_pointer` | 1.453 | preservar | literal absoluto em `0x2001B400…0x2001CC00` |
| `pc_relative_offset` | 277 | preservar | `add rX, pc` com destino dentro do bloco |
| `constant_fp` | 7.896 | preservar | `vldr`/`vldm` |
| `constant` | 638 | preservar | inteiro, máscara, metade de `double` |

Total relocado: **791 palavras** (10 a 20 por modelo). Não há pares
`MOVW`/`MOVT` nos 55 overlays: o compilador materializa endereços por pools
literais PC-relativos. Nenhuma referência absoluta a flash, periféricos ou
firmware residente foi encontrada nos caminhos classificados. Não há referência
à SDRAM nos AMP:0…54.

## Exemplo: AMP:0 Tweed Lux

Overlay de 13.408 bytes, SHA-256
`9e2616351739b793…` (hash completo em
[manifesto](../reports/relocation/manifests/AMP_0.json)).

- Descritor: `name=0x331C4`, `init=0x31729`, `process=0x31A91`.
- `init` carrega, por literal PC-relativo: estado `0x2001B400`, segundo bloco
  `0x2001B448`, tabela de knobs `0x32D20` e tabela `0x33120`. As tabelas são
  ponteiros absolutos para dentro do overlay e precisam de patch; os dois
  endereços DTCM não.
- `process` usa o mesmo par de tabelas (`0x32D20`, `0x33120`) e lê estado em
  `0x2001B400`, `0x2001B52C`, entre outros.
- No fim do bloco há uma tabela *scatter-load* em `0x333F8`:
  `(0x33418, 0x2001B400, 0x48, 0x30050)` e
  `(0x33460, 0x2001B448, 0x1E4, 0x3006C)`, seguida de zeros. Os dois `src`
  incluem o endereço imediatamente após o bloco (`0x33460 = base + size`), que
  também é relocado.
- O código usa `add rX, pc` para alcançar tabelas de `double` em `0x305E8`
  (`0x2E26`, `0x2E16`, …). Esses valores são deslocamentos, não ponteiros: mover
  o bloco inteiro preserva ambos e nenhum patch é aplicado.
- `memcpy`/`memset` internos (`0x30050`, `0x3006C`) aparecem na tabela
  scatter e são relocados com o bit Thumb preservado.

## Ambiguidades e limites

- A varredura por palavra alinhada encontra ~850 valores dentro do intervalo do
  overlay por modelo. A maior parte é **bytes de instrução**; por isso a
  classificação só considera palavras fora de instruções decodificadas e exige
  evidência de pool, scatter, descritor ou uso dinâmico.
- 182 dos 310 ponteiros internos têm confiança `high` (estrutura de pool e
  destino alinhado) em vez de `confirmed` (uso observado como endereço). Eles
  são relocados e a validação diferencial cobre o efeito; caminhos não
  exercitados continuam sem cobertura formal.
- Um overlay não é totalmente position-independent: é uma mistura de código
  PC-relativo, pools com ponteiros absolutos ao próprio bloco e referências
  absolutas ao estado DTCM. A §8 mantém o endereço DTCM original justamente
  para não tocar nas 1.453 referências de estado.
- Cobertura dinâmica não é prova de cobertura de todos os caminhos. O manifesto
  registra `functions`, `instructions` e os sítios indiretos para auditoria.
- AMP:24 (e AMP:3/AMP:10 em certos estímulos) expõe uma limitação do tradutor
  do Unicorn, não do binário; ver
  [M015_RELOCATION_VALIDATION](M015_RELOCATION_VALIDATION.md).

## Reprodução

```sh
python -B dsp-lab/tools/analyze_relocation.py --group AMP --id 0 --dynamic \
  --out dsp-lab/reports/relocation/manifests/AMP_0.json
```

O manifesto contém base, tamanho, hash, entry points, intervalos de código e de
dados, pools, tabelas, referências com offset/valor/classe/ação/confiança/
evidência, dependências externas (referências ao estado DTCM, deslocamentos
PC-relativos, SDRAM, flash e periféricos), referências não resolvidas e ajuste
às duas estratégias de destino.
