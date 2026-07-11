/* AgentPerf core driver — dual-mode.
 *
 *   agentperf_main kernel  <id|name> <work> [seed]     run one kernel, print checksum
 *   agentperf_main worker  [seed]                      warm worker: read "id work seed" lines on
 *                                                       stdin, print checksum per line (native warmpool)
 *   agentperf_main replay  <trajectory.tsv> [seed]     SELF-CONTAINED replay -> the gem5-SE binary.
 *                                                       Runs only the CPU-side kernels; think_us is the
 *                                                       GPU phase and is IGNORED (not CPU work).
 *
 * trajectory.tsv line:  <tool_id_or_name>\t<work>\t<think_us>
 */
#include "kernels.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int parse_id(const char *tok) {
    int id = agentperf_name_to_id(tok);
    if (id >= 0) return id;
    return atoi(tok);
}

static int mode_kernel(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "kernel <id|name> <work> [seed]\n"); return 2; }
    int id = parse_id(argv[2]);
    uint64_t work = strtoull(argv[3], 0, 10);
    uint64_t seed = argc > 4 ? strtoull(argv[4], 0, 10) : 1;
    agentperf_init_for(id, seed);   /* cold call: build only this kernel's working set */
    printf("%llu\n", (unsigned long long)agentperf_run(id, work, seed));
    return 0;
}

static int mode_worker(int argc, char **argv) {
    uint64_t seed = argc > 2 ? strtoull(argv[2], 0, 10) : 1;
    agentperf_init(seed);
    printf("READY\n"); fflush(stdout);
    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        char *a = strtok(line, " \t\n"), *b = strtok(0, " \t\n"), *c = strtok(0, " \t\n");
        if (!a || !b) continue;
        uint64_t r = agentperf_run(parse_id(a), strtoull(b, 0, 10), c ? strtoull(c, 0, 10) : seed);
        printf("%llu\n", (unsigned long long)r); fflush(stdout);
    }
    return 0;
}

static int mode_replay(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "replay <trajectory.tsv> [seed]\n"); return 2; }
    uint64_t seed = argc > 3 ? strtoull(argv[3], 0, 10) : 1;
    agentperf_init(seed);
    FILE *f = strcmp(argv[2], "-") ? fopen(argv[2], "r") : stdin;
    if (!f) { perror("open trajectory"); return 1; }
    char line[256];
    uint64_t acc = 0; long steps = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        char *a = strtok(line, " \t\n"), *b = strtok(0, " \t\n"); /* c=think_us ignored (GPU phase) */
        if (!a || !b) continue;
        acc ^= agentperf_run(parse_id(a), strtoull(b, 0, 10), seed + (uint64_t)steps);
        steps++;
    }
    if (f != stdin) fclose(f);
    printf("steps=%ld checksum=%llu\n", steps, (unsigned long long)acc);
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: agentperf_main kernel|worker|replay ...\n"); return 2; }
    if (!strcmp(argv[1], "kernel")) return mode_kernel(argc, argv);
    if (!strcmp(argv[1], "worker")) return mode_worker(argc, argv);
    if (!strcmp(argv[1], "replay")) return mode_replay(argc, argv);
    fprintf(stderr, "unknown mode %s\n", argv[1]);
    return 2;
}
