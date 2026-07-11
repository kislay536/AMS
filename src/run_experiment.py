#!/usr/bin/env python3
"""
AMS experiment harness. Runs the agent (mock or real ollama) over the task set
under a provisioning STRATEGY and emits the canonical metric record.

  strategies: cold | warm-pool | ams:early | ams:markov | ams:topk

  python3 run_experiment.py --strategy cold        --agent mock --pool 3 --reps 2
  python3 run_experiment.py --strategy ams:early   --agent real --pool 3 --model qwen2.5:0.5b

Metrics: GPU-idle (tool/(tool+decode)), warm-hit-rate, mean in-path cold-start
(load) hidden, tool-latency pctl, end-to-end task time, predictor hit-rate, pool MB.
"""
import argparse, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics
import adapter_nvsmi
import tools as T, agent as A, monitor as M, tasks as TASKS


def build(strategy, K):
    if strategy == "cold":
        return T.ColdRunner(), None
    pool = T.Pool(K, name=strategy)
    mon = None
    if strategy.startswith("ams:"):
        mon = M.AmsMonitor(pool, mode=strategy.split(":", 1)[1])
    return pool, mon


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default="cold")
    ap.add_argument("--agent", default="mock", choices=["mock", "real"])
    ap.add_argument("--pool", type=int, default=3, help="pool size K (warm-pool/ams)")
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--model", default="qwen2.5:0.5b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--decode-ms", type=float, default=300.0, help="mock decode time/step")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    prov, mon = build(a.strategy, a.pool)
    if a.agent == "mock":
        ag = A.MockAgent(prov, decode_ms=a.decode_ms, monitor=mon)
        work = TASKS.mock_sequences()
    else:
        ag = A.RealAgent(prov, model=a.model, url=a.url, monitor=mon)
        work = TASKS.REAL_TASKS

    smp = adapter_nvsmi.Sampler() if a.agent == "real" else None
    if smp: smp.start()
    t0 = time.perf_counter()
    steps = []
    for _ in range(a.reps):
        for item in work:
            steps += ag.run_task(item)
    wall = time.perf_counter() - t0
    if smp: smp.stop = True; smp.join()
    pool_mem = prov.mem_mb() if hasattr(prov, "mem_mb") else -1   # measure BEFORE teardown
    prov.close()
    if mon: mon.close()

    if not steps:
        print("!! no steps recorded (agent produced no tool calls) — check ollama/grammar.")
        return
    decode = sum(s["decode_ms"] for s in steps)
    tool = sum(s["tool_ms"] for s in steps)
    hits = [1 if s["hit"] else 0 for s in steps]
    inpath_load = [s["load_ms"] for s in steps]
    gpu_idle = 100.0 * tool / (tool + decode) if (tool + decode) else 0.0

    rec = metrics.canonical(
        backend=f"ams::{a.strategy}", platform=f"agent={a.agent},pool={a.pool}",
        trajectory="ams-tasks", concurrency=1, isolation="docker",
        strategy=a.strategy, agent=a.agent, pool_k=a.pool, tool_calls=len(steps),
        gpu_idle_pct=round(gpu_idle, 1),
        warm_hit_rate=round(sum(hits) / len(hits), 3),
        mean_inpath_coldstart_ms=round(sum(inpath_load) / len(inpath_load), 2),
        tool_latency_ms=metrics.pctl([s["tool_ms"] for s in steps]),
        task_time_s=round(wall, 2),
        pool_mem_mb=pool_mem,
        predictor=mon.summary() if mon else None,
        gpu_util=(smp.summary() if smp else None),
    )
    print(f"\n=== {a.strategy} (agent={a.agent}, pool={a.pool}) ===")
    print(f"  GPU-idle:            {rec['gpu_idle_pct']}%")
    print(f"  warm-hit-rate:       {rec['warm_hit_rate']}")
    print(f"  in-path cold-start:  {rec['mean_inpath_coldstart_ms']} ms/call (lower=more hidden)")
    print(f"  tool latency p50/p99:{rec['tool_latency_ms']['p50']}/{rec['tool_latency_ms']['p99']} ms")
    print(f"  task wall time:      {rec['task_time_s']} s   pool mem: {rec['pool_mem_mb']} MB")
    if mon: print(f"  predictor:           {rec['predictor']}")
    metrics.save(a.out or f"ams_{a.strategy.replace(':','_')}_{a.agent}_k{a.pool}.json", rec)


if __name__ == "__main__":
    main()
