# M015 — Validação diferencial da relocação

Referência A: payload original em `0x00030000`, mapa original, runtime Unicorn
da M1. Candidato B: payload relocado em ITCM (`0x00008000`) ou SRAM AXI
(`0x24000000`), estado DTCM em `0x2001B400`, mesma FPU, mesmos parâmetros,
buffers e sequência de eventos. A base original **não é mapeada** no candidato.

## Comparações

Para cada bloco: bytes de saída (bit a bit), hash da saída, estado completo do
slot DTCM (6 KiB), falha/PC/LR/registradores normalizados pela base, spans de
leitura/escrita por região normalizados pela base e, no perfil `full`, contagem
de instruções e destinos indiretos normalizados. Erro máximo absoluto e RMSE
são calculados mesmo quando a igualdade é exata (ambos zero).

Sequências: silêncio, impulso, seno em múltiplos níveis, multitom, ruído
determinístico, rampa, transições de amplitude, alteração de parâmetros,
`enable`, `bypass`, `reinit`, `reset` e processamento contínuo.

## Seis modelos prioritários

AMP:0 Tweed Lux, AMP:2 Black Twin, AMP:25 Marshell 800, AMP:36 Eddie 51,
AMP:47 Alchemy Pre, AMP:52 Acoustic Preamp 1.

| Modelo | ITCM bit a bit | AXI bit a bit | Transições | 256 blocos contínuos | Trace completo | SDRAM |
|---|---|---|---|---|---|---|
| AMP:0 | sim | sim | sim | sim | sim | sem acesso |
| AMP:2 | sim | sim | sim | sim | sim | sem acesso |
| AMP:25 | sim | sim | sim | sim | sim | sem acesso |
| AMP:36 | sim | sim | sim | sim | sim | sem acesso |
| AMP:47 | sim | sim | sim | sim | sim | sem acesso |
| AMP:52 | sim | sim | sim | sim | sim | sem acesso |

Erro máximo absoluto 0,0 e RMSE 0,0 em todos; estado DTCM idêntico após `init` e
após cada bloco; base original não mapeada; nenhuma divergência de destino
indireto no trace completo. Relatório bruto:
[`m015_priority.json`](../reports/m015_priority.json).

## 55 amplificadores convencionais

| Métrica | Resultado |
|---|---:|
| Modelos analisados | 55 |
| `RELOCATION_VALIDATED` | **55** |
| `RELOCATION_PARTIAL` | 0 |
| `UNRESOLVED_REFERENCE` | 0 |
| Patches aplicados | 791 |
| Referências críticas não resolvidas | 0 |
| Modelos com equivalência bit a bit em ITCM | 55 |
| Modelos com equivalência bit a bit em SRAM AXI | 55 |
| Modelos com falha idêntica por limitação do Unicorn | 3 (AMP:3, AMP:10, AMP:24) |
| Modelos com SDRAM não mapeada nos cenários | 55 |

Cada modelo foi executado nas duas bases, com 34 blocos na sequência padrão
(mais transições), e os seis prioritários com 256 blocos contínuos. A coluna de
limitação significa que o caminho JIT padrão do Unicorn aborta com um erro que
não ocorre em instrução única; A e B falham de forma **equivalente** e a
execução em instrução única produz equivalência bit a bit. O relatório bruto é
[`m015_amp_matrix.json`](../reports/m015_amp_matrix.json) e a matriz legível é
[M015_AMP_COMPATIBILITY_MATRIX](M015_AMP_COMPATIBILITY_MATRIX.md).

## AMP:24 Soloist 100 Crunch

O defeito da M1 se reproduz: `UC_ERR_INSN_INVALID` em `0x3126A`, instrução
`ble #0x3127C`, imediatamente após `vmrs apsr_nzcv, fpscr` em `0x31266`.

Evidências coletadas:

- Os bytes `07 DD` decodificam como `ble.n` tanto em Capstone 5.0.7 quanto em
  `arm-none-eabi-objdump` 2.36.1; não é instrução inválida.
- Em execução contínua (JIT), o Unicorn para em `0x3126A`. Em execução de uma
  instrução por vez, a mesma chamada percorre **44.386 instruções e retorna**
  com pilha balanceada.
- A falha se reproduz com um bloco mínimo que começa em `0x31238`
  (`iteee gt`), executa o slot `then` (32 bits), pula os três slots `else`,
  passa por `it le`/`pople.w` (não tomado) e chega ao branch condicional.
  Começar em `0x31246` ou `0x3124C`, ou dividir a execução em instruções, não
  falha. Ou seja, o resultado depende de como o tradutor agrupa o bloco, não do
  conteúdo do overlay.
- Não há `IT` ativo arquiteturalmente no branch; o estado é limpo após o
  `it le` de um slot. A hipótese mais forte é um erro do tradutor do QEMU
  embutido no Unicorn 2.1.4 ao avançar o estado `IT` quando um bloco contém
  instruções de 32 bits condicionais puladas.
- A e B falham no mesmo PC normalizado (`0x126A`), com os mesmos registradores
  normalizados. A relocação não altera o comportamento.
- Não havia um segundo backend Cortex-M7 instalado (QEMU system/Renode). A
  comparação possível foi entre dois decodificadores independentes (Capstone e
  GNU objdump) e dois modos do mesmo emulador (JIT contínuo e instrução única).
- Nenhuma instrução foi substituída por NOP e nenhum branch foi alterado.

Classificação: **EMULATOR_LIMITATION**, com relocação validada em instrução
única. Candidato a investigação em hardware físico e a um segundo backend
Cortex-M7. Não bloqueia a M1.5.

O mesmo mecanismo aparece em **AMP:3 Voxy 30HW Norm** e **AMP:10 Baseman
Bright**, mas o sintoma é um `pop {r4,pc}` que carrega `0` para o PC: o ajuste
condicional de pilha é mal executado pelo tradutor e o `pop` lê a palavra nula
do argumento de pilha. Em instrução única os três completam a sequência de 34
blocos e as transições com equivalência bit a bit.

## Limitações

- Equivalência bit a bit em Unicorn não é prova de equivalência no silício: o
  alvo físico tem caches, wait states e temporização diferentes.
- Caminhos internos não exercitados pelos estímulos não têm cobertura formal;
  a matriz registra a limitação e o manifesto lista as funções decodificadas.
- O modo de instrução única evita a limitação do tradutor, mas é lento e foi
  usado apenas nos modelos afetados.
- A base original ficou desmapeada no candidato em todos os testes; nenhum
  candidato acessou `0x00030000`.

## Reprodução

```sh
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py \
  --models priority --blocks 24 --long 256 --extended \
  --json dsp-lab/reports/m015_priority.json
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py \
  --models all --blocks 16 --long 256 \
  --json dsp-lab/reports/m015_amp_matrix.json
```
