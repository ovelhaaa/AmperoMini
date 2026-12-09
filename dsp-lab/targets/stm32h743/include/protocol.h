/*
 * Versioned serial protocol over USART1.
 *
 * Frame layout (little endian):
 *   offset 0  u32 magic   0x314D5041 ("AMP1")
 *   offset 4  u8  version (1)
 *   offset 5  u8  type
 *   offset 6  u8  status (0 in requests)
 *   offset 7  u8  flags  (0)
 *   offset 8  u32 sequence
 *   offset 12 u16 payload length
 *   offset 14 u16 reserved
 *   offset 16 u32 CRC-32 over bytes [0..15] and the payload
 *   offset 20 payload
 *
 * Protocol version 1 keeps the same wire framing.  The M1.6 command additions
 * changed the reply identifiers: 0x8A is reserved for the asynchronous fault
 * event, so SET_CONTROL/DIAG/SELFTEST/GET_PARAM reply with 0x8B..0x8E rather
 * than request|0x80.  Use amp_protocol_reply_type() instead of deriving the
 * reply from the request.  PARAMS performs a live, state-preserving update; it
 * does not initialize the model.  A client must send LOAD, then INIT, then
 * PROCESS.  RESET remains the explicit full-state reset.
 */
#ifndef AMP_PROTOCOL_H
#define AMP_PROTOCOL_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_PROTO_MAGIC 0x314D5041u
#define AMP_PROTO_VERSION 1u
#define AMP_FIRMWARE_VERSION 2u
#define AMP_PROTO_HEADER_SIZE 20u
#define AMP_PROTO_MAX_PAYLOAD 8192u
#define AMP_PROTO_MAX_FRAME (AMP_PROTO_HEADER_SIZE + AMP_PROTO_MAX_PAYLOAD)
#define AMP_PROTO_MAX_BLOCKS 8u
#define AMP_PROTO_BLOCK_BYTES 512u
#define AMP_PROTO_RX_TIMEOUT_MS 2000u

/* Host -> device. */
#define AMP_MSG_PING 0x01u
#define AMP_MSG_INFO 0x02u
#define AMP_MSG_LOAD 0x03u
#define AMP_MSG_INIT 0x04u
#define AMP_MSG_PROCESS 0x05u
#define AMP_MSG_PARAMS 0x06u
#define AMP_MSG_RESET 0x07u
#define AMP_MSG_UNLOAD 0x08u
#define AMP_MSG_GET_FAULT 0x09u
#define AMP_MSG_SET_CONTROL 0x0Au
#define AMP_MSG_DIAG 0x0Bu
#define AMP_MSG_SELFTEST 0x0Cu
#define AMP_MSG_GET_PARAM 0x0Du

/* Device -> host. */
#define AMP_MSG_PING_REPLY 0x81u
#define AMP_MSG_INFO_REPLY 0x82u
#define AMP_MSG_LOAD_REPLY 0x83u
#define AMP_MSG_INIT_REPLY 0x84u
#define AMP_MSG_PROCESS_REPLY 0x85u
#define AMP_MSG_PARAMS_REPLY 0x86u
#define AMP_MSG_RESET_REPLY 0x87u
#define AMP_MSG_UNLOAD_REPLY 0x88u
#define AMP_MSG_FAULT_REPLY 0x89u
#define AMP_MSG_FAULT_EVENT 0x8Au
#define AMP_MSG_CONTROL_REPLY 0x8Bu
#define AMP_MSG_DIAG_REPLY 0x8Cu
#define AMP_MSG_SELFTEST_REPLY 0x8Du
#define AMP_MSG_PARAM_REPLY 0x8Eu
/* Replies to unknown requests, and to frames rejected before dispatch when the
 * request type has no declared reply, use this generic type.  0x8A is never a
 * request reply. */
#define AMP_MSG_ERROR_REPLY 0x8Fu

#define AMP_REPLY_TO(type) ((uint8_t)((type) | 0x80u))

/* Explicit request -> reply table.  Keep this in sync with the host client
 * (dsp-lab/tools/validate_stm32.py) and protocol_reference in the README. */
static inline uint8_t amp_protocol_reply_type(uint8_t request_type)
{
    switch (request_type) {
    case AMP_MSG_PING: return AMP_MSG_PING_REPLY;
    case AMP_MSG_INFO: return AMP_MSG_INFO_REPLY;
    case AMP_MSG_LOAD: return AMP_MSG_LOAD_REPLY;
    case AMP_MSG_INIT: return AMP_MSG_INIT_REPLY;
    case AMP_MSG_PROCESS: return AMP_MSG_PROCESS_REPLY;
    case AMP_MSG_PARAMS: return AMP_MSG_PARAMS_REPLY;
    case AMP_MSG_RESET: return AMP_MSG_RESET_REPLY;
    case AMP_MSG_UNLOAD: return AMP_MSG_UNLOAD_REPLY;
    case AMP_MSG_GET_FAULT: return AMP_MSG_FAULT_REPLY;
    case AMP_MSG_SET_CONTROL: return AMP_MSG_CONTROL_REPLY;
    case AMP_MSG_DIAG: return AMP_MSG_DIAG_REPLY;
    case AMP_MSG_SELFTEST: return AMP_MSG_SELFTEST_REPLY;
    case AMP_MSG_GET_PARAM: return AMP_MSG_PARAM_REPLY;
    default: return AMP_MSG_ERROR_REPLY;
    }
}

/* Status codes carried in the response header. */
#define AMP_STATUS_OK 0u
#define AMP_STATUS_UNKNOWN_CMD 1u
#define AMP_STATUS_BAD_LENGTH 2u
#define AMP_STATUS_UNKNOWN_MODEL 3u
#define AMP_STATUS_BAD_PAYLOAD 4u
#define AMP_STATUS_NOT_LOADED 5u
#define AMP_STATUS_NOT_READY 6u
#define AMP_STATUS_CRC 7u
#define AMP_STATUS_BUSY 8u
#define AMP_STATUS_FAULT 9u
#define AMP_STATUS_TIMEOUT 10u
#define AMP_STATUS_VERSION 11u
#define AMP_STATUS_INTERNAL 12u
#define AMP_STATUS_BAD_PARAM 13u

/* Clock-flag bits exposed in INFO (subset of system.h). */
#define AMP_CLOCK_FLAG_FALLBACK 0x1u

/* Payload sizes, in bytes. */
#define AMP_INFO_PAYLOAD_SIZE 160u
#define AMP_LOAD_PAYLOAD_SIZE 64u
#define AMP_FAULT_PAYLOAD_SIZE 72u
#define AMP_DIAG_PAYLOAD_SIZE 288u
#define AMP_SELFTEST_PAYLOAD_SIZE 128u
#define AMP_PARAM_PAYLOAD_SIZE 40u

void protocol_init(void);
void protocol_poll(void);
void protocol_tick(void);
void protocol_send_fault_event(void);
void protocol_fault_service(void) __attribute__((noreturn));

#endif /* AMP_PROTOCOL_H */
