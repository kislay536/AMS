#!/usr/bin/env python3
"""
AMS standalone CLI.

  python3 ams.py run <run_experiment args>   # one strategy (see: run --help)
  python3 ams.py all                          # full suite + report tables
  python3 ams.py report                       # regenerate tables from results/
  python3 ams.py fc                           # AMS loop on real Firecracker microVMs
  python3 ams.py fc-bench                     # cold-boot vs snapshot-restore times
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
FC = os.path.join(HERE, "firecracker")


def sh(cmd, cwd):
    print("$ " + " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd).returncode


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "run":
        sh(["python3", "run_experiment.py"] + sys.argv[2:], SRC)
    elif cmd == "all":
        sh(["bash", "run_all_ams.sh"], SRC); sh(["python3", "report_ams.py"], SRC)
    elif cmd == "report":
        sh(["python3", "report_ams.py"], SRC)
    elif cmd == "fc":
        sh(["python3", "fc_experiment.py"], FC)
    elif cmd == "fc-bench":
        sh(["python3", "fc_control.py", "snap-restore"], FC)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
