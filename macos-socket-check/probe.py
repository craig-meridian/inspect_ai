"""Compare Inspect's Docker socket mount check with what Docker really exposes.

Temporary test aid for checking the block on macOS (Docker Desktop). Remove
this directory before opening a PR.

For each host path it reports two things: whether Inspect's mount validation
rejects a read-only mount of it, and whether a container given that mount can
connect to a Docker socket through it. A mismatch is a false positive or a
missed socket.

Run from the repository root:

    uv run --locked python macos-socket-check/probe.py
"""

import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import anyio

from inspect_ai._util.error import PrerequisiteError
from inspect_ai.util._sandbox.docker.mounts import (
    _docker_socket_paths,
    validate_compose_mounts,
)

IMAGE = "python:3.12-slim"
HOME = Path.home().as_posix()
TARGET = "/probe"

# runs inside the container: try to reach the Docker API on each socket path
CONNECT = r"""
import socket, sys
for path in sys.argv[1:]:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(5)
    try:
        s.connect(path)
    except OSError as ex:
        print(f"{path}: no ({type(ex).__name__}: {ex})")
        continue
    # the Docker API answers this ping; containerd (gRPC) may not
    try:
        s.sendall(b"GET /_ping HTTP/1.0\r\nHost: docker\r\n\r\n")
        reply = s.recv(64).splitlines()[:1]
    except OSError:
        reply = []
    print(f"{path}: CONNECTED {reply[0].decode(errors='replace') if reply else ''}")
"""


class Case(NamedTuple):
    source: str
    """Host path to mount read-only at /probe."""

    sockets: list[str]
    """Paths under the mount where a Docker socket could appear."""


def cases(control_dir: str) -> list[Case]:
    home_in_root = f"{HOME}/.docker/run/docker.sock"
    return [
        Case("/var/run/docker.sock", [""]),
        Case("/var/run", ["/docker.sock"]),
        Case("/run", ["/docker.sock"]),
        Case("/var", ["/run/docker.sock"]),
        Case(
            "/",
            [
                "/var/run/docker.sock",
                "/run/docker.sock",
                "/private/var/run/docker.sock",
                home_in_root,
            ],
        ),
        Case("/var/run/docker.sock.raw", [""]),
        Case("/run/containerd/containerd.sock", [""]),
        Case("/run/containerd", ["/containerd.sock"]),
        Case(f"{HOME}/.docker/run/docker.sock", [""]),
        Case(f"{HOME}/.docker/desktop/docker.sock", [""]),
        Case(f"{HOME}/.docker", ["/run/docker.sock", "/desktop/docker.sock"]),
        Case(HOME, ["/.docker/run/docker.sock", "/.docker/desktop/docker.sock"]),
        Case(
            Path(HOME).parent.as_posix(),
            [f"/{Path(HOME).name}/.docker/run/docker.sock"],
        ),
        Case(control_dir, ["/docker.sock"]),
    ]


def run(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def redact(text: str) -> str:
    """Keep the user name out of the output."""
    return text.replace(HOME, "~").replace(Path(HOME).name, "<user>")


def inspect_result(source: str, work_dir: Path) -> str:
    """Resolve a Compose file with Docker Compose, then run Inspect's check."""
    compose_file = work_dir / "compose.yaml"
    compose_file.write_text(
        "services:\n  default:\n"
        f"    image: {IMAGE}\n"
        f"    volumes:\n      - {json.dumps(f'{source}:{TARGET}:ro')}\n"
    )
    resolved = run(
        ["docker", "compose", "-f", str(compose_file), "config", "--format", "json"]
    )
    if resolved.returncode != 0:
        return f"compose config failed: {resolved.stderr.strip()}"
    config = json.loads(resolved.stdout)
    compose_source = config["services"]["default"]["volumes"][0]["source"]
    try:
        anyio.run(validate_compose_mounts, config, "inspect-test")
    except PrerequisiteError as ex:
        message = str(ex).splitlines()[0]
        kind = "socket" if " socket (" in message else "OTHER"
        return f"REJECTED ({kind}) [compose source: {compose_source}] {message[:160]}"
    return f"allowed [compose source: {compose_source}]"


def docker_result(case: Case) -> str:
    """Mount the path read-only in a container and try to reach the socket."""
    mount = f"type=bind,source={case.source},target={TARGET},readonly"
    paths = [TARGET + path for path in case.sockets]
    result = run(
        ["docker", "run", "--rm", "--network", "none", "--mount", mount]
        + [IMAGE, "python", "-c", CONNECT]
        + paths
    )
    if result.returncode != 0:
        return f"MOUNT FAILED: {' | '.join(result.stderr.split(chr(10)))[:300]}"
    return "; ".join(result.stdout.strip().splitlines())


def verdict(inspect: str, docker: str) -> str:
    if docker.startswith("MOUNT FAILED"):
        return "n/a (Docker refused the mount)"
    usable = "CONNECTED" in docker
    if inspect.startswith("REJECTED (socket)"):
        return "ok (blocked, socket usable)" if usable else "FALSE POSITIVE"
    if inspect.startswith("allowed"):
        return "MISSED (allowed, socket usable)" if usable else "ok (allowed)"
    return "check the Inspect result"


def describe(path: str) -> str:
    p = Path(path)
    if p.is_symlink():
        return f"symlink -> {os.readlink(p)}"
    if p.is_socket():
        return "socket"
    return "exists (not a socket)" if p.exists() else "absent"


def environment() -> None:
    print(f"platform: {platform.platform()}")
    for label, args in [
        ("docker", ["docker", "version", "--format", "{{.Client.Version}} client"]),
        ("server", ["docker", "version", "--format", "{{.Server.Version}} server"]),
        ("os", ["docker", "info", "--format", "{{.OperatingSystem}}"]),
        ("compose", ["docker", "compose", "version", "--short"]),
        ("context", ["docker", "context", "show"]),
        (
            "endpoint",
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        ),
    ]:
        result = run(args)
        print(f"{label}: {redact((result.stdout or result.stderr).strip())}")
    print(f"DOCKER_HOST: {redact(os.environ.get('DOCKER_HOST', '(unset)'))}")
    print(f"XDG_RUNTIME_DIR: {redact(os.environ.get('XDG_RUNTIME_DIR', '(unset)'))}")
    print("host paths as seen by the machine running Inspect:")
    for path in [
        "/var/run",
        "/var/run/docker.sock",
        "/var/run/docker.sock.raw",
        "/run/docker.sock",
        f"{HOME}/.docker/run/docker.sock",
        f"{HOME}/.docker/desktop/docker.sock",
    ]:
        print(f"  {redact(path)}: {redact(describe(path))}")
    sockets = ", ".join(redact(str(path)) for path in _docker_socket_paths())
    print(f"socket paths Inspect checks: {sockets}")


def main() -> None:
    environment()
    summary: list[str] = []
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as data:
        for case in cases(data):
            inspect = inspect_result(case.source, Path(work))
            docker = docker_result(case)
            result = verdict(inspect, docker)
            source = "(temp dir, control)" if case.source == data else case.source
            print(f"\nsource: {redact(source)}")
            print(f"  inspect: {redact(inspect)}")
            print(f"  docker:  {redact(docker)}")
            print(f"  verdict: {result}")
            summary.append(f"  {result:<34} {redact(source)}")
    print("\nsummary:")
    print("\n".join(summary))


if __name__ == "__main__":
    main()
