#ifndef ORDER_SERVER_H
#define ORDER_SERVER_H

#include <pthread.h>
#include <stddef.h>

#define MAX_LINE 1024
#define MAX_QUEUE 1024
#define DEFAULT_PORT 9000
#define DEFAULT_WORKERS 4
#define DEFAULT_GPU_HOST "127.0.0.1"
#define DEFAULT_GPU_PORT 9100

typedef struct {
    char user_id[64];
    double amount;
    double balance;
    long tx_count;
    char region[32];
    char merchant[64];
} OrderRequest;

typedef struct {
    int fd;
    int fsync_every;
    long write_count;
    pthread_mutex_t lock;
} TxLog;

typedef struct {
    int port;
    int workers;
    char scenario[32];
    long cpu_work;
    char log_file[256];
    int fsync_every;
    char gpu_host[128];
    int gpu_port;
    int enable_log;
    int enable_gpu;
    TxLog tx_log;
} ServerConfig;

long monotonic_us(void);
double risk_cpu_score(const OrderRequest *order, long iterations);
int tx_log_open(TxLog *log, const char *path, int fsync_every);
int tx_log_append(TxLog *log, const OrderRequest *order, double risk_score, long latency_us);
void tx_log_close(TxLog *log);
int gpu_score_request(const char *host, int port, const OrderRequest *order, double *score, long *latency_us);

#endif
