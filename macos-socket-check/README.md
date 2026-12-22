# Docker Desktop socket check

Finds which sockets of a Docker Desktop install give a container the Docker
Engine API or the containerd API. It is for
https://github.com/UKGovernmentBEIS/inspect_ai/pull/7517. This directory is
temporary and is not part of that PR.

## Run

On a Mac with Docker Desktop running:

```bash
cd macos-socket-check
bash docker_desktop_socket_check.sh 2>&1 | tee result.txt
```

It needs only `bash`, `curl` and `docker`. Do not install the Python project.
It takes a few minutes.

## What it does

- Pulls `docker:dind`, for its `docker` and `ctr` clients.
- Part A starts one privileged container in Docker Desktop's VM. It lists every
  listening Unix socket there and says which answer as the Docker Engine API or
  the containerd API.
- Part B finds each socket under `~/.docker` and
  `~/Library/Containers/com.docker.docker`. It tries the Docker Engine API from
  the Mac, then through a read-only mount of the socket file, then through a
  read-only mount of each directory from the socket up to the home directory.

It changes no settings and writes only `result.txt`.

## Report

Reply with the full contents of `result.txt`.

- Report errors as they are. Do not change the scripts to make a step pass.
- If part A fails (for example because Enhanced Container Isolation is on), say
  so and still report part B.
- Afterwards, `docker rmi docker:dind` removes the image if it was not there
  before.
