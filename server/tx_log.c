#include "order_server.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int tx_log_open(TxLog *log, const char *path, int fsync_every) {
    memset(log, 0, sizeof(*log));
    log->fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (log->fd < 0) {
        return -1;
    }
    log->fsync_every = fsync_every;
    pthread_mutex_init(&log->lock, NULL);
    return 0;
}

int tx_log_append(TxLog *log, const OrderRequest *order, double risk_score, long latency_us) {
    char line[MAX_LINE];
    int len = snprintf(line, sizeof(line), "%s,%.2f,%.2f,%ld,%s,%s,%.6f,%ld\n",
                       order->user_id,
                       order->amount,
                       order->balance,
                       order->tx_count,
                       order->region,
                       order->merchant,
                       risk_score,
                       latency_us);
    if (len < 0 || (size_t)len >= sizeof(line)) {
        errno = EINVAL;
        return -1;
    }

    pthread_mutex_lock(&log->lock);
    ssize_t written = write(log->fd, line, (size_t)len);
    int rc = 0;
    if (written != len) {
        rc = -1;
    } else {
        log->write_count++;
        if (log->fsync_every > 0 && log->write_count % log->fsync_every == 0) {
            rc = fsync(log->fd);
        }
    }
    pthread_mutex_unlock(&log->lock);
    return rc;
}

void tx_log_close(TxLog *log) {
    if (log->fd >= 0) {
        close(log->fd);
        log->fd = -1;
        pthread_mutex_destroy(&log->lock);
    }
}
