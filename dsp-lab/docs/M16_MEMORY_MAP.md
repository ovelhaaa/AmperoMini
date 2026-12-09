# M1.6 — Mapa de memória e qualificação de recursos

> **M1.6.1:** o mapa foi preservado. As seções `NOLOAD`
> (`.overlay_window`, `.amp_state`, `.fault_stack`, `.dtcm_scratch`, `.stack`)
> continuam sem carga pelo startup; o loader zera o estado AMP, o overlay é
> copiado em tempo de execução, a pilha é pintada e o fault stack é usado só no
> handler. A MPU cobre os 288 KiB de D2 (256 KiB + 32 KiB), não apenas 32 KiB.
> Não há heap. Builds verificados: `test` (22.980 B FLASH), `priority`
> (91.092 B FLASH) e `480+IWDG` (23.316 B); todos passam `check_map`.

## 1. Mapa do link (build `priority`, 6 assets)

Valores extraídos do ELF/mapa do build local. Não são medições de silício.

| Região | Base | Tamanho | Uso na M1.6.1 |
|---|---:|---:|---|
| FLASH | `0x08000000` | 2 MiB | vetores, `.text`, `.rodata`, payloads dos assets, `.data` LMA |
| ITCM_LOW | `0x00000000` | 32 KiB | livre (self-test usa 256 B) |
| ITCM_OVERLAY | `0x00008000` | 32 KiB | `.overlay_window` NOLOAD; payload relocado em execução |
| DTCM_LOW | `0x20000000` | 109 KiB | `.fault_stack` 4 KiB no início |
| AMP_STATE | `0x2001B400` | 6 KiB | `.amp_state` NOLOAD; endereço ABI preservado |
| DTCM_MID | `0x2001CC00` | 5 KiB | `.dtcm_scratch` 4 KiB (self-test) |
| STACK | `0x2001E000` | 8 KiB | pilha principal MSP |
| AXI SRAM | `0x24000000` | 512 KiB | `.data`, `.bss`, buffers de protocolo, estado do CAB sintético |
| D2 SRAM | `0x30000000` | 288 KiB | declarada, não usada |
| D3 SRAM | `0x38000000` | 64 KiB | declarada, não usada |
| QSPI externo | — | 8 MiB na placa | **não usado** (flash QSPI, não RAM) |
| RAM externa | — | — | **não existe** na WeAct MiniSTM32H7xx (sem SDRAM) |

Seções observadas (build priority):

```text
.text             0x08000298  0x015ABC   ~88 KiB (inclui os 6 payloads embutidos)
.data             0x24000000  0x000010
.bss              0x24000010  0x012818   ~74 KiB
.overlay_window   0x00008000  0x008000   32 KiB NOLOAD
.amp_state        0x2001B400  0x001800   6 KiB NOLOAD
.fault_stack      0x20000000  0x001000   4 KiB NOLOAD
.dtcm_scratch     0x2001CC00  0x001000   4 KiB NOLOAD
.stack            0x2001E000  0x002000   8 KiB NOLOAD
```

Símbolos grandes relevantes:

| Símbolo | Região | Bytes | Papel |
|---|---|---:|---|
| `amp_overlay_window` | ITCM | 32.768 | buffer de execução do overlay |
| `amp_state` | DTCM | 6.144 | estado do modelo (ABI) |
| `main_stack` | DTCM | 8.192 | pilha principal |
| `fault_stack` | DTCM | 4.096 | pilha do handler de falhas |
| `dtcm_scratch` | DTCM | 4.096 | teste de memória |
| `s_cab_state` | AXI | 43.284 | estado do cabinet portátil (self-test) |
| `s_process_reply` | AXI | 4.136 | resposta de PROCESS (8 blocos) |
| `s_rx` / `s_tx` / `s_last_frame` | AXI | 8.212 cada | protocolo serial |
| payloads AMP | FLASH | ~78 KiB | 6 assets prioritários; perfil completo ~642 KiB |

## 2. Pilha, heap e pior caso

- **Heap**: não existe. O firmware é `-nostdlib` e não chama `malloc`; o
  `DIAG.heap_bytes` reporta 0.
- **Pilha**: 8 KiB em DTCM, pintada no boot (`0xC0DEC0DE`), com margem de 256 B
  para os frames ativos do reset. `INFO`/`DIAG` reportam o high-water.
  O emulador mediu 192–208 B de uso de pilha do overlay nos modelos
  prioritários; o pior caso real no silício ainda não foi medido.
- **Troca de modelo**: o payload é copiado para a mesma janela ITCM de 32 KiB;
  não há segunda cópia em RAM. O espaço de assets fica em flash. O pior caso de
  RAM durante a troca é o mesmo do estado normal + frames de chamada; não há
  alocação proporcional ao tamanho do payload.
- **Alinhamento**: o estado em `0x2001B400` é 8-byte aligned; a janela ITCM em
  `0x8000`; os buffers de protocolo têm `aligned(8)`.

## 3. Permissões, caches e DMA

- ITCM/DTCM: normal non-cacheable pela MPU; AXI: write-back write-allocate,
  não-shareable; D2/D3: non-cacheable. Flash: write-through, RO.
- A janela ITCM é executável. O loader copia, limpa D-cache (no-op no ITCM),
  invalida I-cache e executa `DSB`/`ISB` antes da primeira chamada.
- **Não há DMA nesta firmware.** Para o futuro SAI/I2S:
  - buffers de áudio DMA devem ficar em SRAM acessível por DMA (D2/D3 ou AXI),
    **nunca** em DTCM/ITCM;
  - se o buffer estiver em AXI (cacheable), o CPU deve limpar/invalidar as
    linhas antes/depois do DMA; a MPU deve marcar a região como non-cacheable ou
    o código deve fazer manutenção por linha;
  - o estado do modelo em DTCM não é acessível por DMA, o que é desejável.
- A janela de overlay em ITCM não é alterada enquanto um modelo está em
  execução; a troca ocorre entre blocos e invalida o I-cache.

## 4. Instrumentação adicionada

- `stack_init_instrumentation`, `stack_high_water_bytes`,
  `stack_free_bytes`, `stack_instrumentation_ok` (`system.c`).
- `DIAG` expõe `stack_size`, `stack_high_water`, `stack_free`, `stack_ok`,
  gerações de parâmetros/controle, CRC do estado, ciclos de init/process/update,
  contagem de assets, modelo carregado e flags de clock.
- `check_map.py` valida `.dtcm_scratch`, `.amp_state`, `.overlay_window`,
  `.stack`, `.fault_stack`, sobreposições e símbolos.
- O firmware compila com `-Wall -Wextra` sem warnings no build local.

## 5. Limitações

- O mapa acima é de **compilação**, não de execução física. O consumo real de
  pilha, a coerência de cache com DMA e o comportamento do MPU no silício não
  foram medidos.
- O perfil `complete` (55 assets) aumenta o flash para ~700 KiB; o mapa de RAM
  não muda. O número exato depende dos payloads locais.
- A placa WeAct MiniSTM32H7xx tem 8 MiB QSPI flash e 8 MiB SPI flash, mas
  **não tem SDRAM/RAM externa** segundo o repositório oficial da placa; nada
  externo é usado nesta firmware.
