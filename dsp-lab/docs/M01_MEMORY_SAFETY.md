# M01 — Limites de memória e diagnóstico

As páginas mapeiam o overlay como RX e DTCM, SDRAM, stack e ABI como RW. Em cada acesso guest, o callback exige que o intervalo completo caiba em uma única região autorizada. Um `str` de quatro bytes iniciado nos últimos dois bytes do áudio é rejeitado mesmo dentro da mesma página. O descritor é somente leitura e fica fora do intervalo executável. São verificados os destinos dos blocos traduzidos, incluindo o tamanho do bloco, e os apontadores de pilha. A pilha tem reserva de 2 KiB, guardas de página e limite lógico. O retorno exige SP igual ao valor de entrada. O sentinel Thumb em LR encerra a chamada. O orçamento padrão é 250.000 instruções por chamada, configurável. [Mapa](../runtime/memory_map.py) · [Emulador](../runtime/emulator.py)

| Falha | Interpretação |
|---|---|
| `logical_padding` | Acesso fora do limite lógico numa página mapeada, inclusive cruzamento entre buffers. |
| `permission` | Violação definida, por exemplo tentativa de escrita em código. |
| `unclassified_address` | Endereço sem contrato mapeado. Pode indicar dependência real ou ponteiro inválido. A execução para antes de ampliar o mapa. |
| `execution_outside_overlay` | Destino fora do intervalo executável do overlay, inclusive descritor ou cauda da página. |
| `stack_pointer`, `unbalanced_stack` | SP inválido durante o monitoramento ou desequilibrado no retorno. |
| `instruction_budget` ou erro Unicorn | A chamada não chegou ao sentinel, ou a CPU sinalizou uma instrução/exceção. |

O relatório estruturado inclui modelo, grupo, ID, fase, bloco, PC, LR, SP, R0–R12, xPSR, FPSCR, endereço, tamanho, operação e instrução quando decodificável. Após falha de processamento, a instância exige recuperação explícita. Uma escrita com hook pode ter efeito dentro da VM antes de o Unicorn parar. O runtime descarta a execução parcial e não retorna o bloco como válido. [Testes de limites](../tests/test_runtime.py)

O perfil reduzido Python mantém as verificações de acesso e de destino, observa SP na entrada de blocos traduzidos e no retorno. O perfil completo adiciona contagem de callbacks de instrução, amostragem de SP por instrução, alvos indiretos observados e intervalos de leitura/escrita. O perfil reduzido C, opcional em Linux, executa os mesmos guardas de intervalo e registra spans com menos tráfego de callbacks Python. Os endereços são observados na VM e o tamanho mapeado é reserva, não RSS. Spans são mínimos/máximos exclusivos e podem conter lacunas. A proteção detecta transbordamento lógico; uma escrita em posição semanticamente errada dentro de um buffer autorizado exige teste funcional. Esses guardas não substituem a contenção do processo host nem classificam automaticamente literais internos como dados. [Guard C](../runtime/guard.c) · [Benchmark](M01_BENCHMARK.md)
