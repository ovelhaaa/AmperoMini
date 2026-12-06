# M015 — Motor de relocação

[`relocate_overlay.py`](../tools/relocate_overlay.py) lê o payload original do
checkout, valida o SHA-256 contra o manifesto de análise, aplica apenas as
referências marcadas como `relocate` e grava um payload local e um relatório de
patches determinístico. Não existe busca-e-substituição global de endereços.

## Entrada e validação

- `--manifest` é o manifesto auditável produzido por `analyze_relocation.py`.
  `--analyze` gera um novo manifesto com instrumentação Unicorn quando não há
  um arquivo pronto.
- O relocador confere: esquema, grupo/ID, tamanho, SHA-256 do payload, base de
  origem igual à do descritor, alinhamento da nova base e capacidade da região.
- Recusa quando `unresolved_critical` não está vazio, quando um patch não é
  múltiplo de 4, quando os bytes atuais divergem do manifesto, quando a
  relocação mudaria o bit Thumb ou quando o novo ponteiro escaparia do bloco.
- Patches repetidos no mesmo offset só são aceitos se produzirem o mesmo valor.

## Transformação

Para cada referência relocável no offset `o` com valor `v`:

```
novo = v + (nova_base - base_original)
```

Como a diferença é múltipla de 4, o bit 0 (Thumb) é preservado
automaticamente; o relocador verifica isso explicitamente. Entram nessa conta:

- os três campos do descritor (`name`, `init`, `process`);
- os `src` e `helper` das tabelas scatter (incluindo `src == base + size`);
- as palavras de pool literais que apontam para dentro do bloco.

Ficam intocadas:

- referências absolutas ao estado DTCM (`0x2001B400…0x2001CC00`), porque o slot
  é preservado no H743;
- deslocamentos somados a `pc` (`add rX, pc`), porque code e tabela se movem
  juntos;
- constantes inteiras e de ponto flutuante.

## Relatório de patches

Cada patch registra `offset`, endereço original/novo, bytes originais e
modificados, valor anterior e posterior, tipo, motivo, confiança e evidência.
O relatório inclui SHA-256 do payload original e do relocado, estratégia, base,
capacidade, número de patches e o hash do manifesto. O arquivo vai para
`dsp-lab/build/reports/<grupo>_<id>_<estratégia>.patches.json`; o payload vai
para `dsp-lab/build/overlays/`. Ambos são ignorados pelo Git.

## Determinismo

A lista é ordenada por offset e não há dependência de hash aleatório, tempo ou
ordem de dicionário. Duas execuções sobre o mesmo payload e manifesto produzem
os mesmos bytes e o mesmo relatório. O teste `test_deterministic_relocation`
compara bytes e SHA-256 em execuções repetidas.

## Estratégias de destino

| Estratégia | Base | Capacidade | Região |
|---|---:|---:|---|
| `itcm` | `0x00008000` | 32 KiB (`0x00008000`) | metade superior da ITCM; metade inferior reservada a código crítico |
| `axi` | `0x24000000` | 512 KiB (`0x00080000`) | SRAM AXI (D1), executável, cacheável, alcançável por DMA |

O maior overlay tem 18.060 bytes, então ambos os slots comportam qualquer AMP.
A escolha de `0x00008000` deixa `0x00000000…0x00008000` livre para vetores
copiados, rotinas de áudio e o loader. A SRAM AXI começa no próprio base; o
firmware reserva uma janela no início do linker script.

A relocação é idêntica em forma para as duas estratégias; muda apenas o delta.
A validação diferencial roda as duas em Unicorn.

## Uso

```sh
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy axi \
  --manifest dsp-lab/reports/relocation/manifests/AMP_0.json
```

O primeiro comando imprime o caminho do payload, SHA-256, número de patches,
estratégia, base e tamanho. O firmware recebe apenas o payload local; nenhum
blob é versionado.
