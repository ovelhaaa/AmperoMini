# M1.6.1 — Relatório final: prontidão de hardware, correções de revisão e suporte à placa WeAct

## 1. Escopo e classificação

Esta etapa é corretiva e de preparação da primeira execução física. Não houve
execução em hardware. A classificação permitida para o estado atual é:

- **SOFTWARE_QUALIFIED** — correções, testes host/Unicorn, builds ARM e mapas
  verificados. Há uma exceção de contrato do ABI do vendor (AMP:54, §4.2)
  documentada, não mascarada;
- **HARDWARE_READY** — o pacote de bring-up (firmware `test`, DFU, serial,
  DIAG/SELFTEST e procedimento) está pronto para o proprietário executar;
- **HARDWARE_VERIFIED** — **não** utilizado; exige execução física.

O objetivo da M2 continua sendo a qualificação nativa no silício.

## 2. Correções principais

### 2.1 Clock do STM32H743 (bloqueador)

O defeito central era a codificação dos divisores do PLL1. A implementação
anterior gravava `N/P/Q/R` como fatores diretos, mas a RM0433 define
`DIVN1/DIVP1/DIVQ1/DIVR1 = fator − 1`; a leitura também não somava 1. O plano
de 400 MHz, por exemplo, virava `N=26, P=2` e produzia 208 MHz em vez de
400 MHz.

Correções aplicadas:

- `amp_clock_encode_divr()` e `amp_clock_decode_divr()` são a única via de
  escrita/leitura; `DIVM1` continua direto (1..63).
- A comparação de `SWS` passou a usar o campo deslocado (`0x18`), não `3`.
- O perfil padrão passou a ser **HSE 25 MHz / M=5 / N=160 / P=2 → 400 MHz**,
  VOS1, com `Q=4`, `R=2`, `PLL1RGE=10` (4–8 MHz) e VCO de 800 MHz.
- O perfil de **480 MHz** é opt-in (`-DAMP_CLOCK_ALLOW_480=ON`), com
  `M=5/N=96/P=1`, VCO 480 MHz, VOS0/ODEN e revisão mínima `0x2003`.
- `AUTO` seleciona 400 MHz em todas as revisões; nunca habilita overdrive
  sozinho.
- HSE é iniciado com timeout e `HSERDY`; falha → HSI 64 MHz com
  `CLOCK_FALLBACK_HSE`.
- O fallback HSI continua disponível para diagnóstico e é rejeitado pela
  qualificação de desempenho.
- **VOS1**: o apontamento do CodeRabbit estava incorreto; `0b10` é VOS1
  (`0x8000`), conforme RM0433, CMSIS e HAL. O valor foi mantido e está fixado
  por `_Static_assert` e teste de host. Detalhes em
  [M16_CLOCK_CONFIGURATION](M16_CLOCK_CONFIGURATION.md) §2.1.
- **Latência**: em VOS1/200 MHz a tabela 17 exige 2 WS; o plano usa 3 WS
  (conservador). Em VOS0/240 MHz usa 4 WS.

A decisão de infraestrutura foi **manter o bare-metal** e corrigir os
registradores, em vez de introduzir STM32CubeH7 no firmware inteiro. A
superfície de erro era pequena e localizada; a HAL adicionaria startup,
`SystemInit`, IRQ e dependências de build sem reduzir o risco nesta etapa. O
HAL oficial foi usado como **referência de validação** (encodings e sequência de
VOS), não como dependência.

### 2.2 Protocolo serial

- Tabela explícita de requisição → resposta no firmware
  (`amp_protocol_reply_type`) e no host (`REQUEST_REPLIES`).
- `SET_CONTROL` → `0x8B`, `DIAG` → `0x8C`, `SELFTEST` → `0x8D`,
  `GET_PARAM` → `0x8E`; `0x8A` permanece exclusivo do `FAULT_EVENT`.
- Respostas de erro usam o mesmo tipo declarado, inclusive para versão, CRC,
  tamanho e comandos desconhecidos (estes usam `0x8F`).
- O cliente não deriva mais `type | 0x80`; ele consulta a tabela.
- `PARAMS` não inicializa; `INIT` após `LOAD` é obrigatório para `PROCESS`.
- `INIT`/`PARAMS` depois de `UNLOAD` retornam `NOT_LOADED`, não `BAD_PARAM`.
- `SELFTEST` preserva o modelo carregado e documenta os efeitos colaterais.
- O fluxo PING → INFO → DIAG → SELFTEST → LOAD → INIT → PROCESS → PARAMS →
  SET_CONTROL → GET_PARAM → RESET → UNLOAD é exercitado sem hardware por um
  transporte de referência que implementa a mesma tabela e o cache de
  retransmissão.

