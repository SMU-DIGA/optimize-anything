/* Fixed single-thread sentinel for rsi-final-4. No solver code.
 *
 * An integer loop followed by a walk over 64 MiB. Prints the elapsed
 * monotonic nanoseconds of the work and a checksum that must never change.
 * The constants are part of the protocol evidence. Do not tune them.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define BYTES (64u << 20)
#define MIX 435000000ull
#define PASSES 35

static uint64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
}

int main(void) {
    uint64_t *cells = malloc(BYTES);
    size_t count = BYTES / sizeof *cells;
    if (!cells) return 2;
    /* Touch every page before the clock starts. */
    for (size_t i = 0; i < count; i++) cells[i] = i * 0x9e3779b97f4a7c15ull;
    uint64_t start = now();
    uint64_t x = 0x243f6a8885a308d3ull, sum = 0;
    for (uint64_t i = 0; i < MIX; i++) {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        sum += x & 0xff;
    }
    for (int pass = 0; pass < PASSES; pass++) {
        /* One cell per cache line, with a stride that defeats the adjacent-line prefetcher. */
        size_t at = (size_t)pass;
        for (size_t i = 0; i < count / 8; i++) {
            sum += cells[at];
            cells[at] ^= sum;
            at = (at + 8 * 4099) % count;
        }
    }
    uint64_t elapsed = now() - start;
    printf("%llu %016llx\n", (unsigned long long)elapsed, (unsigned long long)sum);
    free(cells);
    return 0;
}
