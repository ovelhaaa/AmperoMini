/*
 * DWT_CYCCNT cycle statistics for init and process calls.
 */
#ifndef AMP_BENCH_H
#define AMP_BENCH_H

#include <stdint.h>

#define AMP_BENCH_INIT_CAPACITY 64u
#define AMP_BENCH_PROCESS_CAPACITY 512u
#define AMP_BENCH_FRAMES_PER_BLOCK 64u

typedef struct {
    uint32_t total;
    uint32_t count;
    uint32_t minimum;
    uint32_t median;
    uint32_t p95;
    uint32_t p99;
    uint32_t maximum;
    uint32_t cycles_per_frame;
} bench_stats;

void bench_init(void);
uint32_t bench_now(void);

void bench_record_init(uint32_t cycles);
void bench_record_process(uint32_t cycles);

bench_stats bench_summary_init(void);
bench_stats bench_summary_process(void);

#endif /* AMP_BENCH_H */