### 2.3 Fixture sintético e CRC

- `synthetic_link.ld` ganhou `ALIGN(4)` no fim de `.payload`; o payload passou
  de 219 B (rejeitado por `amp_load`) para **220 B**.
- O gerador rejeita tamanho não múltiplo de 4, valida magic/next, ponteiros
  Thumb dentro do payload, nome, SHA-256 e CRC do arquivo final.
- Foi adicionado um teste que reproduz o contrato do `amp_load()`: tamanho,
  múltiplo de 4, magic, `next`, nome, `init`/`process` e Thumb.
- A convenção CRC é **CRC-32/ISO-HDLC**: init `0xFFFFFFFF`, polinômio refletido
  `0xEDB88320`, xorout `0xFFFFFFFF`, bytes em ordem de memória. É a mesma de
  `binascii.crc32`.
- O teste antigo inicializava o acumulador com `0xFFFFFFFF` e aplicava XOR
  final, duplicando init/xorout, e esperava `0x24344155`. O valor correto do
  firmware para as 4 saídas do fixture foi confirmado experimentalmente:
  **`0xD5DCFBCB`**. O teste Python e o teste C (`crc32_test`, vetor
  `"123456789"` → `0xCBF43926`) fixam a convenção.

### 2.4 Watchdog, faults e LED

- `iwdg_init()` inicia o watchdog (`0xCCCC`) antes de escrever PR/RLR, espera
  `PVU/RVU/WVU` com timeout e recarrega; não trava mais o boot. Continua
  desabilitado por padrão.
- O handler de fault valida o ponteiro do frame (alinhamento e faixa de SRAM),
  trata frame estendido de FPU (`0x68`) e padrão (`0x20`), captura
  `frame_valid`/`frame_extended` e não desreferencia um SP corrompido.
- Fault antes da UART: padrão de LED; fault repetido: incrementa contador e
  pisca sem sobrescrever o primeiro snapshot.
- Payload de fault passou de 64 para 72 bytes; o host aceita ambos.
- LED onboard PE3 (ativo baixo): aceso no boot, apagado após o self-test,
  padrões no fault. PE3 conflita com `SAI1_SD_B`; a M3 deve revisar.

### 2.5 Continuidade, snapshots e qualificação

- `RunMetrics` ganhou `expected_blocks`; `evaluate()` rejeita execução
  incompleta, falha de runtime, não-finitos, resets e dropout.
- O baseline local de continuidade agora usa o canal correto (esquerda e
  direita) e o DC é calculado assinado por canal antes do `abs()`.
- O gate separa: `enabled=0` (passthrough direto, duro), `bypass=1` (medido;
  os overlays podem reter processamento), reset explícito, e o salto de
  comutação (marcado para crossfade).
- Os bancos duplos mantêm a publicação atômica; o contrato agora documenta
  **produtor único**, uso obrigatório de `amp_param_bank_snapshot()` e o fato
  de que `volatile` não é sincronização. O caminho de áudio continua sem
  alocação e sem reset.
- A qualificação do host exige: sem fallback, readback consistente, plano de
  400/480 MHz, VOS coerente, revisão válida, VCO 192–836 MHz, `boot_failures=0`,
  SELFTEST aprovado, DWT ativo, blocos completos, bit-exact, estado preservado
  em `PARAMS`, sem fault e stack saudável. O perfil HSI só pode ser
  `DIAGNOSTIC_ONLY`.

## 3. Matriz de build

Todos os builds usam `arm-none-eabi-gcc` 10.3.1, CMake ≥ 3.20 e Ninja.

| Perfil | Comando principal | FLASH | AXI usada | `check_map` |
|---|---|---:|---:|---|
| `test` (sintético) | `cmake ... -DAMP_ASSET_PROFILE=test` | 22.980 B | 75.832 B | PASS (10 regiões, 13 seções) |
| `priority` (6 assets) | `-DAMP_ASSET_PROFILE=priority` | 91.092 B | 75.832 B | PASS |
| `test` + 480 MHz + IWDG | `-DAMP_CLOCK_ALLOW_480=ON -DAMP_ENABLE_IWDG=ON` | 23.316 B | 75.832 B | PASS |

