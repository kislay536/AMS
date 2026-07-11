"""Canonical metrics schema + helpers shared by every AgentPerf backend."""
import json, os, statistics, time

RESULTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")
os.makedirs(RESULTS, exist_ok=True)


def pctl(xs):
    xs = sorted(xs); n = len(xs)
    q = lambda p: xs[min(n - 1, int(round(p / 100.0 * (n - 1))))] if n else 0.0
    return {"p50": round(q(50), 4), "p95": round(q(95), 4), "p99": round(q(99), 4),
            "mean": round(statistics.fmean(xs), 4) if xs else 0.0,
            "min": round(xs[0], 4) if xs else 0.0, "n": n}


def ci95(xs):
    if len(xs) < 2: return 0.0
    return round(1.96 * statistics.pstdev(xs) / (len(xs) ** 0.5), 4)


def canonical(backend, platform, trajectory, concurrency, isolation, **fields):
    rec = {"backend": backend, "platform": platform, "trajectory": trajectory,
           "concurrency": concurrency, "isolation": isolation}
    rec.update(fields)
    return rec


def save(name, rec):
    path = os.path.join(RESULTS, name)
    json.dump(rec, open(path, "w"), indent=2)
    print(f"  -> {path}")
    return path
