# AgentPerf kernel-core build.
#   make            -> native binary (this host's uarch), for the native harness
#   make static     -> portable static binary, for gem5 SE / mounting into containers
#   make riscv      -> static RISC-V binary for gem5 SE (needs riscv64-linux-gnu-gcc)
#   make arm        -> static ARM64 binary for gem5 SE (needs aarch64-linux-gnu-gcc)
CC      ?= cc
CFLAGS  ?= -O2 -std=c99 -Wall -Wextra
SRC      = kernels.c agentperf_main.c

native: $(SRC) kernels.h
	$(CC) $(CFLAGS) -march=native -o agentperf_main $(SRC)

static: $(SRC) kernels.h
	$(CC) $(CFLAGS) -static -o agentperf_main.static $(SRC)

riscv: $(SRC) kernels.h
	riscv64-linux-gnu-gcc $(CFLAGS) -static -o agentperf_main.rv64 $(SRC)

arm: $(SRC) kernels.h
	aarch64-linux-gnu-gcc $(CFLAGS) -static -o agentperf_main.arm64 $(SRC)

clean:
	rm -f agentperf_main agentperf_main.static agentperf_main.rv64 agentperf_main.arm64

.PHONY: native static riscv arm clean
