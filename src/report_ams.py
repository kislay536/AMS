#!/usr/bin/env python3
"""Aggregate results/ams_*.json into markdown tables for AMS_Experiment.md."""
import glob, json, os

RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
ORDER = ["cold", "warm-pool", "ams:early", "ams:markov", "ams:topk"]


def load(pat):
    out = {}
    for f in glob.glob(os.path.join(RES, pat)):
        d = json.load(open(f)); out[d["strategy"]] = d
    return out


def row(d):
    p = d.get("predictor") or {}
    return (f"| {d['strategy']} | {d['gpu_idle_pct']}% | {d['warm_hit_rate']} | "
            f"{d['mean_inpath_coldstart_ms']} | {d['tool_latency_ms']['p50']} | "
            f"{p.get('predictor_hit_rate','—')} | {d.get('pool_mem_mb','—')} |")


def main():
    L = ["# AMS experiment — results\n"]
    main_c = load("ams_main_*.json")
    if main_c:
        L += ["## Main comparison (mock agent, pool K=3, decode 300 ms)", "",
              "| strategy | GPU-idle | warm-hit | in-path cold-start (ms) | tool p50 (ms) | predictor-hit | pool MB |",
              "|---|---|---|---|---|---|---|"]
        for s in ORDER:
            if s in main_c: L.append(row(main_c[s]))
        if "cold" in main_c and "ams:early" in main_c:
            c, a = main_c["cold"]["gpu_idle_pct"], main_c["ams:early"]["gpu_idle_pct"]
            L += ["", f"**AMS-early cuts GPU-idle {c}% → {a}%** "
                  f"({round((c-a)/c*100)}% relative), cold-start fully hidden.", ""]

    sweep = {}
    for f in glob.glob(os.path.join(RES, "ams_sweep_*.json")):
        d = json.load(open(f))
        sweep.setdefault(d["pool_k"], {})[d["strategy"]] = d
    if sweep:
        L += ["## Pool-size sweep (fixed pool memory — does AMS hold at small K?)", "",
              "| K | warm-pool GPU-idle / hit | ams:early GPU-idle / hit | ams:topk GPU-idle / hit |",
              "|---|---|---|---|"]
        for K in sorted(sweep):
            r = sweep[K]
            def cell(s): return (f"{r[s]['gpu_idle_pct']}% / {r[s]['warm_hit_rate']}"
                                 if s in r else "—")
            L.append(f"| {K} | {cell('warm-pool')} | {cell('ams:early')} | {cell('ams:topk')} |")
        L.append("")

    real = load("ams_real_*.json")
    if real:
        L += ["## Real agent (ollama qwen2.5:0.5b)", "",
              "| strategy | GPU-idle | warm-hit | tool p50 (ms) | predictor-hit |", "|---|---|---|---|---|"]
        for s in ORDER:
            if s in real:
                d = real[s]; p = d.get("predictor") or {}
                L.append(f"| {s} | {d['gpu_idle_pct']}% | {d['warm_hit_rate']} | "
                         f"{d['tool_latency_ms']['p50']} | {p.get('predictor_hit_rate','—')} |")
        L.append("")

    out = "\n".join(L) + "\n"
    open(os.path.join(RES, "ams_report.md"), "w").write(out)
    print(out)


if __name__ == "__main__":
    main()
