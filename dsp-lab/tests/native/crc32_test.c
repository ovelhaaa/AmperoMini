/* Host unit test for the firmware CRC-32 convention.
 *
 * This is the same translation unit the STM32H743 firmware uses, compiled for
 * the host.  The vector values are the standard CRC-32/ISO-HDLC values and are
 * cross-checked against Python's binascii.crc32 in tests/test_m16.py.
 */
#include <stdio.h>
#include <string.h>

#include "crc32.h"

static int failures;

#define CHECK(condition)                                                       \
    do {                                                                       \
        if (!(condition)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);        \
            ++failures;                                                        \
        }                                                                      \
    } while (0)

int main(void)
{
    static const char digits[] = "123456789";
    static const unsigned char zeros[32] = {0};
    uint32_t state;
    uint32_t split;

    /* Known CRC-32/ISO-HDLC vector. */
    CHECK(crc32(digits, 9u) == 0xCBF43926u);
    CHECK(crc32("", 0u) == 0x00000000u);
    CHECK(crc32(zeros, sizeof(zeros)) == 0x190A55ADu);

    /* Incremental raw-state chaining must equal the one-shot result. */
    state = 0xFFFFFFFFu;
    state = crc32_update(state, digits, 4u);
    state = crc32_update(state, digits + 4, 5u);
    CHECK((state ^ 0xFFFFFFFFu) == 0xCBF43926u);
    CHECK(state != 0xCBF43926u); /* raw state is not the finalized value */

    /* Splitting at every boundary must not change the result. */
    for (split = 0u; split <= 9u; ++split) {
        state = 0xFFFFFFFFu;
        state = crc32_update(state, digits, split);
        state = crc32_update(state, digits + split, 9u - split);
        CHECK((state ^ 0xFFFFFFFFu) == 0xCBF43926u);
    }

    /* The PROCESS reply convention is init/xorout around the block payload. */
    state = 0xFFFFFFFFu;
    state = crc32_update(state, zeros, sizeof(zeros));
    CHECK((state ^ 0xFFFFFFFFu) == crc32(zeros, sizeof(zeros)));

    if (failures == 0) {
        printf("crc32_test: PASS\n");
        return 0;
    }
    printf("crc32_test: %d failure(s)\n", failures);
    return 1;
}
