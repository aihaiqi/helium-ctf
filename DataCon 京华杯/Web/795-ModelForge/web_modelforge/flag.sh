#!/bin/bash
umask 077
printf '%s' "$1" > /flag.tmp
chown root:root /flag.tmp
chmod 0400 /flag.tmp
mv -f /flag.tmp /flag
rm -f /tmp/.modelforge-echo