O build `priority` usa os seis payloads locais (AMP 0,2,25,36,47,52) já
presentes no checkout; nada proprietário foi publicado. O build `test` não usa
nenhum byte da Hotone.

## 4. Testes executados

Ambiente local: Windows 11, Python 3.14, GCC host (MinGW) e ARM GCC 10.3.1.
Comandos:

```powershell
$env:PATH="C:\Users\devx\AppData\Roaming\Python\Python314\Scripts;$env:PATH"
$env:CC='gcc'
$env:AMPERO_LAB_TEST_NATIVE='1'
$env:AMPERO_LAB_TEST_FIRMWARE='1'
$env:AMPERO_LAB_ZIG='python-zig'
python -B -m unittest discover -s dsp-lab/tests -v
```

Resultado: **71 testes, 71 aprovados, 0 falhas, 0 skips** (após instalar
`ziglang==0.15.2` e usar `CC=gcc`; o CI instala `requirements-reference.txt`).

Cobertura relevante:

- M0/M1/M1.5/M1.6: catálogo, inventário, PoC Zig, runtime Unicorn,
  relocação, CAB, wave, manifesto, assets.
- Clock: plano HSE 400/480/HSI, seleção AUTO/480/forçado, revisão gated,
  ausência de HSE, codificação/decodificação `PLL1DIVR`, `PLL1RGE`,
  `PLL1VCOSEL`, `SWS`, VOS oficial, VCO 960 MHz, latência, `HCLK` e divisores.
- CRC: vetor conhecido, incremental, split em todos os pontos, zeros, e
  paridade Python/C.
- Protocolo: tabela de respostas, fluxo completo, erros por tipo, fault event
  0x8A, retransmissão por sequência/tipo/CRC, layouts.
- Fixture: 220 B, múltiplo de 4, descritor, ponteiros, SHA/CRC, contrato do
  loader.
- Continuidade prioritária (6 modelos): **6/6** no gate completo; os 55 em modo
  quick: **54/55**, com a exceção AMP:54 documentada.
- O teste AMP:4 de caminho longo continua passando.
- `validate_stm32.py --self-test`: **14/14**.
- Mapas: `build`, `build-test`, `build-480-wdg` — **PASS**.
- Build ARM: `-Wall -Wextra`, sem warnings novos.

### 4.1 Continuidade prioritária

`validate_m16.py --models priority --mode continuity`:

| Modelo | Continuidade | Bypass switch | Disable switch | Passthrough `enabled=0` |
|---|---:|---:|---:|---:|
| AMP:0 | PASS | 0,0006 | 0,1808 | 0,0 |
| AMP:2 | PASS | 0,0008 | 0,1382 | 0,0 |
| AMP:25 | PASS | 0,0031 | 0,0759 | 0,0 |
| AMP:36 | PASS | 0,0072 | 0,1820 | 0,0 |
| AMP:47 | PASS | 0,0086 | 0,0642 | 0,0 |
| AMP:52 | PASS | 0,0019 | 0,0939 | 0,0 |

Avisos registrados: o bypass de efeito avança o estado em todos os seis
(modelos podem continuar processando parte da cadeia); a comutação de
`enabled` tem descontinuidade de 0,06–0,18 e precisa de crossfade na M2.
O comportamento não é tratado como musicalmente aceitável; é medido e
encaminhado.

### 4.2 Continuidade dos 55 (modo quick, quatro shards)

A suíte corrigida foi executada para os 55 modelos em modo quick, dividida em
quatro shards paralelos e agregada em
`reports/m161_continuity_all_quick.json`:

- **55 modelos cobertos, 54 aprovados, 1 falha**;
- **AMP:54 “Match 30 Clean”**: `module disable passthrough error 0.1626`.
  O modelo não devolve o sinal intacto com `enabled=0`, embora continue finito,
  completo e sem reset. É uma exceção de contrato do ABI do vendor, registrada
  para a M2; não foi escondida nem teve o golden ajustado.
- Nenhuma execução incompleta, NaN/Inf ou reset de estado foi aceito.
- 3 modelos usaram step do Unicorn (limitação do emulador, não do binário).

O valor de ~4,20 citado na M1.6 para o AMP:4 **não foi reproduzido** pela
métrica corrigida (o AMP:4 não está na lista prioritária; uma execução quick
mede salto de bypass ≈0,003 e descontinuidade de disable ≈0,10). A explicação
mais provável é que o valor antigo vinha do baseline de canal/DC defeituoso ou
de outro sinal. A exigência de crossfade permanece registrada; nenhum golden
foi ajustado para esconder o valor antigo.

