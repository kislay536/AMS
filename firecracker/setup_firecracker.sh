#!/usr/bin/env bash
# Fetch Firecracker binary + guest kernel + rootfs (for Phase-2 microVM experiment).
# KVM required (/dev/kvm). Artifacts are ~122 MB total.
set -e
cd "$(dirname "$0")"

FC_VER=v1.16.1
CI=http://spec.ccfc.min.s3.amazonaws.com/firecracker-ci/v1.12/x86_64

echo "downloading guest kernel..."
curl -fsSL -o vmlinux "$CI/vmlinux-6.1.128"
echo "downloading rootfs..."
curl -fsSL -o rootfs.squashfs "$CI/ubuntu-24.04.squashfs"
echo "downloading firecracker $FC_VER..."
curl -fsSL "https://github.com/firecracker-microvm/firecracker/releases/download/$FC_VER/firecracker-$FC_VER-x86_64.tgz" -o fc.tgz
tar -xzf fc.tgz
cp release-$FC_VER-x86_64/firecracker-$FC_VER-x86_64 firecracker
chmod +x firecracker
rm -rf fc.tgz release-$FC_VER-x86_64
./firecracker --version | head -1
echo "done. Try: python3 fc_control.py snap-restore"
