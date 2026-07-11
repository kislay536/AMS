/* AgentPerf portable tool-kernel library.
 * Each kernel reproduces the microarchitectural signature of one tool class.
 * Portable C99, static buffers only (no threads / heavy malloc) so the SAME code
 * runs natively, in gem5 SE, and can be traced for ChampSim.
 */
#ifndef AGENTPERF_KERNELS_H
#define AGENTPERF_KERNELS_H
#include <stdint.h>

enum { K_HASH = 0, K_PARSE = 1, K_COMPILE = 2, K_RETRIEVE = 3, K_INTERP = 4, K_NUM = 5 };
extern const char *const AGENTPERF_KERNEL_NAMES[K_NUM];

void     agentperf_init(uint64_t seed);          /* eager: build ALL buffers (warm worker/replay) */
void     agentperf_init_for(int id, uint64_t seed); /* lazy: build only kernel id's working set (cold call) */
uint64_t agentperf_run(int id, uint64_t work, uint64_t seed);
int      agentperf_name_to_id(const char *name); /* -1 if unknown */

uint64_t k_hash(uint64_t work, uint64_t seed);      /* streaming ALU  (compress/encode) */
uint64_t k_parse(uint64_t work, uint64_t seed);     /* branchy scan   (script/JSON args) */
uint64_t k_compile(uint64_t work, uint64_t seed);   /* scatter + branch (code exec)      */
uint64_t k_retrieve(uint64_t work, uint64_t seed);  /* pointer chase  (vector DB / RAG)  */
uint64_t k_interp(uint64_t work, uint64_t seed);    /* indirect branch (interpreter)     */

#endif
