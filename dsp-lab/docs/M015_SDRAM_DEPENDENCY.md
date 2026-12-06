# M015 — Independência da SDRAM

A M1 não observou acesso à SDRAM nos caminhos exercitados. A M1.5 repete o
teste com a janela SDRAM do AMP (`0x81FC0000`, 256 KiB) **deliberadamente não
mapeada** e amplia os estímulos. Nenhum modelo convencional precisou da janela.

## Método

Para cada AMP:0…AMP:54, o payload relocado em ITCM é executado com
`sdram=False` nos cenários:

| Cenário | Estímulo | Blocos |
|---|---|---:|
| `amplitudes` | silêncio e seno 431 Hz em 0,004 / 0,05 / 0,35 / 0,70 / 0,97 | 6 por modelo |
| `parameters` | cada knob no mínimo e no máximo, mantendo os demais defaults | ~12 por modelo |
| `continuous` | ruído determinístico encadeado | 32 por modelo |

Total: **2.645 blocos** executados sem a janela SDRAM. Se um cenário falha, ele
é repetido com a janela **habilitada** apenas para diagnosticar dependência; a
região não é habilitada preventivamente. Falhas com `instruction_budget` são
repetidas com 1.000.000 de instruções antes da classificação. Falhas que
persistem com e sem SDRAM e que passam em modo de instrução única são
marcadas como limitação do emulador, não como dependência.

A ferramenta é [`sdram_independence.py`](../tools/sdram_independence.py); o
relatório bruto é [`m015_sdram.json`](../reports/m015_sdram.json).

## Resultado

| Classificação | Modelos |
|---|---:|
| `executed_without_sdram` | **55 / 55** |
| `sdram_dependent` | 0 |
| `conditional_dependency` | 0 |
| `fails_independently_of_sdram` | 0 |
| `not_determined` | 0 |

Nenhum acesso à janela `0x81FC0000` foi registrado; nenhuma falha desapareceu
ao mapear a SDRAM. Os 55 amplificadores convencionais são candidatos à execução
exclusiva em RAM interna no que diz respeito a este critério.

## Ressalvas registradas

- **AMP:3, AMP:10, AMP:24**: o cenário `continuous` (e, no AMP:24, também
  `amplitudes`/`parameters`) expõe a limitação do tradutor do Unicorn descrita
  em [M015_RELOCATION_VALIDATION](M015_RELOCATION_VALIDATION.md). Com execução
  em instrução única os três passam sem SDRAM. Não é dependência de memória.
- **AMP:4 Jazz Clean**: um cenário de parâmetros extremos excedeu 250.000
  instruções em um bloco; com 1.000.000 concluiu sem falha e sem SDRAM. O
  limite de orçamento é do laboratório, não do modelo.
- A janela SDRAM do AMP existe no layout original (256 KiB) e continua
  reservada no mapa do H743 por segurança, mas não é necessária para os AMP
  convencionais. Os IDs AMP:55…AMP:59 são Sound Clone e usam `0x81FC0000`
  explicitamente; ficam fora do escopo desta etapa.
- O teste cobre os cenários listados. Um caminho não exercitado pode acessar
  SDRAM; a classificação é "sem SDRAM nos cenários testados", não uma prova
  para todo caminho interno.

## Reprodução

```sh
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/sdram_independence.py --models all
```

Em Windows, o guard nativo compila um DLL local em `dsp-lab/build/native_guard`
quando `AMPERO_LAB_NATIVE_GUARD=1`; sem ele o mesmo teste roda com o guard
Python e leva mais tempo.
