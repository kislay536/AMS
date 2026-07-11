"""
Minimal Firecracker microVM controller (Phase 2). Measures the REAL cold-start
that AMS hides: cold boot (fresh microVM) vs snapshot-restore (a pre-warmed one).

Uses the Firecracker HTTP API over its unix socket (via curl, no extra deps).
Guest console is captured; boot-ready is detected by a console marker.

  python3 fc_control.py boot         # cold-boot time
  python3 fc_control.py snap-restore # snapshot create + restore time
"""
import json, os, signal, subprocess, time, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
FC = os.path.join(HERE, "firecracker")
KERNEL = os.path.join(HERE, "vmlinux")
ROOTFS = os.path.join(HERE, "rootfs.squashfs")
BOOT_ARGS = "console=ttyS0 reboot=k panic=1 pci=off i8042.noaux i8042.nomux i8042.nopnp i8042.dumbkbd"
READY_MARKER = os.environ.get("FC_MARKER", "login:")   # console string signalling boot done


def _api(sock, method, path, body=None):
    cmd = ["curl", "-fsS", "--unix-socket", sock, "-X", method,
           f"http://localhost/{path}", "-H", "Content-Type: application/json"]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


class MicroVM:
    def __init__(self, tag="vm"):
        self.id = f"{tag}_{uuid.uuid4().hex[:8]}"
        self.sock = f"/tmp/fc_{self.id}.sock"
        self.console = f"/tmp/fc_{self.id}.console"
        self.proc = None

    def _start_fc(self):
        for p in (self.sock, self.console):
            try: os.remove(p)
            except OSError: pass
        self.cf = open(self.console, "wb")
        self.proc = subprocess.Popen([FC, "--api-sock", self.sock],
                                     stdout=self.cf, stderr=self.cf)
        for _ in range(200):
            if os.path.exists(self.sock):
                return
            time.sleep(0.01)
        raise RuntimeError("FC api socket never appeared")

    def _wait_ready(self, t0, timeout=30):
        while time.time() - t0 < timeout:
            try:
                if READY_MARKER in open(self.console, "rb").read().decode("latin-1"):
                    return (time.time() - t0) * 1000.0
            except OSError:
                pass
            time.sleep(0.003)
        return -1.0

    def cold_boot(self):
        self._start_fc()
        _api(self.sock, "PUT", "boot-source",
             {"kernel_image_path": KERNEL, "boot_args": BOOT_ARGS})
        _api(self.sock, "PUT", "drives/rootfs",
             {"drive_id": "rootfs", "path_on_host": ROOTFS,
              "is_root_device": True, "is_read_only": True})
        _api(self.sock, "PUT", "machine-config", {"vcpu_count": 1, "mem_size_mib": 128})
        t0 = time.time()
        _api(self.sock, "PUT", "actions", {"action_type": "InstanceStart"})
        return self._wait_ready(t0)

    def snapshot(self, snap, mem):
        _api(self.sock, "PATCH", "vm", {"state": "Paused"})
        t0 = time.time()
        _api(self.sock, "PUT", "snapshot/create",
             {"snapshot_type": "Full", "snapshot_path": snap, "mem_file_path": mem})
        return (time.time() - t0) * 1000.0

    def restore(self, snap, mem):
        self._start_fc()
        t0 = time.time()
        _api(self.sock, "PUT", "snapshot/load",
             {"snapshot_path": snap, "mem_file_path": mem, "resume_vm": True})
        return (time.time() - t0) * 1000.0

    def kill(self):
        if self.proc:
            self.proc.send_signal(signal.SIGKILL)
            self.proc.wait()
        for p in (self.sock, self.console):
            try: os.remove(p)
            except OSError: pass


if __name__ == "__main__":
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "boot"
    if mode == "boot":
        vm = MicroVM()
        print(f"cold-boot ready in {vm.cold_boot():.1f} ms")
        vm.kill()
    elif mode == "snap-restore":
        vm = MicroVM()
        b = vm.cold_boot()
        snap, mem = "/tmp/fc.snap", "/tmp/fc.mem"
        s = vm.snapshot(snap, mem)
        vm.kill()
        vm2 = MicroVM()
        r = vm2.restore(snap, mem)
        vm2.kill()
        print(f"cold-boot {b:.1f} ms | snapshot-create {s:.1f} ms | restore {r:.1f} ms")
