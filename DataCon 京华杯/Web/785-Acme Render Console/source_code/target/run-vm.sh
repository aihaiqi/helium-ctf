#!/bin/sh
set -eu

export TMPDIR=/tmp

exec qemu-system-x86_64 \
  -machine q35 \
  -accel tcg,tb-size=64 \
  -m 128 -smp 1 \
  -kernel /opt/tpctf/bzImage \
  -drive file=/opt/tpctf/rootfs.ext4,if=virtio,format=raw,snapshot=on \
  -virtfs local,path=/answers,mount_tag=answers,security_model=none,readonly=on \
  -append 'root=/dev/vda rw console=ttyS0 panic=-1 init=/sbin/ctf-init' \
  -netdev user,id=n0,hostfwd=tcp:127.0.0.1:18080-10.0.2.15:3000 \
  -device virtio-net-pci,netdev=n0 \
  -sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny \
  -nographic -monitor none -no-reboot
