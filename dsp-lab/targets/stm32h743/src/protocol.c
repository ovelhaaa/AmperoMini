#include "protocol.h"

#include <stddef.h>

#include "amp_assets.h"
#include "amp_build_id.h"
#include "bench.h"
#include "crc32.h"
#include "fault.h"
#include "overlay.h"
#include "registers.h"
#include "selftest.h"
#include "system.h"
#include "uart.h"
#include "util.h"

#ifndef AMP_BUILD_ID
#define AMP_BUILD_ID "local:00000000"
#endif

#ifndef AMP_ASSET_SET_ID
#define AMP_ASSET_SET_ID "assets:none"
#endif

#define AMP_STATUS_FLAG_DWT   (1u << 0)
#define AMP_STATUS_FLAG_UART  (1u << 1)
#define AMP_STATUS_FLAG_FAULT (1u << 2)
#define AMP_STATUS_FLAG_ASSETS (1u << 3)
#define AMP_STATUS_FLAG_STACK (1u << 4)

static uint8_t s_rx[AMP_PROTO_HEADER_SIZE + AMP_PROTO_MAX_PAYLOAD]
    __attribute__((aligned(8)));
static uint8_t s_tx[AMP_PROTO_MAX_FRAME] __attribute__((aligned(8)));
static uint8_t s_last_frame[AMP_PROTO_MAX_FRAME] __attribute__((aligned(8)));
static uint8_t s_audio[AMP_PROTO_BLOCK_BYTES] __attribute__((aligned(8)));
static uint8_t s_process_reply[8u + AMP_PROTO_MAX_BLOCKS * (4u + AMP_PROTO_BLOCK_BYTES)]
    __attribute__((aligned(8)));

static uint32_t s_rx_len;
static uint32_t s_expected;
static uint32_t s_last_rx_cycles;
static uint32_t s_last_len;
static uint32_t s_last_seq;
static uint32_t s_last_req_crc;
static uint8_t s_last_type;
static bool s_last_valid;
static bool s_fault_mode;

static uint32_t s_current_seq;
static uint32_t s_current_req_crc;
static uint8_t s_current_type;
static bool s_current_valid;

static uint32_t s_uptime_ms;
static uint32_t s_cycle_accum;
static uint32_t s_last_cycle;
static uint32_t s_reset_count;

static void copy_text(uint8_t *destination, uint32_t size, const char *text)
{
    uint32_t index = 0u;

    if (size == 0u) {
        return;
    }
    while ((index + 1u) < size && text[index] != '\0') {
        destination[index] = (uint8_t)text[index];
        ++index;
    }
    while (index < size) {
        destination[index++] = 0u;
    }
}

static uint32_t frame_crc(const uint8_t *frame, uint16_t length)
{
    uint32_t crc = crc32_update(0xFFFFFFFFu, frame, 16u);

    crc = crc32_update(crc, frame + AMP_PROTO_HEADER_SIZE, length);
    return crc ^ 0xFFFFFFFFu;
}

static void send_frame(uint8_t type, uint32_t sequence, uint8_t status,
                       const uint8_t *payload, uint16_t length, bool cache)
{
    uint8_t *frame = s_tx;
    uint32_t crc;

    if (length > AMP_PROTO_MAX_PAYLOAD) {
        return;
    }
    put_u32le(frame + 0u, AMP_PROTO_MAGIC);
    frame[4] = (uint8_t)AMP_PROTO_VERSION;
    frame[5] = type;
    frame[6] = status;
    frame[7] = 0u;
    put_u32le(frame + 8u, sequence);
    put_u16le(frame + 12u, length);
    put_u16le(frame + 14u, 0u);
    if (payload != NULL && length != 0u) {
        memcpy(frame + AMP_PROTO_HEADER_SIZE, payload, length);
    }
    crc = frame_crc(frame, length);
    put_u32le(frame + 16u, crc);

    if (!uart_write(frame, (uint32_t)AMP_PROTO_HEADER_SIZE + length)) {
        return;
    }
    if (cache && s_current_valid) {
        memcpy(s_last_frame, frame, (uint32_t)AMP_PROTO_HEADER_SIZE + length);
        s_last_len = (uint32_t)AMP_PROTO_HEADER_SIZE + length;
        s_last_seq = s_current_seq;
        s_last_type = s_current_type;
        s_last_req_crc = s_current_req_crc;
        s_last_valid = true;
    }
}

