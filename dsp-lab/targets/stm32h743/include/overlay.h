/*
 * Relocated AMP overlay loader and ABI adapter.
 *
 * Only models present in the generated asset allow-list can be loaded.  The
 * payload is copied into the reserved 32 KiB ITCM window at 0x00008000 and
 * executed through the original AAPCS32 entry points with the Thumb bit set.
 *
 * Lifecycle (deliberately distinct):
 *   amp_load()        select a model, validate/copy the payload, zero state
 *   amp_init()        zero state and run the model init entry point
 *   amp_set_params()  publish a coherent parameter snapshot; NO state reset
 *   amp_set_control() publish enable/bypass/tempo; NO state reset
 *   amp_reset()       zero state and run init with the active parameters
 *   amp_unload()      zero state and clear the selection
 *   sample-rate changes are not supported by the recovered ABI (44100 Hz).
 */
#ifndef AMP_OVERLAY_H
#define AMP_OVERLAY_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_FRAMES_PER_BLOCK 64u
#define AMP_SCALARS_PER_BLOCK 128u
#define AMP_PARAM_COUNT 15u

#define AMP_DESCRIPTOR_MAGIC 0x5555AAAAu
#define AMP_DESCRIPTOR_WORDS 5u

typedef struct {
    uint16_t model_id;
    uint16_t parameter_count;
    const char *name;
    uint32_t size;
    uint32_t crc32;
    uint8_t sha256[32];
    uint32_t init_address;
    uint32_t process_address;
    uint32_t patch_count;
    uint32_t original_size;
} amp_asset_info_t;

typedef struct {
    const char *name;
    uint16_t max;
    uint16_t default_value;
} amp_param_info_t;

bool amp_load(uint16_t model_id);
bool amp_init(const uint16_t *params);
bool amp_process(float *interleaved, uint16_t frames);
bool amp_set_params(const uint16_t *params);
bool amp_params_valid(const uint16_t *params);
bool amp_reset(void);
void amp_unload(void);

bool amp_model_available(uint16_t model_id);
bool amp_asset_info(uint16_t model_id, amp_asset_info_t *info);
bool amp_parameter_meta(uint16_t model_id, uint16_t index, amp_param_info_t *info);
uint32_t amp_last_init_cycles(void);
uint32_t amp_last_process_cycles(void);
uint32_t amp_last_update_cycles(void);
uint32_t amp_param_generation(void);
uint32_t amp_control_generation(void);
uint32_t amp_state_crc32(void);

void amp_set_tempo(uint16_t tempo);
void amp_set_enable(uint8_t enable);
void amp_set_bypass(uint8_t bypass);
void amp_set_control(uint8_t enable, uint8_t bypass, uint16_t tempo);

uint16_t amp_loaded_model(void);
bool amp_is_loaded(void);
bool amp_is_initialized(void);
const char *amp_loaded_name(void);

#endif /* AMP_OVERLAY_H */
