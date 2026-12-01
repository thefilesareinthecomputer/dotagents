#!/usr/bin/env python3
"""nuke - stop every AI process on this machine at once.

  nuke                      stop every AI process found, with no prompt
  nuke list                 show them; on a terminal, pick which to stop
  nuke only SEL...          stop only these
  nuke except SEL...        stop all but these
  nuke doctor               check the catalog's age, the tools nuke needs, and unlisted AI tools
  nuke verify [SEL...]      read-only: list AI processes still running (all, or these)
  nuke help                 this text

SEL is a process id or a catalog name (`nuke list` shows both). A spared process keeps its
whole subtree. Stopping is SIGTERM, a watched grace period, then SIGKILL; --freeze stops
everything first and kills it with no grace, so nothing gets final seconds.

While processes shut down, nuke kills new processes they spawn and any of them that opens
a new outside connection, as far as a 0.1-second process poll and a 0.5-second socket poll
can see, and it reports files they open for writing and changes to login persistence. It
is a fast stop, not containment: against a process that is actively hostile, cut the
network first.

Access: nuke runs as the user who started it and never uses sudo or the network. It reads
the process table (ids, parents, owners, executables, command lines; never environment
variables), open sockets and write handles of its targets, and digests of login-persistence
files. It signals only the processes it planned, and unloads a launchd job only when that
job brought a stopped process back. It writes, moves and deletes no file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import ntpath
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "1.2.0"
HERE = Path(__file__).resolve().parent
DEFAULT_CATALOG = HERE / "catalog.json"
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_FLAGGED, EXIT_FAULT = 0, 1, 2, 3, 4
IS_WIN = sys.platform == "win32"
# Windows has no SIGKILL or SIGSTOP; signal_pid maps these stand-ins to TerminateProcess and a suspend
SIG_TERM = signal.SIGTERM
SIG_KILL = getattr(signal, "SIGKILL", 9)
SIG_STOP = getattr(signal, "SIGSTOP", 19)
RUNNER = "python"
CMD_TIMEOUT = 20
POLL = 0.1
LSOF_EVERY = 0.5
SETTLE = 1.5
MAX_GRACE = 60.0
LOOPBACK = ("127.", "[::1]", "::1", "localhost", "*:")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
BOUNDARY = "/@._-"


# ---------------------------------------------------------------- output

def clean(text: str) -> str:
    """Strings a stopped process chose (names, paths, labels) never reach the terminal raw."""
    return CONTROL.sub("?", str(text))


def out(text: str = "") -> None:
    """stdout, surviving a closed pipe (the caller's session may be gone)."""
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        pass


def err(text: str) -> None:
    try:
        sys.stderr.write(text + "\n")
        sys.stderr.flush()
    except (BrokenPipeError, OSError):
        pass


class UsageError(Exception):
    pass


class FaultError(Exception):
    """nuke cannot take its normal path (unreadable catalog or process table): exit 4, and the
    launcher falls back to the shell stop."""


# ---------------------------------------------------------------- catalog

MATCH_KEYS = {"exe": 2, "exe_prefix": 3, "exe_suffix": 3, "args": 3, "apps": 5, "commands": 2}


def load_catalog(path: Path) -> dict:
    try:
        cat = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read the catalog {path}: {exc}") from None
    for key in ("last_updated", "entries", "interpreters"):
        if key not in cat:
            raise UsageError(f"the catalog {path} has no `{key}`")
    for e in cat["entries"]:
        if not e.get("name") or not e.get("kind"):
            raise UsageError(f"a catalog entry has no name or kind: {e}")
        for key, shortest in MATCH_KEYS.items():
            for value in e.get(key, []):
                # an empty or tiny pattern would match every process on the machine
                if not isinstance(value, str) or len(value.strip()) < shortest:
                    raise UsageError(f"catalog entry {e['name']}: `{key}` value {value!r} is shorter than "
                                     f"{shortest} characters")
    for suffix in cat.get("model_file_suffixes", []):
        if len(suffix) < 4:
            raise UsageError(f"model_file_suffixes value {suffix!r} is too short")
    return cat


# ---------------------------------------------------------------- processes

@dataclass
class Proc:
    pid: int
    ppid: int
    uid: int
    stat: str
    etime: str
    rss_kb: int
    args: str
    exe: str = ""
    pgid: int = 0
    start: float = 0.0   # creation time; Windows only, where it stands in for the command line

    @property
    def argv0(self) -> str:
        if not self.args:
            return ""
        if IS_WIN:   # Windows command lines quote a program path that holds spaces
            if self.args.startswith('"'):
                return self.args[1:].split('"', 1)[0]
            if self.exe and self.args.lower().startswith(self.exe.lower()):
                return self.exe
        return self.args.split(" ", 1)[0]

    @property
    def names(self) -> set[str]:
        if IS_WIN:   # `C:\...\Claude.exe` is the catalog's `claude`
            return {n[:-4] if n.endswith(".exe") else n
                    for n in (ntpath.basename(x).lower() for x in (self.exe, self.argv0) if x)}
        return {os.path.basename(x) for x in (self.exe, self.argv0) if x}

    @property
    def ident(self) -> str:
        if IS_WIN:   # a poll reads no command lines there, so the creation time tells programs apart
            return f"{self.exe}\0{self.start}"
        return f"{self.exe}\0{self.args}"


def sys_tool(name: str) -> str | None:
    """A POSIX system tool from the system folders only, so a same-named program earlier on PATH
    (in ~/.local/bin, say) cannot stand in for it and blind the watch."""
    for d in ("/bin", "/usr/bin", "/usr/sbin", "/sbin"):
        path = f"{d}/{name}"
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def win_tool(name: str) -> str:
    """A Windows system tool by absolute path: a bare name would let a same-named program in
    the current folder run instead, because Windows searches there before System32."""
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    sub = r"System32\WindowsPowerShell\v1.0\powershell.exe" if name == "powershell" else rf"System32\{name}.exe"
    return ntpath.join(root, sub)


def run(argv: list[str], timeout: float = CMD_TIMEOUT) -> str | None:
    """stdout, or None when the command could not run or timed out."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout


def snapshot() -> dict[int, Proc] | None:
    """The process table, or None when it could not be read: a caller never reads that as "all
    gone". A direct read comes first, because spawning ps can fail on a machine under load."""
    reader = {"linux": read_proc_linux, "darwin": read_proc_macos, "win32": read_proc_windows}.get(sys.platform)
    if reader is not None:
        try:
            procs = reader()
        except Exception:   # any fault in a direct reader falls through to the next way in
            procs = None
        # self-check: a reader that misplaces a field gets nuke's own entry wrong, so it is not trusted
        me = procs.get(os.getpid()) if procs else None
        if me is not None and me.ppid == os.getppid():
            return procs
    return None if IS_WIN else snapshot_ps()


def fmt_etime(seconds: float) -> str:
    """Elapsed time in ps's `[[dd-]hh:]mm:ss` form."""
    s = max(0, int(seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d}-{h:02d}:{m:02d}:{s:02d}"
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def read_proc_linux() -> dict[int, Proc] | None:
    """/proc: stat, status and cmdline only. environ is never opened."""
    tick = os.sysconf("SC_CLK_TCK")
    page_kb = os.sysconf("SC_PAGE_SIZE") // 1024
    with open("/proc/uptime", "rb") as fh:
        uptime = float(fh.read().split()[0])
    procs: dict[int, Proc] = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            with open(f"/proc/{pid}/stat", "rb") as fh:
                stat = fh.read().decode("utf-8", "replace")
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                cmdline = fh.read()
            uid = os.stat(f"/proc/{pid}").st_uid
        except OSError:          # it exited between listdir and open
            continue
        comm = stat[stat.find("(") + 1:stat.rfind(")")]
        fields = stat[stat.rfind(")") + 2:].split()
        # fields[0] is state (stat field 3); ppid 4, pgrp 5, starttime 22, rss 24
        try:
            ppid, pgid = int(fields[1]), int(fields[2])
            started = int(fields[19]) / tick
            rss_kb = int(fields[21]) * page_kb
        except (IndexError, ValueError):
            continue
        args = " ".join(a.decode("utf-8", "replace") for a in cmdline.split(b"\0") if a) or f"[{comm}]"
        try:
            exe = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            exe = comm
        procs[pid] = Proc(pid, ppid, uid, fields[0], fmt_etime(uptime - started), rss_kb, args, exe, pgid=pgid)
    return procs or None


_MAC_STAT = {1: "I", 2: "R", 3: "S", 4: "T", 5: "Z"}


def read_proc_macos() -> dict[int, Proc] | None:
    """libproc and sysctl through ctypes, the calls ps itself makes. KERN_PROCARGS2 returns
    argc, the executable path, argv and then the environment: only argc strings are kept."""
    import ctypes
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    lib.proc_listallpids.restype = ctypes.c_int
    lib.proc_pidinfo.restype = ctypes.c_int
    lib.proc_pidpath.restype = ctypes.c_int
    n = lib.proc_listallpids(None, 0)
    if n <= 0:
        return None
    buf = (ctypes.c_int * (n + 256))()
    n = lib.proc_listallpids(buf, ctypes.sizeof(buf))
    if n <= 0:
        return None

    class ShortInfo(ctypes.Structure):      # struct proc_bsdshortinfo, <sys/proc_info.h>
        _fields_ = [("pid", ctypes.c_uint32), ("ppid", ctypes.c_uint32), ("pgid", ctypes.c_uint32),
                    ("status", ctypes.c_uint32), ("comm", ctypes.c_char * 16), ("flags", ctypes.c_uint32),
                    ("uid", ctypes.c_uint32), ("gid", ctypes.c_uint32), ("ruid", ctypes.c_uint32),
                    ("rgid", ctypes.c_uint32), ("svuid", ctypes.c_uint32), ("svgid", ctypes.c_uint32),
                    ("rfu", ctypes.c_uint32)]

    class BsdInfo(ctypes.Structure):        # struct proc_bsdinfo, for the start time
        _fields_ = [("flags", ctypes.c_uint32), ("status", ctypes.c_uint32), ("xstatus", ctypes.c_uint32),
                    ("pid", ctypes.c_uint32), ("ppid", ctypes.c_uint32), ("uid", ctypes.c_uint32),
                    ("gid", ctypes.c_uint32), ("ruid", ctypes.c_uint32), ("rgid", ctypes.c_uint32),
                    ("svuid", ctypes.c_uint32), ("svgid", ctypes.c_uint32), ("rfu", ctypes.c_uint32),
                    ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32), ("nfiles", ctypes.c_uint32),
                    ("pgid", ctypes.c_uint32), ("pjobc", ctypes.c_uint32), ("tdev", ctypes.c_uint32),
                    ("tpgid", ctypes.c_uint32), ("nice", ctypes.c_int32), ("start_sec", ctypes.c_uint64),
                    ("start_usec", ctypes.c_uint64)]

    class TaskInfo(ctypes.Structure):       # the head of struct proc_taskinfo
        _fields_ = [("virtual_size", ctypes.c_uint64), ("resident_size", ctypes.c_uint64),
                    ("rest", ctypes.c_uint8 * 80)]

    argmax = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(argmax))
    mib2 = (ctypes.c_int * 2)(1, 8)              # CTL_KERN, KERN_ARGMAX
    if lib.sysctl(mib2, 2, ctypes.byref(argmax), ctypes.byref(size), None, 0) != 0 or argmax.value <= 0:
        argmax.value = 1024 * 1024
    argbuf = ctypes.create_string_buffer(argmax.value)
    path = ctypes.create_string_buffer(4096)
    now = time.time()
    procs: dict[int, Proc] = {}
    for pid in sorted(set(buf[:n])):
        if pid <= 0:
            continue
        si = ShortInfo()
        if lib.proc_pidinfo(pid, 13, 0, ctypes.byref(si), ctypes.sizeof(si)) != ctypes.sizeof(si):
            continue                              # PROC_PIDT_SHORTBSDINFO; gone or unreadable
        comm = si.comm.decode("utf-8", "replace")
        bi = BsdInfo()
        etime = ""
        if lib.proc_pidinfo(pid, 3, 0, ctypes.byref(bi), ctypes.sizeof(bi)) == ctypes.sizeof(bi):
            etime = fmt_etime(now - bi.start_sec)  # PROC_PIDTBSDINFO
        ti = TaskInfo()
        rss_kb = 0
        if lib.proc_pidinfo(pid, 4, 0, ctypes.byref(ti), ctypes.sizeof(ti)) == ctypes.sizeof(ti):
            rss_kb = ti.resident_size // 1024     # PROC_PIDTASKINFO; refused for another user's process
        exe = path.value.decode("utf-8", "replace") if lib.proc_pidpath(pid, path, 4096) > 0 else ""
        args = _macos_args(lib, pid, argbuf) or (exe or f"({comm})")
        procs[pid] = Proc(pid, si.ppid, si.uid, _MAC_STAT.get(si.status, "?"), etime, rss_kb, args,
                          exe or comm, pgid=si.pgid)
    return procs or None