static void send_error(uint8_t request_type, uint32_t sequence, uint8_t status,
                       uint32_t detail, const char *message, bool cache)
{
    uint8_t payload[32];

    put_u32le(payload + 0u, detail);
    copy_text(payload + 4u, 28u, message);
    send_frame(amp_protocol_reply_type(request_type), sequence, status, payload,
               (uint16_t)sizeof(payload), cache);
}

static void build_info(uint8_t out[AMP_INFO_PAYLOAD_SIZE])
{
    bench_stats init_stats = bench_summary_init();
    bench_stats process_stats = bench_summary_process();
    uint8_t combined[40];
    uint32_t status_flags = 0u;

    memset(out, 0, AMP_INFO_PAYLOAD_SIZE);
    put_u32le(out + 0u, 0x4F464E49u); /* "INFO" */
    put_u16le(out + 4u, (uint16_t)AMP_PROTO_VERSION);
    put_u16le(out + 6u, (uint16_t)AMP_FIRMWARE_VERSION);

    memset(combined, 0, sizeof(combined));
    copy_text(combined, 20u, AMP_BUILD_ID);
    copy_text(combined + 20u, 20u, AMP_ASSET_SET_ID);
    put_u32le(out + 8u, crc32(combined, sizeof(combined)));
    copy_text(out + 12u, 20u, AMP_BUILD_ID);
    copy_text(out + 32u, 20u, AMP_ASSET_SET_ID);

    put_u32le(out + 52u, g_clock.sysclk_hz);
    put_u32le(out + 56u, g_clock.hclk_hz);
    put_u32le(out + 60u, g_clock.pclk2_hz);
    put_u32le(out + 64u, g_clock.flags);
    put_u32le(out + 68u, AMP_STATE_BASE);
    put_u32le(out + 72u, AMP_STATE_SIZE);
    put_u32le(out + 76u, AMP_OVERLAY_BASE);
    put_u32le(out + 80u, AMP_OVERLAY_SIZE);
    put_u16le(out + 84u, amp_is_loaded() ? amp_loaded_model() : 0xFFFFu);
    put_u16le(out + 86u, (uint16_t)amp_asset_count);
    put_u32le(out + 88u, s_uptime_ms);
    put_u32le(out + 92u, init_stats.total);
    put_u32le(out + 96u, process_stats.total);
    put_u32le(out + 100u, init_stats.minimum);
    put_u32le(out + 104u, init_stats.median);
    put_u32le(out + 108u, init_stats.p95);
    put_u32le(out + 112u, init_stats.p99);
    put_u32le(out + 116u, init_stats.maximum);
    put_u32le(out + 120u, process_stats.minimum);
    put_u32le(out + 124u, process_stats.median);
    put_u32le(out + 128u, process_stats.p95);
    put_u32le(out + 132u, process_stats.p99);
    put_u32le(out + 136u, process_stats.maximum);
    put_u32le(out + 140u, process_stats.cycles_per_frame);
    put_u32le(out + 144u, g_fault.valid);
    put_u32le(out + 148u, g_fault.kind);
    put_u32le(out + 152u, s_reset_count);

    if (g_dwt_ok) {
        status_flags |= AMP_STATUS_FLAG_DWT;
    }
    if (uart_is_ready()) {
        status_flags |= AMP_STATUS_FLAG_UART;
    }
    if (g_fault.valid != 0u) {
        status_flags |= AMP_STATUS_FLAG_FAULT;
    }
    if (amp_asset_count != 0u) {
        status_flags |= AMP_STATUS_FLAG_ASSETS;
    }
    if (stack_instrumentation_ok()) {
        status_flags |= AMP_STATUS_FLAG_STACK;
    }
    put_u32le(out + 156u, status_flags);
}

