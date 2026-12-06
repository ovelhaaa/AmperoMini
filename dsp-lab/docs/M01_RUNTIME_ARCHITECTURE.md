# M01 — Runtime DSP

```mermaid
flowchart LR
  A["Array ADSP original + catálogo M00"] --> B["Store: checksum, descritores, SHA-256"]
  B --> C["Instance: overlay + VM Cortex-M7"]
  D["WAV / parâmetros / automação"] --> E["Chain: blocos de 64 frames LR"]
  E --> C
  C --> F["WAV / hashes / diagnósticos"]
```

`Store` reutiliza o parser de M0. No primeiro acesso a cada raiz, decodifica o array inteiro, valida tamanho, checksum, tag e entry points e compara seu SHA-256 ao catálogo. O índice e o payload imutável ficam em cache no processo. `Overlay` referencia uma fatia do payload com `memoryview`. A VM recebe os bytes do modelo escolhido na base ITCM original. Os slots Sound Clone têm ABI de init diferente e são rejeitados pelo carregador comum. [Store](../runtime/overlay.py) · [ABI M00](M00_ALGORITHM_ABI.md)

`Instance` possui sua própria VM, buffers, registradores e estado DTCM/SDRAM. Configura Cortex-M7 Thumb M-class com CP10/CP11 e FPSCR inicial explícito (zero por padrão). A primitiva M0 e as sondas de FP64 e DSP continuam nos testes. Em `process`, R0–R3 carregam áudio, contagem de escalares, knobs e bypass. Os três argumentos restantes vão para SP alinhado a 8 bytes. O overlay modifica o buffer de áudio in-place. O host carrega e lê 512 bytes a cada chamada. O estado e o FPSCR do guest persistem entre chamadas. [Instance](../runtime/instance.py) · [Emulador](../runtime/emulator.py)

| Operação | Semântica |
|---|---|
| `init` | Chama o init original uma vez sobre a VM recém-criada. |
| `process` / `process_bytes` | Mantém estado e chama a entrada original com 64 frames estéreo de 128 escalares. |
| `update` | Atualiza controles no guest entre blocos. Escreve 15 knobs `uint16`, enable, bypass e tempo. O vetor externo parte de zero na VM nova e permanece residente. |
| `reinit` | Chama init de novo preservando as regiões residentes. Aproxima a reaplicação de preset do firmware. |
| `reset` | Cria uma VM limpa, preserva a configuração do host, zera o contador e chama init. É uma convenção explícita do laboratório. |
| `change_model` | Recria VM e defaults para outro modelo. Exige init explícito e perde o estado anterior. |
| `destroy` | Libera a referência à VM e encerra a instância. |

`Chain` mantém uma lista ordenada de estágios. O modo experimental NR → AMP entrega ao canal ímpar do NR uma cópia do canal par da entrada, conforme o despacho MainDSP observado. Modelos isolados recebem o estéreo fornecido. Cada estágio retém seu estado. A cadeia permite adicionar outras implementações que consumam e retornem um bloco float32. A prova de cadeia executada termina em AMP devido ao bloqueio do CAB. [Chain](../runtime/signal_chain.py) · [CAB](M01_CAB_INTEGRATION.md)
