# M015 — Relatório final

## Resultado

A M1.5 estabeleceu a viabilidade técnica da relocação dos algoritmos AMP
originais para o STM32H743VIT6, com evidência reproduzível:

- **55/55 amplificadores convencionais** (AMP:0…AMP:54) analisados e
  **relocados** para ITCM (`0x00008000`) e SRAM AXI (`0x24000000`);
- **55/55 com equivalência bit a bit** frente ao overlay original no Unicorn
  (3 modelos exigem execução em instrução única por uma limitação do tradutor
  do Unicorn; A e B falham de forma equivalente no modo JIT);
- **791 patches auditáveis**, 0 referências críticas não resolvidas;
- **55/55 sem a janela SDRAM** nos cenários testados;
- estado DTCM preservado em `0x2001B400` (6 KiB) e base original não mapeada no
  candidato;
- CAB corrigido experimentalmente, convolução validada contra referência
  direta e alternativa portátil;
- cadeia AMP + CAB renderizada offline e determinística;
- firmware mínimo STM32H743 compilado, com loader, protocolo serial, DWT e
  diagnóstico de falhas;
- mapa de memória, ABI, benchmark, validação física e arquitetura da pedaleira
  documentados.

Nada foi executado em hardware físico.

## Modelos

| Frente | Quantidade |
|---|---:|
| AMP convencionais analisados | 55 |
| AMP relocados (ITCM e AXI) | 55 |
| Equivalência bit a bit nas duas bases | 55 |
| Prioritários com 256 blocos contínuos, transições e trace completo | 6 |
| Referências críticas não resolvidas | 0 |
| Patches totais | 791 |
| Patches por modelo | 10–20 |
| Modelos com SDRAM não mapeada | 55 |
| Modelos com falha equivalente por limitação do Unicorn | 3 (AMP:3, AMP:10, AMP:24) |

A matriz completa está em
[M015_AMP_COMPATIBILITY_MATRIX](M015_AMP_COMPATIBILITY_MATRIX.md) e os dados
brutos em [`m015_amp_matrix.json`](../reports/m015_amp_matrix.json). Cobertura:
1.795 blocos por estratégia na sequência padrão, 1.536 blocos contínuos nos
prioritários e 102 blocos em instrução única nos três modelos afetados, além das
transições de parâmetros, `enable`, `bypass`, `reset` e `reinit`.

## Referências e patches

| Classe | Ocorrências | Ação |
|---|---:|---|
| descritor (`name`, `init`, `process`) | 165 | relocar |
| tabela *scatter* (`src`, `helper`) | 316 | relocar |
| ponteiro interno em pool literal | 310 | relocar |
| ponteiro ao estado DTCM | 1.453 | preservar |
| deslocamento PC-relativo | 277 | preservar |
| constante FP | 7.896 | preservar |
| constante inteira | 638 | preservar |

Não há pares `MOVW`/`MOVT` nos 55 overlays. Os detalhes e o exemplo do Tweed Lux
estão em [M015_RELOCATION_ANALYSIS](M015_RELOCATION_ANALYSIS.md); o motor e o
formato do manifesto em [M015_RELOCATION_ENGINE](M015_RELOCATION_ENGINE.md).

## Divergências e ambiguidades

- Nenhuma divergência numérica entre original e relocado nos caminhos
  exercitados. Erro máximo absoluto e RMSE iguais a zero.
- Nenhuma referência crítica não resolvida nos manifestos.
- **AMP:24 Soloist 100 Crunch** reproduz `UC_ERR_INSN_INVALID` em `0x3126A`;
  dois decodificadores independentes confirmam que a instrução é válida. Em
  instrução única a mesma chamada percorre 44.386 instruções e retorna; o
  resultado depende do agrupamento de blocos do tradutor do Unicorn 2.1.4.
  Nenhuma instrução foi substituída e nenhum branch foi alterado. Classificado
  como limitação do emulador, com relocação validada em instrução única.
- **AMP:3** e **AMP:10** exibem o mesmo mecanismo em outro sintoma (um
  `pop {r4,pc}` lê a palavra nula do argumento de pilha). Também passam em
  instrução única.
- Caminhos internos não exercitados não têm cobertura formal; o manifesto lista
  funções, instruções e sítios indiretos para auditoria.

## SDRAM

Nenhum AMP convencional precisou da janela `0x81FC0000` nos cenários testados.
Detalhes em [M015_SDRAM_DEPENDENCY](M015_SDRAM_DEPENDENCY.md). Os IDs 55–59 são
Sound Clone, usam a janela explicitamente e ficaram fora do escopo.

## CAB

- Violação de contagem complexa reproduzida com o objeto CMSIS original
  (`0x21001400`), e corrigida por patch separado (256 → 128 amostras
  complexas).
- Caminho desativado com índice fora do bloco corrigido por segundo patch.
- 32 buffers com canais/página de guarda; quatro variantes testadas.
- 60 IRs de fábrica: erro máximo absoluto máximo 1,39e-8 contra convolução
  direta, todos finitos, L/R idênticos.
- Escala Q23 validada (1 LSB, erro relativo 4,0e-8).
- Alternativa portátil independente: 43.284 bytes de estado, 1.024 taps,
  blocos de 64, FFT de 128, sem alocação, erro máximo 1,54e-8.
- Renderizações de referência (AMP isolado, CAB isolado, AMP + CAB,
  NR + AMP + CAB, CAB portátil) determinísticas em [`m015_render.json`](../reports/m015_render.json).

O CAB corrigido **não** é apresentado como reprodução bit a bit do gabinete
comercial. Detalhes em [M015_CAB_CORRECTION](M015_CAB_CORRECTION.md).