static bool build_load_reply(uint16_t model_id, uint8_t out[AMP_LOAD_PAYLOAD_SIZE])
{
    amp_asset_info_t info;

    if (!amp_asset_info(model_id, &info)) {
        return false;
    }
    memset(out, 0, AMP_LOAD_PAYLOAD_SIZE);
    put_u16le(out + 0u, info.model_id);
    put_u16le(out + 2u, info.parameter_count);
    put_u32le(out + 4u, info.size);
    put_u32le(out + 8u, info.crc32);
    memcpy(out + 12u, info.sha256, 32u);
    put_u32le(out + 44u, info.init_address);
    put_u32le(out + 48u, info.process_address);
    put_u32le(out + 52u, info.patch_count);
    put_u32le(out + 56u, AMP_DESCRIPTOR_MAGIC);
    put_u32le(out + 60u, info.original_size);
    return true;
}

static void handle_ping(uint32_t sequence)
{
    uint8_t payload[8];

    put_u32le(payload + 0u, s_uptime_ms);
    put_u32le(payload + 4u, AMP_PROTO_VERSION);
    send_frame(AMP_MSG_PING_REPLY, sequence, AMP_STATUS_OK, payload,
               (uint16_t)sizeof(payload), true);
}

static void handle_info(uint32_t sequence)
{
    uint8_t payload[AMP_INFO_PAYLOAD_SIZE];

    build_info(payload);
    send_frame(AMP_MSG_INFO_REPLY, sequence, AMP_STATUS_OK, payload,
               (uint16_t)sizeof(payload), true);
}

static void handle_load(uint32_t sequence, const uint8_t *payload, uint16_t length)
{
    uint8_t reply[AMP_LOAD_PAYLOAD_SIZE];
    uint16_t model_id;

    if (length != 2u) {
        send_error(AMP_MSG_LOAD, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "LOAD wants one uint16 model id", true);
        return;
    }
    model_id = get_u16le(payload);
    if (!amp_model_available(model_id)) {
        send_error(AMP_MSG_LOAD, sequence, AMP_STATUS_UNKNOWN_MODEL, model_id,
                   "model not in generated allow-list", true);
        return;
    }
    if (!amp_load(model_id)) {
        send_error(AMP_MSG_LOAD, sequence, AMP_STATUS_BAD_PAYLOAD, model_id,
                   "payload hash, size or descriptor rejected", true);
        return;
    }
    if (!build_load_reply(model_id, reply)) {
        send_error(AMP_MSG_LOAD, sequence, AMP_STATUS_INTERNAL, model_id,
                   "asset disappeared", true);
        return;
    }
    send_frame(AMP_MSG_LOAD_REPLY, sequence, AMP_STATUS_OK, reply,
               (uint16_t)sizeof(reply), true);
}

static void handle_init(uint32_t sequence, const uint8_t *payload, uint16_t length,
                        bool params_only)
{
    uint16_t params[AMP_PARAM_COUNT];
    uint8_t reply[8];
    uint16_t tempo;
    uint32_t index;
    bool ok;

    if (length != 32u) {
        send_error(params_only ? AMP_MSG_PARAMS : AMP_MSG_INIT, sequence,
                   AMP_STATUS_BAD_LENGTH, length, "expected 15 params + tempo",
                   true);
        return;
    }
    if (!amp_is_loaded()) {
        send_error(params_only ? AMP_MSG_PARAMS : AMP_MSG_INIT, sequence,
                   AMP_STATUS_NOT_LOADED, 0u, "no loaded overlay", true);
        return;
    }
    for (index = 0u; index < AMP_PARAM_COUNT; ++index) {
        params[index] = get_u16le(payload + index * 2u);
    }
    tempo = get_u16le(payload + 30u);

    if (!amp_params_valid(params)) {
        send_error(params_only ? AMP_MSG_PARAMS : AMP_MSG_INIT, sequence,
                   AMP_STATUS_BAD_PARAM, 0u, "parameter outside the model domain",
                   true);
        return;
    }
    amp_set_tempo(tempo);
    ok = params_only ? amp_set_params(params) : amp_init(params);
    if (!ok) {
        uint8_t status = amp_is_loaded() ? AMP_STATUS_NOT_READY : AMP_STATUS_NOT_LOADED;
        send_error(params_only ? AMP_MSG_PARAMS : AMP_MSG_INIT, sequence,
                   status, 0u, "no loaded overlay or init rejected", true);
        return;
    }
    put_u32le(reply + 0u, params_only ? amp_last_update_cycles() : amp_last_init_cycles());
    put_u32le(reply + 4u, AMP_STATE_BASE);
    send_frame(params_only ? AMP_MSG_PARAMS_REPLY : AMP_MSG_INIT_REPLY,
               sequence, AMP_STATUS_OK, reply, (uint16_t)sizeof(reply), true);
}

