"""
Streaming ReAct agent. The GPU/decode phase is real LLM generation (or a mock
with simulated decode time); each step emits `ACTION: <tool> | <arg>` then
dispatches the tool via a provisioner. Token-level hooks let the out-of-band AMS
monitor watch generation and pre-warm during decode. Based on record.py's ReAct
loop, made streaming.
"""
import json, re, time
import tools as T

SYS = ("You are a tool-using agent. You have EXACTLY these tools: "
       "python, parse, compress, search, compile.\n"
       "Reply with ONE line only, choosing one of those exact tool names:\n"
       "ACTION: <python|parse|compress|search|compile> | <short arg>\n"
       "or when done: FINAL: <answer>.\n"
       "Example: ACTION: python | sort the list")
ACTION_RE = re.compile(r"ACTION:\s*(\w+)")


class Monitor:  # duck-typed; real one in monitor.py. Null monitor = no-op.
    def on_step_start(self, history): pass
    def on_token(self, text): pass
    def on_dispatch(self, tool): pass


def _parse_tool(text):
    m = ACTION_RE.search(text)
    if not m:
        return None
    return T.map_tool(m.group(1))     # map noisy 0.5B tool words to a provisionable tool


class RealAgent:
    """Drives ollama /api/chat with stream=true; hooks fire per streamed chunk."""
    def __init__(self, provisioner, model="qwen2.5:0.5b", url="http://localhost:11434", monitor=None):
        import requests
        self.requests = requests
        self.prov, self.model, self.url = provisioner, model, url
        self.mon = monitor or Monitor()

    def run_task(self, task, max_steps=8):
        msgs = [{"role": "system", "content": SYS}, {"role": "user", "content": task}]
        steps, history = [], []
        for i in range(max_steps):
            self.mon.on_step_start(history)
            t0 = time.perf_counter(); text = ""
            r = self.requests.post(f"{self.url}/api/chat",
                                   json={"model": self.model, "messages": msgs, "stream": True},
                                   stream=True, timeout=120)
            for line in r.iter_lines():
                if not line:
                    continue
                d = json.loads(line)
                text += d.get("message", {}).get("content", "")
                self.mon.on_token(text)
                if d.get("done"):
                    break
            decode_ms = (time.perf_counter() - t0) * 1000.0
            tool = _parse_tool(text)
            if tool is None:
                break
            res = self.prov.run_tool(tool)
            self.mon.on_dispatch(tool)
            steps.append({"i": i, "tool": tool, "decode_ms": round(decode_ms, 2),
                          "tool_ms": round(res["tool_ms"], 2), "load_ms": round(res.get("load_ms",0.0),2), "hit": res["hit"]})
            history.append(tool)
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"OBSERVATION: {tool} ok"}]
        return steps


class MockAgent:
    """Deterministic agent: replays a fixed tool sequence, simulating streaming
    decode (per-token delay) so the monitor hooks fire exactly as with a real LLM.
    Lets us validate the AMS pipeline before ollama is ready."""
    def __init__(self, provisioner, decode_ms=300, monitor=None, seed=1):
        self.prov, self.decode_ms = provisioner, decode_ms
        self.mon = monitor or Monitor()
        self.seed = seed

    def run_task(self, tool_seq, max_steps=8):
        steps, history = [], []
        for i, tool in enumerate(tool_seq[:max_steps]):
            self.mon.on_step_start(history)
            # simulate streaming: "ACTION: <tool> | arg..." emitted token by token
            full = f"ACTION: {tool} | do step {i}"
            toks = full.split(" ")
            per = self.decode_ms / len(toks) / 1000.0
            t0 = time.perf_counter(); text = ""
            for tok in toks:
                text += tok + " "
                self.mon.on_token(text)
                time.sleep(per)                       # decode time (GPU busy)
            decode_ms = (time.perf_counter() - t0) * 1000.0
            res = self.prov.run_tool(tool)
            self.mon.on_dispatch(tool)
            steps.append({"i": i, "tool": tool, "decode_ms": round(decode_ms, 2),
                          "tool_ms": round(res["tool_ms"], 2), "load_ms": round(res.get("load_ms",0.0),2), "hit": res["hit"]})
            history.append(tool)
        return steps