## 5. CI

O workflow `.github/workflows/dsp-lab.yml` foi atualizado para:

- rodar o job `firmware` em push/PR (não apenas `workflow_dispatch`);
- gerar os seis payloads prioritários localmente;
- compilar `priority`;
- compilar `test` (sem assets proprietários);
- compilar `480 MHz + IWDG` (opt-in);
- verificar os três mapas;
- rodar os testes nativos de clock/CRC/param-bank e o `--self-test` do
  protocolo;
- rodar a referência sintética offline.

O CI remoto foi executado no commit `c23fbce`:

- run **48341704762**: `tests` **success**, `firmware` **success**,
  `extended` skipped (manual, por desenho);
- run **48341680679** (duplicata do mesmo push/PR): `tests` success;
  `firmware` ficou preso no `apt-get update` do runner (infraestrutura),
  não em um passo do projeto. A execução 48341704762 é a evidência completa.

O job `extended` continua manual e não é usado como prova de build. Nenhum
artifact com payload proprietário é publicado.

## 6. O que mudou no suporte à placa

O relatório detalhado está em
[M161_LAIKA_BOARD_REUSE](M161_LAIKA_BOARD_REUSE.md). Resumo:

- Reutilizados com adaptação: HSE 25 MHz/400 MHz, LDO/VOS1, estratégia de MPU
  D2 non-cacheable, pinout SAI1 e receita DMA (documentação M3), HSI48/USB,
  LED, DFU.
- Apenas consultados: HAL clock, linker, descritores, DaisySP.
- Corrigidos/não copiados: comentário 480 vs código 400, dupla configuração de
  clock, MPU de 32 KiB para 288 KiB de D2, CRS ausente, PLL3 não exato,
  DMAMUX1 ausente, `DISCARD` de libc, PE3 × SAI1_SD_B.
- Mantidos do Ampero: bare-metal, mapa de memória, loader, protocolo, bancos,
  assets, CMake, testes.

## 7. PlatformIO e DFU

O PlatformIO não foi introduzido como segundo build. Motivo: o framework
`stm32cube` do PlatformIO fornece startup/`SystemInit`/HAL que duplicariam a
camada bare-metal e o linker do Ampero; sem uma placa física e sem tempo para
validar um `framework = cmsis` customizado, um segundo build seria uma
implementação divergente. O CMake permanece a referência. O procedimento DFU
está em [M161_FIRST_POWER_ON](M161_FIRST_POWER_ON.md); o binário é
`dsp-lab/targets/stm32h743/build-test/firmware.bin`.

## 8. Limitações restantes

1. **Nenhuma execução física.** Clock, PLL, VOS, flash WS, SAI e USB não foram
   medidos no silício.
2. **480 MHz** compila e é revision-gated, mas não foi validado em placa.
3. **Continuidade completa**: 55/55 cobertos em quick, 54/55 aprovados; a
   exceção AMP:54 (`enabled=0` não é passthrough direto) é um achado real do
   ABI do vendor, documentado para M2. A prioridade 6/6 passou no gate completo.
4. **Bypass/crossfade**: a comutação tem descontinuidade; o crossfade é M2.
5. **PlatformIO** não foi entregue; DFU via CMake está documentado.
6. **SAI/DMA e USB Audio** não foram implementados; só a preparação M3/M5.
7. **IRs proprietários** não são redistribuídos; o teste físico usa o perfil
   `test` primeiro.
8. **PE3** (LED) conflita com `SAI1_SD_B`; resolver antes do RX da M3.

## 9. Próximos passos (M2)

1. Executar a Fase A do procedimento com o firmware `test`.
2. Confirmar no `DIAG`: HSE, 400 MHz, VOS1, VCO 800 MHz, `fallback_reason=0`,
   DWT, stack.
3. Executar Fase B (DSP sintético, CRC, parâmetros, reset).
4. Só então a Fase C (Tweed Lux) e a Fase D (prioritários).
5. Medir ciclos DWT reais (mín/mediana/p95/p99/máx) e ocupação; não converter
   instruções do Unicorn em ciclos do M7.
6. Implementar crossfade de bypass e, depois, SAI/DMA 44,1 kHz e USB Audio.
