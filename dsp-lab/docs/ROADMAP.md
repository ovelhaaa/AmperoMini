# Roadmap

## M0 — Auditoria e viabilidade (concluída)

Pacote `ADSP_Algor.c` validado (1.969.244 bytes, SHA-256
`14f04b6c…`), catálogo de 317 seleções, 248 overlays, ABI e mapa de memória
documentados, PoC Unicorn do Smart Gate e do Tweed Lux. [Relatórios](M00_REPOSITORY_AUDIT.md).

## M1 — Runtime, renderização e estabilidade (concluída)

Renderizador WAV determinístico, 55 AMP inicializados, 54 executados, seis
modelos por 30 s, parâmetros em tempo de execução, guardas de memória, CAB
bloqueado por violação de limites, AMP:24 com falha de instrução.
[Relatório](M01_FINAL_REPORT.md).

## M1.5 — Portabilidade nativa e relocação (esta etapa)

**Meta.** Provar que os overlays AMP originais podem executar fora de
`0x00030000`, com estado DTCM preservado, equivalência numérica com o Unicorn e
base para a primeira execução no STM32H743.

Resultados:

- analisador de relocação estático + dinâmico e relocador determinístico;
- 55 AMP convencionais analisados, 791 patches, zero referências críticas não
  resolvidas;
- 55/55 com equivalência bit a bit em ITCM e SRAM AXI (3 com execução em
  instrução única devido a uma limitação do tradutor do Unicorn);
- seis prioritários com 256 blocos contínuos, transições e trace completo;
- 55/55 sem a janela SDRAM nos cenários testados;
- AMP:24 diagnosticado como limitação do emulador, não do binário;
- CAB com correção experimental, testes de limites, convolução validada contra
  referência direta e alternativa portátil;
- cadeia AMP + CAB renderizada offline;
- firmware mínimo STM32H743 compilável, loader, protocolo serial, DWT e
  diagnóstico de falhas;
- mapa de memória, ABI, dependência de SDRAM e arquitetura da pedaleira
  documentados.

Limitações: nenhuma execução física; cobertura de caminhos não exercitados;
FPSCR/ABI a confirmar no silício; CAB corrigido não é reprodução bit a bit do
firmware comercial. [Relatório final](M015_FINAL_REPORT.md).

## M1.6 — Runtime hardening e validação DSP (concluída em software)

**Status:** `SOFTWARE_QUALIFIED` / `HARDWARE_READY` (sem execução física).

Resultados:

- clock do H743 corrigido: PLL1 com VCO de 480 MHz (não 960 MHz), plano
  conservador de 400 MHz para revisão Y/desconhecida, fallback HSI e leitura de
  volta por registradores;
- `amp_set_params()` deixou de reinicializar o modelo: bancos duplos de
  parâmetros/controle, snapshot por bloco e API de controle (enable/bypass/
  tempo/metadados/diagnóstico);
- `PARAMS` do protocolo virou live update; `RESET` é o reset explícito;
  `DIAG`, `SELFTEST`, `SET_CONTROL` e `GET_PARAM` adicionados;
- validação diferencial M1.6: 55/55 modelos, silêncio, impulsos, senos,
  multitons, sweep, transientes, amplitudes, parâmetros repetidos, bypass,
  reset, troca de modelo e detecção de NaN/Inf;
- continuidade: 55/55 nos gates duros; caminho longo do AMP:4 (≈255k
  instruções/bloco) descoberto e documentado;
- `indirect_targets_equal` corrigido; a M1.5 relatava falsos negativos;
- CAB: histórico FIR, fronteira de bloco, bypass, troca de IR e benchmark FIR
  direto × particionado; default mantido;
- assets: perfis `complete`/`priority`/`local`/`dev`/`test`, fixture sintético,
  manifestos com SHA-256 e falha explícita para conjunto incompleto;
- memória: mapa detalhado, stack high-water, scratch DTCM, estado CAB no AXI;
- firmware de qualificação: DIAG, SELFTEST, watchdog opcional, captura de
  falhas e procedimento de bancada;
- documentação e relatório final.

Limitações: sem execução física; clocks/ciclos/ABI no silício pendentes; 3
modelos dependem de step no Unicorn; CAB comercial não reproduzido; 48 kHz não
validado. [Relatório final](M16_FINAL_REPORT.md).

## M1.6.1 — Correções de revisão e prontidão de hardware (concluída em software)

**Status:** `SOFTWARE_QUALIFIED` / `HARDWARE_READY`; sem `HARDWARE_VERIFIED`.

