# M1.6 — Endurecimento do runtime e controle em tempo real

## 1. Ciclo de vida explícito

| Operação | Estado DTCM | Entrada `init` | Uso |
|---|---|---|---|
| Construção (`Instance`, `amp_load`) | zerado no `load` | não | criar/selecionar modelo |
| `amp_init` / `init` | **zerado** | sim | primeira execução |
| Troca de modelo (`change_model`/`amp_load`) | **zerado** | não (até `init`) | modelo diferente |
| `amp_set_params` | **preservado** | **não** | controle musical contínuo |
| `amp_set_control` | **preservado** | não | enable/bypass/tempo |
| `amp_reset` / `Instance.reset` | **zerado** | sim | reset explícito |
| `Instance.reinit` | preservado | sim | reexecutar `init` sem limpar (semântica separada) |
| Mudança de sample rate | não suportada | — | ABI recuperada é 44,1 kHz |
| `amp_unload` | zerado | não | liberar seleção |

A M1.5 tratava `PARAMS` como “init” (reset). A M1.6 separa os caminhos: uma
mudança de parâmetro publica um snapshot; não reconstrói o motor.

## 2. Bancos de parâmetros e controle

Implementação em
[`include/param_bank.h`](../targets/stm32h743/include/param_bank.h) e
[`src/param_bank.c`](../targets/stm32h743/src/param_bank.c), sem alocação e sem
dependência de hardware (testável no host).

- Dois bancos de 15 palavras (`uint16_t`) e um índice `active` de 32 bits.
- O produtor escreve o banco **inativo**, executa `DMB` e publica o índice com
  um único store alinhado; depois incrementa a geração.
- O consumidor de áudio copia o banco ativo para uma cópia local de 15 palavras
  com **PRIMASK salvo/restaurado** por ~30 ciclos. Assim, mesmo que o controle
  publique várias vezes durante um bloco, o overlay lê uma cópia coerente.
- `enable`, `bypass` e `tempo` usam o mesmo esquema (banco duplo de
  `amp_control_value`), e o bloco também tira um snapshot único.
- O overlay nunca vê ponteiros para memória que o produtor possa reescrever.

O custo de `amp_set_params` é uma cópia de 30 bytes + barreiras; o custo do
snapshot no áudio é uma cópia de 30 bytes com interrupções mascaradas por um
intervalo limitado. Não há laço dependente de entrada, `malloc`, log ou I/O.

## 3. API do motor

### Firmware (C)

```c
bool amp_load(uint16_t model_id);        /* seleciona e valida o payload */
bool amp_init(const uint16_t *params);   /* zera estado + init */
bool amp_set_params(const uint16_t *params); /* publica, NÃO reinicializa */
void amp_set_control(uint8_t enable, uint8_t bypass, uint16_t tempo);
bool amp_reset(void);                    /* zera estado + init */
void amp_unload(void);

bool amp_asset_info(uint16_t model_id, amp_asset_info_t *info);
bool amp_parameter_meta(uint16_t model_id, uint16_t index,
                        amp_param_info_t *info);
uint32_t amp_last_init_cycles(void);
uint32_t amp_last_process_cycles(void);
uint32_t amp_last_update_cycles(void);
uint32_t amp_param_generation(void);
uint32_t amp_control_generation(void);
uint32_t amp_state_crc32(void);          /* diagnóstico de reset */
```

`amp_params_valid()` valida os 15 valores contra o domínio do modelo
(`max` absoluto; `Sync` usa o maior domínio). Valores fora do domínio são
rejeitados com `BAD_PARAM` em vez de produzir estado indefinido.

### Runtime Python (validação)

`runtime.Instance` expõe `update(raw=..., friendly=..., enabled=...,
bypass=..., tempo=...)`, `reset()`, `reinit()`, `change_model()`, além de
`model`, `values`, `machine.stats()`. O `Store` fornece os metadados do
catálogo. As mesmas convenções são usadas pelo renderizador e pelos testes.

### Protocolo serial (STM32H743)