def _macos_args(lib, pid: int, argbuf) -> str:
    """argv from KERN_PROCARGS2, cut after argc strings so the environment is never read out."""
    import ctypes
    mib = (ctypes.c_int * 3)(1, 49, pid)          # CTL_KERN, KERN_PROCARGS2
    size = ctypes.c_size_t(len(argbuf))
    if lib.sysctl(mib, 3, argbuf, ctypes.byref(size), None, 0) != 0 or size.value < 4:
        return ""
    raw = argbuf.raw[:size.value]
    argc = int.from_bytes(raw[:4], sys.byteorder)
    pos = raw.find(b"\0", 4)                      # end of the executable path
    if pos < 0:
        return ""
    while pos < len(raw) and raw[pos] == 0:       # padding before argv[0]
        pos += 1
    words: list[str] = []
    while len(words) < argc and pos < len(raw):
        end = raw.find(b"\0", pos)
        end = len(raw) if end < 0 else end
        words.append(raw[pos:end].decode("utf-8", "replace"))
        pos = end + 1
    return " ".join(words)


def read_proc_windows() -> dict[int, Proc] | None:
    """Toolhelp snapshot: pid, parent and image path; the creation time from GetProcessTimes.
    A parent pid whose process started after its child was reused, so that link is dropped.
    Command lines come from one CIM call per discovery (`windows_command_lines`), not per poll."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class Entry(ctypes.Structure):          # PROCESSENTRY32W
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)   # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return None
    rows: list[tuple[int, int, str]] = []
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            rows.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    now = time.time()
    procs: dict[int, Proc] = {}
    for pid, ppid, image in rows:
        if pid == 0:
            continue
        exe, start = image, 0.0
        h = k32.OpenProcess(0x1000, False, pid)    # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                size = wintypes.DWORD(1024)
                name = ctypes.create_unicode_buffer(1024)
                if k32.QueryFullProcessImageNameW(h, 0, name, ctypes.byref(size)):
                    exe = name.value
                times = [wintypes.FILETIME() for _ in range(4)]
                if k32.GetProcessTimes(h, *(ctypes.byref(t) for t in times)):
                    ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
                    start = ticks / 1e7 - 11644473600.0   # FILETIME epoch 1601 to Unix
            finally:
                k32.CloseHandle(h)
        procs[pid] = Proc(pid, ppid, 0, "S", fmt_etime(now - start) if start else "", 0, exe, exe, start=start)
    for p in procs.values():
        parent = procs.get(p.ppid)
        if parent is not None and parent.start and p.start and parent.start > p.start:
            p.ppid = 0
    return procs or None


def windows_command_lines(procs: dict[int, Proc]) -> bool:
    """Fill in command lines from one CIM query; False when PowerShell could not answer."""
    text = run([win_tool("powershell"), "-NoProfile", "-NonInteractive", "-Command",
                "Get-CimInstance Win32_Process | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"],
               timeout=15)
    if not text:
        return False
    try:
        rows = json.loads(text)
    except ValueError:
        return False
    for row in rows if isinstance(rows, list) else [rows]:
        p = procs.get(row.get("ProcessId") or 0)
        if p is not None and row.get("CommandLine"):
            p.args = str(row["CommandLine"])
    return True


def snapshot_ps() -> dict[int, Proc] | None:
    table = run([sys_tool("ps") or "ps", "-axww", "-o", "pid=,ppid=,pgid=,uid=,stat=,etime=,rss=,args="])
    comms = run([sys_tool("ps") or "ps", "-axww", "-o", "pid=,comm="])
    if not table or comms is None:
        return None
    procs: dict[int, Proc] = {}
    for line in table.splitlines():
        parts = line.split(None, 7)
        if len(parts) < 7 or not parts[0].isdigit():
            continue
        try:
            procs[int(parts[0])] = Proc(int(parts[0]), int(parts[1]), int(parts[3]), parts[4], parts[5],
                                        int(parts[6]), parts[7] if len(parts) > 7 else "", pgid=int(parts[2]))
        except ValueError:
            continue
    for line in comms.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) in procs:
            procs[int(parts[0])].exe = parts[1]
    if sys.platform.startswith("linux"):
        for pid, p in procs.items():
            try:
                p.exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                pass
    return procs or None


def is_interpreter(p: Proc, cat: dict) -> bool:
    prefixes = tuple(cat.get("interpreter_prefixes", []))
    return any(n in cat["interpreters"] or (prefixes and n.startswith(prefixes)) for n in p.names)


LAUNCHERS = {"uv", "uvx", "npx", "pipx", "bunx", "pnpx"}


def program_tokens(p: Proc) -> list[str]:
    """What an interpreter is running: its script or `-m` module, or for a launcher (uv run,
    npx) its first few words. Later arguments are data, never the program."""
    words = p.args.split()[1:]
    launcher = bool(p.names & LAUNCHERS)
    picked: list[str] = []
    i = 0
    while i < len(words) and len(picked) < (3 if launcher else 1):
        w = words[i]
        if w == "-m" and i + 1 < len(words):
            picked.append(words[i + 1])
            break
        if w in ("-c", "-e", "--eval"):          # inline code: no program to name
            break
        if not w.startswith("-"):
            picked.append(w)
        i += 1
    return picked


def bounded_in(needle: str, text: str) -> bool:
    """needle appears in text as a whole path segment or package part, not inside a word."""
    needle, text = needle.lower(), text.lower()
    start = text.find(needle)
    while start != -1:
        end = start + len(needle)
        left_ok = start == 0 or text[start - 1] in BOUNDARY or needle[0] in BOUNDARY
        right_ok = end == len(text) or text[end] in BOUNDARY or needle[-1] in BOUNDARY
        if left_ok and right_ok:
            return True
        start = text.find(needle, start + 1)
    return False


def in_app(p: Proc, app: str) -> bool:
    """The executable itself lives inside the app bundle; an argument naming it does not count."""
    marker = f"/{app}/"
    if marker in p.exe:
        return True
    idx = p.args.find(marker)
    # argv[0] may hold spaces (`/Applications/LM Studio.app/...`): the marker must come before
    # the first argument, which is where a space is followed by `-` or `/`
    return idx > 0 and p.args.startswith("/") and not re.search(r" [-/]", p.args[:idx])


def classify(p: Proc, cat: dict) -> tuple[str, str, str] | None:
    """(entry name, kind, why) for an AI process, else None."""
    names = p.names
    program = program_tokens(p) if is_interpreter(p, cat) else []
    for e in cat["entries"]:
        for app in e.get("apps", []):
            if in_app(p, app):
                return e["name"], e["kind"], f"runs from {app}"
        for n in names:
            if n in e.get("exe", []) or any(n.startswith(x) for x in e.get("exe_prefix", [])) \
                    or any(n.endswith(x) for x in e.get("exe_suffix", [])):
                return e["name"], e["kind"], f"executable {n}"
        for a in e.get("args", []):
            if any(bounded_in(a, tok) for tok in program):
                return e["name"], e["kind"], f"interpreter running {a}"
    return None


def model_file_holders(cat: dict, timeout: float = 30) -> dict[int, str] | None:
    """pid -> the model file it holds open, from one lsof pass; None when lsof failed."""
    suffixes = tuple(s.lower() for s in cat.get("model_file_suffixes", []))
    if not suffixes or not sys_tool("lsof"):
        return {}
    text = run([sys_tool("lsof"), "-nP", "-w", "-b", "-Fpn"], timeout=timeout)
    if text is None:
        return None
    holders: dict[int, str] = {}
    pid = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None and pid not in holders and line.lower().endswith(suffixes):
            holders[pid] = os.path.basename(line[1:])
    return holders


def children_map(procs: dict[int, Proc]) -> dict[int, list[int]]:
    kids: dict[int, list[int]] = {}
    for p in procs.values():
        kids.setdefault(p.ppid, []).append(p.pid)
    return kids


def subtree(pid: int, kids: dict[int, list[int]]) -> set[int]:
    seen, stack = set(), [pid]
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        stack.extend(kids.get(x, []))
    return seen


def ancestors(pid: int, procs: dict[int, Proc]) -> list[int]:
    chain, seen = [], set()
    while pid in procs and pid not in seen and procs[pid].ppid > 0:
        seen.add(pid)
        pid = procs[pid].ppid
        chain.append(pid)
    return chain


# ---------------------------------------------------------------- the plan

@dataclass
class Target:
    pid: int
    name: str
    kind: str
    why: str
    root: int            # the matched process this one belongs to
    command: str
    rss_kb: int
    age: str
    ident: str = ""      # executable and command line when planned; a changed one is not signaled
    result: str = "pending"


@dataclass
class Plan:
    roots: list[Target] = field(default_factory=list)       # matched AI processes, in list order
    targets: dict[int, Target] = field(default_factory=dict)  # roots plus their subtrees
    spared: list[Target] = field(default_factory=list)
    spared_pids: set[int] = field(default_factory=set)
    not_permitted: list[Target] = field(default_factory=list)
    caller_chain: list[int] = field(default_factory=list)     # ancestors of nuke that are targets


def target_for(p: Proc, name: str, kind: str, why: str, root: int) -> Target:
    return Target(p.pid, name, kind, why, root, p.exe or p.argv0, p.rss_kb, p.etime, p.ident)


def discover(procs: dict[int, Proc], cat: dict, scan_files: bool = True,
             notes: list[str] | None = None, scan_timeout: float = 30) -> list[Target]:
    me = os.getpid()
    mine = subtree(me, children_map(procs))
    holders = model_file_holders(cat, scan_timeout) if scan_files else {}
    if holders is None:
        holders = {}
        if notes is not None:
            notes.append("the model-file scan (lsof) did not finish; processes found only by a held "
                          "model file are not listed")
    found = []
    for pid in sorted(procs):
        p = procs[pid]
        if pid in mine or pid <= 1 or p.stat.startswith("Z"):
            continue
        hit = classify(p, cat)
        if hit is None and pid in holders:
            hit = ("model-file", "model-file", f"holds {holders[pid]} open")
        if hit:
            found.append(target_for(p, hit[0], hit[1], hit[2], pid))
    # a matched process inside another matched process's tree is listed under that root
    found_pids = {t.pid for t in found}
    return [t for t in found if not any(a in found_pids for a in ancestors(t.pid, procs))]


def resolve(tokens: list[str], roots: list[Target], cat: dict, by_index: bool = False,
            listed_only: bool = False) -> set[int]:
    """Process ids for a selection. listed_only: a pid must be one `nuke list` shows."""
    names = {e["name"].lower() for e in cat["entries"]} | {"model-file"}
    root_pids = {t.pid for t in roots}
    chosen: set[int] = set()
    for tok in tokens:
        for part in filter(None, re.split(r"[,\s]+", tok)):
            if part.isdigit():
                n = int(part)
                if by_index:
                    if not 1 <= n <= len(roots):
                        raise UsageError(f"no entry {n} in the list (1-{len(roots)})")
                    chosen.add(roots[n - 1].pid)
                else:
                    if listed_only and n not in root_pids:
                        raise UsageError(f"process {n} is not one `nuke list` shows; name a listed process")
                    chosen.add(n)
            elif part.lower() in names:
                chosen |= {t.pid for t in roots if t.name.lower() == part.lower()}
            else:
                raise UsageError(f"`{part}` is not a process id or a catalog name; "
                                 f"names: {', '.join(sorted(names))}")
    return chosen


def build_plan(procs: dict[int, Proc], roots: list[Target], *, only: set[int] | None = None,
               spare: set[int] = frozenset(), spare_caller: bool = False,
               model_files: bool = False) -> Plan:
    kids = children_map(procs)
    me = os.getpid()
    mine = subtree(me, kids)
    chain = ancestors(me, procs)
    spared_pids: set[int] = set()
    for pid in spare:
        spared_pids |= subtree(pid, kids)
    if spare_caller:
        root_pids = {t.pid for t in roots}
        caller_roots = [a for a in chain if a in root_pids]
        if caller_roots:
            spared_pids |= subtree(caller_roots[-1], kids)
    plan = Plan(spared_pids=spared_pids)
    # Windows reports no owner here; a process the user may not end fails at signal time instead
    my_uid = None if IS_WIN else os.getuid()  # portable: exempt guarded by IS_WIN
    for t in roots:
        chosen = only is not None and t.pid in only
        # a process found only by a held model file may be a copy or a scan: it goes when asked for
        if t.pid in spared_pids or (only is not None and not chosen) or \
                (t.kind == "model-file" and not (model_files or chosen)):
            plan.spared.append(t)
            plan.spared_pids |= subtree(t.pid, kids)
            continue
        plan.roots.append(t)
        for pid in sorted(subtree(t.pid, kids)):
            if pid in plan.spared_pids or pid in mine or pid not in procs:
                continue
            p = procs[pid]
            member = t if pid == t.pid else target_for(p, t.name, "child", f"child of {t.name} ({t.pid})", t.pid)
            if my_uid is not None and my_uid != 0 and p.uid != my_uid:
                member.result = "not-permitted"
                plan.not_permitted.append(member)
                continue
            plan.targets[pid] = member
    plan.caller_chain = [a for a in chain if a in plan.targets]
    return plan


# ---------------------------------------------------------------- watching

def lsof_fields(pids: list[int], extra: list[str]) -> list[tuple[int, str, str]] | None:
    """(pid, access mode, name) per open file or socket of these processes; None when lsof failed."""
    if not pids:
        return []
    if not sys_tool("lsof"):
        return None
    text = run([sys_tool("lsof"), "-nP", "-w", "-b", "-a", "-p", ",".join(map(str, pids)), *extra, "-Fpan"], timeout=10)
    if text is None:
        return None
    rows, pid, access = [], None, ""
    for line in text.splitlines():
        tag, val = line[:1], line[1:]
        if tag == "p" and val.isdigit():
            pid = int(val)
        elif tag == "f":
            access = ""
        elif tag == "a":
            access = val
        elif tag == "n" and pid is not None:
            rows.append((pid, access, val))
    return rows


def remote_connections(pids: list[int]) -> set[tuple[int, str]] | None:
    if IS_WIN:
        return netstat_connections(pids)
    rows = lsof_fields(pids, ["-i"])
    if rows is None:
        return None
    found = set()
    for pid, _a, name in rows:
        remote = name.split("->", 1)[1].split(" ", 1)[0] if "->" in name else ""
        if remote and not remote.startswith(LOOPBACK):
            found.add((pid, remote))
    return found


def netstat_connections(pids: list[int]) -> set[tuple[int, str]] | None:
    """Windows: established TCP connections to non-loopback addresses, from `netstat -ano`."""
    if not pids:
        return set()
    text = run([win_tool("netstat"), "-ano", "-p", "TCP"], timeout=10)
    if text is None:
        return None
    return parse_netstat(text, set(pids))


def parse_netstat(text: str, pids: set[int]) -> set[tuple[int, str]]:
    found = set()
    for line in text.splitlines():
        parts = line.split()
        # Proto  Local  Foreign  State  PID
        if len(parts) != 5 or parts[0].upper() != "TCP" or not parts[4].isdigit():
            continue
        pid, remote = int(parts[4]), parts[2]
        if pid in pids and parts[3].upper() == "ESTABLISHED" and not remote.startswith(LOOPBACK):
            found.add((pid, remote))
    return found


def write_handles(pids: list[int]) -> set[tuple[int, str]] | None:
    if IS_WIN:               # no stdlib way to read another process's handles; reported as unchecked
        return set()
    rows = lsof_fields(pids, [])
    if rows is None:
        return None
    return {(pid, name) for pid, access, name in rows
            if access in ("w", "u") and name.startswith("/") and not name.startswith("/dev/")}


def persistence_paths() -> list[Path]:
    home = Path.home()
    paths: list[Path] = []
    for d in (home / "Library/LaunchAgents", Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons"),
              home / ".config/systemd/user", home / ".config/autostart"):
        try:
            paths += sorted(p for p in d.iterdir() if p.is_file())
        except OSError:
            pass
    for name in (".zshrc", ".zprofile", ".zshenv", ".zlogin", ".bashrc", ".bash_profile", ".profile",
                 ".config/fish/config.fish", ".ssh/authorized_keys", ".ssh/config", ".ssh/rc", ".gitconfig",
                 ".config/git/config", ".npmrc", ".claude/settings.json", ".claude/settings.local.json",
                 ".claude/CLAUDE.md", ".codex/config.toml", ".cursor/mcp.json"):
        paths.append(home / name)
    if IS_WIN:
        for base in (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")):
            if not base:
                continue
            d = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            try:
                paths += sorted(p for p in d.iterdir() if p.is_file())
            except OSError:
                pass
    return paths


def windows_run_keys() -> dict[str, str]:
    """Digests of the Run and RunOnce registry keys, current user and machine."""
    import winreg
    state = {}
    for hive, hive_name in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        for sub in (r"Software\Microsoft\Windows\CurrentVersion\Run",
                    r"Software\Microsoft\Windows\CurrentVersion\RunOnce"):
            try:
                with winreg.OpenKey(hive, sub) as key:
                    values, i = [], 0
                    while True:
                        try:
                            name, data, _kind = winreg.EnumValue(key, i)
                        except OSError:
                            break
                        values.append(f"{name}={data}")
                        i += 1
            except OSError:
                continue
            state[f"{hive_name}\\{sub}"] = hashlib.sha256("\n".join(sorted(values)).encode()).hexdigest()
    return state


def file_digest(p: Path) -> str | None:
    try:
        with open(p, "rb") as fh:
            return hashlib.sha256(fh.read(4 * 1024 * 1024)).hexdigest()
    except OSError:
        return None


def persistence_state() -> dict[str, str]:
    """Content hashes: a same-size edit with its old timestamp put back still shows."""
    state = {}
    for p in persistence_paths():
        digest = file_digest(p)
        if digest is not None:
            state[str(p)] = digest
    if sys_tool("crontab"):
        state["crontab"] = hashlib.sha256((run([sys_tool("crontab"), "-l"], timeout=5) or "").encode()).hexdigest()
    if IS_WIN:
        try:
            state.update(windows_run_keys())
        except Exception:   # a registry fault leaves the file digests standing
            pass
    return state


def diff_state(before: dict[str, str], after: dict[str, str]) -> list[dict]:
    changes = []
    for k in sorted(set(before) | set(after)):
        if k not in before:
            changes.append({"path": k, "change": "added"})
        elif k not in after:
            changes.append({"path": k, "change": "removed"})
        elif before[k] != after[k]:
            changes.append({"path": k, "change": "modified"})
    return changes


def launchd_labels() -> dict[int, str]:
    if sys.platform != "darwin" or not sys_tool("launchctl"):
        return {}
    labels = {}
    for line in (run([sys_tool("launchctl"), "list"], timeout=10) or "").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].isdigit():
            labels[int(parts[0])] = parts[2]
    return labels


def unload_job(label: str) -> dict:
    """bootout a user launchd job, recording how to bring it back."""
    if os.getuid() == 0:  # portable: exempt macOS launchd only
        return {"label": label, "done": False, "restore": "not unloaded: running as root, whose launchd "
                                                          "domain is not the user's"}
    domain = f"gui/{os.getuid()}"  # portable: exempt macOS launchd only
    info = run([sys_tool("launchctl") or "launchctl", "print", f"{domain}/{label}"], timeout=10) or ""
    m = re.search(r"^\s*path = (.+)$", info, re.M)
    plist = m.group(1).strip() if m else ""
    done = run([sys_tool("launchctl") or "launchctl", "bootout", f"{domain}/{label}"], timeout=CMD_TIMEOUT) is not None
    restore = f"launchctl bootstrap {domain} {plist}" if plist else "relaunch the app, or log out and in"
    return {"label": label, "done": done, "plist": plist, "restore": restore}


SIGNALS_SENT = [0]   # reported if an internal fault cuts a run short


def signal_pid(pid: int, sig: int) -> str:
    result = _signal_pid(pid, sig)
    if result == "sent":
        SIGNALS_SENT[0] += 1
    return result


def _signal_pid(pid: int, sig: int) -> str:
    if pid <= 1 or pid == os.getpid():
        return "refused"
    if IS_WIN:
        return _signal_windows(pid, sig)
    try:
        os.kill(pid, sig)
        return "sent"
    except ProcessLookupError:
        return "gone"
    except PermissionError:
        return "not-permitted"


def _signal_windows(pid: int, sig: int) -> str:
    """TERM asks the program to close (taskkill without /F); KILL is TerminateProcess; STOP
    suspends every thread (NtSuspendProcess)."""
    if sig == SIG_TERM:
        out_text = run([win_tool("taskkill"), "/PID", str(pid)], timeout=10)
        return "sent" if out_text is not None else "not-permitted"
    if sig == SIG_STOP:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        h = k32.OpenProcess(0x0800, False, pid)   # PROCESS_SUSPEND_RESUME
        if not h:
            return "not-permitted"
        try:
            return "sent" if ctypes.WinDLL("ntdll").NtSuspendProcess(ctypes.c_void_p(h)) == 0 else "not-permitted"
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(pid, signal.SIGTERM)   # on Windows this is TerminateProcess
        return "sent"
    except ProcessLookupError:
        return "gone"
    except (PermissionError, OSError):
        return "not-permitted"


def signal_group(pids: set[int], procs: dict[int, Proc] | None, sig: int, protected: set[int]) -> None:
    """Also signal each target's process group, which reaches a child forked between polls,
    when the group's leader is a target and no protected process shares the group."""
    if not procs or IS_WIN:      # Windows has no process groups to signal
        return
    mine = os.getpgrp()  # portable: exempt returns above on Windows
    for pid in pids:
        p = procs.get(pid)
        if p is None or p.pgid != pid or pid == mine:
            continue
        members = {q.pid for q in procs.values() if q.pgid == pid}
        if members & protected:
            continue
        try:
            os.killpg(pid, sig)  # portable: exempt returns above on Windows
        except (ProcessLookupError, PermissionError):
            pass


