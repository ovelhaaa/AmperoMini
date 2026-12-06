# M015 — Validação física (preparação)

O firmware experimental está em
[`dsp-lab/targets/stm32h743`](../targets/stm32h743/README.md). Ele compila para
o STM32H743VIT6, carrega um overlay relocado localmente na ITCM e executa
`init`/`process` pela ABI original. **Nada foi gravado ou executado em hardware
nesta etapa.** Os passos abaixo são para o usuário executar.

## O que o firmware faz

1. Inicializa clocks (480 MHz quando a revisão permitir; fallback seguro),
   FPU, MPU, caches, DWT e USART1 (PA9/PA10, 115200 8N1).
2. Recebe comandos por um protocolo versionado.
3. Valida o payload relocado (tamanho, SHA-256, CRC-32, descritor, entry points,
   alinhamento) e o copia para `0x00008000` na ITCM.
4. Zera o slot DTCM `0x2001B400…0x2001CC00`.
5. Chama `init` e `process` por ponteiro de função, com 64 frames estéreo
   convertidos explicitamente em 128 escalares.
6. Mede ciclos com `DWT_CYCCNT` e devolve a saída `float32` e o CRC-32.
7. Captura HardFault, MemManage, BusFault e UsageFault com PC, LR, SP, xPSR,
   CFSR, HFSR, MMFAR, BFAR, modelo ativo e fase.

Não há ADC, DAC, SAI, USB Audio nem processamento de áudio físico nesta etapa.

## Protocolo serial

Frame little-endian, cabeçalho de 20 bytes:

| Offset | Campo |
|---:|---|
| 0 | `u32` magic `0x314D5041` ("AMP1") |
| 4 | `u8` versão (1) |
| 5 | `u8` tipo |
| 6 | `u8` status (0 no pedido) |
| 7 | `u8` flags |
| 8 | `u32` sequência |
| 12 | `u16` tamanho do payload |
| 14 | `u16` reservado |
| 16 | `u32` CRC-32 sobre os 16 primeiros bytes + payload |
| 20 | payload |

| Pedido | Resposta | Conteúdo |
|---|---|---|
| `PING` | `0x81` | uptime, versão |
| `INFO` | `0x82` | clock, build, asset set, modelo, base/tamanho do slot, estatísticas DWT, estado de falha |
| `LOAD` | `0x83` | modelo, tamanho, CRC, SHA-256, init/process, patches |
| `INIT` | `0x84` | 15 knobs + tempo; devolve ciclos e endereço do estado |
| `PARAMS` | `0x86` | atualiza knobs sem `init` |
| `PROCESS` | `0x85` | 1–8 blocos de 512 bytes; devolve amostras + CRC + ciclos |
| `RESET` | `0x87` | recria a VM/estado |
| `UNLOAD` | `0x88` | libera o modelo |
| `GET_FAULT` | `0x89` | registro de falha |

Códigos de erro: comando desconhecido, tamanho inválido, modelo desconhecido,
payload inválido, não carregado, não pronto, CRC, ocupado, falha, timeout,
versão, interno. O receptor tem timeout de 2 s e ressincroniza pelo magic +
CRC.

## Vetores e comparação

Os vetores de referência são os mesmos blocos determinísticos do runtime
Unicorn (`dsp-lab/runtime/differential.py`). O fluxo:

1. Gerar os payloads relocados locais:
   `python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze`
   (repetir para 2, 25, 36, 47 e 52).
2. Gerar os assets do firmware (script local, com verificação de hash):
   `python -B dsp-lab/tools/prepare_firmware_assets.py --models priority`.
3. Compilar:
   ```powershell
   cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja `
     "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake"
   cmake --build dsp-lab/targets/stm32h743/build
   ```
4. Gravar com ST-LINK/SWD (comandos no README do alvo).
5. Rodar
   `python -B dsp-lab/tools/validate_stm32.py --amp 0 --blocks 8 --reference dsp-lab/targets/stm32h743/build/reference_AMP_0.json`
   para gerar a referência offline e depois
   `python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0 --blocks 8 --reference ...`
   para comparar.
6. Comparar bit a bit; divergências são reportadas com bloco, amostra, valor de
   referência e valor do hardware.

O allow-list do firmware é gerado a partir dos manifestos locais; por padrão
contém os seis prioritários. Nenhum payload é versionado.

## O que ainda NÃO está validado

- Execução física, ciclos reais, caches, wait states e contenção.
- ABI no silício (alinhamento de pilha, FPSCR, registradores VFP).
- Comportamento dos overlays em SRAM AXI no hardware.
- Integração de áudio (ADC/DAC/SAI/USB).
- Qualquer alegação de fidelidade sonora ao equipamento.

## Critério de aceite físico

O primeiro teste deve carregar AMP:0 Tweed Lux, executar os vetores padrão e
comparar bit a bit com o Unicorn. Se houver divergência, o firmware devolve o
ponto exato e o registrador de falha; o teste não deve ser repetido com
tolerância até que a causa seja identificada. Só depois medir ciclos e repetir
com os outros cinco prioritários.
