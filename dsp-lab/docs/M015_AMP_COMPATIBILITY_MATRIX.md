# M015 — Matriz de compatibilidade dos 55 amplificadores

Cada linha resume o manifesto, os patches aplicados, a execução original em Unicorn, as duas execuções relocadas (ITCM `0x8000` e SRAM AXI `0x24000000`), a equivalência bit a bit, o uso observado de DTCM/pilha, dependências externas, SDRAM e a classificação final.

`Bit-exact` = `sim` quando a sequência padrão e as transições foram idênticas nas duas bases; `passo` quando o caminho JIT padrão do Unicorn aborta por uma limitação do tradutor e a equivalência foi obtida em instrução única (A e B falham de forma equivalente no modo JIT).

| ID | Modelo | Bytes | Refs abs. | Patches | Não resolv. | Original | ITCM | AXI | Bit-exact | DTCM B | Pilha B | Deps. DTCM | SDRAM | Classe |
|---:|---|---:|---:|---:|---:|---|---|---|---|---:|---:|---:|---|---|
| 0 | Tweed Lux | 13408 | 12 | 12 | 0 | OK | OK | OK | sim | 475 | 192 | 24 | sem acesso | RELOCATION_VALIDATED |
| 1 | Baseman Norm | 16620 | 16 | 16 | 0 | OK | OK | OK | sim | 559 | 176 | 22 | sem acesso | RELOCATION_VALIDATED |
| 2 | Black Twin | 12096 | 14 | 14 | 0 | OK | OK | OK | sim | 591 | 168 | 17 | sem acesso | RELOCATION_VALIDATED |
| 3 | Voxy 30HW Norm | 16016 | 14 | 14 | 0 | falha | passo | passo | passo | 651 | 176 | 30 | sem acesso | RELOCATION_VALIDATED |
| 4 | Jazz Clean | 7496 | 11 | 11 | 0 | OK | OK | OK | sim | 200 | 288 | 11 | sem acesso | RELOCATION_VALIDATED |
| 5 | Emperor Clean | 9612 | 20 | 20 | 0 | OK | OK | OK | sim | 483 | 224 | 13 | sem acesso | RELOCATION_VALIDATED |
| 6 | Superstar Clean | 13504 | 16 | 16 | 0 | OK | OK | OK | sim | 595 | 168 | 20 | sem acesso | RELOCATION_VALIDATED |
| 7 | Glacian Clean | 16344 | 14 | 14 | 0 | OK | OK | OK | sim | 771 | 176 | 27 | sem acesso | RELOCATION_VALIDATED |
| 8 | Tweed Prince | 4688 | 10 | 10 | 0 | OK | OK | OK | sim | 611 | 152 | 26 | sem acesso | RELOCATION_VALIDATED |
| 9 | Black Prince | 8424 | 14 | 14 | 0 | OK | OK | OK | sim | 983 | 128 | 40 | sem acesso | RELOCATION_VALIDATED |
| 10 | Baseman Bright | 16612 | 16 | 16 | 0 | falha | passo | passo | passo | 559 | 176 | 23 | sem acesso | RELOCATION_VALIDATED |
| 11 | Voxy 30HW TB | 17520 | 14 | 14 | 0 | OK | OK | OK | sim | 787 | 192 | 34 | sem acesso | RELOCATION_VALIDATED |
| 12 | Emperor Drive | 9652 | 20 | 20 | 0 | OK | OK | OK | sim | 483 | 224 | 13 | sem acesso | RELOCATION_VALIDATED |
| 13 | Superstar Drive | 15264 | 20 | 20 | 0 | OK | OK | OK | sim | 488 | 176 | 18 | sem acesso | RELOCATION_VALIDATED |
| 14 | Marshell 45 | 11300 | 14 | 14 | 0 | OK | OK | OK | sim | 895 | 240 | 32 | sem acesso | RELOCATION_VALIDATED |
| 15 | Marshell 45+ | 11856 | 14 | 14 | 0 | OK | OK | OK | sim | 971 | 216 | 39 | sem acesso | RELOCATION_VALIDATED |
| 16 | Marshell 45 Jump | 12396 | 14 | 14 | 0 | OK | OK | OK | sim | 1055 | 240 | 33 | sem acesso | RELOCATION_VALIDATED |
| 17 | Marshell 50 | 11560 | 14 | 14 | 0 | OK | OK | OK | sim | 939 | 240 | 34 | sem acesso | RELOCATION_VALIDATED |
| 18 | Marshell 50+ | 11776 | 14 | 14 | 0 | OK | OK | OK | sim | 1003 | 216 | 36 | sem acesso | RELOCATION_VALIDATED |
| 19 | Marshell 50 Jump | 12860 | 14 | 14 | 0 | OK | OK | OK | sim | 1175 | 240 | 45 | sem acesso | RELOCATION_VALIDATED |
| 20 | Hot Kitty Drive | 10988 | 17 | 17 | 0 | OK | OK | OK | sim | 839 | 160 | 23 | sem acesso | RELOCATION_VALIDATED |
| 21 | Messe IIC+ 1 | 12436 | 16 | 16 | 0 | OK | OK | OK | sim | 727 | 168 | 30 | sem acesso | RELOCATION_VALIDATED |
| 22 | Messe IIC+ 2 | 12472 | 16 | 16 | 0 | OK | OK | OK | sim | 727 | 144 | 30 | sem acesso | RELOCATION_VALIDATED |
| 23 | Messe IIC+ 3 | 12508 | 16 | 16 | 0 | OK | OK | OK | sim | 727 | 144 | 30 | sem acesso | RELOCATION_VALIDATED |
| 24 | Soloist 100 Crunch | 11580 | 16 | 16 | 0 | falha | passo | passo | passo | 523 | 144 | 16 | sem acesso | RELOCATION_VALIDATED |
| 25 | Marshell 800 | 9584 | 12 | 12 | 0 | OK | OK | OK | sim | 543 | 208 | 20 | sem acesso | RELOCATION_VALIDATED |
| 26 | Fryman B1 | 12908 | 16 | 16 | 0 | OK | OK | OK | sim | 851 | 176 | 29 | sem acesso | RELOCATION_VALIDATED |
| 27 | Fryman B2 | 12896 | 16 | 16 | 0 | OK | OK | OK | sim | 851 | 176 | 25 | sem acesso | RELOCATION_VALIDATED |
| 28 | Glacian Drive | 18060 | 16 | 16 | 0 | OK | OK | OK | sim | 751 | 176 | 27 | sem acesso | RELOCATION_VALIDATED |
| 29 | Marshell 900 | 7808 | 15 | 15 | 0 | OK | OK | OK | sim | 459 | 224 | 12 | sem acesso | RELOCATION_VALIDATED |
| 30 | Dizzle VH B | 11984 | 14 | 14 | 0 | OK | OK | OK | sim | 895 | 176 | 34 | sem acesso | RELOCATION_VALIDATED |
| 31 | Dizzle VH S | 11760 | 14 | 14 | 0 | OK | OK | OK | sim | 771 | 152 | 27 | sem acesso | RELOCATION_VALIDATED |
| 32 | Engle Saga 1 | 10692 | 12 | 12 | 0 | OK | OK | OK | sim | 671 | 200 | 25 | sem acesso | RELOCATION_VALIDATED |
| 33 | Engle Saga 2 | 10724 | 12 | 12 | 0 | OK | OK | OK | sim | 671 | 200 | 25 | sem acesso | RELOCATION_VALIDATED |
| 34 | Fryman HB | 12916 | 16 | 16 | 0 | OK | OK | OK | sim | 851 | 200 | 29 | sem acesso | RELOCATION_VALIDATED |
| 35 | Fryman HB+ | 12908 | 16 | 16 | 0 | OK | OK | OK | sim | 851 | 200 | 25 | sem acesso | RELOCATION_VALIDATED |
| 36 | Eddie 51 | 12056 | 14 | 14 | 0 | OK | OK | OK | sim | 699 | 176 | 26 | sem acesso | RELOCATION_VALIDATED |
| 37 | Soloist 100 Lead | 12388 | 16 | 16 | 0 | OK | OK | OK | sim | 759 | 176 | 27 | sem acesso | RELOCATION_VALIDATED |
| 38 | Messe IV Lead 1 | 11640 | 14 | 14 | 0 | OK | OK | OK | sim | 827 | 160 | 34 | sem acesso | RELOCATION_VALIDATED |
| 39 | Messe IV Lead 2 | 11592 | 14 | 14 | 0 | OK | OK | OK | sim | 827 | 160 | 34 | sem acesso | RELOCATION_VALIDATED |
| 40 | Messe IV Lead 3 | 11632 | 14 | 14 | 0 | OK | OK | OK | sim | 827 | 160 | 35 | sem acesso | RELOCATION_VALIDATED |
| 41 | Tangerine R100 | 6072 | 13 | 13 | 0 | OK | OK | OK | sim | 431 | 160 | 13 | sem acesso | RELOCATION_VALIDATED |
| 42 | Rector Dual V | 11708 | 14 | 14 | 0 | OK | OK | OK | sim | 883 | 176 | 33 | sem acesso | RELOCATION_VALIDATED |
| 43 | Rector Dual M | 11624 | 14 | 14 | 0 | OK | OK | OK | sim | 883 | 200 | 33 | sem acesso | RELOCATION_VALIDATED |
| 44 | Dizzle VH+ B | 11980 | 14 | 14 | 0 | OK | OK | OK | sim | 895 | 168 | 34 | sem acesso | RELOCATION_VALIDATED |
| 45 | Dizzle VH+ S | 11788 | 14 | 14 | 0 | OK | OK | OK | sim | 771 | 152 | 27 | sem acesso | RELOCATION_VALIDATED |
| 46 | Boger XT Red M | 12272 | 14 | 14 | 0 | OK | OK | OK | sim | 907 | 192 | 33 | sem acesso | RELOCATION_VALIDATED |
| 47 | Alchemy Pre | 4848 | 11 | 11 | 0 | OK | OK | OK | sim | 368 | 80 | 12 | sem acesso | RELOCATION_VALIDATED |
| 48 | Ampage Classic | 14084 | 13 | 13 | 0 | OK | OK | OK | sim | 352 | 320 | 15 | sem acesso | RELOCATION_VALIDATED |
| 49 | Ampage Flip | 4652 | 10 | 10 | 0 | OK | OK | OK | sim | 383 | 184 | 11 | sem acesso | RELOCATION_VALIDATED |
| 50 | Voxy Bass | 4512 | 11 | 11 | 0 | OK | OK | OK | sim | 176 | 152 | 10 | sem acesso | RELOCATION_VALIDATED |
| 51 | Messe Bass 400 | 7216 | 14 | 14 | 0 | OK | OK | OK | sim | 675 | 152 | 23 | sem acesso | RELOCATION_VALIDATED |
| 52 | Acoustic Preamp 1 | 15028 | 15 | 15 | 0 | OK | OK | OK | sim | 252 | 184 | 16 | sem acesso | RELOCATION_VALIDATED |
| 53 | Acoustic Preamp 2 | 15012 | 15 | 15 | 0 | OK | OK | OK | sim | 252 | 184 | 16 | sem acesso | RELOCATION_VALIDATED |
| 54 | Match 30 Clean | 10292 | 12 | 12 | 0 | OK | OK | OK | sim | 1323 | 180 | 77 | sem acesso | RELOCATION_VALIDATED |

## Totais

- 55 modelos analisados, 55 `RELOCATION_VALIDATED`.
- 791 patches no total (10 a 20 por modelo).
- 0 referências críticas não resolvidas e 0 ponteiros externos a SDRAM/flash/periféricos.
- 55 modelos executados sem a janela SDRAM nos cenários testados.
- Nenhuma base original (`0x00030000`) mapeada no candidato.

Fonte: [`m015_amp_matrix.json`](../reports/m015_amp_matrix.json). Uso de DTCM e pilha é o span observado, não a capacidade máxima comprovada.
