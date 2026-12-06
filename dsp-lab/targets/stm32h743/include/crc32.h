/*
 * CRC-32 (IEEE 802.3, reflected polynomial 0xEDB88320).
 *
 * Used both for frame integrity and as the per-block output hash in PROCESS
 * responses.  This is the same polynomial as zlib/Python's binascii.crc32.
 */
#ifndef AMP_CRC32_H
#define AMP_CRC32_H

#include <stddef.h>
#include <stdint.h>

uint32_t crc32_update(uint32_t state, const void *data, size_t length);
uint32_t crc32(const void *data, size_t length);

#endif /* AMP_CRC32_H */