## Firmware STM32H743

Projeto em [`dsp-lab/targets/stm32h743`](../targets/stm32h743/README.md):
startup, clocks, FPU, MPU, linker script, caches, loader, reserva DTCM, buffers
de teste, chamada por ponteiro, DWT, UART, protocolo versionado e handlers de
falha. Compila com `arm-none-eabi-gcc` e CMake/Ninja; o `.map` confirma
`.amp_state` em `0x2001B400` (6 KiB), `.stack` em `0x2001E000` e o overlay em
`0x00008000`, com asserts de não sobreposição.

Tamanhos observados do build local: `text` 79.684 B, `data` 16 B, `bss`
83.088 B, `firmware.elf` 206.108 B, `firmware.bin` 79.700 B. O `check_map`
passa com 10 regiões e 14 seções; `.amp_state` em `0x2001B400 + 0x1800`,
`.overlay_window` em `0x00008000 + 0x8000`, `.stack` em `0x2001E000 + 0x2000`.
São dados de compilação, não de execução. O autoteste do protocolo
(`validate_stm32.py --self-test`) passa em 9 verificações, incluindo CRC,
enquadramento, ressincronização, layouts de resposta, loopback e um vetor de
referência do Unicorn.

**Nenhuma gravação ou execução física foi realizada.**

## CI e testes

- 54 testes locais passam (`python -B -m unittest discover -s dsp-lab/tests`),
  incluindo 19 de CAB, 12 de relocação e a verificação do mapa do linker
  (esta última habilitada por `AMPERO_LAB_TEST_FIRMWARE=1` depois do build).
- Os testes M0/M1 continuam passando. Duas correções de portabilidade foram
  necessárias: normalização de separadores de caminho no catálogo e leitura
  UTF-8 do golden Markdown; o teste do bloqueio do CAB foi atualizado porque a
  M1.5 abre esse caminho por desenho.
- O workflow `.github/workflows/dsp-lab.yml` mantém o job rápido e o estendido;
  nenhum artifact com payload é publicado. O job hospedado não foi executado
  nesta sessão.

## Limitações

- Nenhuma execução física; compatibilidade elétrica, ABI no silício, caches,
  wait states e ciclos reais não foram medidos.
- Equivalência bit a bit no Unicorn não prova equivalência sonora no hardware.
- Três modelos dependem de execução em instrução única por uma limitação do
  tradutor do Unicorn; a causa raiz no QEMU embutido não foi corrigida.
- Caminhos internos não exercitados permanecem sem cobertura formal.
- O firmware usa apenas RAM interna e não implementa ADC/DAC/SAI/USB.
- No firmware, `PARAMS` re-inicializa o modelo e zera o estado. A atualização de
  parâmetros com preservação de estado, como no runtime Unicorn, ainda precisa
  ser implementada antes de comparar automação de parâmetros no hardware.
- O CAB corrigido é uma variante experimental; a FFT de referência não é
  bit-idêntica à CMSIS do fabricante.
- A licença Source Available Non-Commercial da Hotone permanece em análise.

## Comandos exatos

```sh
# dependências
python -m pip install -r dsp-lab/requirements.txt

# análise, relocação e validação
python -B dsp-lab/tools/analyze_relocation.py --group AMP --id 0 --dynamic \
  --out dsp-lab/reports/relocation/manifests/AMP_0.json
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy axi --analyze
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py \
  --models priority --blocks 24 --long 256 --extended \
  --json dsp-lab/reports/m015_priority.json
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py \
  --models all --blocks 16 --long 256 \
  --json dsp-lab/reports/m015_amp_matrix.json
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/sdram_independence.py --models all

# CAB e renderização
python -B dsp-lab/tools/cab_build.py
python -B dsp-lab/tools/cab_report.py
python -B -m unittest dsp-lab.tests.test_cab -v
python -B dsp-lab/tools/render_reference.py --input dsp-lab/build/guitar_di.wav

# firmware
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja
cmake --build dsp-lab/targets/stm32h743/build
python -B dsp-lab/tools/validate_stm32.py --self-test
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0

# testes
AMPERO_LAB_NATIVE_GUARD=1 python -B -m unittest discover -s dsp-lab/tests -v
```

Em Windows, `AMPERO_LAB_NATIVE_GUARD=1` compila um DLL local; sem ele o guard
Python funciona, mais lento. O WAV de entrada é gerado localmente (o repositório
não contém áudio).

## Níveis de evidência

| Nível | O que foi feito |
|---|---|
| Análise estática | Capstone + estrutura de pools/scatter em 55 overlays |
| Execução original emulada | Unicorn 2.1.4, base `0x30000`, 55 modelos |
| Execução relocada emulada | Unicorn, ITCM `0x8000` e AXI `0x24000000`, 55 modelos |
| Compilação para hardware | firmware ARM compilado, `.map` e autoteste de protocolo |
| Execução física real | **não realizada** |

## Recomendação para a M2

Priorizar, nesta ordem: (1) gravar e executar AMP:0 no H743, comparando bit a
bit com os vetores Unicorn e capturando falhas; (2) confirmar ABI, FPSCR e
alinhamento no silício; (3) medir ciclos reais e ocupação; (4) repetir os seis
prioritários e depois os 55; (5) levar o CAB ao hardware; (6) integrar SAI/DAC
e só então USB Audio. A meta estratégica é a primeira cadeia AMP + CAB nativa,
com equivalência verificável e ciclos medidos, antes de expandir efeitos ou
interface gráfica.
