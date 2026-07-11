# AMS — Predictive, Out-of-Band Agent-Sandbox Provisioning

A **standalone** experiment testbed for the idea: a monitor that watches an LLM
agent's generation and **pre-places a hot sandbox from a warm pool *before* the
agent asks** — hiding sandbox cold-start behind the GPU-decode window, without
being an in-path middle-man. Substrates: **Docker** (containers) and
**Firecracker** (microVMs — E2B's real tech).

> **Honesty note:** the core mechanism (predict the tool during generation to
> overlap/hide latency) overlaps published 2026 work on **speculative tool
> execution** (PASTE et al.) and serverless **predictive prewarming**. The
> defensible angle here is the *safe systems variant*: speculatively **provision
> the sandbox** (needs only the tool identity, hides cold-start, out-of-band, no
> side-effects) rather than speculatively **execute** the tool. See
> `docs/AMS_Experiment.md` for the full evaluation, design, and results.

## The result (measured on i5-11400H + RTX 3050)
- **Docker:** GPU-idle **cold 39.4% → warm-pool 29.7% → ams:early 23.8%**; and at pool size **K=1**, AMS holds warm-hit **1.0** where a reactive pool drops to **0.08** (AMS at K=1 = warm-pool at K=4).
- **Firecracker:** cold-boot **745 ms** vs snapshot-restore **6.1 ms** (**124×**); AMS restores during decode → **GPU-idle 70.3% → 0%** (cold-boot fully hidden).
- Reproduces with a **real streaming LLM** (ollama qwen2.5:0.5b).

## Layout
```
ams.py                 CLI entry (run | all | report | fc | fc-bench)
src/
  tools.py             tool set + containerized executor + capacity pool w/ out-of-band prewarm()
  agent.py             streaming ReAct agent — RealAgent (ollama) + MockAgent + token hooks
  monitor.py           AMS monitor: out-of-band thread, predictors early / markov / topk
  tasks.py             mock workflows (learnable + diverse) + real task prompts
  run_experiment.py    harness -> canonical metrics
  run_all_ams.sh       full suite (main comparison + pool sweep + real agent)
  report_ams.py        aggregate results -> markdown tables
  metrics.py           canonical metric schema (inlined, self-contained)
  adapter_nvsmi.py     GPU-util sampler (inlined)
kernels/               the "tool work" run inside sandboxes (C kernel + prebuilt static binary)
firecracker/           fc_control.py (boot/snapshot/restore) + fc_experiment.py + FC binary/kernel/rootfs
docs/AMS_Experiment.md full writeup (idea, prior art, design, results, limits)
reference_results/     the numbers from the run above
results/               your run outputs (gitignored)
```

## Setup
```bash
./setup.sh                       # build the kernel binary; checks Docker/ollama/FC
# install a local LLM (for real-agent runs):
curl -fsSL https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst \
  | tar --zstd -x -C ~/.local
export PATH=~/.local/bin:$PATH LD_LIBRARY_PATH=~/.local/lib/ollama
ollama serve & ollama pull qwen2.5:0.5b
```
Requirements: Python 3 + `requests` (`pip install -r requirements.txt`), Docker
(no sudo needed if in the `docker` group), and — for Phase 2 — KVM (`/dev/kvm`).

## Run
```bash
# Docker experiment (mock agent = clean comparison; real = actual LLM)
python3 ams.py run --strategy cold      --agent mock --pool 3 --reps 2
python3 ams.py run --strategy warm-pool --agent mock --pool 3 --reps 2
python3 ams.py run --strategy ams:early --agent mock --pool 3 --reps 2
python3 ams.py run --strategy ams:early --agent real --pool 3         # real ollama
python3 ams.py all                                                    # full suite + tables

# Firecracker (Phase 2) — real microVMs
python3 ams.py fc-bench                                               # cold-boot vs restore
python3 ams.py fc                                                     # AMS loop on real microVMs
```

## Strategies
`cold` · `warm-pool` (reactive) · `ams:early` · `ams:markov` · `ams:topk`

## Metrics
GPU-idle (`tool/(tool+decode)`), warm-hit-rate, in-path cold-start (ms; lower =
more hidden), tool-latency pctl, task wall time, predictor hit-rate, pool MB.
Expected: **AMS ≤ warm-pool ≤ cold** on GPU-idle; AMS keeps hit-rate high at small K.

## Scope
Docker cold-start is emulated (per-tool streamed MB) for control; Firecracker is
real. Absolute numbers are laptop-class; the ratios and mechanism generalize. See
`docs/AMS_Experiment.md` §6–8 for honest limits and Phase-3 items (per-tool
snapshots, vsock exec channel, a learned predictor, and a PASTE comparison).
