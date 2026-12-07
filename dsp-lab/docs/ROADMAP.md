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

## M2 — Primeira execução física e cadeia AMP + CAB no hardware

Prioridades, em ordem:

1. **Gravar e executar** o firmware de teste sintético e depois AMP:0;
   comparar com os vetores Unicorn e validar `DIAG`/`SELFTEST`.
2. **Confirmar o clock no silício**: rev V 480 MHz/VOS0 ou rev Y 400 MHz/VOS1,
   VCO 480/400, 4/3 WS, `ACTVOS`, fallback e jitter.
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
silício.


WASM, GUI no PC, portes dos motores próprios e quatro canais USB ficam para
etapas posteriores à primeira execução física.