static void handle_process(uint32_t sequence, const uint8_t *payload, uint16_t length)
{
    uint32_t blocks;
    uint32_t index;
    uint32_t crc = 0xFFFFFFFFu;

    if (length == 0u || (length % AMP_PROTO_BLOCK_BYTES) != 0u ||
        (length / AMP_PROTO_BLOCK_BYTES) > AMP_PROTO_MAX_BLOCKS) {
        send_error(AMP_MSG_PROCESS, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "PROCESS wants 1..8 blocks of 512 bytes", true);
        return;
    }
    blocks = length / AMP_PROTO_BLOCK_BYTES;
    put_u16le(s_process_reply + 0u, (uint16_t)blocks);
    put_u16le(s_process_reply + 2u, 0u);
    put_u32le(s_process_reply + 4u, 0u);

    for (index = 0u; index < blocks; ++index) {
        uint8_t *destination = s_process_reply + 8u + index * (4u + AMP_PROTO_BLOCK_BYTES);
        memcpy(s_audio, payload + index * AMP_PROTO_BLOCK_BYTES, AMP_PROTO_BLOCK_BYTES);
        if (!amp_process((float *)s_audio, (uint16_t)AMP_FRAMES_PER_BLOCK)) {
            send_error(AMP_MSG_PROCESS, sequence, AMP_STATUS_NOT_READY, index,
                       "process rejected", true);
            return;
        }
        put_u32le(destination + 0u, amp_last_process_cycles());
        memcpy(destination + 4u, s_audio, AMP_PROTO_BLOCK_BYTES);
        crc = crc32_update(crc, s_audio, AMP_PROTO_BLOCK_BYTES);
    }
    put_u32le(s_process_reply + 4u, crc ^ 0xFFFFFFFFu);
    send_frame(AMP_MSG_PROCESS_REPLY, sequence, AMP_STATUS_OK, s_process_reply,
               (uint16_t)(8u + blocks * (4u + AMP_PROTO_BLOCK_BYTES)), true);
}

static void handle_reset(uint32_t sequence, uint16_t length)
{
    if (length != 0u) {
        send_error(AMP_MSG_RESET, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "RESET takes no payload", true);
        return;
    }
    if (s_fault_mode) {
        send_frame(AMP_MSG_RESET_REPLY, sequence, AMP_STATUS_OK, NULL, 0u, false);
        uart_flush();
        sys_reset();
    }
    if (!amp_reset()) {
        send_error(AMP_MSG_RESET, sequence, AMP_STATUS_NOT_LOADED, 0u,
                   "no loaded overlay", true);
        return;
    }
    ++s_reset_count;
    send_frame(AMP_MSG_RESET_REPLY, sequence, AMP_STATUS_OK, NULL, 0u, true);
}

static void handle_unload(uint32_t sequence, uint16_t length)
{
    if (length != 0u) {
        send_error(AMP_MSG_UNLOAD, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "UNLOAD takes no payload", true);
        return;
    }
    if (s_fault_mode) {
        send_frame(AMP_MSG_UNLOAD_REPLY, sequence, AMP_STATUS_OK, NULL, 0u, false);
        uart_flush();
        sys_reset();
    }
    amp_unload();
    send_frame(AMP_MSG_UNLOAD_REPLY, sequence, AMP_STATUS_OK, NULL, 0u, true);
}

