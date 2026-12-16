# macOS check of the Docker socket mount block

Temporary test aid. Remove this directory before opening a PR.

## Background

This branch makes Inspect's Docker sandbox reject mounts that expose the
Docker socket, even read-only (see `_reject_docker_socket_mounts` in
`src/inspect_ai/util/_sandbox/docker/mounts.py`). The check compares mount
sources with the usual socket paths. It was developed and tested on Linux
only. Docker Desktop for Mac runs the daemon in a VM and treats some paths
specially, so two things are unknown there:

- whether the tests pass on macOS;
- whether the paths the check rejects are the ones that really give a
  container a usable socket (no false positives, nothing missed).

## What to do

Run these from the repository root on a Mac with Docker Desktop running.
Do not change any code; this is a measurement.

1. Confirm Docker works: `docker info`.
2. Install dependencies: `uv sync --locked`.
3. Run the tests:

   ```bash
   uv run --locked pytest tests/util/sandbox/test_docker_compose_config.py -q -rs
   ```

   Check the skip summary. Skips for `--runtrio` and `--runslow` are
   expected. A skip that says Docker is unavailable means the Docker-backed
   tests did not run.
4. Run the probe:

   ```bash
   uv run --locked python macos-socket-check/probe.py
   ```

   It pulls `python:3.12-slim` if needed. For each host path it resolves a
   Compose file, runs Inspect's check, then starts a short-lived container
   (no network, read-only mount) that only tries to connect to a socket
   under the mount. Some cases mount `/` and the home directory read-only.
   Nothing is read or copied from them. Sources that don't exist are
   reported as `MOUNT FAILED`, not created.

## What to report back to Craig

- The pytest summary line, plus the full output of any failure.
- The complete output of the probe. It replaces the home directory and
  user name with `~` and `<user>`.
- Anything else you noticed, such as a Docker Desktop prompt or a file
  sharing error.

Report in chat. Don't post the output anywhere else, and don't open a PR
or push to this branch.
