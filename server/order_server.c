#include "order_server.h"

#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

typedef struct {
    int fds[MAX_QUEUE];
    int head;
    int tail;
    int count;
    pthread_mutex_t lock;
    pthread_cond_t not_empty;
    pthread_cond_t not_full;
} ConnQueue;

static volatile sig_atomic_t g_running = 1;
static volatile sig_atomic_t g_listener_fd = -1;
static ServerConfig g_config;
static ConnQueue g_queue;

static void on_signal(int sig) {
    (void)sig;
    g_running = 0;
    if (g_listener_fd >= 0) {
        close((int)g_listener_fd);
    }
}

static void queue_init(ConnQueue *q) {
    memset(q, 0, sizeof(*q));
    pthread_mutex_init(&q->lock, NULL);
    pthread_cond_init(&q->not_empty, NULL);
    pthread_cond_init(&q->not_full, NULL);
}

static void queue_push(ConnQueue *q, int fd) {
    pthread_mutex_lock(&q->lock);
    while (q->count == MAX_QUEUE && g_running) {
        pthread_cond_wait(&q->not_full, &q->lock);
    }
    if (!g_running) {
        pthread_mutex_unlock(&q->lock);
        close(fd);
        return;
    }
    q->fds[q->tail] = fd;
    q->tail = (q->tail + 1) % MAX_QUEUE;
    q->count++;
    pthread_cond_signal(&q->not_empty);
    pthread_mutex_unlock(&q->lock);
}

static int queue_pop(ConnQueue *q) {
    pthread_mutex_lock(&q->lock);
    while (q->count == 0 && g_running) {
        pthread_cond_wait(&q->not_empty, &q->lock);
    }
    if (q->count == 0) {
        pthread_mutex_unlock(&q->lock);
        return -1;
    }
    int fd = q->fds[q->head];
    q->head = (q->head + 1) % MAX_QUEUE;
    q->count--;
    pthread_cond_signal(&q->not_full);
    pthread_mutex_unlock(&q->lock);
    return fd;
}

static void print_help(const char *argv0) {
    printf("Usage: %s [options]\n", argv0);
    printf("\nOptions:\n");
    printf("  --port N              TCP listen port (default: %d)\n", DEFAULT_PORT);
    printf("  --workers N           Fixed worker thread count (default: %d)\n", DEFAULT_WORKERS);
    printf("  --scenario NAME       baseline, cpu-contention, sync-log, gpu-scoring, combined, mitigated\n");
    printf("  --cpu-work N          CPU risk check iterations\n");
    printf("  --log-file PATH       Enable append-only transaction log\n");
    printf("  --fsync-every N       fsync log every N writes; 0 disables fsync\n");
    printf("  --gpu-host HOST       Enable GPU scoring TCP client (default host: %s)\n", DEFAULT_GPU_HOST);
    printf("  --gpu-port N          GPU scoring TCP port (default: %d)\n", DEFAULT_GPU_PORT);
    printf("  --help                Show this help\n");
}

static int parse_int_arg(const char *value, int min, const char *name) {
    char *end = NULL;
    long parsed = strtol(value, &end, 10);
    if (!value[0] || *end || parsed < min || parsed > 2147483647L) {
        fprintf(stderr, "Invalid %s: %s\n", name, value);
        exit(2);
    }
    return (int)parsed;
}

static long parse_long_arg(const char *value, long min, const char *name) {
    char *end = NULL;
    long parsed = strtol(value, &end, 10);
    if (!value[0] || *end || parsed < min) {
        fprintf(stderr, "Invalid %s: %s\n", name, value);
        exit(2);
    }
    return parsed;
}

static void init_config(ServerConfig *cfg) {
    memset(cfg, 0, sizeof(*cfg));
    cfg->port = DEFAULT_PORT;
    cfg->workers = DEFAULT_WORKERS;
    cfg->cpu_work = 0;
    cfg->fsync_every = 0;
    cfg->gpu_port = DEFAULT_GPU_PORT;
    cfg->tx_log.fd = -1;
    snprintf(cfg->scenario, sizeof(cfg->scenario), "baseline");
    snprintf(cfg->gpu_host, sizeof(cfg->gpu_host), "%s", DEFAULT_GPU_HOST);
}