static void handle_get_fault(uint32_t sequence, uint16_t length)
{
    uint8_t payload[AMP_FAULT_PAYLOAD_SIZE];

    if (length != 0u) {
        send_error(AMP_MSG_GET_FAULT, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "GET_FAULT takes no payload", true);
        return;
    }
    fault_encode(payload);
    send_frame(AMP_MSG_FAULT_REPLY, sequence, AMP_STATUS_OK, payload,
               (uint16_t)sizeof(payload), true);
}

static void build_diag(uint8_t out[AMP_DIAG_PAYLOAD_SIZE])
{
    const selftest_report *boot = selftest_boot_report();

    memset(out, 0, AMP_DIAG_PAYLOAD_SIZE);
    put_u32le(out + 0u, 0x47414944u); /* "DIAG" */
    put_u16le(out + 4u, (uint16_t)AMP_PROTO_VERSION);
    put_u16le(out + 6u, (uint16_t)AMP_FIRMWARE_VERSION);
    put_u32le(out + 8u, g_clock.rev_id);
    put_u32le(out + 12u, g_clock.dev_id);
    put_u32le(out + 16u, g_clock.sysclk_hz);
    put_u32le(out + 20u, g_clock.hclk_hz);
    put_u32le(out + 24u, g_clock.pclk1_hz);
    put_u32le(out + 28u, g_clock.pclk2_hz);
    put_u32le(out + 32u, g_clock.pclk4_hz);
    put_u32le(out + 36u, g_clock.flags);
    put_u32le(out + 40u, g_clock.fallback_reason);
    put_u32le(out + 44u, g_clock.pll_m);
    put_u32le(out + 48u, g_clock.pll_n);
    put_u32le(out + 52u, g_clock.pll_p);
    put_u32le(out + 56u, g_clock.pll_q);
    put_u32le(out + 60u, g_clock.pll_r);
    put_u32le(out + 64u, g_clock.pll_ref_hz);
    put_u32le(out + 68u, g_clock.pll_vco_hz);
    put_u32le(out + 72u, g_clock.flash_latency);
    put_u32le(out + 76u, g_clock.flash_wrhighfreq);
    put_u32le(out + 80u, g_clock.vos_configured);
    put_u32le(out + 84u, g_clock.actual_vos);
    put_u32le(out + 88u, g_clock.overdrive ? 1u : 0u);
    put_u32le(out + 92u, g_clock.mpu_regions);
    put_u32le(out + 96u, stack_size_bytes());
    put_u32le(out + 100u, stack_high_water_bytes());
    put_u32le(out + 104u, stack_free_bytes());
    put_u32le(out + 108u, stack_instrumentation_ok() ? 1u : 0u);
    put_u32le(out + 112u, boot->checks);
    put_u32le(out + 116u, boot->failures);
    put_u32le(out + 120u, boot->flags);
    put_u32le(out + 124u, g_dwt_ok ? 1u : 0u);
    put_u32le(out + 128u, amp_asset_count);
    put_u32le(out + 132u, amp_is_loaded() ? amp_loaded_model() : 0xFFFFFFFFu);
    put_u32le(out + 136u, amp_is_initialized() ? 1u : 0u);
    put_u32le(out + 140u, amp_param_generation());
    put_u32le(out + 144u, amp_control_generation());
    put_u32le(out + 148u, amp_state_crc32());
    put_u32le(out + 152u, amp_last_init_cycles());
    put_u32le(out + 156u, amp_last_process_cycles());
    put_u32le(out + 160u, amp_last_update_cycles());
    put_u32le(out + 164u, s_uptime_ms);
    put_u32le(out + 168u, s_reset_count);
    put_u32le(out + 172u, 0u); /* heap bytes: there is no heap */
    put_u32le(out + 176u, AMP_OVERLAY_BASE);
    put_u32le(out + 180u, AMP_OVERLAY_SIZE);
    put_u32le(out + 184u, AMP_STATE_BASE);
    put_u32le(out + 188u, AMP_STATE_SIZE);
    copy_text(out + 192u, 32u, AMP_BUILD_ID);
    copy_text(out + 224u, 32u, AMP_ASSET_SET_ID);
    put_u32le(out + 256u, SCB_CCR);
    put_u32le(out + 260u,
              ((SCB_CCR & (SCB_CCR_IC | SCB_CCR_DC)) == (SCB_CCR_IC | SCB_CCR_DC))
                  ? 1u : 0u);
    put_u32le(out + 264u, SCB_CPACR);
    put_u32le(out + 268u,
              (boot->detail[4] == 0x408C0000u &&
               (boot->detail[5] & 0x01000000u) != 0u) ? 1u : 0u);
    put_u32le(out + 272u, g_dwt_ok ? 1u : 0u);
    put_u32le(out + 276u, iwdg_ready() ? 1u : 0u);
    put_u32le(out + 280u, clock_profile_is_performance() ? 1u : 0u);
    put_u32le(out + 284u, clock_is_fallback() ? 0u : 1u);
}

