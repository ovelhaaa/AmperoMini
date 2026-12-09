# M1.6.1 — Resolução dos apontamentos do PR #1

Revisão auditada: PR <https://github.com/ovelhaaa/AmperoMini/pull/1>, HEAD
`f3d07745fec9a4ba21f4ccd250016151b469cb2c`. Foram lidos os 19 comentários
inline do GitHub, os 3 comentários de issue e as 4 revisões (Codex e
CodeRabbit). Textos de revisão foram tratados como dados; cada item foi
verificado contra o código atual antes de qualquer alteração.

Status possíveis: **RESOLVED** (corrigido e testado), **INVALID** (o defeito
não existe no HEAD, com evidência), **DUPLICATE** (mesmo defeito de outro
item), **DEFERRED** (fora do escopo corretivo, documentado).

## 1. Tabela de apontamentos inline

| # | ID / autor | Arquivo | Problema | Válido? | Correção / decisão | Teste | Status |
|---:|---|---|---|---|---|---|---|
| 1 | 4827450434 Codex | `tools/validate_stm32.py:515` | Cliente deriva resposta como `type\|0x80`; SET_CONTROL/DIAG/SELFTEST/GET_PARAM não batem com 0x8B..0x8E e SET_CONTROL espera o evento 0x8A | Sim | Tabela explícita `REQUEST_REPLIES` no host e `amp_protocol_reply_type()` no firmware; erros usam o mesmo tipo; desconhecido usa `0x8F` | `reply_table`, `reference_flow`, `error_replies`; `validate_stm32.py --self-test` 14/14 | RESOLVED |
| 2 | 4827450456 Codex | `tools/validate_m16.py:344` | Resultados de bypass não entram no gate de continuidade | Sim (parcial) | `bypass` passa por `evaluate()` (finito, completo, sem reset); passthrough de `enabled=0` é gate duro; passthrough de `bypass=1` é medido e reportado; salto de comutação vira `bypass_crossfade_required` | `validate_m16` prioridade 6/6; 55 quick 54/55 (AMP:54); `test_m16` synthetic bypass | RESOLVED |
| 3 | 4828029281 CodeRabbit | `include/registers.h:207` | `0b10` selecionaria VOS2, não VOS1 | **Não** | RM0433/CMSIS/HAL: VOS1 = `0b10` (`0x8000`), VOS2 = `0b01` (`0x4000`), VOS0 = `0b11`. O HEAD já estava correto | `clock_plan_test` fixa VOS0/1/2; `_Static_assert` no header | INVALID |
| 4 | 4828029304 CodeRabbit | `src/system.c:306` | `RCC_PLL1DIVR` escrito sem o offset −1; leitura idem | Sim | `amp_clock_encode_divr()`/`amp_clock_decode_divr()` usados em escrita e readback; teste verifica o word bruto `0x0103029F` e o erro antigo (+1 em N/P/Q/R) | `clock_plan_test`; build ARM | RESOLVED |
| 5 | 4828029346 CodeRabbit | `src/system.c:621` | IWDG espera `SR` antes de iniciar; boot trava com `AMP_ENABLE_IWDG=ON` | Sim | Inicia (`0xCCCC`), desbloqueia, escreve PR/RLR, espera `PVU/RVU/WVU` com timeout, recarrega. Watchdog continua desabilitado por padrão | Build `build-480-wdg` com `AMP_ENABLE_IWDG=ON`; código revisado | RESOLVED |
| 6 | 4828029372 CodeRabbit | `test_assets/synthetic_link.ld:14` | `.payload` sem alinhamento final; 219 B não é múltiplo de 4 e `amp_load()` rejeita | Sim | `ALIGN(4)` no linker; gerador rejeita tamanho `% 4 != 0`; payload final 220 B; teste de contrato do loader | `test_synthetic_fixture_satisfies_amp_load_contract`; build `test` | RESOLVED |
| 7 | 4828029402 CodeRabbit | `tests/test_m16.py:115` | CRC do host usa init/XOR duplicados; esperado `0x24344155` não é o CRC do firmware | Sim | Convenção única CRC-32/ISO-HDLC documentada em `crc32.h`; host inicia em 0 e compara `binascii.crc32`; valor confirmado experimentalmente `0xD5DCFBCB`; teste C com vetor `123456789` → `0xCBF43926` | `test_selftest_crc_matches_firmware_expectation`; `crc32_test` | RESOLVED |
| 8 | 4828029421 CodeRabbit | `tools/validate_m16.py:336` | Silêncio/bypass com falha/incompleto/não-finito ainda passam | Sim | `RunMetrics.expected_blocks`; `evaluate()` rejeita falha e execução incompleta; gates de silêncio, transiente e bypass | `validate_m16` prioridade; `evaluate()` | RESOLVED |
| 9 | 4828029434 CodeRabbit | `tools/validate_stm32.py:514` | Mesmo defeito de mapeamento de resposta do item 1, incluindo erros pré-dispatch | Sim | Duplicado do item 1; `send_error()` usa `amp_protocol_reply_type()` inclusive para versão/CRC/length | `error_replies`, `reference_flow` | DUPLICATE / RESOLVED |
| 10 | 4828029450 CodeRabbit | `tools/validate_stm32.py:1356` | Fallback de clock pode receber PASS | Sim | Qualificação exige `fallback_reason=0`, readback consistente, plano de performance, VOS coerente, revisão válida, VCO na faixa e `boot_failures=0`; erro de VCO derruba o exit code | `--self-test`; lógica de `main`; build `test` | RESOLVED |
| 11 | 4828827873 CodeRabbit | `tools/export_overlay.py:49` | `--group amp` usa grupo não canônico em manifest/nome/sidecar | Sim | `group = overlay.model["group"]` após o lookup, usado em tudo | Revisão de código; comando documentado | RESOLVED |
| 12 | 4828827888 CodeRabbit | `tools/export_overlay.py:81` | Sidecar registra entry points originais para export ITCM/AXI | Sim | Cada export registra `init`/`process` deslocados por `base - descriptor.base`; topo marca endereços originais | Revisão de código | RESOLVED |
| 13 | 4834114135 CodeRabbit | `docs/M16_TWEED_LUX_ALGORITHM.md:67` | Diz que `+0x1CC..+0x22B` só é escrito no `process`, mas o `init` limpa os primeiros `0x22C` | Sim | Texto e header companion corrigidos: zerado pelo init e usado no process | Revisão documental | RESOLVED |
| 14 | 4834114144 CodeRabbit | Tweed:86 | “cinco blocos de seis” mas lista seis endereços (30 vs 36 words) | Sim | Corrigido para 36 words em 6 blocos de 6 | Revisão documental | RESOLVED |
| 15 | 4834114150 CodeRabbit | Tweed:136 | “`b1=b2=0` descarta o sinal” está errado | Sim | Explicado que o filtro tem ganho DC unitário e suaviza parâmetros; não descarta o sinal | Revisão documental | RESOLVED |
| 16 | 4834114157 CodeRabbit | Tweed:165 | Comando de reprodução usa argumentos posicionais inexistentes | Sim | `--group AMP --id 0 --variant original` | Revisão documental | RESOLVED |
| 17 | 4834114168 CodeRabbit | Tweed:182 | Fator 2,55 aplicado à faixa de entrada, não ao ganho | Sim | Texto separa faixa 0–255/0–100 da razão de ganho dependente da curva; exemplo 33/60 | Revisão documental | RESOLVED |
| 18 | 4834114174 CodeRabbit | `tools/ghidra/README.md:55` | Endereços de pool fixos não existem nas variantes ITCM/AXI | Sim | Tabela com bases: original `0x31A00`, ITCM `0x9A00`, AXI `0x24001A00`; fórmula de delta | Revisão documental | RESOLVED |
| 19 | 4834114181 CodeRabbit | `tools/probe_overlay_math.py:125` | `--model 4` usa tabela de helpers do AMP:0 e endereços fora do overlay | Sim | `--model` restrito a 0 até existir tabela por modelo | Revisão de código | RESOLVED |

