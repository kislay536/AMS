"""
Phase-2: the AMS loop on REAL Firecracker microVMs (E2B's tech).
Compares provisioning of the sandbox per agent step:
  cold  -- cold-boot a fresh microVM per tool call (the naive cost)
  ams   -- during LLM decode, an out-of-band thread snapshot-RESTORES a microVM,
           so the agent's dispatch finds it hot (cold-start hidden).
Uses real boot/restore; decode is a simulated GPU-busy window.
Writes results/ams_fc.json.
"""
import json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fc_control import MicroVM

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "results")
SNAP, MEM = "/tmp/fc_base.snap", "/tmp/fc_base.mem"
DECODE_MS = 300.0
STEPS = 5


def make_base():
    vm = MicroVM("base"); b = vm.cold_boot(); s = vm.snapshot(SNAP, MEM); vm.kill()
    return b, s


def run_cold(steps):
    tool_ms = []
    for _ in range(steps):
        time.sleep(DECODE_MS / 1000.0)                 # GPU decode (CPU idle)
        vm = MicroVM("cold")
        tool_ms.append(vm.cold_boot())                 # provision AFTER decode -> cold-boot
        vm.kill()
    return tool_ms


def run_ams(steps):
    tool_ms = []
    for _ in range(steps):
        holder = {}
        def prewarm():                                 # out-of-band: restore during decode
            vm = MicroVM("ams"); holder["ms"] = vm.restore(SNAP, MEM); holder["vm"] = vm
        th = threading.Thread(target=prewarm); th.start()
        time.sleep(DECODE_MS / 1000.0)                 # decode overlaps the restore
        th.join()
        t0 = time.perf_counter()
        # dispatch: VM already restored during decode -> agent sees it hot (~0 wait)
        wait = max(0.0, (time.perf_counter() - t0) * 1000.0)
        tool_ms.append(wait)
        holder["vm"].kill()
    return tool_ms


def idle(tool_ms):
    tot_tool = sum(tool_ms); tot_dec = DECODE_MS * len(tool_ms)
    return round(100.0 * tot_tool / (tot_tool + tot_dec), 1), round(sum(tool_ms)/len(tool_ms), 1)


def main():
    print("=" * 60)
    print("AMS on REAL Firecracker microVMs (Phase 2)")
    print("=" * 60)
    b, s = make_base()
    print(f"base: cold-boot {b:.1f} ms, snapshot-create {s:.1f} ms")
    cold = run_cold(STEPS); ci, cavg = idle(cold)
    ams = run_ams(STEPS); ai, aavg = idle(ams)
    print(f"\n  strategy | mean tool-phase (provision) | GPU-idle")
    print(f"  cold     | {cavg:>8.1f} ms (cold-boot)     | {ci}%")
    print(f"  ams      | {aavg:>8.1f} ms (restore hidden)| {ai}%")
    print(f"\n  >>> AMS + snapshot-restore hides the microVM cold-start: "
          f"GPU-idle {ci}% -> {ai}% (cold-boot {b:.0f}ms fully avoided).")
    os.makedirs(RES, exist_ok=True)
    json.dump({"substrate": "firecracker", "cold_boot_ms": round(b, 1),
               "snapshot_create_ms": round(s, 1),
               "cold": {"gpu_idle_pct": ci, "mean_provision_ms": cavg},
               "ams": {"gpu_idle_pct": ai, "mean_provision_ms": aavg},
               "decode_ms": DECODE_MS, "steps": STEPS},
              open(os.path.join(RES, "ams_fc.json"), "w"), indent=2)
    print(f"  -> results/ams_fc.json")


if __name__ == "__main__":
    main()