Resultados:

- clock HSE 25 MHz/400 MHz como padrão; 480 MHz opt-in e revision-gated;
  `PLL1DIVR` codificado/decodificado com −1, `SWS` corrigido, VOS1 confirmado
  contra a documentação oficial, HSE/HSI fallback e testes de registradores;
- protocolo com tabela explícita de requisição/resposta, erros consistentes,
  `0x8A` reservado ao fault e fluxo completo validado por transporte de
  referência;
- fixture sintético com 220 B (múltiplo de 4), contrato do loader testado;
- CRC-32/ISO-HDLC unificado; valor do firmware `0xD5DCFBCB` confirmado e
  comparado em C e Python;
- watchdog iniciado na ordem correta, fault handler robusto, LED de
  diagnóstico;
- continuidade com gates de execução incompleta, não-finitos, reset, bypass e
  estado; prioridade 6/6;
- qualificação do host rejeita fallback, clock inconsistente, SELFTEST/DWT/
  stack/estado inválidos;
- relatório de reaproveitamento do Laika-Daisy e procedimento de primeira
  execução física no Windows;
- builds `test`, `priority`, `480+IWDG` e três mapas aprovados.

Limitações: sem execução física; 480 não validado no silício; continuidade
55/55 não reexecutada sob a nova métrica nesta sessão (prioridade 6/6);
crossfade de bypass fica para M2; PlatformIO não entregue (CMake + DFU).
[Relatório final](M161_FINAL_REPORT.md) ·
[Revisões](M161_REVIEW_RESOLUTION.md) ·
[Laika](M161_LAIKA_BOARD_REUSE.md) ·
[Primeira execução](M161_FIRST_POWER_ON.md).

## M2 — Primeira execução física e cadeia AMP + CAB no hardware

Prioridades, em ordem:

1. **Gravar e executar** o firmware de teste sintético e depois AMP:0;
   comparar com os vetores Unicorn e validar `DIAG`/`SELFTEST`.
2. **Confirmar o clock no silício**: 400 MHz/VOS1 por padrão; 480 MHz/VOS0
   apenas se a revisão e o plano forem comprovados, com 4 WS e `ACTVOS`.
   Medir jitter e validar o fallback.
3. **Medir ciclos reais** de `init`/`process`/`PARAMS` com DWT, incluindo o
   caminho longo do AMP:4; p95/p99 e ocupação.
4. **Repetir os 6 prioritários e os 55** no hardware; publicar a matriz com
   ciclos medidos.
5. **CAB no hardware**: IR própria, latência, limites, CMSIS-DSP FIR ×
   particionado; decidir o default com dados.
6. **Áudio**: SAI/DAC/ADC externos, DMA, buffers em SRAM acessível, coerência de
   cache, primeiro sinal contínuo; depois USB Audio UAC2.
7. **Cadeia completa** delay/reverb com orçamento medido; arenas e telemetria.
8. **Controlador** ESP32-S3 (UI, ADC, encoders, MIDI) fora do caminho crítico.

Critérios de saída da M2: AMP original executando nativamente com equivalência
verificável e ciclos medidos; cadeia AMP + CAB estável; nenhum caminho crítico
dependente de SDRAM; orçamento de delay/reverb demonstrado com números do
silício; crossfade de bypass implementado.

## M3 — SAI/DMA, ADC/DAC e cadeia de áudio

- SAI1 Block A master TX + Block B slave RX síncrono; PLL3Q para 44,1 kHz.
- PCM1808 (ADC) e PCM5102/PCM5100 (DAC), MCLK 256·fs, BCLK 64·fs, frame de
  64 bits, blocos de 64 frames.
- float32 interno, PCM24/PCM32 com saturação nas fronteiras.
- DMA circular com meio-buffer, sem processamento no ISR.
- pinout de RX a confirmar (PE3/LED é candidato e conflita).

## M4 — Efeitos, IR e memória

- Arenas de delay/reverb fornecidas pelo host, sem heap no caminho crítico.
- D2/AXI com coerência de cache e MPU por buffer.
- Cadeia completa com orçamento medido no silício.

## M5 — USB Audio Class 2.0

- HSI48 + CRS, PHY FS, PA11/PA12, descritores AC/AS novos.
- 2×2, 44,1 kHz, PCM24, reamping, monitoramento, feedback assíncrono e
  buffers de sincronização.
- TinyUSB do Laika é referência de integração, não implementação de UAC2.



WASM, GUI no PC, portes dos motores próprios e quatro canais USB ficam para
etapas posteriores à primeira execução física.