static void handle_set_control(uint32_t sequence, const uint8_t *payload, uint16_t length)
{
    if (length != 4u) {
        send_error(AMP_MSG_SET_CONTROL, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "CONTROL wants enable u8, bypass u8, tempo u16", true);
        return;
    }
    amp_set_control(payload[0], payload[1], get_u16le(payload + 2u));
    send_frame(AMP_MSG_CONTROL_REPLY, sequence, AMP_STATUS_OK, NULL, 0u, true);
}

static void handle_diag(uint32_t sequence, uint16_t length)
{
    uint8_t payload[AMP_DIAG_PAYLOAD_SIZE];

    if (length != 0u) {
        send_error(AMP_MSG_DIAG, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "DIAG takes no payload", true);
        return;
    }
    build_diag(payload);
    send_frame(AMP_MSG_DIAG_REPLY, sequence, AMP_STATUS_OK, payload,
               (uint16_t)sizeof(payload), true);
}

static void handle_selftest(uint32_t sequence, const uint8_t *payload, uint16_t length)
{
    selftest_report report;
    uint8_t encoded[AMP_SELFTEST_PAYLOAD_SIZE];
    uint32_t groups = 0u;

    if (length != 0u && length != 4u) {
        send_error(AMP_MSG_SELFTEST, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "SELFTEST takes no payload or u32 groups", true);
        return;
    }
    if (length == 4u) {
        groups = get_u32le(payload);
    }
    (void)selftest_run(groups, &report);
    selftest_encode(&report, encoded);
    send_frame(AMP_MSG_SELFTEST_REPLY, sequence, AMP_STATUS_OK, encoded,
               (uint16_t)sizeof(encoded), true);
}

static void handle_get_param(uint32_t sequence, const uint8_t *payload, uint16_t length)
{
    amp_param_info_t info;
    uint8_t reply[AMP_PARAM_PAYLOAD_SIZE];
    uint16_t model_id;
    uint16_t index;

    if (length != 3u) {
        send_error(AMP_MSG_GET_PARAM, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "GET_PARAM wants u16 model, u8 index", true);
        return;
    }
    model_id = get_u16le(payload);
    index = payload[2];
    if (!amp_parameter_meta(model_id, index, &info)) {
        send_error(AMP_MSG_GET_PARAM, sequence, AMP_STATUS_UNKNOWN_MODEL,
                   ((uint32_t)model_id << 16) | index,
                   "unknown model or parameter index", true);
        return;
    }
    memset(reply, 0, sizeof(reply));
    put_u16le(reply + 0u, model_id);
    put_u16le(reply + 2u, index);
    put_u16le(reply + 4u, info.max);
    put_u16le(reply + 6u, info.default_value);
    put_u32le(reply + 8u, 1u); /* present */
    copy_text(reply + 12u, 28u, info.name);
    send_frame(AMP_MSG_PARAM_REPLY, sequence, AMP_STATUS_OK, reply,
               (uint16_t)sizeof(reply), true);
}

