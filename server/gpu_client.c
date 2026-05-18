#include "order_server.h"

#include <errno.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static int connect_tcp(const char *host, int port) {
    char port_text[16];
    struct addrinfo hints;
    struct addrinfo *result = NULL;
    struct addrinfo *rp = NULL;
    int fd = -1;

    snprintf(port_text, sizeof(port_text), "%d", port);
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;

    if (getaddrinfo(host, port_text, &hints, &result) != 0) {
        return -1;
    }

    for (rp = result; rp != NULL; rp = rp->ai_next) {
        fd = socket(rp->ai_family, rp->ai_socktype, rp->ai_protocol);
        if (fd < 0) {
            continue;
        }
        if (connect(fd, rp->ai_addr, rp->ai_addrlen) == 0) {
            break;
        }
        close(fd);
        fd = -1;
    }

    freeaddrinfo(result);
    return fd;
}

static int read_line(int fd, char *buf, size_t len) {
    size_t pos = 0;
    while (pos + 1 < len) {
        char ch;
        ssize_t n = recv(fd, &ch, 1, 0);
        if (n <= 0) {
            return -1;
        }
        if (ch == '\n') {
            break;
        }
        buf[pos++] = ch;
    }
    buf[pos] = '\0';
    return 0;
}

int gpu_score_request(const char *host, int port, const OrderRequest *order, double *score, long *latency_us) {
    int fd = connect_tcp(host, port);
    if (fd < 0) {
        return -1;
    }

    char request[MAX_LINE];
    int hour = (int)(order->tx_count % 24);
    double avg_amount = order->tx_count > 0 ? order->balance / (double)order->tx_count : order->amount;
    int len = snprintf(request, sizeof(request), "SCORE %.2f %d %.2f %s %s %.2f %ld\n",
                       order->amount,
                       hour,
                       avg_amount,
                       order->region,
                       order->merchant,
                       order->balance,
                       order->tx_count);
    if (len < 0 || (size_t)len >= sizeof(request)) {
        close(fd);
        errno = EINVAL;
        return -1;
    }

    size_t sent = 0;
    while (sent < (size_t)len) {
        ssize_t n = send(fd, request + sent, (size_t)len - sent, 0);
        if (n <= 0) {
            close(fd);
            return -1;
        }
        sent += (size_t)n;
    }

    char response[MAX_LINE];
    if (read_line(fd, response, sizeof(response)) != 0) {
        close(fd);
        return -1;
    }
    close(fd);

    if (sscanf(response, "SCORE %lf %ld", score, latency_us) != 2) {
        errno = EPROTO;
        return -1;
    }
    return 0;
}
