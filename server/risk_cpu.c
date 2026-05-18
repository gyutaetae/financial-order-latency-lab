#include "order_server.h"

#include <math.h>
#include <stdint.h>

double risk_cpu_score(const OrderRequest *order, long iterations) {
    uint64_t state = 1469598103934665603ULL;
    const unsigned char *p = (const unsigned char *)order->user_id;

    while (*p) {
        state ^= (uint64_t)(*p++);
        state *= 1099511628211ULL;
    }

    state ^= (uint64_t)(order->amount * 100.0);
    state *= 1099511628211ULL;
    state ^= (uint64_t)(order->balance * 100.0);
    state *= 1099511628211ULL;
    state ^= (uint64_t)order->tx_count;

    if (iterations < 0) {
        iterations = 0;
    }

    volatile double acc = fmod(order->amount + order->balance + order->tx_count, 997.0);
    for (long i = 0; i < iterations; i++) {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        acc += (double)(state % 1009) * 0.000001;
        if (acc > 1000.0) {
            acc -= 997.0;
        }
    }

    double base = fmod((double)(state % 10000) / 10000.0 + acc / 1000.0, 1.0);
    return base < 0.0 ? 0.0 : base;
}