static void dispatch(uint8_t type, uint32_t sequence, const uint8_t *payload,
                     uint16_t length)
{
    if (s_fault_mode && type != AMP_MSG_PING && type != AMP_MSG_INFO &&
        type != AMP_MSG_GET_FAULT && type != AMP_MSG_RESET &&
        type != AMP_MSG_UNLOAD) {
        send_error(type, sequence, AMP_STATUS_FAULT, type,
                   "fault latched; RESET or UNLOAD to reboot", true);
        return;
    }

    switch (type) {
    case AMP_MSG_PING:
        handle_ping(sequence);
        break;
    case AMP_MSG_INFO:
        handle_info(sequence);
        break;
    case AMP_MSG_LOAD:
        handle_load(sequence, payload, length);
        break;
    case AMP_MSG_INIT:
        handle_init(sequence, payload, length, false);
        break;
    case AMP_MSG_PROCESS:
        handle_process(sequence, payload, length);
        break;
    case AMP_MSG_PARAMS:
        handle_init(sequence, payload, length, true);
        break;
    case AMP_MSG_RESET:
        handle_reset(sequence, length);
        break;
    case AMP_MSG_UNLOAD:
        handle_unload(sequence, length);
        break;
    case AMP_MSG_GET_FAULT:
        handle_get_fault(sequence, length);
        break;
    case AMP_MSG_SET_CONTROL:
        handle_set_control(sequence, payload, length);
        break;
    case AMP_MSG_DIAG:
        handle_diag(sequence, length);
        break;
    case AMP_MSG_SELFTEST:
        handle_selftest(sequence, payload, length);
        break;
    case AMP_MSG_GET_PARAM:
        handle_get_param(sequence, payload, length);
        break;
    default:
        send_error(type, sequence, AMP_STATUS_UNKNOWN_CMD, type,
                   "unknown command", true);
        break;
    }
}

static void handle_frame(uint32_t frame_size)
{
    uint8_t type = s_rx[5];
    uint8_t version = s_rx[4];
    uint16_t length = get_u16le(s_rx + 12u);
    uint32_t sequence = get_u32le(s_rx + 8u);
    uint32_t stored_crc = get_u32le(s_rx + 16u);
    uint32_t computed_crc;

    if (version != AMP_PROTO_VERSION) {
        send_error(type, sequence, AMP_STATUS_VERSION, version,
                   "unsupported protocol version", false);
        return;
    }
    computed_crc = frame_crc(s_rx, length);
    if (computed_crc != stored_crc) {
        send_error(type, sequence, AMP_STATUS_CRC, stored_crc,
                   "frame CRC mismatch", false);
        return;
    }
    if ((uint32_t)length + AMP_PROTO_HEADER_SIZE != frame_size) {
        send_error(type, sequence, AMP_STATUS_BAD_LENGTH, length,
                   "frame length mismatch", false);
        return;
    }

    if (s_last_valid && sequence == s_last_seq && type == s_last_type &&
        stored_crc == s_last_req_crc) {
        /* Idempotent retry of the previous request: resend, do not re-run. */
        (void)uart_write(s_last_frame, s_last_len);
        return;
    }

    s_current_seq = sequence;
    s_current_type = type;
    s_current_req_crc = stored_crc;
    s_current_valid = true;
    dispatch(type, sequence, s_rx + AMP_PROTO_HEADER_SIZE, length);
    s_current_valid = false;
}

static void drop_first_byte(void)
{
    if (s_rx_len == 0u) {
        return;
    }
    memmove(s_rx, s_rx + 1u, s_rx_len - 1u);
    --s_rx_len;
}

