#!/usr/bin/env python3
"""ollama_tunnel: turn the SSH tunnel to another machine's Ollama on and off, from the client.

    ollama_tunnel.py on        ask for the key's passphrase, then open the tunnel in the background
    ollama_tunnel.py off       close it
    ollama_tunnel.py status    print "on" or "off"

The SSH host alias comes from --host, or else from the first line of
~/.config/ollama-tunnel/host. Its ~/.ssh/config entry holds the address, account, key and
forward (docs/harnesses/SPEC-OLLAMA.md). "on" always asks for the key's passphrase in a terminal:
it ignores the Keychain and any running ssh-agent, so neither an agent nor a script on this
machine can open the tunnel without the user typing it. The open tunnel is one ssh process
behind a control socket (~/.config/ollama-tunnel/control.sock), which "off" and "status" talk to.

Exit: 0 on success (status: on), 1 when a step failed (status: off), 2 on a usage error,
3 when "on" has no terminal to ask for the passphrase.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

__version__ = "1.0.1"

CONFIG_DIR = Path.home() / ".config" / "ollama-tunnel"
ALIAS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
ON_TIMEOUT = 120    # seconds for the passphrase prompt and the connection
QUICK_TIMEOUT = 15  # seconds for check and exit on the control socket
EXIT_WAIT = 10      # seconds "off" waits for the tunnel's ssh to exit and free its port
MASTER_PID = re.compile(r"Master running \(pid=(\d+)\)")
NO_AGENT = ["-o", "IgnoreUnknown=UseKeychain", "-o", "IdentityAgent=none", "-o", "AddKeysToAgent=no",
            "-o", "UseKeychain=no", "-o", "IdentitiesOnly=yes",
            "-o", "BatchMode=no", "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3"]


def say(msg: str) -> None:
    print(f"ollama_tunnel: {msg}", file=sys.stderr)


def resolve_host(flag: str | None, config_dir: Path) -> str:
    if flag is not None:
        host = flag
    else:
        path = config_dir / "host"
        try:
            host = path.read_text(encoding="utf-8").splitlines()[0].strip()
        except (OSError, IndexError):
            raise ValueError(f"no host alias: pass --host ALIAS, or write the alias on the first line of {path}")
    if not ALIAS.fullmatch(host):
        raise ValueError(f"the host alias must be a plain ~/.ssh/config Host name, got {host!r}")
    return host


def control(sock: Path, host: str, op: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-S", str(sock), "-O", op, host],
                          capture_output=True, text=True, timeout=QUICK_TIMEOUT)


def is_on(sock: Path, host: str) -> bool:
    return sock.exists() and control(sock, host, "check").returncode == 0


def cmd_on(host: str, sock: Path, interactive: bool) -> int:
    if is_on(sock, host):
        say(f"already on ({host})")
        return 0
    if not interactive:
        say("turning the tunnel on asks for the key's passphrase; run `ollama_tunnel.py on` in a terminal")
        return 3
    if sock.exists():
        sock.unlink()  # a stale socket from an ssh that died; check above found no master behind it
    r = subprocess.run(["ssh", "-f", "-N", "-M", "-S", str(sock), *NO_AGENT, host], timeout=ON_TIMEOUT)
    if r.returncode != 0:
        say(f"the tunnel did not open (ssh exit {r.returncode}); check the passphrase and that "
            f"`ssh -N {host}` works, then retry")
        return 1
    if not is_on(sock, host):
        say(f"ssh started but its control socket does not answer, so this tool cannot manage it; "
            f"an ssh may still be holding the forward: find it with `pgrep -fl 'ssh .*-M -S {sock}'`, "
            "stop it, then retry")
        return 1
    say(f"on ({host}); turn it off with `ollama_tunnel.py off`")
    return 0


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def cmd_off(host: str, sock: Path) -> int:
    check = control(sock, host, "check") if sock.exists() else None
    if check is None or check.returncode != 0:
        if sock.exists():
            sock.unlink()
        say("already off")
        return 0
    m = MASTER_PID.search(check.stderr)
    r = control(sock, host, "exit")
    if r.returncode != 0:
        say(f"could not close the tunnel: {r.stderr.strip() or 'ssh exit ' + str(r.returncode)}")
        return 1
    # ssh -O exit returns once the master accepts the request, before the master has exited and
    # freed the forwarded port, so an `on` right after would fail to bind. Wait for it to go.
    if m is None or int(m.group(1)) < 2:  # 0 and 1 are never an ssh master; os.kill(0, 0) probes our own group
        say(f"exit sent, but ssh did not report the tunnel's pid, so its exit is unconfirmed; "
            f"check with `pgrep -fl 'ssh .*-M -S {sock}'`")
        return 1
    pid, deadline = int(m.group(1)), time.monotonic() + EXIT_WAIT
    while alive(pid):
        if time.monotonic() > deadline:
            say(f"exit sent, but the tunnel's ssh (pid {pid}) is still running after {EXIT_WAIT} s; "
                f"stop it with `kill {pid}`, then retry")
            return 1
        time.sleep(0.05)
    say("off")
    return 0


def main(argv=None, interactive: bool | None = None, config_dir: Path = CONFIG_DIR) -> int:
    ap = argparse.ArgumentParser(prog="ollama_tunnel.py", description=__doc__.split("\n\n")[0],
                                 epilog="example: ollama_tunnel.py on")
    ap.add_argument("action", choices=["on", "off", "status"])
    ap.add_argument("--host", metavar="ALIAS", help="the ~/.ssh/config Host alias (default: from the config file)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = ap.parse_args(argv)
    try:
        host = resolve_host(a.host, config_dir)
    except ValueError as e:
        ap.error(str(e))
    config_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    sock = config_dir / "control.sock"
    try:
        if a.action == "on":
            return cmd_on(host, sock, sys.stdin.isatty() if interactive is None else interactive)
        if a.action == "off":
            return cmd_off(host, sock)
        on = is_on(sock, host)
        print("on" if on else "off")
        return 0 if on else 1
    except subprocess.TimeoutExpired as e:
        say(f"ssh did not finish within {e.timeout:.0f} s; check the network and retry")
        return 1
    except FileNotFoundError:
        say("ssh is not on PATH; install OpenSSH or fix PATH")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
