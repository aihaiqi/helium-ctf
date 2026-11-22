#!/bin/sh
set -u

nginx_pid=
qemu_pid=

stop() {
    trap - INT TERM
    if [ -n "$nginx_pid" ]; then kill "$nginx_pid" 2>/dev/null || true; fi
    if [ -n "$qemu_pid" ]; then kill "$qemu_pid" 2>/dev/null || true; fi
    if [ -n "$nginx_pid" ]; then wait "$nginx_pid" 2>/dev/null || true; fi
    if [ -n "$qemu_pid" ]; then wait "$qemu_pid" 2>/dev/null || true; fi
    exit 0
}
trap stop INT TERM

start_nginx() {
    nginx -g 'daemon off;' &
    nginx_pid=$!
}

start_qemu() {
    gosu nobody /usr/local/bin/run-vm.sh &
    qemu_pid=$!
}

start_nginx
start_qemu

while :; do
    if ! kill -0 "$nginx_pid" 2>/dev/null; then
        wait "$nginx_pid" 2>/dev/null || true
        echo 'nginx exited; restarting' >&2
        start_nginx
    fi
    if ! kill -0 "$qemu_pid" 2>/dev/null; then
        wait "$qemu_pid" 2>/dev/null || true
        echo 'QEMU exited; restarting' >&2
        start_qemu
    fi
    sleep 1
done