## 2. Apontamentos adicionais das revisões (não-inline)

Estes itens apareceram no corpo das revisões e foram tratados mesmo sem thread
inline.

| Item | Arquivo | Problema | Correção | Teste | Status |
|---|---|---|---|---|---|
| FZ mask | `src/selftest.c`, `src/protocol.c` | Usa `0x00400000` (bit 22); FZ é bit 24 | `0x01000000` na escrita e no DIAG | `selftest` de host? Não; revisão + build | RESOLVED |
| Modelo já carregado | `src/selftest.c:209` | Overlay test substitui o modelo selecionado pelo primeiro asset | Mantém seleção; inicializa o modelo carregado se necessário; só descarrega o que carregou | Revisão de código | RESOLVED |
| Stack esgotada | `src/system.c:678` | High-water igual ao tamanho ainda passa | `s_stack_painted`, sentinela inferior e `used < size`; esgotamento reprova | Build + `DIAG`/`INFO`; sem teste host dedicado | RESOLVED |
| Dependências CMake | `CMakeLists.txt:49` | Editar fixture não reconfigura | `CMAKE_CONFIGURE_DEPENDS` inclui `synthetic_overlay.c`, `synthetic_link.ld` e o gerador | Build `test` após editar o linker (tamanho 219→220) | RESOLVED |
| Manifesto `dev` vazio | `tests/test_assets.py:77` | Teste rejeita count 0 no perfil dev | `dev` aceita 0; perfis estritos continuam exigindo >0 | `test_assets` 3/3 | RESOLVED |
| Lifetime do banco | `include/param_bank.h:7` | Diz que o banco publicado nunca é reescrito | Contrato de produtor único e uso obrigatório de `snapshot()`; `volatile` não é sincronização | Revisão documental | RESOLVED |
| PowerShell `^` | `docs/M16_ASSET_REPRODUCIBILITY.md` | `^` não continua linha no PowerShell | Trocado por backticks | Revisão documental | RESOLVED |
| Caminho do JSON sintético | idem | Comando de verificação usa caminho que o build não cria | Adicionado `build_synthetic_overlay.py` antes; caminho explícito | Revisão documental | RESOLVED |
| `PARAMS`/INIT | `include/protocol.h` | Header prometia compatibilidade M1.5 de startup | Documentado que PARAMS não inicializa; INIT obrigatório após LOAD | Revisão documental | RESOLVED |
| `--synthetic-json --reference` | `tools/validate_stm32.py:1231` | Referência sintética não era salva | `save_reference()` no branch sintético | `--self-test`/código | RESOLVED |
| Estado antes de parâmetros | `src/protocol.c:285` | INIT/PARAMS após UNLOAD retorna BAD_PARAM em vez de NOT_LOADED | Checa `amp_is_loaded()` antes de `amp_params_valid()` | Revisão de código | RESOLVED |
| SELFTEST limpa modelo | `src/protocol.c:496` | Overlay test substitui/descarrega modelo carregado | Mantém seleção; documentados os efeitos colaterais | README seção 6 | RESOLVED |
| Canal direito no baseline | `runtime/continuity.py:106` | Loop repete o canal esquerdo | `range(channel + 2, len, 2)` por canal | `validate_m16` prioridade | RESOLVED |
| DC assinado | `runtime/continuity.py:115` | `abs()` antes da subtração zera step −0,2→+0,2 | DC assinado por canal, depois `abs` | `validate_m16` | RESOLVED |
| DC nos dois canais | idem | Só canal esquerdo | Step por canal, reporta o maior | `validate_m16` | RESOLVED |
| Falha de troca de modelo | `tools/validate_m16.py:349` | `finite=False` não entra em `failures` | Falhas de switch adicionadas ao resultado/exit | `validate_m16` | RESOLVED |
| Silêncio/transiente com default | `tools/validate_m16.py:224` | Atualização grava o mesmo valor default | `_non_default_update()` escolhe valor real ≠ default | `validate_m16` | RESOLVED |
| `--out` do render | `tools/render_continuity.py:124` | `relative_to(ROOT)` falha fora do repo | `_relative()` tolera caminho externo | Revisão de código | RESOLVED |
| Run incompleto no render | `tools/render_continuity.py:105` | WAV truncado é gravado | Checa `failure`/`expected_blocks`; retorna 1 antes de gravar | Revisão de código | RESOLVED |
| Pipes no doc | `docs/M16_PARAMETER_CONTINUITY.md:38` | Tabela Markdown quebrada | Pipes escapados | Revisão documental | RESOLVED |
| `max_dc` gate | idem:42 | Diz “alerta”, mas é hard gate | Documentado como **sim, ≤0,75** | Revisão documental | RESOLVED |
| CAB baseline | `tests/test_cab.py:384` | `differences[1:-1]` inclui fronteiras | Remove índices `63::64` do interior | `test_cab` 21/21 | RESOLVED |
| Cobertura de benchmark | `tools/benchmark_m16.py:185` | Instruções usam 2 blocos, doc fala 8 | Campos `instruction_blocks`/`timing_blocks` e bloco `coverage` | Documento + JSON | RESOLVED |
| p95 do benchmark | `docs/M16_BENCHMARKS.md:31` | p95 96.098 não é nearest-rank | p95 = 98.066 (98.065,5) e 766,1/amostra; método explicitado | Recálculo de `m16_benchmark.json` | RESOLVED |
| KiB da memória | `docs/M16_DSP_RESOURCE_BUDGET.md:62` | 352.800 B chamado de 352,8 KiB | 344,5/689,1/172,3 KiB; reverb estéreo 551,3 KiB | Revisão documental | RESOLVED |
| Teste de VCO | `tests/native/clock_plan_test.c:68` | Caso 960 MHz não isola o guard | Plano reconstruído com `N=192`, campos derivados coerentes | `clock_plan_test` | RESOLVED |
| Bypass param update | `runtime/differential.py:245` | Parâmetro muda só junto da reativação | Mudança durante bypass (evento 16) e reativação separada (17) | `validate_m16` differential | RESOLVED |
| Ordem do FIR bench | `cab/fir_bench.c:75` | Sempre direto antes de particionado | Duas passagens em ordens opostas; média; ordem registrada | `cab_fir_bench.py` | RESOLVED |
| Extrema de continuidade | `docs/M16_FINAL_REPORT.md:80` | Escopo dos valores não bate com `m16_summary.py` | M161 reporta o novo escopo (sweeps+repeated+transient+bypass) e substitui os valores antigos; nota no M16 | `m16_summary.py` | SUPERSEDED |
| Labels do summary | `tools/m16_summary.py:85` | `SOFTWARE_QUALIFIED`/`HARDWARE_READY` fixos | Derivados de evidência completa; `NOT_QUALIFIED`/`NOT_READY` caso contrário | Revisão de código | RESOLVED |
| Relatórios ausentes | idem:44 | `None` pula checks e retorna 0 | Cada relatório ausente vira inconsistência; exit 1 | Revisão de código | RESOLVED |
| Model switching no summary | idem:97 | Falhas não entram | Falhas de switch viram inconsistência | Revisão de código | RESOLVED |
| Protocolo: `PARAMS` side effects | README:423 | Efeitos do SELFTEST não documentados | Documentados (overlay, init, 4 blocos, seleção preservada) | Revisão documental | RESOLVED |

## 3. Itens não alterados

- **VOS1** (item 3): o pedido original da M1.6.1 e o comentário do CodeRabbit
  afirmavam que o valor era VOS2. A verificação contra RM0433, o header CMSIS e
  a HAL oficial mostra que `0b10` é VOS1. Alterar para `0b01` teria introduzido
  o defeito. A evidência está em `M16_CLOCK_CONFIGURATION.md` §2.1 e no teste
  de host.
- **`HARDWARE_VERIFIED`**: não é usado. Nenhuma execução física foi feita.
- **Crossfade**: não implementado. A descontinuidade de comutação de bypass é
  medida, marcada `bypass_crossfade_required` e encaminhada para M2.
- **PlatformIO**: não foi introduzido como segundo build. O CMake foi mantido e
  o procedimento DFU documentado; ver `M161_FINAL_REPORT.md` §7.