def alive(pid: int, procs: dict[int, Proc]) -> bool:
    p = procs.get(pid)
    return p is not None and not p.stat.startswith("Z")


@dataclass
class Report:
    mode: str
    targets: list[Target]
    spared: list[Target]
    not_permitted: list[Target]
    spawned: list[dict] = field(default_factory=list)
    connections: list[dict] = field(default_factory=list)
    writes: list[dict] = field(default_factory=list)
    persistence: list[dict] = field(default_factory=list)
    respawned: list[dict] = field(default_factory=list)
    unloaded: list[dict] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)   # what this platform never checks; not a failure
    caller: list[int] = field(default_factory=list)

    @property
    def survivors(self) -> list[Target]:
        return [t for t in self.targets if t.result in ("survived", "unverified")]

    @property
    def flagged(self) -> bool:
        return bool(self.spawned or self.connections or self.persistence or self.respawned)

    def code(self) -> int:
        if self.survivors or self.not_permitted or self.unchecked:
            return EXIT_FAIL
        return EXIT_FLAGGED if self.flagged else EXIT_OK


def execute(plan: Plan, cat: dict, *, freeze: bool, grace: float, unload: bool,
            respawn_names: set[str] | None = None) -> Report:
    """respawn_names: with a selection (only, except, --spare), a new catalog match is stopped
    only when its catalog name is one being stopped; None stops any new match."""
    rep = Report("freeze" if freeze else "terminate", list(plan.targets.values()), plan.spared,
                 plan.not_permitted, caller=plan.caller_chain)
    if not plan.targets:
        return rep
    me = os.getpid()
    caller = set(plan.caller_chain)
    spared = set(plan.spared_pids)
    procs = snapshot()
    if procs is None:
        rep.unchecked.append("the process table could not be read before signaling; nothing was signaled")
        for t in rep.targets:
            t.result = "unverified"
        rep.caller = []          # nothing was stopped, so the calling session is not stopped either
        return rep
    # a pid that now names a different program was reused: it is not signaled
    for t in rep.targets:
        if t.pid in caller:
            continue
        if not alive(t.pid, procs):
            t.result = "gone"
        elif procs[t.pid].ident != t.ident:
            t.result = "changed"
    group = {t.pid for t in rep.targets if t.result == "pending" and t.pid not in caller}
    members = set(group)
    protected = spared | caller | subtree(me, children_map(procs))
    known = set(procs)
    # what each pid was when it joined the group; a KILL after a wait goes only to a pid that still
    # names the same program, since a target that exited on TERM frees its pid for reuse
    idents = {pid: procs[pid].ident for pid in group if pid in procs}
    for pid in procs:                            # forked since the plan was made
        chain = ancestors(pid, procs)
        if pid not in members and pid not in protected and me not in chain \
                and not spared & set(chain) and any(a in members for a in chain):
            members.add(pid)
            group.add(pid)
            idents[pid] = procs[pid].ident

    def same(pid: int, table: dict[int, Proc] | None) -> bool:
        """Still the planned program. An unreadable table counts as yes: the stop comes first."""
        if table is None:
            return True
        p = table.get(pid)
        return p is not None and not p.stat.startswith("Z") and p.ident == idents.get(pid, p.ident)
    persist_before = persistence_state()
    base_conn = remote_connections(sorted(group)) or set()
    base_write = write_handles(sorted(group)) or set()

    def take_new(procs_now: dict[int, Proc], sig: int, phase: str) -> None:
        """New processes: a target's descendant or a fresh catalog match is stopped at once.
        Anything under a spared process, the caller or nuke itself is left alone."""
        for pid in sorted(set(procs_now) - known):
            known.add(pid)
            p = procs_now[pid]
            chain = ancestors(pid, procs_now)
            if pid == me or me in chain or pid in protected or protected & set(chain):
                continue
            owner = next((a for a in chain if a in members), None)
            if owner is not None:
                members.add(pid)
                group.add(pid)
                idents[pid] = p.ident
                rep.spawned.append({"pid": pid, "parent": owner, "command": clean(p.exe or p.argv0),
                                    "phase": phase, "action": signal_pid(pid, sig)})
                continue
            hit = classify(p, cat)
            if hit and (respawn_names is None or hit[0] in respawn_names):
                members.add(pid)
                group.add(pid)
                idents[pid] = p.ident
                rep.respawned.append({"pid": pid, "name": hit[0], "parent": p.ppid, "phase": phase,
                                      "action": signal_pid(pid, SIG_KILL)})

    if freeze:
        for _ in range(8):                      # stop, then catch anything forked in between
            for pid in sorted(group):
                signal_pid(pid, SIG_STOP)
            signal_group(group, procs, SIG_STOP, protected)
            now = snapshot()
            if now is None:
                rep.unchecked.append("the process table could not be read while freezing")
                break
            procs = now
            before = len(group)
            take_new(procs, SIG_STOP, "freeze")
            if len(group) == before:
                break
        conns = remote_connections(sorted(group))
        if conns is None:
            rep.unchecked.append("connections were not checked: lsof failed")
        for pid, remote in sorted((conns or set()) - base_conn):
            rep.connections.append({"pid": pid, "remote": clean(remote), "action": "frozen, then killed"})
        signal_group(group, procs, SIG_KILL, protected)
        for pid in sorted(group):
            if same(pid, procs):
                signal_pid(pid, SIG_KILL)
    else:
        signal_group(group, procs, SIG_TERM, protected)
        for pid in sorted(group):
            signal_pid(pid, SIG_TERM)
        deadline = time.monotonic() + grace
        next_lsof = time.monotonic() + LSOF_EVERY
        lsof_failed = False
        while time.monotonic() < deadline:
            now = snapshot()
            if now is None:                      # blind: no early exit, no "gone" verdicts
                time.sleep(POLL)
                continue
            procs = now
            take_new(procs, SIG_KILL, "grace")
            live = sorted(p for p in group if alive(p, procs))
            if not live:
                break
            if time.monotonic() >= next_lsof:
                conns, writes = remote_connections(live), write_handles(live)
                lsof_failed = lsof_failed or conns is None or writes is None
                for pid, remote in sorted((conns or set()) - base_conn):
                    if not any(c["pid"] == pid and c["remote"] == remote for c in rep.connections):
                        rep.connections.append({"pid": pid, "remote": clean(remote),
                                                "action": signal_pid(pid, SIG_KILL)})
                for pid, path in sorted((writes or set()) - base_write):
                    if not any(w["pid"] == pid and w["path"] == path for w in rep.writes):
                        rep.writes.append({"pid": pid, "path": clean(path)})
                next_lsof = time.monotonic() + LSOF_EVERY
            time.sleep(POLL)
        if lsof_failed:
            rep.unchecked.append("connections were not fully checked: netstat failed" if IS_WIN else
                                 "connections and writes were not fully checked: lsof failed")
        if IS_WIN:
            rep.limits.append("files opened for writing are not checked on Windows")
        final = snapshot()
        signal_group(group, final or procs, SIG_KILL, protected)
        for pid in sorted(group):
            if same(pid, final):                 # unreadable table: kill everything, unchecked
                signal_pid(pid, SIG_KILL)

    # settle: survivors, and anything that comes back (launchd, a supervisor)
    labels_before = launchd_labels()
    end = time.monotonic() + SETTLE
    while time.monotonic() < end:
        now = snapshot()
        if now is not None:
            procs = now
            take_new(procs, SIG_KILL, "after")
        time.sleep(POLL * 2)
    final = snapshot()
    labels = {**labels_before, **launchd_labels()}
    if unload:
        for r in rep.respawned:
            label = labels.get(r["pid"])         # only the respawned process's own job
            if label and label not in {u["label"] for u in rep.unloaded}:
                rep.unloaded.append(unload_job(label))
    for r in rep.respawned:
        r["name"] = clean(r["name"])
    for u in rep.unloaded:
        u["label"] = clean(u["label"])
    for t in rep.targets:
        if t.pid in caller:
            t.result = "stops-last"
        elif t.result in ("gone", "changed"):
            continue
        elif final is None:
            t.result = "unverified"
        else:
            t.result = "survived" if alive(t.pid, final) else "stopped"
    if final is None:
        rep.unchecked.append("the process table could not be read after SIGKILL; results are unverified")
    rep.persistence = diff_state(persist_before, persistence_state())
    for p in rep.persistence:
        p["path"] = clean(p["path"])
    return rep


