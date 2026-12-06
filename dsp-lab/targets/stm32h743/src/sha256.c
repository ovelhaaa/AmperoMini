#include "sha256.h"

#include <string.h>

static const uint32_t sha256_k[64] = {
    0x428A2F98u, 0x71374491u, 0xB5C0FBCFu, 0xE9B5DBA5u,
    0x3956C25Bu, 0x59F111F1u, 0x923F82A4u, 0xAB1C5ED5u,
    0xD807AA98u, 0x12835B01u, 0x243185BEu, 0x550C7DC3u,
    0x72BE5D74u, 0x80DEB1FEu, 0x9BDC06A7u, 0xC19BF174u,
    0xE49B69C1u, 0xEFBE4786u, 0x0FC19DC6u, 0x240CA1CCu,
    0x2DE92C6Fu, 0x4A7484AAu, 0x5CB0A9DCu, 0x76F988DAu,
    0x983E5152u, 0xA831C66Du, 0xB00327C8u, 0xBF597FC7u,
    0xC6E00BF3u, 0xD5A79147u, 0x06CA6351u, 0x14292967u,
    0x27B70A85u, 0x2E1B2138u, 0x4D2C6DFCu, 0x53380D13u,
    0x650A7354u, 0x766A0ABBu, 0x81C2C92Eu, 0x92722C85u,
    0xA2BFE8A1u, 0xA81A664Bu, 0xC24B8B70u, 0xC76C51A3u,
    0xD192E819u, 0xD6990624u, 0xF40E3585u, 0x106AA070u,
    0x19A4C116u, 0x1E376C08u, 0x2748774Cu, 0x34B0BCB5u,
    0x391C0CB3u, 0x4ED8AA4Au, 0x5B9CCA4Fu, 0x682E6FF3u,
    0x748F82EEu, 0x78A5636Fu, 0x84C87814u, 0x8CC70208u,
    0x90BEFFFAu, 0xA4506CEBu, 0xBEF9A3F7u, 0xC67178F2u,
};

static uint32_t rotr(uint32_t value, unsigned shift)
{
    return (value >> shift) | (value << (32u - shift));
}

static void sha256_compress(sha256_context *context, const uint8_t block[64])
{
    uint32_t w[64];
    uint32_t a, b, c, d, e, f, g, h;
    unsigned index;

    for (index = 0; index < 16u; ++index) {
        const uint8_t *p = block + index * 4u;
        w[index] = ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
                   ((uint32_t)p[2] << 8) | (uint32_t)p[3];
    }
    for (index = 16u; index < 64u; ++index) {
        uint32_t s0 = rotr(w[index - 15u], 7) ^ rotr(w[index - 15u], 18) ^ (w[index - 15u] >> 3);
        uint32_t s1 = rotr(w[index - 2u], 17) ^ rotr(w[index - 2u], 19) ^ (w[index - 2u] >> 10);
        w[index] = w[index - 16u] + s0 + w[index - 7u] + s1;
    }

    a = context->state[0];
    b = context->state[1];
    c = context->state[2];
    d = context->state[3];
    e = context->state[4];
    f = context->state[5];
    g = context->state[6];
    h = context->state[7];

    for (index = 0; index < 64u; ++index) {
        uint32_t s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t temp1 = h + s1 + ch + sha256_k[index] + w[index];
        uint32_t s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t temp2 = s0 + maj;

        h = g;
        g = f;
        f = e;
        e = d + temp1;
        d = c;
        c = b;
        b = a;
        a = temp1 + temp2;
    }

    context->state[0] += a;
    context->state[1] += b;
    context->state[2] += c;
    context->state[3] += d;
    context->state[4] += e;
    context->state[5] += f;
    context->state[6] += g;
    context->state[7] += h;
}

void sha256_init(sha256_context *context)
{
    context->state[0] = 0x6A09E667u;
    context->state[1] = 0xBB67AE85u;
    context->state[2] = 0x3C6EF372u;
    context->state[3] = 0xA54FF53Au;
    context->state[4] = 0x510E527Fu;
    context->state[5] = 0x9B05688Cu;
    context->state[6] = 0x1F83D9ABu;
    context->state[7] = 0x5BE0CD19u;
    context->bits = 0u;
    context->used = 0u;
}

void sha256_update(sha256_context *context, const void *data, size_t length)
{
    const uint8_t *bytes = (const uint8_t *)data;

    context->bits += (uint64_t)length * 8u;
    while (length > 0u) {
        size_t space = SHA256_BLOCK_SIZE - context->used;
        size_t take = (length < space) ? length : space;

        memcpy(context->buffer + context->used, bytes, take);
        context->used += take;
        bytes += take;
        length -= take;
        if (context->used == SHA256_BLOCK_SIZE) {
            sha256_compress(context, context->buffer);
            context->used = 0u;
        }
    }
}

void sha256_final(sha256_context *context, uint8_t digest[SHA256_DIGEST_SIZE])
{
    uint64_t bits = context->bits;
    unsigned index;

    context->buffer[context->used++] = 0x80u;
    if (context->used > 56u) {
        while (context->used < SHA256_BLOCK_SIZE) {
            context->buffer[context->used++] = 0u;
        }
        sha256_compress(context, context->buffer);
        context->used = 0u;
    }
    while (context->used < 56u) {
        context->buffer[context->used++] = 0u;
    }
    for (index = 0; index < 8u; ++index) {
        context->buffer[56u + index] = (uint8_t)(bits >> (56u - index * 8u));
    }
    sha256_compress(context, context->buffer);

    for (index = 0; index < 8u; ++index) {
        digest[index * 4u + 0u] = (uint8_t)(context->state[index] >> 24);
        digest[index * 4u + 1u] = (uint8_t)(context->state[index] >> 16);
        digest[index * 4u + 2u] = (uint8_t)(context->state[index] >> 8);
        digest[index * 4u + 3u] = (uint8_t)(context->state[index]);
    }
}

void sha256(const void *data, size_t length, uint8_t digest[SHA256_DIGEST_SIZE])
{
    sha256_context context;
    sha256_init(&context);
    sha256_update(&context, data, length);
    sha256_final(&context, digest);
}
