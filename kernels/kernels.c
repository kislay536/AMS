/* AgentPerf tool-kernel library — implementations. See kernels.h. */
#include "kernels.h"
#include <string.h>

const char *const AGENTPERF_KERNEL_NAMES[K_NUM] = {
    "hash", "parse", "compile", "retrieve", "interp"
};

/* --- static buffers (sized to exceed the 12 MB LLC where locality matters) --- */
#define BUF_BYTES  (4u << 20)          /* 4 MB streaming/scatter buffer            */
#define CHASE_N    (8u << 20)          /* 8M * 4B = 32 MB random pointer-chase set  */
#define PROG_N     (1u << 16)          /* 64K bytecodes for the interpreter         */

static unsigned char sbuf[BUF_BYTES];
static uint32_t      chase[CHASE_N];
static uint8_t       prog[PROG_N];
static unsigned char classtab[256];   /* char -> token class, for table-driven parse */

static uint64_t splitmix(uint64_t *s) {
    uint64_t z = (*s += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

static int sbuf_ok, chase_ok, prog_ok;

static void build_sbuf(uint64_t seed) {
    uint64_t s = seed ? seed : 0x1234567ULL;
    for (uint32_t i = 0; i < BUF_BYTES; i++) sbuf[i] = (unsigned char)(splitmix(&s));
    for (int c = 0; c < 256; c++) {                 /* alpha=1 digit=2 space=3 punct=4 */
        unsigned char lc = (unsigned char)(c | 32);
        classtab[c] = (lc >= 'a' && lc <= 'z') ? 1 : (c >= '0' && c <= '9') ? 2
                     : (c == ' ' || c == '\n' || c == '\t') ? 3 : 4;
    }
    sbuf_ok = 1;
}
static void build_prog(uint64_t seed) {
    uint64_t s = (seed ? seed : 0x1234567ULL) ^ 0xABCDEF;
    for (uint32_t i = 0; i < PROG_N; i++) prog[i] = (uint8_t)(splitmix(&s));
    prog_ok = 1;
}
static void build_chase(uint64_t seed) {   /* random permutation -> cache-missing hops */
    uint64_t s = (seed ? seed : 0x1234567ULL) ^ 0x5A5A5A;
    for (uint32_t i = 0; i < CHASE_N; i++) chase[i] = i;
    for (uint32_t i = CHASE_N - 1; i > 0; i--) {
        uint32_t j = (uint32_t)(splitmix(&s) % (i + 1));
        uint32_t t = chase[i]; chase[i] = chase[j]; chase[j] = t;
    }
    chase_ok = 1;
}

void agentperf_init(uint64_t seed) {            /* eager: everything */
    build_sbuf(seed); build_prog(seed); build_chase(seed);
}

void agentperf_init_for(int id, uint64_t seed) { /* lazy: only what kernel `id` needs */
    switch (id) {
        case K_HASH: case K_PARSE: case K_COMPILE: if (!sbuf_ok)  build_sbuf(seed);  break;
        case K_RETRIEVE:                           if (!chase_ok) build_chase(seed); break;
        case K_INTERP:                             if (!prog_ok)  build_prog(seed);  break;
        default: break;
    }
}

static inline uint64_t load64(const unsigned char *p) { uint64_t v; memcpy(&v, p, 8); return v; }

/* streaming read + heavy ALU mixing — high IPC, prefetch-friendly (Snappy-like) */
uint64_t k_hash(uint64_t work, uint64_t seed) {
    uint64_t h = seed ? seed : 0x9e3779b97f4a7c15ULL, pos = 0;
    for (uint64_t i = 0; i < work; i++) {
        h ^= load64(&sbuf[pos & (BUF_BYTES - 8)]);
        h *= 0x100000001b3ULL; h ^= h >> 29;
        pos += 8;
    }
    return h;
}

/* table-driven tokenizer: streaming loads + class-table lookup + token-boundary
 * branch — matches a native word/token scanner (wc-like): high Dref, branchy */
uint64_t k_parse(uint64_t work, uint64_t seed) {
    uint64_t acc = 0, pos = seed % BUF_BYTES;
    unsigned char prev = 0;
    for (uint64_t i = 0; i < work; i++) {
        unsigned char c  = sbuf[pos];          /* stream load  */
        unsigned char cl = classtab[c];        /* table load   */
        acc += cl;
        if (cl != prev) { acc += (pos & 7); prev = cl; }   /* token boundary */
        pos = (pos + 1) & (BUF_BYTES - 1);
    }
    return acc;
}

/* branchy updates over a small hot working set (symbol-table-like): nested
 * data-dependent branches, moderate misses — matches a compiler's inner loops */
uint64_t k_compile(uint64_t work, uint64_t seed) {
    const uint32_t HOT = 256u << 10;           /* 256 KB hot region (fits L2)   */
    uint64_t acc = 0, x = seed | 1;
    for (uint64_t i = 0; i < work; i++) {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        uint32_t idx = (uint32_t)(x % HOT);
        unsigned char v = sbuf[idx];           /* load */
        if (v & 1) { if (v & 2) { sbuf[idx] = v + 1; acc += v; }
                     else       { sbuf[idx] = v ^ 7; acc += idx & 15; } }
        else       { if (v & 4) { sbuf[idx] = v + 3; acc ^= v; }
                     else       {                    acc += 1; } }
    }
    return acc;
}

/* random pointer chase over a permutation — memory-latency bound, low IPC */
uint64_t k_retrieve(uint64_t work, uint64_t seed) {
    uint32_t idx = (uint32_t)(seed % CHASE_N);
    uint64_t acc = 0;
    for (uint64_t i = 0; i < work; i++) { idx = chase[idx]; acc += idx; }
    return acc;
}

/* bytecode dispatch via function-pointer table — megamorphic indirect branch */
static uint64_t op0(uint64_t s){return s + 1;}      static uint64_t op1(uint64_t s){return s ^ 0x5bd1e995ULL;}
static uint64_t op2(uint64_t s){return s * 3;}       static uint64_t op3(uint64_t s){return (s >> 1) | (s << 63);}
static uint64_t op4(uint64_t s){return s - 0x9e37ULL;} static uint64_t op5(uint64_t s){return s + (s << 3);}
static uint64_t op6(uint64_t s){return s ^ (s >> 11);} static uint64_t op7(uint64_t s){return s * 0x2545F4914F6CDD1DULL;}
typedef uint64_t (*op_fn)(uint64_t);
static op_fn optab[8] = { op0, op1, op2, op3, op4, op5, op6, op7 };

/* dispatch every iteration, but each "bytecode body" does real ALU work so the
 * indirect-branch frequency per instruction matches a real interpreter (CPython
 * does many ops per dispatch). Small prog window stays cache-resident. */
#define PROG_MASK 0x0FFF                       /* 4 KB dispatch window (cache-resident) */
uint64_t k_interp(uint64_t work, uint64_t seed) {
    uint64_t s = seed | 1;
    for (uint64_t i = 0; i < work; i++) {
        uint8_t op = prog[(uint32_t)((i ^ (s >> 3)) & PROG_MASK)] & 7;   /* indirect target */
        s = optab[op](s);
        s ^= s >> 13; s *= 0xff51afd7ed558ccdULL; s ^= s >> 33;          /* bytecode-body work */
        s += (s << 7) ^ (s >> 5);
    }
    return s;
}

uint64_t agentperf_run(int id, uint64_t work, uint64_t seed) {
    switch (id) {
        case K_HASH:     return k_hash(work, seed);
        case K_PARSE:    return k_parse(work, seed);
        case K_COMPILE:  return k_compile(work, seed);
        case K_RETRIEVE: return k_retrieve(work, seed);
        case K_INTERP:   return k_interp(work, seed);
        default:         return 0;
    }
}

int agentperf_name_to_id(const char *name) {
    for (int i = 0; i < K_NUM; i++) if (strcmp(name, AGENTPERF_KERNEL_NAMES[i]) == 0) return i;
    return -1;
}
