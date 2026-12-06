/*
 * Compact SHA-256 (FIPS 180-4) used to validate relocated payloads.
 *
 * The firmware refuses to load an asset whose digest does not match the
 * digest embedded at build time.  This is an integrity check against a
 * corrupted image or a wrong asset, not a security boundary.
 */
#ifndef AMP_SHA256_H
#define AMP_SHA256_H

#include <stddef.h>
#include <stdint.h>

#define SHA256_DIGEST_SIZE 32u
#define SHA256_BLOCK_SIZE 64u

typedef struct {
    uint32_t state[8];
    uint64_t bits;
    uint8_t buffer[SHA256_BLOCK_SIZE];
    size_t used;
} sha256_context;

void sha256_init(sha256_context *context);
void sha256_update(sha256_context *context, const void *data, size_t length);
void sha256_final(sha256_context *context, uint8_t digest[SHA256_DIGEST_SIZE]);
void sha256(const void *data, size_t length, uint8_t digest[SHA256_DIGEST_SIZE]);

#endif /* AMP_SHA256_H */
