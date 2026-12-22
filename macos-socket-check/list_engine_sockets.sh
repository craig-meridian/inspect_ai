#!/bin/sh
# List every listening Unix socket that has a filesystem path, in every network
# namespace visible from here, with the process that owns it and whether it
# answers as the Docker Engine API or the containerd API.
# Reads /proc only, then connects to each listed socket with the docker and ctr
# clients. Run it on a throwaway Docker host or in Docker Desktop's VM, not on
# a shared machine: it sends one request to every listening socket.
#
# ROOT is where the Docker host's root directory is mounted ("" when the script
# runs on the Docker host itself).
ROOT=${ROOT:-}

cat /proc/[0-9]*/net/unix 2>/dev/null |
  awk '$4 == "00010000" && $8 ~ /^\// { print $7, $8 }' | sort -u -k2 |
  while read -r inode path; do
    owner="?"
    for fd in /proc/[0-9]*/fd/*; do
      if [ "$(readlink "$fd" 2>/dev/null)" = "socket:[$inode]" ]; then
        pid=${fd#/proc/}
        owner=$(cat "/proc/${pid%%/*}/comm" 2>/dev/null)
        break
      fi
    done
    api="no engine API"
    if [ ! -S "$ROOT$path" ]; then
      api="not at this path on the Docker host"
    elif v=$(DOCKER_HOST='' timeout 5 docker -H "unix://$ROOT$path" version --format '{{.Server.Version}}' 2>/dev/null) && [ -n "$v" ]; then
      api="Docker Engine API ($v)"
    elif v=$(timeout 5 ctr --address "$ROOT$path" --connect-timeout 3s version 2>/dev/null | awk '/^Server:/ { s = 1 } s && /Version:/ { print $2; exit }') && [ -n "$v" ]; then
      api="containerd API ($v)"
    fi
    printf '%-62s %-16s %s\n' "$path" "$owner" "$api"
  done
