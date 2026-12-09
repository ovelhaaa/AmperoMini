/*
 * CRC-32/ISO-HDLC (IEEE 802.3), reflected polynomial 0xEDB88320.
 *
 * The one documented convention used by the firmware, the host tools and the
 * tests is:
 *
 *   init   = 0xFFFFFFFF
 *   update = reflected bitwise/nibble CRC over bytes in memory order
 *   xorout = 0xFFFFFFFF
 *   crc32(data) = xorout(update(init, data)) = binascii.crc32(data)
 *
 * Incremental use must chain the *raw* state:
 *   state = 0xFFFFFFFF;
 *   state = crc32_update(state, chunk1);
 *   state = crc32_update(state, chunk2);
 *   result = state ^ 0xFFFFFFFF;
 * which is equivalent to Python's
 *   result = binascii.crc32(chunk2, binascii.crc32(chunk1))
 * because binascii.crc32 accepts the finalized value.
 *
 * Known vector: crc32("123456789", 9) == 0xCBF43926.
 */
#ifndef AMP_CRC32_H
#define AMP_CRC32_H

#include <stddef.h>
#include <stdint.h>

uint32_t crc32_update(uint32_t state, const void *data, size_t length);
uint32_t crc32(const void *data, size_t length);

#endif /* AMP_CRC32_H */
