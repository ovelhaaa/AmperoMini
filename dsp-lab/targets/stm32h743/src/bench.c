#include "bench.h"

#include <stdbool.h>

#include "system.h"

static uint32_t s_init_samples[AMP_BENCH_INIT_CAPACITY];
static uint32_t s_process_samples[AMP_BENCH_PROCESS_CAPACITY];
static uint32_t s_init_head;
static uint32_t s_process_head;
static uint32_t s_init_calls;
static uint32_t s_process_calls;
static uint32_t s_init_min;
static uint32_t s_init_max;
static uint32_t s_process_min;
static uint32_t s_process_max;

void bench_init(void)
{
    s_init_head = 0u;
    s_process_head = 0u;
    s_init_calls = 0u;
    s_process_calls = 0u;
    s_init_min = 0xFFFFFFFFu;
    s_init_max = 0u;
    s_process_min = 0xFFFFFFFFu;
    s_process_max = 0u;
}

uint32_t bench_now(void)
{
    return dwt_cycles();
}

void bench_record_init(uint32_t cycles)
{
    s_init_samples[s_init_head] = cycles;
    s_init_head = (s_init_head + 1u) % AMP_BENCH_INIT_CAPACITY;
    ++s_init_calls;
    if (cycles < s_init_min) {
        s_init_min = cycles;
    }
    if (cycles > s_init_max) {
        s_init_max = cycles;
    }
}

void bench_record_process(uint32_t cycles)
{
    s_process_samples[s_process_head] = cycles;
    s_process_head = (s_process_head + 1u) % AMP_BENCH_PROCESS_CAPACITY;
    ++s_process_calls;
    if (cycles < s_process_min) {
        s_process_min = cycles;
    }
    if (cycles > s_process_max) {
        s_process_max = cycles;
    }
}

static uint32_t used_samples(uint32_t calls, uint32_t capacity)
{
    return (calls < capacity) ? calls : capacity;
}

static void copy_samples(const uint32_t *ring, uint32_t capacity, uint32_t used,
                         uint32_t *out)
{
    uint32_t index;

    for (index = 0u; index < used; ++index) {
        out[index] = ring[index % capacity];
    }
}

static void sort_u32(uint32_t *values, uint32_t count)
{
    uint32_t index;

    for (index = 1u; index < count; ++index) {
        uint32_t value = values[index];
        uint32_t position = index;

        while (position > 0u && values[position - 1u] > value) {
            values[position] = values[position - 1u];
            --position;
        }
        values[position] = value;
    }
}

static uint32_t percentile(const uint32_t *sorted, uint32_t count, uint32_t percent)
{
    uint32_t rank;

    if (count == 0u) {
        return 0u;
    }
    rank = (percent * count + 99u) / 100u;
    if (rank == 0u) {
        rank = 1u;
    }
    if (rank > count) {
        rank = count;
    }
    return sorted[rank - 1u];
}

static bench_stats summarize(const uint32_t *ring, uint32_t capacity,
                             uint32_t calls, uint32_t minimum, uint32_t maximum,
                             bool per_frame)
{
    uint32_t scratch[AMP_BENCH_PROCESS_CAPACITY];
    uint32_t used = used_samples(calls, capacity);
    bench_stats stats;

    stats.total = calls;
    stats.count = used;
    stats.minimum = 0u;
    stats.median = 0u;
    stats.p95 = 0u;
    stats.p99 = 0u;
    stats.maximum = 0u;
    stats.cycles_per_frame = 0u;
    if (used == 0u) {
        return stats;
    }

    copy_samples(ring, capacity, used, scratch);
    sort_u32(scratch, used);
    stats.minimum = (minimum == 0xFFFFFFFFu) ? scratch[0] : minimum;
    stats.maximum = maximum;
    stats.median = percentile(scratch, used, 50u);
    stats.p95 = percentile(scratch, used, 95u);
    stats.p99 = percentile(scratch, used, 99u);
    if (per_frame && AMP_BENCH_FRAMES_PER_BLOCK != 0u) {
        stats.cycles_per_frame = stats.median / AMP_BENCH_FRAMES_PER_BLOCK;
    }
    return stats;
}

bench_stats bench_summary_init(void)
{
    return summarize(s_init_samples, AMP_BENCH_INIT_CAPACITY, s_init_calls,
                     s_init_min, s_init_max, false);
}

bench_stats bench_summary_process(void)
{
    return summarize(s_process_samples, AMP_BENCH_PROCESS_CAPACITY, s_process_calls,
                     s_process_min, s_process_max, true);
}
