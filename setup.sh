#!/usr/bin/env bash
# AMS standalone setup: build the kernel "tool work" binary + check prerequisites.
set -e
cd "$(dirname "$0")"

echo "### build kernel binary (native + static) ###"
make -C kernels native >/dev/null && make -C kernels static >/dev/null && echo "  built kernels/agentperf_main.static"

echo "### prerequisite checks ###"
python3 -c "import requests" 2>/dev/null && echo "  [ok] python requests" || echo "  [!] pip install -r requirements.txt"
docker ps >/dev/null 2>&1 && echo "  [ok] docker (no sudo)" || echo "  [!] docker not usable (need daemon + docker group)"
docker image inspect ubuntu:24.04 >/dev/null 2>&1 && echo "  [ok] ubuntu:24.04 image" || echo "  [..] pulling ubuntu:24.04..." && docker pull ubuntu:24.04 >/dev/null 2>&1 || true
command -v ollama >/dev/null 2>&1 && echo "  [ok] ollama on PATH" || echo "  [i] ollama not found — needed only for --agent real (see README)"
[ -e /dev/kvm ] && echo "  [ok] /dev/kvm (Firecracker Phase 2 usable)" || echo "  [i] no /dev/kvm — Firecracker Phase 2 unavailable"
[ -x firecracker/firecracker ] && echo "  [ok] firecracker binary present" || echo "  [i] run firecracker/setup_firecracker.sh to fetch FC artifacts"

echo "### done. Try: python3 ams.py run --strategy ams:early --agent mock --pool 3 ###"
