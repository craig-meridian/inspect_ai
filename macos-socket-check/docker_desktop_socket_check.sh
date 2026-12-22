#!/bin/bash
# Lists the sockets of a Docker Desktop install that give the Docker Engine API
# or the containerd API. Run on a Mac (or Linux) with Docker Desktop running:
#
#     bash docker_desktop_socket_check.sh
#
# It changes nothing. It pulls the docker:dind image (for the docker and ctr
# clients) and starts short-lived containers with read-only mounts. Part A
# needs a privileged container, which Enhanced Container Isolation does not
# allow. Part B mounts each directory from a socket up to the home directory.
set -u
here=$(cd "$(dirname "$0")" && pwd)
image=docker:dind

echo "== Docker"
docker version --format 'client {{.Client.Version}}, server {{.Server.Version}}'
echo "context: $(docker context show)"
docker info --format 'Docker host: {{.OperatingSystem}}, kernel {{.KernelVersion}}, {{.Architecture}}'
if command -v sw_vers >/dev/null; then echo "this machine: $(sw_vers -productName) $(sw_vers -productVersion), $(uname -m)"; fi
docker pull -q "$image" >/dev/null

echo
echo "== A. Listening sockets on the Docker host (Docker Desktop's VM)"
docker run --rm -i --privileged --pid=host --network=host -v /:/host:ro \
  -e ROOT=/host --entrypoint sh "$image" -s <"$here/list_engine_sockets.sh"

echo
echo "== B. Docker Desktop's sockets in the home directory"
echo "   (the Docker Engine version when the socket answers, otherwise 'no')"
probe() { # probe <host path> <socket path below it, or empty for the file>
  docker run --rm -v "$1:/probe:ro" --entrypoint sh "$image" -c \
    'timeout 10 docker -H "unix:///probe$0" version --format "{{.Server.Version}}" 2>/dev/null' "$2" </dev/null
}
find "$HOME/.docker" "$HOME/Library/Containers/com.docker.docker" -type s 2>/dev/null |
  while IFS= read -r socket; do
    local_api=$(curl -s -m 3 --unix-socket "$socket" http://d/version | sed -n 's/.*"Version":"\([^"]*\)".*/\1/p' | head -1)
    echo
    echo "$socket"
    echo "    from this machine:           ${local_api:-no}"
    result=$(probe "$socket" "")
    echo "    mount of the socket file:    ${result:-no}"
    dir=$(dirname "$socket")
    while :; do
      result=$(probe "$dir" "${socket#"$dir"}")
      echo "    mount of $dir:  ${result:-no}"
      if [ "$dir" = "$HOME" ] || [ "$dir" = "/" ]; then break; fi
      dir=$(dirname "$dir")
    done
  done
