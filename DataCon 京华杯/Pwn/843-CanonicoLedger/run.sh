#!/bin/sh
# Local launch of the challenge kernel for development.
set -eu
cd "$(dirname "$0")"
exec qemu-system-x86_64 -M pc -cpu max -smp 4 -m 2048 \
	-kernel bzImage -initrd initramfs.cpio.gz \
	-append "console=ttyS0 quiet oops=panic panic=-1 lsm=capability,sentinel_guard" \
	-nodefaults -display none -vga none -nic none -serial stdio \
	-drive if=none,id=flagdisk,file=flagdisk_dummy.img,format=raw \
	-device virtio-blk-pci,drive=flagdisk -no-reboot
