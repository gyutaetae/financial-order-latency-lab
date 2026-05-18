CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra -pedantic -std=c11 -D_POSIX_C_SOURCE=200809L
LDFLAGS ?=
LDLIBS ?= -pthread -lm

OBJS = order_server.o risk_cpu.o tx_log.o gpu_client.o metrics.o

.PHONY: all clean

all: order_server

order_server: $(OBJS)
	$(CC) $(LDFLAGS) -o $@ $(OBJS) $(LDLIBS)

%.o: %.c order_server.h
	$(CC) $(CFLAGS) -c $< -o $@

clean:
	rm -f $(OBJS) order_server
