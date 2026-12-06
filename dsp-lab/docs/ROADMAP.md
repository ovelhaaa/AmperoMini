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

## M2 — Primeira execução física e cadeia AMP + CAB no hardware

Prioridades, em ordem:

1. **Gravar e executar** o firmware em um STM32H743VIT6, carregar AMP:0,
   reproduzir os vetores Unicorn e comparar bit a bit. Capturar falhas com
   PC/LR/SP/CFSR.
2. **Confirmar a ABI** no silício: alinhamento de pilha, FPSCR, registradores
   VFP, bit Thumb, retorno.
3. **Medir ciclos reais** de `init` e `process` com DWT, ocupação por bloco,
   p95/p99 e efeito de ITCM × SRAM AXI/caches. Meta de engenharia: cadeia
   completa abaixo de 70–75 % do orçamento.
4. **Repetir os seis prioritários** no hardware e depois os 55; publicar a
   matriz com ciclos medidos.
5. **CAB no hardware**: IR de fábrica e IR próprio, latência de impulso,
   limites e custo.
6. **Integrar áudio**: SAI/DAC/ADC externos, buffers DMA, primeiro sinal
   contínuo; depois USB Audio UAC2 e reamping.
7. **Abrir a arquitetura** para delay/reverb próprios com a interface comum,
   arenas e telemetria.
8. **Controlador** ESP32-P4/S3 e interface gráfica fora do caminho crítico.

Critérios de saída da M2: um AMP original executando nativamente com
equivalência numérica verificável e ciclos medidos; cadeia AMP + CAB audível e
estável; nenhum caminho crítico dependente de SDRAM externa.

WASM, GUI no PC, portes dos motores próprios e quatro canais USB ficam para
etapas posteriores à primeira execução física.