static void apply_scenario_defaults(ServerConfig *cfg, int cpu_work_set, int fsync_set, int log_file_set, int gpu_set) {
    if (strcmp(cfg->scenario, "cpu-contention") == 0) {
        if (!cpu_work_set) {
            cfg->cpu_work = 50000;
        }
    } else if (strcmp(cfg->scenario, "sync-log") == 0) {
        if (!log_file_set) {
            snprintf(cfg->log_file, sizeof(cfg->log_file), "results/tx.log");
            cfg->enable_log = 1;
        }
        if (!fsync_set) {
            cfg->fsync_every = 1;
        }
    } else if (strcmp(cfg->scenario, "gpu-scoring") == 0) {
        if (!gpu_set) {
            cfg->enable_gpu = 1;
        }
    } else if (strcmp(cfg->scenario, "combined") == 0) {
        if (!cpu_work_set) {
            cfg->cpu_work = 50000;
        }
        if (!log_file_set) {
            snprintf(cfg->log_file, sizeof(cfg->log_file), "results/tx.log");
            cfg->enable_log = 1;
        }
        if (!fsync_set) {
            cfg->fsync_every = 1;
        }
        if (!gpu_set) {
            cfg->enable_gpu = 1;
        }
    } else if (strcmp(cfg->scenario, "mitigated") == 0) {
        if (!cpu_work_set) {
            cfg->cpu_work = 10000;
        }
        if (!log_file_set) {
            snprintf(cfg->log_file, sizeof(cfg->log_file), "results/tx.log");
            cfg->enable_log = 1;
        }
        if (!fsync_set) {
            cfg->fsync_every = 100;
        }
    } else if (strcmp(cfg->scenario, "baseline") != 0) {
        fprintf(stderr, "Unknown scenario: %s\n", cfg->scenario);
        exit(2);
    }
}

static void parse_args(ServerConfig *cfg, int argc, char **argv) {
    int cpu_work_set = 0;
    int fsync_set = 0;
    int log_file_set = 0;
    int gpu_set = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--help") == 0) {
            print_help(argv[0]);
            exit(0);
        } else if (strcmp(argv[i], "--port") == 0 && i + 1 < argc) {
            cfg->port = parse_int_arg(argv[++i], 1, "port");
        } else if (strcmp(argv[i], "--workers") == 0 && i + 1 < argc) {
            cfg->workers = parse_int_arg(argv[++i], 1, "workers");
        } else if (strcmp(argv[i], "--scenario") == 0 && i + 1 < argc) {
            snprintf(cfg->scenario, sizeof(cfg->scenario), "%s", argv[++i]);
        } else if (strcmp(argv[i], "--cpu-work") == 0 && i + 1 < argc) {
            cfg->cpu_work = parse_long_arg(argv[++i], 0, "cpu-work");
            cpu_work_set = 1;
        } else if (strcmp(argv[i], "--log-file") == 0 && i + 1 < argc) {
            snprintf(cfg->log_file, sizeof(cfg->log_file), "%s", argv[++i]);
            cfg->enable_log = 1;
            log_file_set = 1;
        } else if (strcmp(argv[i], "--fsync-every") == 0 && i + 1 < argc) {
            cfg->fsync_every = parse_int_arg(argv[++i], 0, "fsync-every");
            fsync_set = 1;
        } else if (strcmp(argv[i], "--gpu-host") == 0 && i + 1 < argc) {
            snprintf(cfg->gpu_host, sizeof(cfg->gpu_host), "%s", argv[++i]);
            cfg->enable_gpu = 1;
            gpu_set = 1;
        } else if (strcmp(argv[i], "--gpu-port") == 0 && i + 1 < argc) {
            cfg->gpu_port = parse_int_arg(argv[++i], 1, "gpu-port");
            cfg->enable_gpu = 1;
            gpu_set = 1;
        } else {
            fprintf(stderr, "Unknown or incomplete option: %s\n", argv[i]);
            fprintf(stderr, "Run with --help for usage.\n");
            exit(2);
        }
    }

    apply_scenario_defaults(cfg, cpu_work_set, fsync_set, log_file_set, gpu_set);
}

static int parse_order(const char *line, OrderRequest *order) {
    char command[16];
    int fields = sscanf(line, "%15s %63s %lf %lf %ld %31s %63s",
                        command,
                        order->user_id,
                        &order->amount,
                        &order->balance,
                        &order->tx_count,
                        order->region,
                        order->merchant);
    if (fields != 7 || strcmp(command, "ORDER") != 0) {
        return -1;
    }
    return 0;
}

static int send_all(int fd, const char *buf, size_t len) {
    size_t sent = 0;
    while (sent < len) {
        ssize_t n = send(fd, buf + sent, len - sent, 0);
        if (n <= 0) {
            return -1;
        }
        sent += (size_t)n;
    }
    return 0;
}