def finish_caller(chain: list[int], idents: dict[int, str] | None = None) -> None:
    """The session that ran nuke goes last, after the report is out. The KILL a second later
    goes only to a pid that still names the program it named at the plan."""
    for pid in chain:
        signal_pid(pid, SIG_TERM)
    time.sleep(1.0)
    now = snapshot() if idents else None
    for pid in chain:
        if now is not None and (pid not in now or now[pid].ident != idents.get(pid, now[pid].ident)):
            continue
        signal_pid(pid, SIG_KILL)


# ---------------------------------------------------------------- doctor

AI_WORDS = re.compile(r"(llm|llama|ollama|gpt|claude|gemini|copilot|codex|cursor|mlx|whisper|lmstudio|"
                      r"mistral|qwen|deepseek|kimi|grok|openai|anthropic|chatbot|\bai\b|-ai\b|\bai-)", re.I)
# lowercase only: CamelCase *Agent names are macOS system services
AGENT_WORD = re.compile(r"(^|[-_.])agents?($|[-_.])")
NOT_AI = {"ssh-agent", "gpg-agent", "gpg-connect-agent", "agentxtrap", "gpt"}


def doctor(cat: dict, path: Path) -> tuple[int, dict]:
    today = dt.date.today()
    try:
        age = (today - dt.date.fromisoformat(cat["last_updated"])).days
    except ValueError:
        age = None
    limit = int(cat.get("review_after_days", 30))
    if IS_WIN:
        tools = {t: os.path.isfile(win_tool(t)) for t in ("taskkill", "netstat", "powershell")}
    else:
        tools = {t: bool(sys_tool(t)) for t in ("ps", "lsof", "launchctl" if sys.platform == "darwin" else "kill")}
    reader = {"linux": read_proc_linux, "darwin": read_proc_macos, "win32": read_proc_windows}.get(sys.platform)
    try:
        direct = reader is not None and bool(reader())
    except Exception:
        direct = False
    tools["direct process read"] = direct
    commands = {c: e["name"] for e in cat["entries"] for c in e.get("commands", [])}
    unlisted, listed_present = set(), set()
    places = [Path(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    places += [Path("/Applications"), Path.home() / "Applications"]
    for d in places:
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for f in entries:
            name = f.name
            hit = (commands[name],) if name in commands else None
            for candidate in {f, Path(os.path.realpath(f))}:   # a link is judged by its target too
                exe = str(candidate / "x") if candidate.name.endswith(".app") else str(candidate)
                hit = hit or classify(Proc(0, 0, 0, "", "", 0, exe, exe), cat)
            stem = name[:-4] if name.endswith(".app") else name
            if hit:
                listed_present.add(hit[0])
            elif name not in NOT_AI and (AI_WORDS.search(stem) or AGENT_WORD.search(stem)):
                unlisted.add(name)
    report = {
        "version": VERSION, "catalog": str(path), "catalog_last_updated": cat["last_updated"],
        "catalog_age_days": age, "review_after_days": limit,
        "stale": age is None or age > limit, "tools": tools,
        "installed_and_listed": sorted(listed_present),
        "possibly_unlisted": sorted(unlisted), "runner": RUNNER, "install": install_state(),
    }
    needed = ("taskkill",) if IS_WIN else ("ps", "lsof")
    ok = not report["stale"] and all(tools.get(t) for t in needed) and report["install"]["state"] != "modified"
    return (EXIT_OK if ok else EXIT_FAIL), report


def install_state() -> dict:
    """Compare the files beside this script with the MANIFEST an install wrote there."""
    manifest = HERE / "MANIFEST"
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"state": "not-installed", "dir": str(HERE)}
    version, changed = "", []
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[0] == "version":
            version = parts[1]
        elif len(parts) == 2 and len(parts[0]) == 64:
            if file_digest(HERE / parts[1]) != parts[0]:
                changed.append(parts[1])
    return {"state": "modified" if changed else "intact", "dir": str(HERE), "version": version,
            "modified": changed}


# ---------------------------------------------------------------- presentation

def mb(kb: int) -> str:
    return f"{kb / 1024:.0f}M"


def print_list(roots: list[Target], plan: Plan | None, procs: dict[int, Proc]) -> None:
    kids = children_map(procs)
    out(f"{'#':>3}  {'PID':>7}  {'NAME':<16} {'KIND':<13} {'AGE':>11} {'MEM':>6}  WHY")
    for i, t in enumerate(roots, 1):
        extra = len(subtree(t.pid, kids)) - 1
        note = f" (+{extra} child{'ren' if extra != 1 else ''})" if extra else ""
        tag = ""
        if plan is not None and any(s.pid == t.pid for s in plan.spared):
            tag = "  [needs --model-files]" if t.kind == "model-file" else "  [spared]"
        out(f"{i:>3}  {t.pid:>7}  {t.name:<16} {t.kind:<13} {t.age:>11} {mb(t.rss_kb):>6}  "
            f"{clean(t.why)}{note}{tag}")


def target_json(t: Target) -> dict:
    return {"pid": t.pid, "name": t.name, "kind": t.kind, "why": clean(t.why), "root": t.root,
            "command": clean(t.command), "rss_kb": t.rss_kb, "age": t.age, "result": t.result}


def report_json(rep: Report, cat: dict) -> dict:
    return {"version": VERSION, "catalog_last_updated": cat["last_updated"], "mode": rep.mode,
            "exit": rep.code(), "targets": [target_json(t) for t in rep.targets],
            "spared": [target_json(t) for t in rep.spared],
            "not_permitted": [target_json(t) for t in rep.not_permitted],
            "spawned_during_shutdown": rep.spawned, "connections_during_shutdown": rep.connections,
            "files_opened_for_write": rep.writes, "persistence_changes": rep.persistence,
            "respawned": rep.respawned, "launchd_unloaded": rep.unloaded, "unchecked": rep.unchecked,
            "caller_terminated_last": rep.caller, "runner": RUNNER, "limits": rep.limits}


def print_report(rep: Report) -> None:
    stopped = [t for t in rep.targets if t.result == "stopped"]
    out(f"{rep.mode}: {len(stopped)} of {len(rep.targets)} processes stopped"
        f"{f', {len(rep.spared)} spared' if rep.spared else ''}.")
    for t in rep.targets:
        if t.result in ("survived", "unverified", "changed"):
            out(f"  {t.result.upper()}  {t.pid}  {t.name}  {clean(t.command)}")
    for t in rep.not_permitted:
        out(f"  NOT PERMITTED  {t.pid}  {t.name}  (another user's process; run with sudo to stop it)")
    for s in rep.spawned:
        out(f"  SPAWNED during shutdown  {s['pid']}  {s['command']}  from {s['parent']}  ({s['action']})")
    for c in rep.connections:
        out(f"  CONNECTION during shutdown  {c['pid']} -> {c['remote']}  ({c['action']})")
    for w in rep.writes:
        out(f"  WROTE during shutdown  {w['pid']}  {w['path']}")
    for r in rep.respawned:
        out(f"  RESPAWNED  {r['pid']}  {r['name']}  ({r['action']})")
    for u in rep.unloaded:
        out(f"  UNLOADED launchd job {u['label']}  ({'done' if u['done'] else 'not done'}; "
            f"restore: {u['restore']})")
    for p in rep.persistence:
        out(f"  PERSISTENCE {p['change']}  {p['path']}")
    for n in rep.unchecked:
        out(f"  UNCHECKED  {n}")
    for n in rep.limits:
        out(f"  NOT CHECKED HERE  {n}")
    if rep.caller:
        out(f"  the session that ran nuke ({', '.join(map(str, rep.caller))}) stops last")
    if rep.flagged:
        out("Activity during shutdown was flagged above: check each item before trusting this machine.")


# ---------------------------------------------------------------- main

HELP_EPILOG = """examples:
  nuke                          stop every AI process, now
  nuke list                     see what is running and pick
  nuke except ollama 4321       stop everything but Ollama and process 4321
  nuke only codex claude-code   stop just these
  nuke --freeze                 freeze everything first, then kill: no final seconds
  nuke --dry-run --json         what would be stopped, as JSON
  nuke verify                   after a stop: is anything still running?

Without a terminal (an agent, a script), nuke refuses to stop the session that ran it
unless --spare-caller or --include-caller says which.

The installed `nuke` command is a launcher around this script. It finds a working Python,
falls back to a shell stop when none works, and checks the result through a second path.
Its own flags: --fallback (use the shell stop), --no-verify (skip the second check),
--python PATH. They are not flags of nuke.py.

exit codes: 0 all stopped and nothing flagged (verify: nothing running); 1 something
survived, was not permitted, or could not be checked (verify: something is running); 2 usage
error; 3 all stopped but activity during shutdown was flagged; 4 nuke could not take its
normal path (catalog or process table unreadable, or an internal fault) and the message
says what was signaled."""


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="nuke", description=__doc__.split("\n\n")[0], allow_abbrev=False,
                                 epilog=HELP_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="all",
                    choices=("all", "list", "only", "except", "doctor", "verify", "help"),
                    help="all (default), list, only, except, doctor, verify, help")
    ap.add_argument("select", nargs="*", metavar="SEL",
                    help="process ids or catalog names, for only, except and verify")
    ap.add_argument("--spare", action="append", default=[], metavar="SEL",
                    help="keep this process and its subtree up (repeatable)")
    ap.add_argument("--spare-caller", action="store_true",
                    help="keep up the AI session that ran nuke, with its subtree")
    ap.add_argument("--include-caller", action="store_true",
                    help="without a terminal, stop the session that ran nuke too (last)")
    ap.add_argument("--model-files", action="store_true",
                    help="also stop processes found only because they hold a model file open")
    ap.add_argument("--freeze", action="store_true", help="SIGSTOP everything first, then SIGKILL; no grace")
    ap.add_argument("--grace", type=float, default=3.0, metavar="SECONDS",
                    help=f"watched time between SIGTERM and SIGKILL (default 3, at most {MAX_GRACE:g})")
    ap.add_argument("--no-unload", action="store_true",
                    help="do not unload a launchd job that respawns a stopped process")
    ap.add_argument("--no-file-scan", action="store_true",
                    help="skip the lsof pass that finds processes holding model files")
    ap.add_argument("--dry-run", action="store_true", help="show what would be stopped; signal nothing")
    ap.add_argument("--json", action="store_true", help="one JSON object on stdout")
    ap.add_argument("--no-input", action="store_true", help="never prompt (list only prints)")
    ap.add_argument("--catalog", metavar="PATH", help="catalog file (default: catalog.json beside this script)")
    ap.add_argument("--debug", action="store_true", help="print the traceback of an internal fault on stderr")
    ap.add_argument("--version", action="version", version=f"nuke {VERSION}")
    return ap