| Comando | Payload | Efeito |
|---|---|---|
| `PARAMS` (0x06) | 15×u16 + tempo | **live update**, preserva estado; resposta `update_cycles, state_base` |
| `SET_CONTROL` (0x0A) | `u8 enable, u8 bypass, u16 tempo` | publica controle |
| `DIAG` (0x0B) | vazio | 256 bytes: revisão, PLL, VCO, VOS, stack, memória, gerações, CRC do estado |
| `SELFTEST` (0x0C) | vazio ou `u32 groups` | testes on-target (128 bytes) |
| `GET_PARAM` (0x0D) | `u16 model, u8 index` | nome, máximo, default |
| `RESET` (0x07) | vazio | reset completo explícito |

`INIT` e `PARAMS` mantêm o mesmo layout de 32 bytes para compatibilidade com
clientes M1.5, mas `PARAMS` mudou de semântica (documentado no README e em
`protocol.h`). O `INFO` existente não mudou de layout.

## 4. Segurança em tempo real

- Nenhuma alocação dinâmica no caminho de áudio: o firmware não tem heap; o
  estado do cabinet synthetic é estático; `s_audio` e buffers do protocolo são
  estáticos.
- Nenhuma operação bloqueante no callback: o overlay é chamado diretamente; o
  snapshot usa só cópia e barreiras. `DIAG`/`SELFTEST` são comandos de
  diagnóstico, não fazem parte do caminho de áudio.
- Execução limitada: `amp_process` tem um caminho fixo; o pior caso é medido por
  DWT no hardware (pendente). Não há laço de retry ilimitado.
- Snapshot coerente: banco duplo + PRIMASK no consumidor.
- O controle pode rodar a ≥100 Hz: um update custa dezenas de ciclos; a
  publicação é independente do tamanho do bloco. O teste de host atualiza a
  cada bloco (≈689 Hz a 44,1 kHz/64) em `repeated_params_sequence`.
- Condições de corrida: o produtor pode ser uma ISR; o consumidor de áudio
  protege a cópia. O produtor nunca escreve o banco ativo.

## 5. O que mudou em relação à M1.5

- `amp_set_params` não chama mais `zero_state` nem `amp_init_with_phase`.
- `amp_process` tira um snapshot local; antes passava o array global mutável.
- `amp_init` e `amp_reset` passam a usar o snapshot e a validar domínios.
- `amp_load` inicializa os bancos com os defaults do modelo e zera o estado.
- O protocolo ganhou controle, diagnóstico, self-test e metadados.
- O estado do modelo não é mais reconstruído em updates ordinários.

## 6. Evidência executada

- `test_native_units.py::ParamBankTests` compila `param_bank.c` no host e
  verifica publicação, geração e snapshot. **Passa**.
- `test_firmware.py::RuntimeSourceContractTests` garante, por análise de fonte,
  que `amp_set_params` não chama `zero_state`/`amp_init_with_phase` e que
  `amp_process` chama `amp_param_bank_snapshot`. **Passa**.
- `validate_m16.py --mode continuity` mede 0 resets de estado em updates live
  para os 55 modelos (quick) e compara com o reset completo. Ver
  [M16_PARAMETER_CONTINUITY](M16_PARAMETER_CONTINUITY.md).
- `validate_stm32.py` (hardware, quando disponível) compara o `state_crc32` do
  `DIAG` antes/depois de `PARAMS`: deve ser idêntico. Esse é o teste definitivo
  no silício; **ainda não executado**.

## 7. Limitações

- O ABI recuperado processa 64 frames por chamada; não há suporte a sample rate
  variável nem a blocos de 32/128/256 frames sem agregar chamadas.
- O overlay lê os knobs no início do `process`; a suavização de parâmetros
  dentro do modelo não é imposta pelo runtime. Onde o modelo aplica degraus
  internos, o teste de continuidade mede o degrau; não o esconde.
- O controle é single-writer (um contexto de controle). Múltiplos produtores
  concorrentes não são suportados.
