#!/bin/sh
if [ ! -e /flag ]; then
    : > /flag
fi
chown root:root /flag
chmod 0400 /flag

cd /opt/modelforge
while true; do
    setpriv --reuid=10001 --regid=10001 --init-groups python -m app.main
    echo "modelforge exited ($?), restarting in 1s" >&2
    sleep 1
done