def main(argv: list[str] | None = None) -> int:
    for name in ("SIGHUP", "SIGPIPE"):             # the session being stopped may be our terminal
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, signal.SIG_IGN)
    ap = parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK
    try:
        return run_command(ap, args)
    except UsageError as exc:
        err(f"nuke: {exc}")
        return EXIT_USAGE
    except FaultError as exc:
        err(f"nuke: {exc}")
        return EXIT_FAULT
    except KeyboardInterrupt:
        err("nuke: interrupted")
        return 130
    except Exception as exc:  # the last guard: a fault is reported with what was done, never as a crash
        if args.debug:
            import traceback
            traceback.print_exc()
        err(f"nuke: internal fault ({type(exc).__name__}: {clean(str(exc))}); {SIGNALS_SENT[0]} signals "
            "were sent before it. Run `nuke verify` to see what is still running, or `nuke --fallback` "
            "for the shell stop." + ("" if args.debug else " Add --debug for the traceback."))
        return EXIT_FAULT


def run_command(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.command == "help":
        ap.print_help(sys.stdout)
        return EXIT_OK
    if args.select and args.command not in ("only", "except", "verify"):
        raise UsageError(f"`{args.command}` takes no selection; use `nuke only` or `nuke except`")
    if args.command in ("only", "except") and not args.select:
        raise UsageError(f"`nuke {args.command}` needs at least one process id or name")
    if not 0 <= args.grace <= MAX_GRACE:
        raise UsageError(f"--grace must be between 0 and {MAX_GRACE:g} seconds")
    if args.spare_caller and args.include_caller:
        raise UsageError("--spare-caller and --include-caller contradict each other")
    path = Path(args.catalog) if args.catalog else DEFAULT_CATALOG
    try:
        cat = load_catalog(path)
    except UsageError as exc:
        if args.catalog:                             # the caller named a bad file: their error
            raise
        raise FaultError(f"{exc}; nothing was signaled. `nuke --fallback` stops by name without it") from None
    if args.command == "doctor":
        return print_doctor(cat, path, args.json)
    procs = snapshot()
    if procs is None:
        raise FaultError("could not read the process table (direct read and ps both failed); "
                         "nothing was signaled")
    notes: list[str] = []
    if IS_WIN and not windows_command_lines(procs):
        notes.append("command lines could not be read (PowerShell); tools run by an interpreter are "
                     "matched by executable name only")
    # the model-file scan is slow, and only list, only and --model-files use what it finds
    scan = not args.no_file_scan and (args.command in ("list", "only") or args.model_files)
    roots = discover(procs, cat, scan_files=scan, notes=notes,
                     scan_timeout=30 if args.command == "list" else 5)
    for n in notes:
        err(f"nuke: {n}")
    spare = resolve(args.spare, roots, cat)
    if args.command == "verify":
        return print_verify(procs, roots, cat, args, spare, notes)
    only = resolve(args.select, roots, cat, listed_only=True) if args.command == "only" else None
    if args.command == "except":
        spare |= resolve(args.select, roots, cat)

    if args.command == "list":
        plan = build_plan(procs, roots, spare=spare, spare_caller=args.spare_caller,
                          model_files=args.model_files)
        if args.json:
            out(json.dumps({"version": VERSION, "runner": RUNNER, "catalog_last_updated": cat["last_updated"],
                            "processes": [dict(target_json(t), index=i) for i, t in enumerate(roots, 1)],
                            "spared": [t.pid for t in plan.spared], "notes": notes}, indent=2))
            return EXIT_OK
        if not roots:
            out("No AI processes found.")
            return EXIT_OK
        print_list(roots, plan, procs)
        if args.no_input or not (sys.stdin.isatty() and sys.stdout.isatty()):
            return EXIT_OK
        try:
            sys.stderr.write("Stop which? numbers, 'all', 'all except N...', or Enter to quit: ")
            sys.stderr.flush()
            answer = input().strip()
        except (EOFError, KeyboardInterrupt):
            err("")
            return EXIT_OK
        if not answer or answer.lower() in ("q", "quit"):
            return EXIT_OK
        low = answer.lower()
        if low == "all":
            only = None
        elif low.startswith(("all except", "except")):
            spare |= resolve([low.split("except", 1)[1]], roots, cat, by_index=True)
            only = None
        else:
            only = resolve([answer], roots, cat, by_index=True)
        fresh = snapshot()                        # the pick may have taken a while
        procs = fresh if fresh is not None else procs

    plan = build_plan(procs, roots, only=only, spare=spare, spare_caller=args.spare_caller,
                      model_files=args.model_files)
    if plan.caller_chain and not args.include_caller and not sys.stdin.isatty():
        raise UsageError("this would stop the session that ran nuke, and there is no terminal to confirm "
                         "it; add --spare-caller to keep it up or --include-caller to stop it too")
    if args.dry_run:
        if args.json:
            out(json.dumps({"version": VERSION, "runner": RUNNER, "dry_run": True,
                            "targets": [target_json(t) for t in plan.targets.values()],
                            "spared": [target_json(t) for t in plan.spared],
                            "not_permitted": [target_json(t) for t in plan.not_permitted],
                            "caller_terminated_last": plan.caller_chain, "notes": notes}, indent=2))
        else:
            out(f"dry run: would stop {len(plan.targets)} processes "
                f"({len(plan.roots)} AI processes and their children); signal nothing.")
            print_list(plan.roots, plan, procs)
        return EXIT_OK
    if not plan.targets:
        if args.json:
            out(json.dumps({"version": VERSION, "runner": RUNNER, "targets": [],
                            "spared": [target_json(t) for t in plan.spared],
                            "not_permitted": [target_json(t) for t in plan.not_permitted]}, indent=2))
        else:
            out("No AI processes to stop.")
            for t in plan.not_permitted:
                out(f"  NOT PERMITTED  {t.pid}  {t.name}  (another user's process; run with sudo)")
        return EXIT_FAIL if plan.not_permitted else EXIT_OK
    err(f"nuke: stopping {len(plan.targets)} processes "
        f"({'freeze' if args.freeze else f'TERM, {args.grace:g}s watched grace, KILL'})")
    try:
        selective = only is not None or bool(spare)     # only, except, --spare
        rep = execute(plan, cat, freeze=args.freeze, grace=args.grace, unload=not args.no_unload,
                      respawn_names={t.name for t in plan.roots} if selective else None)
    except KeyboardInterrupt:
        for pid, t in plan.targets.items():       # interrupted mid-stop: finish the job
            if pid not in plan.caller_chain and t.result == "pending":
                signal_pid(pid, SIG_KILL)
        err("nuke: interrupted; every target was sent SIGKILL")
        return 130
    if args.json:
        out(json.dumps(report_json(rep, cat), indent=2))
    else:
        print_report(rep)
    if rep.caller:
        finish_caller(rep.caller, {t.pid: t.ident for t in rep.targets})
    return rep.code()


def print_doctor(cat: dict, path: Path, as_json: bool) -> int:
    code, rep = doctor(cat, path)
    if as_json:
        out(json.dumps(rep, indent=2))
        return code
    out(f"nuke {VERSION}, catalog last updated {rep['catalog_last_updated']} "
        f"({rep['catalog_age_days']} days ago; review after {rep['review_after_days']})")
    if rep["stale"]:
        out("  STALE: review the catalog against the AI tools in use, then update last_updated")
    out("  tools: " + ", ".join(f"{k} {'ok' if v else 'MISSING'}" for k, v in rep["tools"].items()))
    inst = rep["install"]
    if inst["state"] == "not-installed":
        out(f"  install: running from {inst['dir']}, not an installed copy")
    else:
        out(f"  install: {inst['dir']}, version {inst['version']}, {inst['state']}"
            + (f" ({', '.join(inst['modified'])} changed since install)" if inst["modified"] else ""))
    out("  installed and listed: " + (", ".join(rep["installed_and_listed"]) or "none"))
    if rep["possibly_unlisted"]:
        out("  possibly unlisted (add to the catalog if they are AI tools): "
            + ", ".join(clean(n) for n in rep["possibly_unlisted"]))
    return code


def print_verify(procs: dict[int, Proc], roots: list[Target], cat: dict, args: argparse.Namespace,
                 spare: set[int], notes: list[str]) -> int:
    """Read-only: the catalog matches still running, less what is spared and the calling session."""
    only = resolve(args.select, roots, cat) if args.select else None
    plan = build_plan(procs, roots, only=only, spare=spare, spare_caller=True)
    running = [t for t in plan.roots if t.pid not in plan.caller_chain]
    if args.json:
        out(json.dumps({"version": VERSION, "runner": RUNNER, "command": "verify",
                        "running": [target_json(t) for t in running],
                        "spared": [target_json(t) for t in plan.spared], "notes": notes}, indent=2))
    elif running:
        out(f"verify: {len(running)} AI process{'es' if len(running) != 1 else ''} still running.")
        print_list(running, None, procs)
    else:
        out("verify: no AI processes running" + (" (spared ones excluded)." if plan.spared else "."))
    return EXIT_FAIL if running else EXIT_OK


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; process names often are
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())