static void feed_byte(uint8_t byte)
{
    uint32_t consumed;

    s_last_rx_cycles = bench_now();
    if (s_rx_len >= (AMP_PROTO_HEADER_SIZE + AMP_PROTO_MAX_PAYLOAD)) {
        s_rx_len = 0u;
    }
    s_rx[s_rx_len++] = byte;

    for (;;) {
        uint8_t version;
        uint16_t length;

        if (s_rx_len < 4u) {
            return;
        }
        if (get_u32le(s_rx) != AMP_PROTO_MAGIC) {
            drop_first_byte();
            continue;
        }
        if (s_rx_len < AMP_PROTO_HEADER_SIZE) {
            return;
        }
        version = s_rx[4];
        length = get_u16le(s_rx + 12u);
        if (version != AMP_PROTO_VERSION || length > AMP_PROTO_MAX_PAYLOAD) {
            drop_first_byte();
            continue;
        }
        s_expected = AMP_PROTO_HEADER_SIZE + length;
        if (s_rx_len < s_expected) {
            return;
        }

        consumed = s_expected;
        handle_frame(consumed);
        memmove(s_rx, s_rx + consumed, s_rx_len - consumed);
        s_rx_len -= consumed;
        s_expected = 0u;
        if (s_rx_len == 0u) {
            return;
        }
    }
}

static uint32_t rx_timeout_cycles(void)
{
    uint32_t cycles_per_ms = g_clock.sysclk_hz / 1000u;

    if (cycles_per_ms == 0u) {
        cycles_per_ms = AMP_CLOCK_HSI_HZ / 1000u;
    }
    return cycles_per_ms * AMP_PROTO_RX_TIMEOUT_MS;
}

void protocol_init(void)
{
    s_rx_len = 0u;
    s_expected = 0u;
    s_last_rx_cycles = 0u;
    s_last_len = 0u;
    s_last_seq = 0u;
    s_last_req_crc = 0u;
    s_last_type = 0u;
    s_last_valid = false;
    s_fault_mode = false;
    s_current_seq = 0u;
    s_current_type = 0u;
    s_current_req_crc = 0u;
    s_current_valid = false;
    s_uptime_ms = 0u;
    s_cycle_accum = 0u;
    s_last_cycle = bench_now();
    s_reset_count = 0u;
}

void protocol_tick(void)
{
    uint32_t now = bench_now();
    uint32_t delta = now - s_last_cycle;
    uint32_t cycles_per_ms = g_clock.sysclk_hz / 1000u;

    s_last_cycle = now;
    if (cycles_per_ms == 0u) {
        cycles_per_ms = AMP_CLOCK_HSI_HZ / 1000u;
    }
    s_uptime_ms += delta / cycles_per_ms;
    s_cycle_accum += delta % cycles_per_ms;
    if (s_cycle_accum >= cycles_per_ms) {
        s_uptime_ms += s_cycle_accum / cycles_per_ms;
        s_cycle_accum %= cycles_per_ms;
    }
}

void protocol_poll(void)
{
    uint8_t byte;
    uint32_t guard = 0u;

    protocol_tick();
    if (!uart_is_ready()) {
        return;
    }
    while (guard++ < 65536u && uart_read_byte(&byte)) {
        feed_byte(byte);
    }
    if (s_rx_len != 0u &&
        (uint32_t)(bench_now() - s_last_rx_cycles) > rx_timeout_cycles()) {
        s_rx_len = 0u;
        s_expected = 0u;
    }
}

void protocol_send_fault_event(void)
{
    uint8_t payload[AMP_FAULT_PAYLOAD_SIZE];

    fault_encode(payload);
    send_frame(AMP_MSG_FAULT_EVENT, 0u, AMP_STATUS_OK, payload,
               (uint16_t)sizeof(payload), false);
}

void protocol_fault_service(void)
{
    uint8_t byte;

    s_fault_mode = true;
    s_rx_len = 0u;
    s_expected = 0u;
    s_last_valid = false;

    for (;;) {
        if (uart_read_byte(&byte)) {
            feed_byte(byte);
        } else if (s_rx_len != 0u &&
                   (uint32_t)(bench_now() - s_last_rx_cycles) > rx_timeout_cycles()) {
            s_rx_len = 0u;
            s_expected = 0u;
        }
    }
}
