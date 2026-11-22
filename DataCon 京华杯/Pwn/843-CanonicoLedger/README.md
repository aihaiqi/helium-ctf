# CanonicoLedger

A hardened KVM monitor exposes a per-VM watchpoint interface and a relay
that forwards notifications between VMs. The operator's flag is served by
the monitor's `/dev/flag` device, but only to a caller that has crossed the
monitor's notification path and attested itself.

## Local

    ./run.sh

Boots the kernel and initramfs with a local test flag disk. You get a shell
inside the jail. Transfer files with

    /bin/upload <path> <len>

which reads `<len>` raw bytes from the console and writes them to `<path>`
(mode 0755), then run them.

The local `flagdisk_dummy.img` only contains a placeholder; do not rely on
its value.

## Remote

The competition platform gives you the target's address and port. Connect
directly:

    nc <IP> <PORT>

You get the same jail shell. The real flag is at `/dev/flag`; capture it and
submit it on the platform.