static void send_err(int fd, const char *reason) {
    char line[MAX_LINE];
    int len = snprintf(line, sizeof(line), "ERR %s\n", reason);
    if (len > 0 && (size_t)len < sizeof(line)) {
        send_all(fd, line, (size_t)len);
    }
}

static void process_line(int fd, const char *line) {
    OrderRequest order;
    memset(&order, 0, sizeof(order));
    long start = monotonic_us();

    if (parse_order(line, &order) != 0) {
        send_err(fd, "bad_request");
        return;
    }

    double risk_score = risk_cpu_score(&order, g_config.cpu_work);
    if (g_config.enable_gpu) {
        double gpu_score = 0.0;
        long gpu_latency_us = 0;
        if (gpu_score_request(g_config.gpu_host, g_config.gpu_port, &order, &gpu_score, &gpu_latency_us) != 0) {
            send_err(fd, "gpu_unavailable");
            return;
        }
        risk_score = (risk_score + gpu_score) / 2.0;
    }

    long latency_us = monotonic_us() - start;
    if (g_config.enable_log) {
        if (tx_log_append(&g_config.tx_log, &order, risk_score, latency_us) != 0) {
            send_err(fd, "log_write_failed");
            return;
        }
        latency_us = monotonic_us() - start;
    }

    char response[MAX_LINE];
    int len = snprintf(response, sizeof(response), "OK %ld %.6f\n", latency_us, risk_score);
    if (len <= 0 || (size_t)len >= sizeof(response)) {
        send_err(fd, "response_too_large");
        return;
    }
    send_all(fd, response, (size_t)len);
}

static void handle_connection(int fd) {
    char line[MAX_LINE];
    size_t pos = 0;

    while (g_running) {
        char ch;
        ssize_t n = recv(fd, &ch, 1, 0);
        if (n == 0) {
            break;
        }
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            break;
        }
        if (ch == '\r') {
            continue;
        }
        if (ch == '\n') {
            line[pos] = '\0';
            if (pos > 0) {
                process_line(fd, line);
            }
            pos = 0;
            continue;
        }
        if (pos + 1 >= sizeof(line)) {
            send_err(fd, "line_too_long");
            pos = 0;
            continue;
        }
        line[pos++] = ch;
    }

    close(fd);
}

static void *worker_main(void *arg) {
    (void)arg;
    while (g_running) {
        int fd = queue_pop(&g_queue);
        if (fd >= 0) {
            handle_connection(fd);
        }
    }
    return NULL;
}

static int create_listener(int port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        return -1;
    }

    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons((uint16_t)port);

    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return -1;
    }
    if (listen(fd, 128) != 0) {
        close(fd);
        return -1;
    }
    return fd;
}

int main(int argc, char **argv) {
    init_config(&g_config);
    parse_args(&g_config, argc, argv);

    if (g_config.enable_log) {
        if (tx_log_open(&g_config.tx_log, g_config.log_file, g_config.fsync_every) != 0) {
            perror("open transaction log");
            return 1;
        }
    }

    int listener = create_listener(g_config.port);
    if (listener < 0) {
        perror("listen");
        tx_log_close(&g_config.tx_log);
        return 1;
    }

    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_signal;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);
    g_listener_fd = listener;

    queue_init(&g_queue);
    pthread_t *threads = calloc((size_t)g_config.workers, sizeof(*threads));
    if (!threads) {
        perror("calloc");
        close(listener);
        tx_log_close(&g_config.tx_log);
        return 1;
    }

    for (int i = 0; i < g_config.workers; i++) {
        if (pthread_create(&threads[i], NULL, worker_main, NULL) != 0) {
            perror("pthread_create");
            close(listener);
            free(threads);
            tx_log_close(&g_config.tx_log);
            return 1;
        }
    }

    fprintf(stderr, "order_server listening on port %d with %d workers, scenario=%s\n",
            g_config.port, g_config.workers, g_config.scenario);

    while (g_running) {
        int fd = accept(listener, NULL, NULL);
        if (fd < 0) {
            if (errno == EINTR) {
                continue;
            }
            if (g_running) {
                perror("accept");
            }
            break;
        }
        queue_push(&g_queue, fd);
    }

    close(listener);
    g_listener_fd = -1;
    pthread_mutex_lock(&g_queue.lock);
    pthread_cond_broadcast(&g_queue.not_empty);
    pthread_cond_broadcast(&g_queue.not_full);
    pthread_mutex_unlock(&g_queue.lock);

    for (int i = 0; i < g_config.workers; i++) {
        pthread_join(threads[i], NULL);
    }
    free(threads);
    tx_log_close(&g_config.tx_log);
    return 0;
}
