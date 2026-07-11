"""
AMS tool set + containerized executor + capacity-limited warm pool.

A "tool call" runs the tool's mapped kernel (real CPU work) inside a container.
Each tool has a per-tool COLD-START COST (`load_mb` streamed on warming) so tools
differ in warm cost — which is what makes *predicting the right one to pre-warm*
matter under a limited pool. Reuses the DockerWarm pattern from replay/backends.py
and the tool->kernel idea from record/record.py.

Provisioners:
  ColdRunner        -- fresh `docker run` per call (spawn + load + kernel)   [baseline]
  Pool(K)           -- K pre-started containers; warm hit skips the load.
                       .run_tool(tool)  (agent path)   .prewarm(tool)  (AMS, out-of-band)
"""
import os, subprocess, threading, time, uuid

KDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kernels")
IMG = "ubuntu:24.04"
STATIC = "/ap/agentperf_main.static"

# tool -> (kernel, work, load_mb).  load_mb = per-tool cold-start cost (streamed MB).
TOOLS = {
    "python":   ("interp",   200000,  60),   # interpreter/runtime
    "parse":    ("parse",    400000,  40),   # light text tool
    "compress": ("hash",     400000,  80),   # encode/compress
    "search":   ("retrieve", 100000, 200),   # vector-DB/RAG: big working set
    "compile":  ("compile",  200000, 300),   # toolchain: most expensive to warm
}
TOOL_NAMES = list(TOOLS)

# map a model's free-form tool word -> a provisionable tool (0.5B models are noisy)
_ALIASES = {
    "py": "python", "code": "python", "run": "python", "sort": "python", "print": "python",
    "exec": "python", "script": "python", "calc": "python", "compute": "python",
    "find": "search", "lookup": "search", "retrieve": "search", "query": "search",
    "max": "search", "grep": "search", "rag": "search", "vector": "search",
    "extract": "parse", "read": "parse", "json": "parse", "tokenize": "parse",
    "zip": "compress", "encode": "compress", "gzip": "compress", "hash": "compress",
    "build": "compile", "gcc": "compile", "make": "compile", "cc": "compile",
}


def map_tool(word):
    if word in TOOLS:
        return word
    w = word.lower()
    if w in _ALIASES:
        return _ALIASES[w]
    for k, v in _ALIASES.items():
        if k in w:
            return v
    return "python"        # default provisionable tool


def _ms(fn):
    t0 = time.perf_counter(); fn(); return (time.perf_counter() - t0) * 1000.0


def _run(cmd, timeout=120):
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True, timeout=timeout)


def _load_cmd(mb):        # emulate loading the tool's runtime/image (streamed MB)
    return ["dd", "if=/dev/zero", "of=/dev/null", "bs=1M", f"count={mb}"]


def _kernel_cmd(tool):
    k, w, _ = TOOLS[tool]
    return [STATIC, "kernel", k, str(w), "1"]


class ColdRunner:
    """Fresh container per call — spawn + load + kernel every time (naive baseline)."""
    name = "cold-docker"
    def run_tool(self, tool):
        k, w, mb = TOOLS[tool]
        t = _ms(lambda: _run(["docker", "run", "--rm", "--network", "none",
                              "-v", f"{KDIR}:/ap:ro", IMG, "sh", "-c",
                              " ".join(_load_cmd(mb)) + f" && {STATIC} kernel {k} {w} 1"]))
        return {"hit": False, "load_hidden": False, "tool_ms": t}
    def prewarm(self, tool): return "n/a"
    def mem_mb(self): return 0
    def close(self): pass


