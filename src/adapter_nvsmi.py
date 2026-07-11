"""GPU-idle adapter: sample nvidia-smi utilization while a workload runs.
Use with the phase-timed GPU-idle in the harness (nvidia-smi under-counts short
gaps due to ~1s integration; phase-timing is the accurate estimator)."""
import subprocess, threading, time


class Sampler(threading.Thread):
    def __init__(self, period=0.05):
        super().__init__(daemon=True); self.period = period; self.samples = []; self.stop = False
    def run(self):
        while not self.stop:
            try:
                u = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu",
                                    "--format=csv,noheader,nounits"],
                                   stdout=subprocess.PIPE, text=True, timeout=1).stdout.strip()
                self.samples.append(int(u.splitlines()[0]))
            except Exception:
                pass
            time.sleep(self.period)
    def summary(self):
        s = self.samples
        if not s: return {}
        return {"gpu_util_mean": round(sum(s) / len(s), 1),
                "gpu_idle_sampled_pct": round(100.0 * sum(1 for u in s if u < 5) / len(s), 1),
                "n_samples": len(s)}
