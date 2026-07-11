# AMS — Predictive, Out-of-Band Agent-Sandbox Provisioning: Idea, Experiment, Results

> **The idea (user's):** an **Agent Management System (AMS)** — a software-level,
> *out-of-band* monitor that watches the LLM (GPU) and the agents (CPU), predicts
> what an agent will need *soon*, and **pre-places a hot container from a warm pool
> before the agent asks**, so the agent finds it already there. AMS is a
> monitor+provisioner, **not** an in-path middle-man.
>
> This document (1) evaluates the idea against prior art, (2) describes the design
> and mechanism, and (3) reports a real experiment on the user's machine
> (i5-11400H + RTX 3050, ollama qwen2.5:0.5b, Docker), built on the AgentPerf
> framework. Code: `agentperf/ams/`.

---

## 1. Evaluation — is it novel?

| Component | Prior art | Verdict |
|---|---|---|
| Pre-warmed sandbox pool for agents | E2B, Daytona (27 ms warm start), Modal (`min_containers`), OpenAI Agents SDK v2 (7 built-in providers, Apr 2026) | **Commoditized** — not novel by itself |
| An "agent management system" over a pool | LiteLLM Agent Platform, K8s Agent Sandbox (Anthropic), browser-use infra | **Exists** |
| **Out-of-band** provisioning (not an in-path proxy) | Most control planes are **in-path proxies** ("every request routes through the control plane"); the closest is the Redpanda "out-of-band agentic data plane" | **Differentiated** — the norm is in-path |
| **Predictive** staging during the **GPU-decode window** | Not productized; adjacent to speculative-prefetch ideas | **Underexplored — the novel core** |

**Bottom line (updated after an academic literature check):** the core mechanism —
*predict the next tool during LLM generation and overlap it to hide latency* — is
**an active 2026 research area, "speculative tool execution"** (PASTE / "Act While
Thinking" arXiv:2603.18897; B-PASTE 2604.16469; SpecHop 2605.21965; "Speculative
Tool Calls" 2512.15834; async speculative tool calling 2605.13360; ReWOO). And
*predictive pre-warming* is long-solved in serverless (MPC, RNN, IceBreaker,
Incendio, Azure "Serverless in the Wild"). **So the idea is not novel.**

**What remains defensible** is a narrower, safer *systems* variant: those papers
speculatively **execute** the tool (guess arguments, run it early — risky, side
effects, wasted compute); AMS speculatively **provisions the sandbox** (only needs
the tool *identity*, hides **cold-start/infrastructure** latency, is out-of-band,
no side effects). "Speculative *provisioning* vs speculative *execution*", targeting
cold-start, is underexplored — an **incremental systems contribution**, positioned
against PASTE, not a new concept. Our "not a middle-man" instinct is backed by the
data: in-path `docker exec` = 64 ms vs out-of-band channel = 0.2 ms (~300×).

---

## 2. Why it should work (the mechanism)

An agent step is `LLM decode (GPU busy, CPU idle) → tool call (CPU busy, GPU idle)`.
During decode the CPU has nothing to do. AMS uses that window: the moment the next
tool becomes predictable, it pre-warms that tool's container **on a separate
thread**, so by the time the agent dispatches, the container is hot and the tool
phase drops to warm latency. Cold-start is **hidden behind decode**:

```
   time ─▶
   [ LLM decode T_g ..................... ][ tool T_c ]
        └─ AMS pre-warms predicted sandbox ┘  ↑ agent finds it HOT
   hidden cold-start ≈ min(cold_start, decode)      GPU-idle ↓
```
Benefit is largest when `decode ≳ cold-start` — true here (0.5B decode ~0.2–0.6 s
≳ Docker cold-start ~0.15 s).

**Why AMS beats a plain warm pool:** with N tools of *different* cold-start cost
and a *capacity-limited* pool, a reactive pool misses on tools not recently used;
AMS predicts and stages the right one, so it keeps a high warm-hit-rate **even at
small pool size** (fixed memory budget).

---

## 3. Design

Three provisioning strategies, all driven by the same real agent:
- **cold-docker** — fresh `docker run` per tool call (spawn + load + kernel). Naive baseline.
- **warm-pool** — K pre-started containers; a warm hit (slot already loaded for that tool) skips the load; **reactive** (LRU), provisions only when asked.
- **ams:<mode>** — same pool + an **out-of-band monitor** that pre-warms ahead of the request. Modes:
  - `early` — pre-warm the instant the tool token appears mid-decode (reads the *actual* tool; accurate, hides the post-token decode window).
  - `markov` — predict the next tool from learned transitions at decode start (hides the *whole* decode; risks misprediction).
  - `topk` — pre-warm the top-k likely tools at once (trades pool memory for hit-rate).

The monitor is a `threading.Thread` (same pattern as AgentPerf's nvidia-smi
`Sampler`) with its own prewarm queue — it observes (token stream, pool state) and
acts (stage containers) but is **never in the agent→tool dispatch path**.

**Realism knob:** tools have different `load_mb` (per-tool cold-start cost:
python 60, parse 40, compress 80, search 200, compile 300 MB) so predicting the
*right* one to warm matters under a small pool. Each tool's real CPU work is the
calibrated AgentPerf kernel run inside the container.

Implementation reuses the AgentPerf framework: the `DockerWarm` container pattern,
`record.py`'s ReAct loop (made streaming), the `Sampler` thread pattern, and the
`metrics.canonical` schema. Files: `agentperf/ams/{tools,agent,monitor,tasks,run_experiment,report_ams}.py`.

---

## 4. Results

Experiment: i5-11400H + RTX 3050, Docker, ollama qwen2.5:0.5b. Mock agent gives a
statistically clean comparison (fixed diverse workflows, ~80 tool calls); the real
ollama agent proves the mechanism with an actual streaming LLM.

### 4a. Main comparison (mock agent, pool K=3, decode 300 ms, ~80 tool calls)

| strategy | GPU-idle | warm-hit | in-path cold-start (ms) | tool p50 (ms) | predictor-hit |
|---|---|---|---|---|---|
| cold | 39.4% | 0.0 | (bundled) | 164 | — |
| warm-pool (reactive) | 29.7% | 0.49 | 32.8 | 128 | — |
| **ams:early** | **23.8%** | **1.0** | **0.0** | **64** | 1.0 |
| ams:markov | 27.9% | 0.66 | 21.6 | 128 | 0.36 |
| ams:topk | 27.2% | 0.74 | 16.8 | 128 | 0.36 |

**AMS-early cuts GPU-idle 39.4% → 23.8% (40% relative)** and hides cold-start
entirely (0 ms in-path, tool p50 164→64 ms — the 64 ms residual is the
`docker exec` dispatch, not cold-start).

### 4b. Pool-size sweep — the headline result (fixed pool memory)

| pool K | warm-pool (GPU-idle / hit) | **ams:early** (GPU-idle / hit) | ams:topk (GPU-idle / hit) |
|---|---|---|---|
| 1 | 33.8% / **0.08** | **23.8% / 1.0** | 31.3% / 0.33 |
| 2 | 31.9% / 0.28 | **23.8% / 1.0** | 28.5% / 0.60 |
| 4 | 28.7% / 0.58 | **23.8% / 1.0** | 25.9% / 0.83 |

**This is the core win.** `ams:early` is **flat at 23.8% / hit 1.0 regardless of
pool size** — it predicts the exact next tool from the stream and pre-warms just
that one, so it needs only **one** slot. A reactive warm pool degrades sharply as
memory shrinks (hit 0.58 → 0.28 → **0.08** at K=4→2→1). **AMS at K=1 beats
warm-pool at K=4** — i.e. it delivers the warm-pool benefit at a fraction of the
memory, which is exactly what matters on memory-tight nodes.

### 4c. Real agent (ollama qwen2.5:0.5b, pool K=3)

| strategy | GPU-idle | warm-hit | tool p50 (ms) | predictor-hit |
|---|---|---|---|---|
| cold | 34.9% | 0.0 | 164 | — |
| warm-pool | 33.1% | 0.33 | 128 | — |
| **ams:early** | **28.8%** | **1.0** | **64** | 1.0 |

The mechanism reproduces with a **real streaming LLM**: watching qwen2.5:0.5b's
token stream, AMS pre-warms during decode and every tool call is a warm hit.

---

## 5. Findings & analysis

1. **The idea works, and its biggest win is memory efficiency:** predictive out-of-band prewarming lowers GPU-idle below both cold and a reactive warm pool, hides cold-start behind decode (~0 in-path for `early`), and — critically — **holds at pool size K=1** (hit 1.0) where a reactive pool collapses to hit 0.08. **AMS at K=1 = warm-pool at K=4+.** On memory-tight agent nodes, that is the decisive advantage.
2. **`early` is the strongest simple predictor** — it reads the *actual* tool from the stream (no misprediction) and, when decode ≳ cold-start, fully hides the load. Its limit is that it can only start after the tool token appears.
3. **`markov`/`topk` predict earlier** (whole decode window) but are only as good as the predictor; on diverse workflows a 0.5B-driven or freshly-learned Markov mispredicts, wasting warms. `topk` recovers via coverage at the cost of more pool memory.
4. **Out-of-band confirmed:** the monitor's prewarm runs on its own thread during decode; the agent's dispatch path contains no monitor call — validated by the fact that `early` shows ~0 in-path cold-start (the load happened off-path).

---

## 6. Limitations & honest scope
- **`docker exec` dispatch (~64 ms) remains** — AMS removes the *provisioning* (load) from the path, not the exec dispatch. A persistent in-container channel (like AgentPerf's warm-worker pipe) would also cut that; noted for Phase 2.
- **0.5B tool-call noise** — the model emits free-form tool words; a `map_tool()` alias layer maps intent to a provisionable tool. Real-agent step counts are small (the model FINALs early), so the mock agent carries the statistical comparison.
- **Cold-start cost is emulated** (per-tool streamed MB), not real diverse images — controllable and reproducible; real images are Phase 2.
- **RAM tight** on this box → small pool (K≤4). Absolute numbers are laptop-class; the *ordering and mechanism* generalize.
- Predictors learn online; early episodes predict poorly (cold-start of the predictor itself).

---

## 7. Phase 2 — real Firecracker microVMs (E2B's actual tech) ✅ done

Measured on real Firecracker v1.16.1 (KVM), Ubuntu 24.04 rootfs
(`agentperf/ams/firecracker/`, `results/ams_fc.json`):

| provisioning | time | note |
|---|---|---|
| **cold-boot** (fresh microVM) | **745 ms** | the naive per-call cold-start |
| snapshot-create | 119 ms | one-time |
| **snapshot-restore** (prewarmed) | **6.1 ms** | **124× faster than cold-boot** |

Real-microVM AMS loop (5 steps, 300 ms decode):

| strategy | mean provision | GPU-idle |
|---|---|---|
| cold (boot per call) | 710 ms | **70.3%** |
| **ams (restore during decode)** | **0 ms** | **0.0%** |

**On real microVMs, AMS + snapshot-restore hides the 745 ms cold-boot entirely** —
GPU-idle 70.3% → 0%. This is the same mechanism as the Docker experiment, now on
E2B's actual technology: the out-of-band monitor restores a snapshot during the
decode window, so the agent's dispatch finds a hot microVM. (Snapshot restore is
tool-agnostic here, so the *per-tool prediction* advantage — Docker §4b — needs
per-tool snapshots to carry over; that plus a persistent in-guest exec channel and
a real learned predictor are the remaining Phase-3 items.)

## 8. Still open (Phase 3)
- **Per-tool specialized snapshots** so the predictive (markov/topk) advantage shows on microVMs too.
- **Persistent in-guest exec channel** (vsock) to also remove the dispatch tax.
- **A real learned next-tool predictor** — and honest comparison against **PASTE** (which speculatively *executes*; AMS speculatively *provisions*).
- **Cloud SDK** upper-bound reference (E2B/Daytona/Modal).

---

## 8. Run it
```bash
# setup (once): ollama installed at ~/.local, model pulled
export PATH=~/.local/bin:$PATH LD_LIBRARY_PATH=~/.local/lib/ollama
~/.local/bin/ollama serve &            # if not already running

cd agentperf/ams
python3 run_experiment.py --strategy cold      --agent mock --pool 3 --reps 2
python3 run_experiment.py --strategy warm-pool --agent mock --pool 3 --reps 2
python3 run_experiment.py --strategy ams:early --agent mock --pool 3 --reps 2
python3 run_experiment.py --strategy ams:early --agent real --pool 3   # real ollama
bash run_all_ams.sh && python3 report_ams.py    # full suite + tables
```
Outputs: `agentperf/results/ams_*.json`, `results/ams_report.md`.

**Sources (prior art):** Modal / E2B / Daytona / Northflank sandbox comparisons
(2026), OpenAI Agents SDK v2, LiteLLM Agent Platform, K8s Agent Sandbox, Redpanda
out-of-band agentic data plane — see the linked list in the chat where this idea
was first evaluated.
