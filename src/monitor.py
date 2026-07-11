"""
The AMS monitor — an OUT-OF-BAND observer/provisioner. It watches the agent's
LLM generation (token hooks) + learns tool transitions, and pre-warms the pool
on its OWN worker thread so provisioning overlaps LLM decode. It is never in the
agent -> tool dispatch path. Same thread pattern as adapters/adapter_nvsmi.Sampler.

Predictor modes:
  early  -- pre-warm the moment the tool token appears mid-decode (accurate, hides
            the post-tool-token decode window).
  markov -- predict next tool from learned transitions at decode START (hides the
            whole decode, risks misprediction).
  topk   -- pre-warm the top-k most likely tools at once (trades pool memory for hit-rate).
"""
import collections, queue, re, threading
import tools as T

ACTION_RE = re.compile(r"ACTION:\s*(\w+)")


class AmsMonitor:
    def __init__(self, pool, mode="early", topk=2):
        self.pool, self.mode, self.topk = pool, mode, topk
        self.q = queue.Queue()
        self.trans = collections.defaultdict(collections.Counter)  # last -> Counter(next)
        self.marginal = collections.Counter()
        self.last = None
        self._requested = set()      # tools already enqueued this step (dedup)
        self._predicted = None       # what we predicted for the current step
        self.stop = False
        self.stats = {"predictions": 0, "pred_hits": 0, "prewarms": 0, "dispatches": 0}
        self.t = threading.Thread(target=self._worker, daemon=True); self.t.start()

    def _worker(self):
        while not self.stop:
            try:
                tool = self.q.get(timeout=0.05)
            except queue.Empty:
                continue
            if tool is None:
                break
            self.pool.prewarm(tool)          # slow load, OFF the agent's path
            self.stats["prewarms"] += 1

    def _enqueue(self, tool):
        if tool and tool in T.TOOLS and tool not in self._requested:
            self._requested.add(tool)
            self.q.put(tool)

    def _predict(self):
        if self.last and self.trans[self.last]:
            return self.trans[self.last].most_common(1)[0][0]
        if self.marginal:
            return self.marginal.most_common(1)[0][0]
        return None

    # --- hooks called by the agent (agent thread) ---
    def on_step_start(self, history):
        self._requested = set(); self._predicted = None
        if self.mode == "markov":
            p = self._predict()
            if p:
                self._predicted = p; self.stats["predictions"] += 1; self._enqueue(p)
        elif self.mode == "topk":
            cands = [t for t, _ in (self.trans[self.last].most_common(self.topk) if self.last else [])]
            for t, _ in self.marginal.most_common(self.topk):
                if t not in cands:
                    cands.append(t)
            for t in cands[:self.topk]:
                self._enqueue(t)
            if cands:
                self._predicted = cands[0]; self.stats["predictions"] += 1
        # 'early' waits for tokens

    def on_token(self, text):
        if self.mode == "early":
            m = ACTION_RE.search(text)
            if m:
                tool = T.map_tool(m.group(1))
                if self._predicted is None:
                    self._predicted = tool; self.stats["predictions"] += 1
                self._enqueue(tool)

    def on_dispatch(self, tool):
        self.stats["dispatches"] += 1
        if self._predicted == tool:
            self.stats["pred_hits"] += 1
        if self.last is not None:            # online-learn transitions
            self.trans[self.last][tool] += 1
        self.marginal[tool] += 1
        self.last = tool

    def summary(self):
        s = self.stats
        return {"mode": self.mode, "predictions": s["predictions"],
                "predictor_hit_rate": round(s["pred_hits"] / max(s["dispatches"], 1), 3),
                "prewarms": s["prewarms"]}

    def close(self):
        self.stop = True; self.q.put(None)
