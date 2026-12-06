#include "util.h"

void *memcpy(void *destination, const void *source, size_t length)
{
    uint8_t *out = (uint8_t *)destination;
    const uint8_t *in = (const uint8_t *)source;

    while (length--) {
        *out++ = *in++;
    }
    return destination;
}

void *memmove(void *destination, const void *source, size_t length)
{
    uint8_t *out = (uint8_t *)destination;
    const uint8_t *in = (const uint8_t *)source;

    if (out == in || length == 0u) {
        return destination;
    }
    if (out < in) {
        while (length--) {
            *out++ = *in++;
        }
    } else {
        out += length;
        in += length;
        while (length--) {
            *--out = *--in;
        }
    }
    return destination;
}

void *memset(void *destination, int value, size_t length)
{
    uint8_t *out = (uint8_t *)destination;

    while (length--) {
        *out++ = (uint8_t)value;
    }
    return destination;
}

int memcmp(const void *left, const void *right, size_t length)
{
    const uint8_t *a = (const uint8_t *)left;
    const uint8_t *b = (const uint8_t *)right;

    while (length--) {
        if (*a != *b) {
            return (int)*a - (int)*b;
        }
        ++a;
        ++b;
    }
    return 0;
}

size_t strlen(const char *text)
{
    size_t length = 0u;
    while (text[length] != '\0') {
        ++length;
    }
    return length;
}

size_t strnlen(const char *text, size_t maximum)
{
    size_t length = 0u;
    while (length < maximum && text[length] != '\0') {
        ++length;
    }
    return length;
}

/*
 * GCC and the AEABI runtime may call the __aeabi_* names instead of the
 * ISO-C names.  Small wrappers keep the types exact; aliases would trigger
 * -Wattribute-alias because the AEABI helpers return void.
 */
void __aeabi_memcpy(void *destination, const void *source, size_t length)
{
    (void)memcpy(destination, source, length);
}

void __aeabi_memcpy4(void *destination, const void *source, size_t length)
{
    (void)memcpy(destination, source, length);
}

void __aeabi_memcpy8(void *destination, const void *source, size_t length)
{
    (void)memcpy(destination, source, length);
}

void __aeabi_memmove(void *destination, const void *source, size_t length)
{
    (void)memmove(destination, source, length);
}

void __aeabi_memmove4(void *destination, const void *source, size_t length)
{
    (void)memmove(destination, source, length);
}

void __aeabi_memmove8(void *destination, const void *source, size_t length)
{
    (void)memmove(destination, source, length);
}

void __aeabi_memset(void *destination, size_t length, int value)
{
    (void)memset(destination, value, length);
}

void __aeabi_memset4(void *destination, size_t length, int value)
{
    (void)memset(destination, value, length);
}

void __aeabi_memset8(void *destination, size_t length, int value)
{
    (void)memset(destination, value, length);
}

void __aeabi_memclr(void *destination, size_t length)
{
    (void)memset(destination, 0, length);
}

void __aeabi_memclr4(void *destination, size_t length)
{
    (void)memset(destination, 0, length);
}

void __aeabi_memclr8(void *destination, size_t length)
{
    (void)memset(destination, 0, length);
}
