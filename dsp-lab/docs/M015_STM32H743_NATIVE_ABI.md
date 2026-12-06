# M015 — ABI nativa no STM32H743

Contrato dos overlays ARM no Cortex-M7 (ARMv7E-M, Thumb-2, FPv5-D16,
AAPCS32). A mesma assinatura já era usada pelo runtime Unicorn da M1.

## Assinaturas

```c
typedef void (*amp_init_fn)(volatile uint16_t *knob, uint16_t *tap_tempo);

typedef void (*amp_process_fn)(float *audio, uint16_t scalars,
                               volatile uint16_t *knob, uint8_t *bypass,
                               uint8_t *enable, uint16_t *tap_tempo,
                               uint16_t *ext_param);
```

| Chamada | R0 | R1 | R2 | R3 | [SP] | [SP+4] | [SP+8] |
|---|---|---|---|---|---|---|---|
| `init` | knobs | tempo | — | — | — | — | — |
| `process` | áudio | 128 escalares | knobs | bypass | enable | tempo | extParam |

- `process` recebe **64 frames estéreo = 128 floats intercalados** no mesmo
  buffer, modificado *in place*.
- `init` e `process` retornam `void`.
- Os ponteiros de função no descritor têm o bit Thumb (valor ímpar). O
  relocador preserva esse bit.
- A pilha deve estar alinhada a 8 bytes na fronteira da chamada.
- `r4…r11`, `SP` e `LR` são callee-saved; `s16…s31`/`d8…d15` também. `s0…s15`,
  `d0…d7`, `r0…r3`, `r12` e `LR` são caller-saved.
- `FPSCR` não é preservado pelo ABI. O runtime Unicorn inicia com `FPSCR = 0` e
  mantém o valor entre chamadas; o firmware experimental zera `FPSCR` antes de
  cada `init` e de cada `process`. Os bits de status acumulam mas não alteram o
  resultado aritmético, e os bits de controle são zero nas duas configurações.
  A diferença é registrada; a comparação Unicorn × hardware deve confirmar que
  ela não muda a saída.

## Adaptador de 64 frames

O firmware expõe:

```c
bool amp_process(float *interleaved_audio, uint16_t frames);
```

e converte explicitamente `frames == 64` para a chamada original com
`scalars == 128`. Não há conversão de formato: o buffer já é `float32` LR
intercalado. O adaptador valida `frames == 64`, o alinhamento do buffer e a
disponibilidade do modelo antes de chamar.

## Chamada a partir de C

A chamada é feita por um typedef exato, não por `void*`:

```c
static amp_process_fn process_entry;

bool amp_process(float *audio, uint16_t frames)
{
    if (!ready || frames != 64) return false;
    if (((uintptr_t)audio & 3u) != 0u) return false;
    process_entry(audio, 128u, knobs, &bypass, &enable, &tempo, ext);
    return true;
}
```

O compilador ARM gera a passagem correta dos três argumentos de pilha e o
alinhamento de 8 bytes. O bit Thumb é aplicado pelo `blx` gerado a partir do
ponteiro ímpar. O firmware verifica no `LOAD` que `init & 1` e `process & 1`
são 1 e que os dois caem dentro do payload carregado.

## Verificação

O firmware experimental inclui um autoteste de ABI antes de executar um modelo:

1. `SP % 8 == 0` na entrada da chamada;
2. `r4…r11` e `d8…d15` guardados/restaurados em uma chamada de teste;
3. retorno por `bx lr` com `SP` igual ao de entrada;
4. bit Thumb dos dois entry points;
5. `FPSCR` lido antes/depois e registrado (não presumido).

O runtime Unicorn já verifica o equilíbrio de pilha em cada chamada
(`unbalanced_stack`) e o alinhamento de `SP` a 4 bytes; o firmware usa 8 bytes
na fronteira, como o ABI exige.

## Limitações

- O overlay foi gerado por outro compilador (ARMCC/Keil) e não há símbolos de
  depuração. O contrato acima é inferido do código e reproduzido pelo Unicorn;
  a primeira execução física deve confirmar `FPSCR`, alinhamento e preservação
  dos registros VFP.
- Não há garantia de que caminhos não exercitados respeitem o ABI. O teste
  físico deve começar pelos seis modelos prioritários e comparar com os vetores
  Unicorn.
