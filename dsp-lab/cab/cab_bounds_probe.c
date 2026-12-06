/*
 * Guard-page probe for the disabled-branch bound problem.
 *
 * The unfixed branch does `data[2*i] = data[2*i]`, which writes the value that
 * it just read.  A value canary cannot observe such a self-assignment, so this
 * probe places the 128-scalar I/O buffer immediately before an inaccessible
 * page: any access beyond the 128 scalars faults.  The process exits with
 * status 42 on the fault and 0 otherwise, which is what the Python test reads.
 *
 * Usage: cab_bounds_probe <moduleSwitch 0|1> [scalars 128]
 */
#ifndef _WIN32
#  define _GNU_SOURCE 1
#endif

#include "cab_host.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <signal.h>
#include <sys/mman.h>
#include <unistd.h>
#endif

static float *g_buffer;
static size_t g_bytes = 128 * sizeof(float);

#ifdef _WIN32
static LONG CALLBACK fault_handler(EXCEPTION_POINTERS *info)
{
    if (info->ExceptionRecord->ExceptionCode == EXCEPTION_ACCESS_VIOLATION) {
        const ULONG_PTR *arguments = info->ExceptionRecord->ExceptionInformation;
        fprintf(stderr, "cab_bounds_probe: %s access at 0x%llx (first scalar beyond 128)\n",
                arguments[0] ? "write" : "read",
                (unsigned long long)arguments[1]);
        fflush(stderr);
        TerminateProcess(GetCurrentProcess(), 42);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}
#else
static void fault_handler(int signal_number)
{
    static const char message[] = "cab_bounds_probe: access violation beyond 128 scalars\n";
    (void)signal_number;
    if (write(STDERR_FILENO, message, sizeof(message) - 1) < 0) {
        /* nothing sensible to do in a signal handler */
    }
    _exit(42);
}
#endif

static void *guard_page_allocation(void)
{
#ifdef _WIN32
    SYSTEM_INFO info;
    DWORD old_protect;
    unsigned char *memory;
    GetSystemInfo(&info);
    memory = (unsigned char *)VirtualAlloc(NULL, info.dwPageSize * 3,
                                           MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (memory == NULL) {
        return NULL;
    }
    VirtualProtect(memory + info.dwPageSize * 2, info.dwPageSize, PAGE_NOACCESS, &old_protect);
    return memory + info.dwPageSize * 2 - g_bytes;
#else
    long page = sysconf(_SC_PAGESIZE);
    unsigned char *memory = mmap(NULL, (size_t)page * 3, PROT_READ | PROT_WRITE,
                                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (memory == MAP_FAILED) {
        return NULL;
    }
    mprotect(memory + (size_t)page * 2, (size_t)page, PROT_NONE);
    return memory + (size_t)page * 2 - g_bytes;
#endif
}

int main(int argc, char **argv)
{
    uint16_t knobs[CAB_KNOB_COUNT];
    int32_t ir[1024];
    uint16_t tap_tempo = 0;
    uint8_t bypass_type = 0;
    uint8_t module;
    int i;
    double checksum = 0.0;

    if (argc < 2) {
        fprintf(stderr, "usage: %s <moduleSwitch 0|1> [scalars 128]\n", argv[0]);
        return 2;
    }
    module = (uint8_t)(atoi(argv[1]) != 0);
    if (argc > 2) {
        int scalars = atoi(argv[2]);
        if (scalars > 0 && scalars <= CAB_FFT_POINTS) {
            g_bytes = (size_t)scalars * sizeof(float);
        }
    }

#ifdef _WIN32
    AddVectoredExceptionHandler(1, fault_handler);
#else
    {
        struct sigaction action;
        memset(&action, 0, sizeof(action));
        action.sa_handler = fault_handler;
        sigaction(SIGSEGV, &action, NULL);
    }
#endif

    g_buffer = (float *)guard_page_allocation();
    if (g_buffer == NULL) {
        fprintf(stderr, "cab_bounds_probe: allocation failed\n");
        return 3;
    }

    cab_default_knobs(knobs, CAB_KNOB_COUNT);
    cab_set_knobs(knobs, CAB_KNOB_COUNT);
    memset(ir, 0, sizeof(ir));
    ir[0] = 8388608; /* 1.0 in Q23 */
    cab_set_ir_q23(ir, 1024);
    cab_init();

    for (i = 0; i < CAB_FFT_POINTS; i++) {
        g_buffer[i] = 0.25f * (float)((i % 7) - 3);
    }

    IR_CAB_IR_process(g_buffer, (uint16_t)(g_bytes / sizeof(float)),
                      (__IO uint16_t *)knobs, &bypass_type, &module, &tap_tempo, NULL);

    for (i = 0; i < 128; i++) {
        checksum += (double)g_buffer[i] * (double)(i + 1);
    }
    printf("module=%u scalars=%u checksum=%.9f\n", module,
           (unsigned)(g_bytes / sizeof(float)), checksum);
    return 0;
}