class _Slot:
    def __init__(self):
        self.name = f"ams_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "run", "-d", "--name", self.name,
                        "-v", f"{KDIR}:/ap:ro", IMG, "sleep", "infinity"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        self.warmed_for = None      # tool this slot is currently warm for
        self.state = "free"         # free | loading | warm | busy
        self.last_used = 0.0
    def load(self, tool):
        _, _, mb = TOOLS[tool]
        _run(["docker", "exec", self.name] + _load_cmd(mb))
        self.warmed_for = tool
    def run_kernel(self, tool):
        _run(["docker", "exec", self.name] + _kernel_cmd(tool))
    def close(self):
        subprocess.run(["docker", "rm", "-f", self.name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Pool:
    """K pre-started containers. Warm hit (already loaded for `tool`) skips the load.
    `prewarm` is called OUT-OF-BAND by the AMS monitor during LLM decode."""
    def __init__(self, K, name="warm-pool"):
        self.name = name
        self.slots = [_Slot() for _ in range(K)]
        self.lock = threading.Lock()
        self.prewarm_hits = 0
        import atexit; atexit.register(self.close)

    def _pick_victim(self):
        """Choose a slot to (re)warm: a free one, else the LRU non-busy one."""
        free = [s for s in self.slots if s.state == "free"]
        if free:
            return free[0]
        cand = [s for s in self.slots if s.state in ("warm",)]
        return min(cand, key=lambda s: s.last_used) if cand else None

    def prewarm(self, tool):
        """AMS out-of-band: stage `tool` into a slot ahead of the agent's request."""
        with self.lock:
            if any(s.warmed_for == tool and s.state == "warm" for s in self.slots):
                return "already-warm"
            s = self._pick_victim()
            if s is None:
                return "no-slot"           # all busy
            s.state = "loading"; s.warmed_for = tool
        s.load(tool)                        # slow load OFF the agent's path
        with self.lock:
            s.state = "warm"; s.last_used = time.perf_counter()
        return "warmed"

    def run_tool(self, tool):
        """Agent dispatch path. Warm hit if a slot is already loaded for `tool`;
        if a prewarm for `tool` is still in flight, wait for it (partial hide)."""
        s = None; hit = False; inflight = None
        with self.lock:
            warm = next((x for x in self.slots
                         if x.warmed_for == tool and x.state == "warm"), None)
            if warm:                                   # prewarm finished in time
                warm.state = "busy"; hit = True; s = warm
            else:
                inflight = next((x for x in self.slots
                                 if x.warmed_for == tool and x.state == "loading"), None)
                if inflight is None:                   # true miss -> load in-path
                    s = self._pick_victim()
                    while s is None:
                        self.lock.release(); time.sleep(0.001); self.lock.acquire()
                        s = self._pick_victim()
                    s.state = "loading"; s.warmed_for = tool
        load_ms = 0.0
        if inflight is not None:                       # wait for in-flight prewarm
            t0 = time.perf_counter()
            while inflight.state == "loading":
                time.sleep(0.001)
            load_ms = (time.perf_counter() - t0) * 1000.0   # only the UN-hidden remainder
            with self.lock:
                inflight.state = "busy"
            s = inflight; hit = True
        elif not hit:
            load_ms = _ms(lambda: s.load(tool))        # full cold-start cost, in-path
        kernel_ms = _ms(lambda: s.run_kernel(tool))
        with self.lock:
            s.state = "warm"; s.last_used = time.perf_counter()
        return {"hit": hit, "load_hidden": hit, "load_ms": round(load_ms, 2),
                "kernel_ms": round(kernel_ms, 2), "tool_ms": load_ms + kernel_ms}

    def mem_mb(self):
        try:
            out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}"]
                                 + [s.name for s in self.slots],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 text=True, timeout=15).stdout
            total = 0.0
            for line in out.splitlines():
                used = line.split("/")[0].strip()            # e.g. "12.3MiB"
                num = float("".join(c for c in used if c.isdigit() or c == "."))
                unit = "".join(c for c in used if c.isalpha())
                total += num * {"KiB": 1/1024, "MiB": 1, "GiB": 1024, "B": 1/1e6}.get(unit, 1)
            return round(total, 1)
        except Exception:
            return -1

    def close(self):
        for s in self.slots:
            s.close()
