#!/usr/bin/env python3
"""Read-only snapshot of what is using this machine's memory, CPU, swap, disk and heat.

Samples every process over a short interval, groups helper processes under the app
that owns them, and turns what it sees into findings with a suggested setting or
action for each. It reads only: it never stops a process or changes a setting.

Supported on macOS and Linux. Standard library only; Python 3.9 or newer.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time

VERSION = "1.0.0"  # the program's version for --version; the JSON contract is "schema" in the output

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_PARTIAL = 3
EXIT_UNSUPPORTED = 4

# Each system utility this script calls (ps, top, sysctl, pmset) answers in well under
# a second, apart from top, which runs for the sampling interval. A hang past this
# margin is a broken utility, reported as a probe error.
PROBE_MARGIN = 15

GIB = 1024 ** 3

# Thresholds scale with the machine: memory as a share of its RAM, CPU as a share of
# one core (100 = one core busy for the whole sample), load against its core count.
MEM_AVAILABLE_MEDIUM = 20      # percent of RAM available
MEM_AVAILABLE_HIGH = 10
SWAP_SHARE = 0.10              # swap in use, as a share of RAM
PSI_MEDIUM = 10.0              # Linux memory pressure, percent of time stalled (avg10)
PSI_HIGH = 30.0
DISK_FREE_MEDIUM = (0.10, 10 * GIB)   # share of the volume, or bytes, whichever is hit
DISK_FREE_HIGH = (0.05, 5 * GIB)
PROC_CPU_HOG = 80.0            # percent of one core over the sample
APP_MEM_MEDIUM = 0.15          # share of RAM held by one app
APP_MEM_HIGH = 0.30
APP_MANY_PROCS = 20
APP_MANY_PROCS_MEM = 0.05
KNOWN_CPU = 25.0               # a known process is reported at this CPU ...
KNOWN_MEM = 0.05               # ... or this share of RAM

# Every System Settings location the report names, written once: when Apple renames a pane,
# one edit here changes every finding and setting line that points at it.
PANES = {
    "spotlight": "System Settings > Spotlight",
    "spotlight_privacy": "System Settings > Spotlight > Search Privacy",
    "time_machine": "System Settings > General > Time Machine > Options",
    "display": "System Settings > Accessibility > Display",
    "software_update": "System Settings > General > Software Update",
    "siri": "System Settings > Apple Intelligence & Siri",
    "dictation": "System Settings > Keyboard > Dictation",
    "analytics": "System Settings > Privacy & Security > Analytics & Improvements",
    "advertising": "System Settings > Privacy & Security > Apple Advertising",
    "login_items": "System Settings > General > Login Items & Extensions",
    "storage": "System Settings > General > Storage",
}

# Processes this script recognizes, with what each one is and what to change.
# "names" match a process's executable name or its app name exactly; "prefixes" match the
# start of either; both are lowercase and compared with the lowercased name (a test holds
# this). "os" limits a rule to one platform. "background": True lists the family in the
# background table whatever its size. kernel_task's advice depends on the thermal reading,
# so it carries one text per case: "suggest_hot" when heat limits the CPU, "suggest_unknown"
# when heat was not measured, "suggest" otherwise (rule_suggestion picks one).
KNOWN = [
    {"key": "spotlight", "os": "darwin", "background": True,
     "names": ["mds", "mds_stores", "mdsync", "corespotlightd"],
     "prefixes": ["mdworker", "spotlightknowledged"],
     "what": "Spotlight indexing processes",
     "suggest": "Usually temporary after many files change. To make it lasting, add folders that churn "
                f"(code checkouts, node_modules, build output, VM images) in {PANES['spotlight_privacy']}."},
    {"key": "time_machine", "os": "darwin", "background": True, "names": ["backupd", "backupd-helper"],
     "prefixes": [],
     "what": "Time Machine backup processes",
     "suggest": f"Temporary while a backup runs. Let it finish, or in {PANES['time_machine']} exclude large "
                "folders that change often (VM disks, caches, build output) and lower the backup frequency."},
    {"key": "photos_analysis", "os": "darwin", "background": True,
     "names": ["photoanalysisd", "mediaanalysisd", "photolibraryd"], "prefixes": [],
     "what": "Photos library analysis processes",
     "suggest": "Temporary, mostly after an import. It runs harder while the Mac is idle and on power, "
                "so leaving it plugged in and idle finishes it sooner."},
    {"key": "icloud_sync", "os": "darwin", "background": True, "names": ["bird", "cloudd", "fileproviderd"],
     "prefixes": [],
     "what": "iCloud Drive sync processes",
     "suggest": "Usually temporary. If it keeps returning, move folders that churn (code checkouts, build "
                "output, VM images) out of iCloud-synced Desktop and Documents."},
    {"key": "kernel_task", "os": "darwin", "names": ["kernel_task"], "prefixes": [], "cpu_only": True,
     "what": "kernel_task, which macOS also uses to hold the CPU back when the Mac runs hot",
     "suggest_hot": "Not a process to quit. The Thermal line shows heat limiting the CPU: close the "
                    "heaviest apps below, check the vents are clear and keep the Mac off soft surfaces; "
                    "the share drops as it cools.",
     "suggest": "Not a process to quit. The Thermal line shows no CPU limit, so this snapshot does not "
                "show the cause; rerun with a longer --interval to see whether it persists, and if the "
                "Mac feels hot, check the vents are clear.",
     "suggest_unknown": "Not a process to quit. Heat was not measured in this run, so this snapshot does "
                        "not show the cause; rerun with a longer --interval to see whether it persists, and "
                        "if the Mac feels hot, check the vents are clear."},
    {"key": "window_server", "os": "darwin", "names": ["windowserver"], "prefixes": [],
     "what": "WindowServer, the macOS display server",
     "suggest": f"Turn on Reduce transparency and Reduce motion in {PANES['display']}, close windows and "
                "Spaces you are not using, and on an external display try a default instead of scaled "
                "resolution."},
    {"key": "software_update", "os": "darwin", "background": True,
     "names": ["softwareupdated", "installd", "nsurlsessiond", "mobileassetd"], "prefixes": [],
     "what": "macOS update processes",
     "suggest": f"Temporary. Let it finish, or install pending updates in {PANES['software_update']}."},
    {"key": "browser", "os": None,
     "names": ["google chrome", "chrome", "safari", "com.apple.webkit.webcontent",
               "microsoft edge", "msedge", "brave browser", "brave", "arc", "opera", "vivaldi"],
     "prefixes": ["google chrome helper", "firefox", "chromium"],
     "what": "web browser processes",
     "suggest": "Each tab and extension is its own process. Close or suspend idle tabs, remove unused "
                "extensions, and turn on the browser's tab-sleeping setting (Chrome: Settings > Performance "
                "> Memory Saver; Edge: Settings > System and performance > Sleeping tabs). The browser's "
                "own task manager (Chrome: Window > Task Manager on macOS, Shift+Esc elsewhere; Firefox: "
                "about:processes) shows which tab is heavy."},
    {"key": "editor", "os": None,
     "names": ["visual studio code", "code", "cursor", "windsurf", "zed"],
     "prefixes": ["code helper", "cursor helper"],
     "what": "code editor processes, extensions and language servers included",
     "suggest": "Help > Open Process Explorer (VS Code and Cursor) shows which extension is heavy; disable "
                "extensions you do not use, close workspaces you are not working in, and add generated "
                "folders to files.watcherExclude and search.exclude."},
    {"key": "chat_app", "os": None,
     "names": ["slack", "discord", "microsoft teams", "teams", "zoom.us", "zoom"], "prefixes": [],
     "what": "chat or meeting app processes",
     "suggest": "Quit it when not needed, or close busy workspaces and channels you do not follow."},
    {"key": "containers_vm", "os": None,
     "names": ["docker", "docker desktop", "com.docker.backend", "com.docker.hyperkit", "orbstack",
               "com.apple.virtualization.virtualmachine", "vmware fusion", "parallels desktop",
               "utm", "colima", "lima"],
     "prefixes": ["qemu-system", "vfkit"],
     "what": "virtual machine or container runtime processes",
     "suggest": "A VM holds its whole memory allowance while it runs. Stop containers and VMs you are not "
                "using, and lower the memory limit (Docker Desktop: Settings > Resources, where Resource "
                "Saver also stops its VM while no container runs; OrbStack: Settings > System)."},
    {"key": "local_models", "os": None,
     "names": ["lm studio", "lms"],
     "prefixes": ["ollama", "llama"],
     "what": "local model runtime processes",
     "suggest": "A loaded model keeps its memory until unloaded. 'ollama ps' lists loaded models and "
                "'ollama stop MODEL' unloads one; a shorter OLLAMA_KEEP_ALIVE unloads idle models sooner. "
                "LM Studio unloads from its model list."},
    {"key": "dev_runtime", "os": None,
     "names": ["node", "python", "python3", "java", "ruby", "bun", "deno", "dotnet", "gradle"],
     "prefixes": ["python3."],
     "what": "developer runtimes (dev servers, build daemons, language servers, scripts)",
     "suggest": "Check the parent column to see what started it, then stop dev servers, watchers and build "
                "daemons not in use (Gradle: ./gradlew --stop)."},
    {"key": "agent_cli", "os": None, "names": ["claude", "codex", "gemini", "copilot", "aider"],
     "prefixes": [],
     "what": "AI agent CLI processes",
     "suggest": "Each open agent session holds memory, and its tools can leave child processes behind. "
                "Close idle sessions; the parent column shows what each process belongs to."},
    {"key": "siri", "os": "darwin", "background": True,
     "names": ["assistantd", "corespeechd", "localspeechrecognition", "voicebankingd", "media-indexer"],
     "prefixes": ["siri"],
     "what": "Siri and dictation processes",
     "suggest": f"Siri is set in {PANES['siri']}, dictation in {PANES['dictation']} (search Siri or "
                "Dictation). With both off, macOS still keeps some of these processes loaded, mostly small. "
                "Disabling Apple's own services with launchctl is unsupported and can break features and "
                "updates, so it is not suggested here."},
    {"key": "apple_intelligence", "os": "darwin", "background": True,
     "names": ["knowledgeconstructiond", "modelmanagerd", "modelcatalogd", "modelcatalogagent"],
     "prefixes": ["generativeexperiences", "intelligenceplatform", "intelligenceflow"],
     "what": "Apple Intelligence processes",
     "suggest": f"Apple Intelligence is switched in {PANES['siri']} (search Apple Intelligence). With it "
                "off, some of these processes stay loaded."},
    {"key": "analytics", "os": "darwin", "background": True,
     "names": ["analyticsd", "analyticsagent", "submitdiaginfo", "osanalyticshelper", "diagnostics_agent",
               "geoanalyticsd", "wifianalyticsd", "inputanalyticsd", "spindump", "reportcrash", "symptomsd",
               "triald", "triald_system"],
     "prefixes": [],
     "what": "analytics, diagnostics and crash-report processes",
     "suggest": f"Sharing is set in {PANES['analytics']} (search Analytics): Share Mac Analytics, Improve "
                "Siri & Dictation, Share with app developers. With sharing off, macOS still records "
                "diagnostics locally. spindump runs while an app hangs and ReportCrash when one crashes, so "
                "either staying busy points at a misbehaving app."},
    {"key": "ads", "os": "darwin", "background": True, "names": ["adprivacyd"], "prefixes": ["adplatforms"],
     "what": "Apple advertising processes",
     "suggest": f"Personalized ads are set in {PANES['advertising']} (search Personalized Ads)."},
    {"key": "suggestions", "os": "darwin", "background": True,
     "names": ["suggestd", "knowledge-agent", "duetexpertd", "coreduetd", "contextstoreagent", "contextstored",
               "biomeagent", "biomed", "parsecd", "routined", "tipsd"],
     "prefixes": [],
     "what": "Siri Suggestions and on-device learning processes",
     "suggest": "These learn from app use for suggestions in Spotlight, Siri and sharing. Search System "
                "Settings for Suggestions to limit which apps they learn from, and for Significant Locations "
                "(routined)."},
    {"key": "third_party_updaters", "os": "darwin", "background": True,
     "names": ["googlesoftwareupdateagent", "ksfetch", "shipit", "microsoft update assistant"],
     "prefixes": ["googleupdater", "google software update", "keystone", "microsoft autoupdate"],
     "what": "third-party updater processes",
     "suggest": f"These start from login items. {PANES['login_items']} (search Login Items) lists them "
                "under Allow in the Background; turning one off may delay that app's updates."},
    {"key": "gnome_tracker", "os": "linux", "background": True, "names": [],
     "prefixes": ["tracker-miner", "tracker-extract"],
     "what": "GNOME search indexing processes",
     "suggest": "Usually temporary. In Settings > Search, turn off search locations you do not need."},
    {"key": "kde_baloo", "os": "linux", "background": True, "names": ["baloo_file", "baloo_file_extractor"],
     "prefixes": [],
     "what": "KDE search indexing processes",
     "suggest": "Usually temporary. In System Settings > Search > File Search, exclude folders that churn "
                "or turn off content indexing."},
    {"key": "package_updates", "os": "linux", "background": True,
     "names": ["packagekitd", "snapd", "unattended-upgr"], "prefixes": [],
     "what": "package update processes",
     "suggest": "Temporary. Let it finish, or run updates yourself at a time that suits you."},
]

# macOS switches that drive background work or data sharing, read with `defaults read`.
# "documented": False marks the two "Data Sharing Status" keys Apple does not document: 2
# was read with the switch off, and 1 for on follows the same scheme. Any other value is
# shown raw as unknown.
_ON_OFF = {"1": "on", "0": "off"}
_SHARING = {"1": "on", "2": "off"}
_SUPPORT = "com.apple.assistant.support"
_DIAG = "/Library/Application Support/CrashReporter/DiagnosticMessagesHistory"
SETTINGS = [
    {"key": "siri", "label": "Siri", "domain": _SUPPORT, "name": "Assistant Enabled", "values": _ON_OFF,
     "documented": True, "family": "siri", "where": f"{PANES['siri']} (search Siri)"},
    {"key": "dictation", "label": "Dictation", "domain": _SUPPORT, "name": "Dictation Enabled",
     "values": _ON_OFF, "documented": True, "family": "siri", "where": f"{PANES['dictation']} (search Dictation)"},
    {"key": "improve_siri", "label": "Improve Siri & Dictation", "domain": _SUPPORT,
     "name": "Siri Data Sharing Opt-In Status", "values": _SHARING, "documented": False, "family": "analytics",
     "where": f"{PANES['analytics']} (search Improve Siri)"},
    {"key": "improve_search", "label": "Help Apple Improve Search", "domain": _SUPPORT,
     "name": "Search Queries Data Sharing Status", "values": _SHARING, "documented": False,
     "family": "spotlight", "where": f"{PANES['spotlight']} (search Improve Search)"},
    {"key": "mac_analytics", "label": "Share Mac Analytics", "domain": _DIAG, "name": "AutoSubmit",
     "values": _ON_OFF, "documented": True, "family": "analytics", "where": f"{PANES['analytics']} (search Analytics)"},
    {"key": "app_developers", "label": "Share with app developers", "domain": _DIAG,
     "name": "ThirdPartyDataSubmit", "values": _ON_OFF, "documented": True, "family": "analytics",
     "where": f"{PANES['analytics']} (search Analytics)"},
    {"key": "personalized_ads", "label": "Personalized Ads", "domain": "com.apple.AdLib",
     "name": "allowApplePersonalizedAdvertising", "values": _ON_OFF, "documented": True, "family": "ads",
     "where": f"{PANES['advertising']} (search Personalized Ads)"},
]
# Folders that hold launch agents and daemons installed by other software. The home one is
# shown as "~" in output.
LAUNCH_FOLDERS = ["~/Library/LaunchAgents", "/Library/LaunchAgents", "/Library/LaunchDaemons"]


class ProbeError(Exception):
    """A system utility or file this script reads failed."""


# ---------------------------------------------------------------- helpers

# Where macOS ships the utilities this script calls (Linux calls none; it reads /proc).
# Only these paths are run, never a PATH lookup, so a PATH entry cannot substitute
# another program.
SYSTEM_UTILITIES = {"ps": "/bin/ps", "top": "/usr/bin/top", "sysctl": "/usr/sbin/sysctl",
                    "pmset": "/usr/bin/pmset", "defaults": "/usr/bin/defaults", "launchctl": "/bin/launchctl",
                    "mdutil": "/usr/bin/mdutil", "mdfind": "/usr/bin/mdfind"}


def resolve_utility(name: str) -> str:
    fixed = SYSTEM_UTILITIES.get(name)
    if not fixed or not os.access(fixed, os.X_OK):
        raise ProbeError(f"{name} is not at its system path {fixed or '(none known)'}")
    return fixed


def run_raw(argv: list[str], timeout: float) -> subprocess.CompletedProcess:
    """Run a short read-only system utility from its system path; ProbeError when it cannot run."""
    argv = [resolve_utility(argv[0])] + argv[1:]
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, errors="replace")
    except subprocess.TimeoutExpired:
        raise ProbeError(f"{' '.join(argv)} did not answer within {timeout:.0f} s") from None
    except OSError as exc:
        raise ProbeError(f"{argv[0]} could not run: {exc}") from None


def run_utility(argv: list[str], timeout: float) -> str:
    """Run a short read-only system utility and return its stdout, or raise ProbeError.

    A nonzero exit with output on stdout is accepted on purpose: sysctl exits 1 when one of
    several names is unknown and still prints the others, which the caller checks one by one.
    """
    r = run_raw(argv, timeout)
    if r.returncode != 0 and not r.stdout.strip():
        err = (r.stderr.strip().splitlines() or ["no output"])[0]
        raise ProbeError(f"{argv[0]} exited {r.returncode}: {clean(err)}")
    return r.stdout


_SIZE = re.compile(r"^([\d.]+)([BKMGT]?)[+\-*]?$")
_UNITS = {"": 1, "B": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}


def parse_size(text: str):
    """Parse a top-style size ('283M+', '4432K', '1.2G') into bytes; None when unparseable."""
    m = _SIZE.match(text.strip())
    if not m:
        return None
    try:
        return int(float(m.group(1)) * _UNITS[m.group(2)])
    except ValueError:
        return None


def app_of(path: str, name: str) -> str:
    """The app a process belongs to: the outermost macOS .app bundle in its path, else its name.

    Only an app's own executables and helper apps count (their path holds `.app/Contents/MacOS/`).
    A command-line tool shipped inside a bundle, such as Xcode's `git` under
    `Xcode.app/Contents/Developer/usr/bin`, groups by its own name, so a quit aimed at the
    app never reaches it.
    """
    if path and ".app/Contents/MacOS/" in path:
        for part in path.split("/"):
            if part.endswith(".app") and len(part) > 4:
                return part[:-4]
    return name


NAME_CAP = 80


def clean(text, cap=None):
    """Make OS-supplied text (process names, paths) safe to print.

    Any process can choose its own name and path, so a control character would reach the
    user's terminal (escape sequences) or forge report lines (newlines). Each one becomes
    '?'. A cap shortens a name to a length the report can show.
    """
    if text is None:
        return None
    out = "".join(ch if ch.isprintable() else "?" for ch in text)
    if cap and len(out) > cap:
        out = out[:cap - 3] + "..."
    return out


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}es" if word.endswith("s") else f"{n} {word}s"


def fmt_bytes(n) -> str:
    if n is None:
        return "?"
    for unit, size in (("TiB", 1024 ** 4), ("GiB", GIB), ("MiB", 1024 ** 2), ("KiB", 1024)):
        if n >= size:
            return f"{n / size:.1f} {unit}"
    return f"{n} B"


# ---------------------------------------------------------------- macOS

def mac_sysctl(timeout: float) -> dict:
    """hw.memsize, kern.memorystatus_level and vm.swapusage, by name."""
    out = run_utility(["sysctl", "hw.memsize", "kern.memorystatus_level", "vm.swapusage"], timeout)
    values = {}
    for line in out.splitlines():
        key, sep, val = line.partition(":")
        if sep:
            values[key.strip()] = val.strip()
    return values


def parse_swapusage(text: str) -> dict:
    """'total = 2048.00M  used = 1013.62M  free = 1034.38M  (encrypted)' -> bytes."""
    found = dict(re.findall(r"(total|used|free) = ([\d.]+[BKMGT]?)", text))
    if "total" not in found or "used" not in found:
        raise ProbeError(f"vm.swapusage not understood: {text!r}")
    return {"total": parse_size(found["total"]), "used": parse_size(found["used"])}


def parse_top(text: str) -> dict:
    """Parse the last sample of `top -l 2 -stats pid,cpu,mem`.

    The first sample's CPU figures cover no interval, so only the last block counts.
    """
    blocks = re.split(r"(?m)^(?=Processes:)", text)
    blocks = [b for b in blocks if b.startswith("Processes:")]
    if not blocks:
        raise ProbeError("top printed no sample")
    block = blocks[-1]
    # "unparsed" counts table rows not understood; "missing" names header figures not found.
    # Either is reported, so a changed top format never reads as a quiet, healthy machine.
    result = {"procs": {}, "cpu_usage": None, "compressor": None, "unparsed": 0, "missing": []}
    in_table = False
    for line in block.splitlines():
        if not in_table:
            if line.startswith("CPU usage:"):
                m = re.findall(r"([\d.]+)% (user|sys|idle)", line)
                result["cpu_usage"] = {k: float(v) for v, k in m} or None
            elif line.startswith("PhysMem:"):
                m = re.search(r"([\d.]+[BKMGT]) compressor", line)
                result["compressor"] = parse_size(m.group(1)) if m else None
            elif line.split()[:1] == ["PID"]:
                in_table = True
            continue
        parts = line.split()
        if not parts:
            continue
        if len(parts) < 3:
            result["unparsed"] += 1
            continue
        try:
            pid = int(parts[0])
            cpu = float(parts[1])
        except ValueError:
            result["unparsed"] += 1
            continue
        mem = parse_size(parts[2])
        if mem is None:
            result["unparsed"] += 1
        result["procs"][pid] = {"cpu": cpu, "mem": mem}
    if not in_table:
        raise ProbeError("top sample had no process table")
    if result["cpu_usage"] is None:
        result["missing"].append("CPU usage line")
    if result["compressor"] is None:
        result["missing"].append("compressed memory on the PhysMem line")
    return result


def parse_ps(text: str):
    """Parse `ps -axo pid=,ppid=,comm=` into (pid -> (ppid, path), pids listed more than once).

    A path holding a newline splits one row in two, and the second half can pose as another
    process's row. A pid listed twice is therefore dropped rather than trusted.
    Lines that are not rows (such as such a path's leftover text) are skipped.
    """
    procs = {}
    dupes = set()
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if pid in procs:
            dupes.add(pid)
        procs[pid] = (ppid, parts[2].strip())
    for pid in dupes:
        del procs[pid]
    return procs, dupes


def parse_therm(text: str):
    """CPU speed limit (percent) from `pmset -g therm`; None when macOS says none is recorded.

    Output that is neither raises ProbeError, so a reworded pmset never reads as "no limit".
    """
    m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", text)
    if m:
        return int(m.group(1))
    if "No CPU power status has been recorded" in text:
        return None
    raise ProbeError(f"pmset -g therm output not understood: {clean(text.strip()[:80])!r}")


def collect_darwin(interval: int, errors: list) -> dict:
    timeout = PROBE_MARGIN
    values = mac_sysctl(timeout)
    if not values.get("hw.memsize", "").isdigit():
        raise ProbeError(f"sysctl hw.memsize not understood: {values.get('hw.memsize', 'not reported')!r}")
    total = int(values["hw.memsize"])
    memory = {"total": total, "available": None, "available_pct": None,
              "swap_total": None, "swap_used": None, "compressed": None, "pressure_psi": None,
              "process_memory_kind": "footprint"}
    level = values.get("kern.memorystatus_level")
    if level is not None and level.isdigit():
        pct = int(level)
        memory["available_pct"] = pct
        memory["available"] = total * pct // 100
    else:
        errors.append({"probe": "sysctl kern.memorystatus_level",
                       "error": "not reported" if level is None else f"not understood: {level!r}"})
    if "vm.swapusage" in values:
        try:
            swap = parse_swapusage(values["vm.swapusage"])
            memory["swap_total"], memory["swap_used"] = swap["total"], swap["used"]
        except ProbeError as exc:
            errors.append({"probe": "sysctl vm.swapusage", "error": str(exc)})
    else:
        errors.append({"probe": "sysctl vm.swapusage", "error": "not reported"})

    top = parse_top(run_utility(["top", "-l", "2", "-s", str(interval),
                                 "-stats", "pid,cpu,mem"], interval + timeout))
    if top["unparsed"]:
        errors.append({"probe": "top", "error": f"{top['unparsed']} process rows not understood"})
    if top["missing"]:
        errors.append({"probe": "top", "error": f"not found in its header: {', '.join(top['missing'])}"})
    memory["compressed"] = top["compressor"]
    ps, dupes = parse_ps(run_utility(["ps", "-axo", "pid=,ppid=,comm="], timeout))
    if not ps:
        raise ProbeError("ps listed no processes")
    if dupes:
        errors.append({"probe": "ps", "error": f"a process path held a line break, so pids {sorted(dupes)} "
                                               "are shown without a name or parent"})

    # A process top sampled that ps no longer lists has exited (top itself among them),
    # so nothing is left to act on and it is left out. A pid ps listed twice stays in, by
    # its top figures, so a forged row cannot hide a heavy process.
    processes = []
    for pid, t in top["procs"].items():
        if pid in dupes:
            processes.append({"pid": pid, "ppid": None, "name": f"pid {pid} (name unreadable)",
                              "path": None, "cpu": t["cpu"], "mem": t["mem"]})
            continue
        if pid not in ps:
            continue
        ppid, path = ps[pid]
        processes.append({"pid": pid, "ppid": ppid, "name": os.path.basename(path) or f"pid {pid}",
                          "path": path or None, "cpu": t["cpu"], "mem": t["mem"]})
    if not processes:
        # top and ps both answered yet share no pid: one of their formats changed. An empty
        # process list would read as an idle, healthy machine, so this is a failure.
        raise ProbeError(f"top ({len(top['procs'])} rows) and ps ({len(ps)} rows) shared no process; "
                         "one of their output formats has changed")
    names = {pid: os.path.basename(path) for pid, (_, path) in ps.items()}
    ppids = {pid: ppid for pid, (ppid, _) in ps.items()}

    thermal = None
    try:
        thermal = {"cpu_speed_limit": parse_therm(run_utility(["pmset", "-g", "therm"], timeout))}
    except ProbeError as exc:
        errors.append({"probe": "pmset -g therm", "error": str(exc)})

    return {"os_name": "macOS " + platform.mac_ver()[0], "memory": memory, "processes": processes,
            "names": names, "ppids": ppids, "cpu_usage": top["cpu_usage"], "thermal": thermal}


def read_default(domain: str, name: str, timeout: float):
    """One `defaults read` value as text; None when the key or domain does not exist."""
    r = run_raw(["defaults", "read", domain, name], timeout)
    if r.returncode == 0:
        return r.stdout.strip()
    if "does not exist" in r.stderr or "Could not find" in r.stderr or "not found" in r.stderr:
        return None
    raise ProbeError(f"defaults read {domain} {name!r} exited {r.returncode}: "
                     f"{clean((r.stderr.strip().splitlines() or ['no output'])[0])}")


def parse_launchctl_list(text: str) -> dict:
    """`launchctl list` -> label -> pid (int) or None when loaded but not running.

    The header must be `PID<tab>Status<tab>Label` and at least one row must parse; anything
    else raises ProbeError, since a changed format would otherwise mark every item unloaded.
    """
    lines = text.splitlines()
    if not lines or lines[0].split("\t") != ["PID", "Status", "Label"]:
        raise ProbeError(f"launchctl list header not understood: {clean((lines or [''])[0][:60])!r}")
    jobs = {}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        jobs[parts[2].strip()] = int(parts[0]) if parts[0].strip().isdigit() else None
    if not jobs:
        raise ProbeError(f"launchctl list printed {len(lines) - 1} lines and no row this script understands")
    return jobs


def is_apple_label(label: str) -> bool:
    return label.startswith(("com.apple.", "application.com.apple."))


def collect_settings(errors: list, launch_folders=None) -> dict:
    """The switches in SETTINGS, Spotlight's indexing state, and third-party launch items.

    launch_folders maps each folder as shown to its real path (tests pass their own).
    """
    if launch_folders is None:
        launch_folders = {f: os.path.expanduser(f) for f in LAUNCH_FOLDERS}
    timeout = PROBE_MARGIN
    settings = []
    for s in SETTINGS:
        try:
            raw = read_default(s["domain"], s["name"], timeout)
            state = ("not set" if raw is None
                     else s["values"].get(raw, f"value {clean(raw, 20)} (meaning unknown)"))
        except ProbeError as exc:
            errors.append({"probe": f"setting {s['label']}", "error": str(exc)})
            state = "not measured"
        settings.append({"key": s["key"], "label": s["label"], "state": state, "family": s["family"],
                         "documented": s["documented"], "where": s["where"]})

    indexing = None
    try:
        out = run_utility(["mdutil", "-s", "/System/Volumes/Data"], timeout)
        indexing = "on" if "Indexing enabled" in out else "off" if "disabled" in out else clean(out.strip(), 60)
    except ProbeError as exc:
        errors.append({"probe": "mdutil -s", "error": str(exc)})

    loaded = None  # None: launchctl could not be read, so no item's state is known
    try:
        loaded = parse_launchctl_list(run_utility(["launchctl", "list"], timeout))
    except ProbeError as exc:
        errors.append({"probe": "launchctl list", "error": str(exc)})
    items = []
    for folder, real in launch_folders.items():
        try:
            names = sorted(n for n in os.listdir(real) if n.endswith(".plist"))
        except FileNotFoundError:
            continue  # the folder does not exist on this Mac: nothing installed there
        except OSError as exc:
            errors.append({"probe": f"list {folder}", "error": str(exc)})
            continue
        for name in names:
            label = name[:-len(".plist")]
            if loaded is None:
                state = "not measured"
            elif loaded.get(label):
                state = "running"
            elif label in loaded:
                state = "loaded"
            elif folder.endswith("LaunchDaemons"):
                state = "system daemon"  # the user's launchctl list does not show system daemons
            else:
                state = "installed"
            # Apple's own items live under /System/Library. One named com.apple.* in these
            # folders was put there by an installer, and the name alone proves nothing, so it
            # is listed and marked rather than hidden.
            items.append({"label": clean(label, NAME_CAP), "folder": folder, "state": state,
                          "apple_named": is_apple_label(label)})
    return {"settings": settings, "spotlight_indexing": indexing, "launch_items": items}


INDEX_TIMEOUT = 45  # one folder; a large indexed tree takes seconds, and 5 fit in a 300 s call


def indexed_count(folder: str) -> int:
    """How many items under one folder Spotlight has indexed (0: excluded or not reached).

    The folder goes to mdfind as one argument, never through a shell.
    """
    out = run_utility(["mdfind", "-onlyin", folder, "-count", "kMDItemFSSize >= 0"], INDEX_TIMEOUT)
    text = out.strip()
    if not text.isdigit():
        raise ProbeError(f"mdfind -count printed {clean(text, 40)!r}, not a number")
    return int(text)


def show_path(path: str) -> str:
    home = os.path.expanduser("~").rstrip("/") + "/"
    return "~/" + path[len(home):] if path.startswith(home) else path


def run_indexed(folders: list, as_json: bool) -> int:
    """--indexed: one Spotlight count per folder the user named; no sampling."""
    resolved = []
    for folder in folders:
        real = os.path.realpath(os.path.expanduser(folder))
        if not os.path.isdir(real):
            print(f"sysres.py: --indexed {clean(show_path(folder))!r} is not a folder; give a folder path "
                  "such as ~/dev",
                  file=sys.stderr)
            return EXIT_USAGE
        resolved.append(real)
    rows = []
    for real in resolved:
        try:
            with os.scandir(real) as entries:
                empty = next(entries, None) is None
            rows.append({"path": clean(show_path(real)), "indexed_items": indexed_count(real), "empty": empty})
        except OSError as exc:
            print(f"sysres.py: could not read {clean(show_path(real))}: {exc}", file=sys.stderr)
            return EXIT_FAIL
        except ProbeError as exc:
            print(f"sysres.py: could not check the Spotlight index for {clean(show_path(real))}: {exc}",
                  file=sys.stderr)
            return EXIT_FAIL
    if as_json:
        json.dump({"schema": 1, "tool": "system-resources", "indexed": rows}, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        lines = ["Spotlight index check"]
        for r in rows:
            if r["indexed_items"]:
                note = "indexed"
            elif r["empty"]:
                note = "empty folder: nothing to index"
            else:
                note = "not indexed: excluded, or not yet reached"
            lines.append(f"  {r['path']}  {r['indexed_items']} items  ({note})")
        sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_OK


# ---------------------------------------------------------------- Linux

def read_meminfo(proc: str) -> dict:
    values = {}
    with open(os.path.join(proc, "meminfo"), encoding="utf-8") as fh:
        for line in fh:
            key, _, rest = line.partition(":")
            fields = rest.split()
            if fields and fields[0].isdigit():
                values[key] = int(fields[0]) * 1024
    if "MemTotal" not in values:
        raise ProbeError(f"{proc}/meminfo has no MemTotal")
    return values


def read_psi(proc: str):
    """'some avg10' from the memory pressure file; None when the kernel does not provide it."""
    path = os.path.join(proc, "pressure", "memory")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        m = re.search(r"^some avg10=([\d.]+)", fh.read(), re.M)
    if not m:
        raise ProbeError(f"{path} not understood")
    return float(m.group(1))


def read_cpu_times(proc: str) -> list:
    with open(os.path.join(proc, "stat"), encoding="utf-8") as fh:
        first = fh.readline().split()
    if not first or first[0] != "cpu" or len(first) < 6 or not all(x.isdigit() for x in first[1:]):
        raise ProbeError(f"{proc}/stat has no cpu line this script understands")
    return [int(x) for x in first[1:]]


def parse_pid_stat(text: str):
    """(name, ppid, cpu_ticks, rss_pages) from /proc/<pid>/stat; the name may hold spaces and parens."""
    left, right = text.find("("), text.rfind(")")
    if left < 0 or right < left:
        return None
    name = text[left + 1:right]
    fields = text[right + 2:].split()
    # Fields after the name, zero-based: 0 state, 1 ppid, 11 utime, 12 stime, 21 rss.
    if len(fields) < 22:
        return None
    try:
        return name, int(fields[1]), int(fields[11]) + int(fields[12]), int(fields[21])
    except ValueError:
        return None


def read_procs(proc: str):
    """(pid -> (name, ppid, cpu_ticks, rss_pages, exe path or None), count of unreadable entries)."""
    out = {}
    unreadable = 0
    for entry in os.listdir(proc):
        if not entry.isdigit():
            continue
        base = os.path.join(proc, entry)
        try:
            with open(os.path.join(base, "stat"), encoding="utf-8", errors="replace") as fh:
                parsed = parse_pid_stat(fh.read())
        except (FileNotFoundError, ProcessLookupError):
            continue  # the process exited between the listing and the read: nothing to report
        except PermissionError:
            unreadable += 1
            continue
        if parsed is None:
            unreadable += 1
            continue
        try:
            exe = os.readlink(os.path.join(base, "exe"))
        except OSError:
            exe = None  # another user's process, or a kernel thread
        out[int(entry)] = parsed + (exe,)
    return out, unreadable


def collect_common(errors: list) -> dict:
    """Load average and free space on the home volume, read the same way on macOS and Linux."""
    out = {"load": None, "disk": None}
    try:
        out["load"] = [round(x, 2) for x in os.getloadavg()]
    except OSError as exc:
        errors.append({"probe": "load average", "error": str(exc)})
    try:
        usage = shutil.disk_usage(os.path.expanduser("~"))
        # "~", not the expanded path: reports get pasted into issues, and the home path names the user.
        out["disk"] = {"path": "~", "total": usage.total, "free": usage.free}
    except OSError as exc:
        errors.append({"probe": "disk usage", "error": str(exc)})
    return out


def collect_linux(interval: int, errors: list, proc: str = "/proc", sleep=time.sleep,
                  clock=time.monotonic) -> dict:
    info = read_meminfo(proc)
    total = info["MemTotal"]
    available = info.get("MemAvailable")
    memory = {"total": total, "available": available,
              "available_pct": round(available * 100 / total) if available is not None else None,
              "swap_total": info.get("SwapTotal"),
              "swap_used": (info["SwapTotal"] - info.get("SwapFree", 0)) if "SwapTotal" in info else None,
              "compressed": None, "pressure_psi": None, "process_memory_kind": "rss"}
    if available is None:
        errors.append({"probe": "meminfo MemAvailable", "error": "not reported by this kernel"})
    try:
        memory["pressure_psi"] = read_psi(proc)
    except (OSError, ProbeError) as exc:
        errors.append({"probe": "pressure/memory", "error": str(exc)})

    ticks = os.sysconf("SC_CLK_TCK")
    page = os.sysconf("SC_PAGE_SIZE")
    cpu0, (first, _) = read_cpu_times(proc), read_procs(proc)
    started = clock()
    sleep(interval)
    cpu1, (second, unreadable) = read_cpu_times(proc), read_procs(proc)
    # The measured span, not the requested one: the second /proc scan adds time, and dividing
    # by the shorter requested interval would inflate every figure.
    elapsed = max(clock() - started, 0.001)
    if not second:
        raise ProbeError(f"no readable processes under {proc}")
    if unreadable:
        errors.append({"probe": f"{proc}/<pid>/stat",
                       "error": f"{unreadable} processes could not be read and are left out"})

    deltas = [b - a for a, b in zip(cpu0, cpu1)]
    span = sum(deltas) or 1
    # /proc/stat columns: user nice system idle iowait irq softirq steal ...
    cpu_usage = {"user": round((deltas[0] + deltas[1]) * 100 / span, 2),
                 "sys": round(sum(deltas[2:3] + deltas[5:7]) * 100 / span, 2),
                 "idle": round(sum(deltas[3:5]) * 100 / span, 2)}

    processes = []
    for pid, (name, ppid, ticks1, rss, exe) in second.items():
        before = first.get(pid)
        ticks0 = before[2] if before else 0
        cpu = max(ticks1 - ticks0, 0) * 100.0 / ticks / elapsed
        processes.append({"pid": pid, "ppid": ppid, "name": name, "path": exe,
                          "cpu": round(cpu, 1), "mem": rss * page})
    names = {pid: v[0] for pid, v in second.items()}
    ppids = {pid: v[1] for pid, v in second.items()}
    # Thermal state is not read on Linux; the report says so on its Thermal line.
    return {"os_name": "Linux " + platform.release(), "memory": memory, "processes": processes,
            "names": names, "ppids": ppids, "cpu_usage": cpu_usage, "thermal": None}


# ---------------------------------------------------------------- analysis

def rule_matches(rule: dict, name: str, app: str) -> bool:
    for candidate in (name.lower(), app.lower()):
        if candidate in rule["names"] or any(candidate.startswith(p) for p in rule["prefixes"]):
            return True
    return False


def group_apps(processes: list) -> list:
    groups = {}
    for p in processes:
        g = groups.setdefault(p["app"], {"app": p["app"], "count": 0, "cpu": 0.0, "mem": 0, "pids": []})
        g["count"] += 1
        g["cpu"] = round(g["cpu"] + p["cpu"], 1)
        g["mem"] += p["mem"] or 0
        g["pids"].append(p["pid"])
    return list(groups.values())


def background_families(processes: list, os_key: str) -> list:
    """Every background family that has a running process, whatever its size; each process counts once."""
    rules = [r for r in KNOWN if r.get("background") and r["os"] in (None, os_key)]
    families = {}
    for p in processes:
        for rule in rules:
            if rule_matches(rule, p["name"], p["app"]):
                f = families.setdefault(rule["key"], {"key": rule["key"], "what": rule["what"], "count": 0,
                                                      "cpu": 0.0, "mem": 0, "names": set(),
                                                      "suggestion": rule["suggest"]})
                f["count"] += 1
                f["cpu"] = round(f["cpu"] + p["cpu"], 1)
                f["mem"] += p["mem"] or 0
                f["names"].add(p["name"])
                break
    out = sorted(families.values(), key=lambda f: f["mem"], reverse=True)
    for f in out:
        f["names"] = sorted(f["names"])[:8]
    return out


def finding(fid: str, severity: str, title: str, evidence: str, suggestion: str) -> dict:
    return {"id": fid, "severity": severity, "title": title, "evidence": evidence, "suggestion": suggestion}


def heat_limited(thermal):
    """True when heat limits the CPU, False when it does not, None when heat was not measured."""
    if not thermal:
        return None
    limit = thermal.get("cpu_speed_limit")
    return limit is not None and limit < 100


def rule_suggestion(rule: dict, thermal) -> str:
    hot = heat_limited(thermal)
    if hot and "suggest_hot" in rule:
        return rule["suggest_hot"]
    if hot is None and "suggest_unknown" in rule:
        return rule["suggest_unknown"]
    return rule["suggest"]


def system_findings(snap: dict, os_key: str) -> list:
    """Memory, swap, pressure, load, disk and heat, against thresholds scaled to this machine."""
    out = []
    add = lambda *a: out.append(finding(*a))  # noqa: E731
    mem = snap["memory"]
    total = mem["total"]
    cores = snap["cores"]
    pct = mem["available_pct"]
    if pct is not None and pct < MEM_AVAILABLE_MEDIUM:
        add("memory_low", "high" if pct < MEM_AVAILABLE_HIGH else "medium", "Memory is nearly full",
            f"{pct}% of {fmt_bytes(total)} available",
            "Quit or restart the apps at the top of the memory list; restarting an app that has run for "
            "days often returns memory it no longer uses.")
    if mem["swap_used"] and mem["swap_used"] >= total * SWAP_SHARE:
        tight = pct is not None and pct < MEM_AVAILABLE_MEDIUM
        add("swap_in_use", "medium" if tight else "info", "Swap is in use",
            f"{fmt_bytes(mem['swap_used'])} of swap used",
            "Swap is slow disk standing in for RAM. With memory now free it is only a leftover from "
            "an earlier peak; while memory is tight, close heavy apps. A restart clears it.")
    psi = mem.get("pressure_psi")
    if psi is not None and psi >= PSI_MEDIUM:
        add("memory_pressure", "high" if psi >= PSI_HIGH else "medium", "Processes are waiting on memory",
            f"memory pressure some avg10={psi}",
            "Tasks are stalling while the kernel reclaims memory; close the heaviest apps below.")

    load1 = snap["load"][0] if snap["load"] else None
    if load1 is not None and load1 > cores:
        add("cpu_saturated", "high" if load1 > 2 * cores else "medium", "More work than CPU cores",
            f"1-minute load {load1:.2f} on {cores} cores",
            "Work is queuing for the CPU. Check the CPU list below; the 1-minute load can stay high "
            "after a burst has ended, so a rerun confirms it.")

    disk = snap["disk"]
    if disk:
        share = disk["free"] / disk["total"] if disk["total"] else 1
        for severity, (share_cap, bytes_cap) in (("high", DISK_FREE_HIGH), ("medium", DISK_FREE_MEDIUM)):
            if share < share_cap or disk["free"] < bytes_cap:
                tip = (f"{PANES['storage']} shows what is using the space."
                       if os_key == "darwin" else "`du -sh ~/* | sort -h` shows the largest folders.")
                add("disk_low", severity, "Disk space is low",
                    f"{fmt_bytes(disk['free'])} free of {fmt_bytes(disk['total'])} on {disk['path']}",
                    "Swap, caches and updates need free space. Empty the trash and clear old downloads, "
                    "build output and VM or container images. " + tip)
                break

    if heat_limited(snap["thermal"]):
        add("thermal_throttled", "high", "The CPU is slowed down by heat",
            f"CPU speed limit {snap['thermal']['cpu_speed_limit']}%",
            "Close heavy apps, clear the vents and keep the machine on a hard surface.")
    return out


def known_findings(snap: dict, os_key: str):
    """Recognized process families over a threshold, and the apps they cover."""
    out = []
    total = snap["memory"]["total"]
    matched_apps = set()
    for rule in KNOWN:
        if rule["os"] not in (None, os_key):
            continue
        hits = [p for p in snap["processes"] if rule_matches(rule, p["name"], p["app"])]
        if not hits:
            continue
        cpu = round(sum(p["cpu"] for p in hits), 1)
        used = sum(p["mem"] or 0 for p in hits)
        mem_counts = not rule.get("cpu_only")
        if cpu < KNOWN_CPU and not (mem_counts and used >= total * KNOWN_MEM):
            continue
        matched_apps.update(p["app"] for p in hits)
        apps = sorted({p["app"] for p in hits})
        # Same scale as the generic app finding this one replaces, so a known app holding
        # most of the RAM ranks as high as an unknown one would.
        if mem_counts and used >= total * APP_MEM_HIGH:
            severity = "high"
        elif cpu >= PROC_CPU_HOG or (mem_counts and used >= total * APP_MEM_MEDIUM):
            severity = "medium"
        else:
            severity = "info"
        out.append(finding(
            "known:" + rule["key"], severity, rule["what"][0].upper() + rule["what"][1:],
            f"{', '.join(apps[:4])}{' and others' if len(apps) > 4 else ''}: {plural(len(hits), 'process')}, "
            f"{cpu}% CPU, {fmt_bytes(used)}", rule_suggestion(rule, snap["thermal"])))
    return out, matched_apps


def app_findings(snap: dict, matched_apps: set) -> list:
    """Apps and single processes over a threshold that no known family already covers."""
    out = []
    add = lambda *a: out.append(finding(*a))  # noqa: E731
    total = snap["memory"]["total"]
    for g in snap["apps"]:
        if g["app"] in matched_apps:
            continue
        if g["mem"] >= total * APP_MEM_MEDIUM:
            add("app_memory", "high" if g["mem"] >= total * APP_MEM_HIGH else "medium",
                f"{g['app']} holds a large share of memory",
                f"{fmt_bytes(g['mem'])} across {plural(g['count'], 'process')} ({g['mem'] * 100 // total}% of RAM)",
                "Quit or restart it if it is idle, or look in its own settings for a cache or memory limit.")
        elif g["count"] >= APP_MANY_PROCS and g["mem"] >= total * APP_MANY_PROCS_MEM:
            add("app_many_processes", "info", f"{g['app']} runs many processes",
                f"{g['count']} processes, {fmt_bytes(g['mem'])}",
                "Each window, tab or plugin may be its own process; close the ones you are not using.")
    for p in snap["processes"]:
        if p["cpu"] >= PROC_CPU_HOG and p["app"] not in matched_apps:
            add("process_cpu", "medium", f"{p['name']} is keeping a CPU core busy",
                f"pid {p['pid']} at {p['cpu']}% CPU over the {snap['interval']} s sample"
                + (f", started by {p['parent']}" if p.get("parent") else ""),
                "If it is not doing work you expect, quit it from its app; rerun with a longer "
                "--interval to see whether the load is sustained.")
    return out


def settings_findings(snap: dict) -> list:
    """With --settings: each switch that is on, and the third-party launch items loaded."""
    out = []
    audit = snap.get("settings") or {}
    for s in audit.get("settings", []):
        if s["state"] == "on":
            caveat = "" if s["documented"] else " (read from an undocumented key; confirm in System Settings)"
            out.append(finding("setting:" + s["key"], "info", f"{s['label']} is on", f"{s['label']}: on{caveat}",
                               f"If you do not use it, turn it off in {s['where']}."))
    items = [i for i in audit.get("launch_items", []) if i["state"] in ("running", "loaded")]
    if items:
        out.append(finding(
            "launch_items", "info", "Third-party background items are loaded",
            f"{plural(len(items), 'item')}: {', '.join(i['label'] for i in items[:6])}"
            + (" and others" if len(items) > 6 else ""),
            f"{PANES['login_items']} (search Login Items) lists them under Allow in the Background; turn "
            "off the ones for apps you no longer use."))
    return out


def find_issues(snap: dict, os_key: str) -> list:
    """Turn a snapshot into findings, most severe first."""
    known, matched_apps = known_findings(snap, os_key)
    findings = system_findings(snap, os_key) + known + app_findings(snap, matched_apps) + settings_findings(snap)
    order = {"high": 0, "medium": 1, "info": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    return findings


def ancestors_of(pid: int, ppids: dict) -> set:
    """The pids that started this one, up to the first process (bounded by the table's size)."""
    found = set()
    for _ in range(len(ppids) + 1):
        pid = ppids.get(pid)
        if not pid or pid in found:
            break
        found.add(pid)
    return found


def build_snapshot(raw: dict, interval: int, top_n: int, os_key: str, errors: list, settings=None) -> dict:
    me = os.getpid()
    names = raw["names"]
    # The shell and agent session that ran this script are marked, so a reader can tell
    # their own session apart from the rest. pid 1 (launchd, systemd) is not a session.
    session = ancestors_of(me, raw.get("ppids", {})) - {1}
    processes = []
    for p in raw["processes"]:
        if p["pid"] == me or p["ppid"] == me:
            continue  # this script and the utilities it ran
        p["name"] = clean(p["name"], NAME_CAP)
        p["path"] = clean(p["path"])
        p["app"] = clean(app_of(p["path"] or "", p["name"]), NAME_CAP)
        if p["path"]:
            p["path"] = show_path(p["path"])  # the home path names the user; reports get pasted
        p["parent"] = clean(names.get(p["ppid"]), NAME_CAP) if p["ppid"] else None
        p["this_session"] = p["pid"] in session
        processes.append(p)
    apps = group_apps(processes)
    load, disk = raw.get("load"), raw.get("disk")

    snap = {
        "schema": 1, "tool": "system-resources", "version": VERSION,
        "platform": {"os": raw["os_name"], "machine": platform.machine()},
        "cores": os.cpu_count() or 1, "interval": interval, "load": load,
        "cpu_usage": raw["cpu_usage"], "memory": raw["memory"], "disk": disk, "thermal": raw["thermal"],
        "processes": processes, "apps": apps, "settings": settings,
        "background": background_families(processes, os_key),
    }
    snap["findings"] = find_issues(snap, os_key)

    def slim(p):
        return {k: p[k] for k in ("pid", "ppid", "parent", "name", "app", "path", "cpu", "mem", "this_session")}

    mem_key = lambda x: x["mem"] or 0  # noqa: E731
    result = {k: v for k, v in snap.items() if k not in ("processes", "apps")}
    result["process_count"] = len(processes)
    result["apps_by_memory"] = sorted(apps, key=mem_key, reverse=True)[:top_n]
    result["apps_by_cpu"] = sorted(apps, key=lambda x: x["cpu"], reverse=True)[:top_n]
    result["processes_by_cpu"] = [slim(p) for p in sorted(processes, key=lambda x: x["cpu"], reverse=True)[:top_n]]
    result["processes_by_memory"] = [slim(p) for p in sorted(processes, key=mem_key, reverse=True)[:top_n]]
    result["probe_errors"] = errors
    return result


# ---------------------------------------------------------------- output

def render_text(r: dict) -> str:
    mem = r["memory"]
    kind = "footprint" if mem["process_memory_kind"] == "footprint" else "RSS"
    lines = [f"system-resources  {r['platform']['os']}  {r['cores']} cores  {fmt_bytes(mem['total'])} RAM  "
             f"sampled over {r['interval']} s  {r['process_count']} processes", ""]
    avail = (f"{fmt_bytes(mem['available'])} available ({mem['available_pct']}%)"
             if mem["available"] is not None else "available: unknown")
    extra = []
    if mem["swap_used"] is not None:
        extra.append(f"swap {fmt_bytes(mem['swap_used'])} used")
    if mem["compressed"]:
        extra.append(f"compressed {fmt_bytes(mem['compressed'])}")
    if mem["pressure_psi"] is not None:
        extra.append(f"pressure avg10 {mem['pressure_psi']}")
    lines.append("Memory   " + "   ".join([avail] + extra))
    cpu = "CPU      "
    cpu += (f"load {' / '.join(str(x) for x in r['load'])}" if r["load"] else "load: unknown")
    if r["cpu_usage"]:
        u = r["cpu_usage"]
        cpu += f"   in sample: {u.get('user', 0):.0f}% user, {u.get('sys', 0):.0f}% sys, {u.get('idle', 0):.0f}% idle"
    lines.append(cpu)
    if r["disk"]:
        d = r["disk"]
        lines.append(f"Disk     {fmt_bytes(d['free'])} free of {fmt_bytes(d['total'])} on the home volume")
    if r["thermal"] is not None:
        lim = r["thermal"].get("cpu_speed_limit")
        lines.append("Thermal  " + ("no CPU limit recorded" if lim is None or lim >= 100
                                    else f"CPU limited to {lim}% by heat"))
    else:
        lines.append("Thermal  not measured" + (" on Linux" if r["platform"]["os"].startswith("Linux") else ""))

    lines += ["", "Findings"]
    if not r["findings"]:
        lines.append("  none: nothing crosses a threshold")
    for f in r["findings"]:
        lines.append(f"  [{f['severity']}] {f['title']} ({f['id']})")
        lines.append(f"      {f['evidence']}")
        lines.append(f"      suggestion: {f['suggestion']}")

    for title, rows in ((f"Apps by memory ({kind})", r["apps_by_memory"]), ("Apps by CPU", r["apps_by_cpu"])):
        lines += ["", title, f"  {'APP':<34} {'PROCS':>5} {'MEMORY':>10} {'CPU%':>7}"]
        for a in rows:
            # The name is printed whole (it is capped at NAME_CAP when collected): a quit
            # command is built from this column, so it must never be a shortened name.
            lines.append(f"  {a['app']:<34} {a['count']:>5} {fmt_bytes(a['mem']):>10} {a['cpu']:>7.1f}")
    for title, rows in (("Processes by CPU", r["processes_by_cpu"]),
                        (f"Processes by memory ({kind})", r["processes_by_memory"])):
        lines += ["", title, f"  {'PID':>7} {'NAME':<30} {'CPU%':>7} {'MEMORY':>10}  PARENT"]
        for p in rows:
            mark = "  (this session)" if p["this_session"] else ""
            # clean(..., 30) ends a cut name in "...", which SKILL.md's signal rule treats as
            # altered; a silent cut would make the name check fail and look like a reused PID.
            lines.append(f"  {p['pid']:>7} {clean(p['name'], 30):<30} {p['cpu']:>7.1f} {fmt_bytes(p['mem']):>10}  "
                         f"{clean(p['parent'] or '-', 30)}{mark}")
    lines += ["", "Background services (listed whatever their size)",
              f"  {'FAMILY':<22} {'PROCS':>5} {'MEMORY':>10} {'CPU%':>7}  WHAT"]
    if not r["background"]:
        lines.append("  none of the known background families is running")
    for f in r["background"]:
        lines.append(f"  {f['key']:<22} {f['count']:>5} {fmt_bytes(f['mem']):>10} {f['cpu']:>7.1f}  {f['what']}")
    audit = r.get("settings")
    if audit and audit.get("unsupported"):
        lines += ["", f"Settings  not read: {audit['unsupported']}"]
    elif audit:
        lines += ["", "Settings that drive background work or sharing"]
        for s in audit["settings"]:
            lines.append(f"  {s['label']:<28} {s['state']:<10} {s['where']}")
        if audit["spotlight_indexing"]:
            lines.append(f"  {'Spotlight indexing':<28} {audit['spotlight_indexing']:<10} "
                         f"{PANES['spotlight']} (search Spotlight); folders: {PANES['spotlight_privacy']}")
        lines += ["", "Third-party launch items"]
        if not audit["launch_items"]:
            lines.append("  none installed")
        for i in audit["launch_items"]:
            mark = "  (Apple-named, outside /System)" if i.get("apple_named") else ""
            lines.append(f"  {i['label']:<52} {i['state']:<14} {i['folder']}{mark}")
        if r["background"]:
            lines += ["", "What controls each background family"]
            for f in r["background"]:
                lines.append(f"  {f['key']}: {f['suggestion']}")
    if kind == "RSS":
        lines += ["", "Note: RSS counts shared memory in every process that maps it, so app totals overstate."]
    for e in r["probe_errors"]:
        lines.append(f"Not measured: {e['probe']} - {e['error']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI

def bounded_int(lo: int, hi: int):
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"expected a whole number from {lo} to {hi}, got {text!r}") from None
        if not lo <= value <= hi:
            raise argparse.ArgumentTypeError(f"expected a whole number from {lo} to {hi}, got {value}")
        return value
    return parse


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sysres.py",
        description="Show which apps and processes are using this machine's memory and CPU, with system "
                    "memory, swap, load, disk and heat, and findings with suggested changes. Read-only: "
                    "it never stops a process or changes a setting. macOS and Linux.",
        epilog="examples:\n"
               "  python3 sysres.py                  # 2-second sample, text report\n"
               "  python3 sysres.py --interval 10    # longer sample, steadier CPU figures\n"
               "  python3 sysres.py --settings       # also the macOS settings behind background work\n"
               "  python3 sysres.py --indexed ~/dev  # is this folder in the Spotlight index?\n"
               "  python3 sysres.py --json --top 20  # JSON for another program\n\n"
               "exit codes: 0 report complete; 1 could not measure (nothing printed on stdout);\n"
               "  2 usage error; 3 report printed but a probe failed (named on stderr);\n"
               "  4 unsupported operating system; 130 interrupted",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    # None as the parsed default tells "not given" apart, so --indexed can refuse report flags.
    p.add_argument("--interval", type=bounded_int(1, 60), default=None, metavar="SECONDS",
                   help="how long to sample CPU use, 1-60 (default 2)")
    p.add_argument("--top", type=bounded_int(1, 100), default=None, metavar="N",
                   help="rows per list, 1-100 (default 10)")
    p.add_argument("--settings", action="store_true",
                   help="also read the macOS settings that drive background work and sharing (Siri, "
                        "analytics, ads, Spotlight) and list third-party launch items; read-only")
    p.add_argument("--indexed", action="append", metavar="FOLDER",
                   help="instead of the report, count the items Spotlight has indexed under FOLDER "
                        "(0 means excluded or not yet reached); repeat for up to 5 folders; macOS only")
    p.add_argument("--json", action="store_true", help="print one JSON object instead of the text report")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return p


UNSUPPORTED = "sysres.py supports macOS and Linux only, not {os}. Use the system's own process monitor."
UNSUPPORTED_WINDOWS = ("sysres.py supports macOS and Linux only, not Windows. Open Task Manager "
                       "(Ctrl+Shift+Esc) and sort the Processes tab by Memory or CPU.")


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    os_key = "darwin" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else None
    if os_key is None:
        message = (UNSUPPORTED_WINDOWS if sys.platform in ("win32", "cygwin")
                   else UNSUPPORTED.format(os=platform.system() or sys.platform))
        print(message, file=sys.stderr)
        return EXIT_UNSUPPORTED
    if args.indexed:
        given = [f for f, v in (("--settings", args.settings), ("--interval", args.interval),
                                ("--top", args.top)) if v]
        if given:
            print(f"sysres.py: --indexed runs on its own and takes no {', '.join(given)}; run the report "
                  "as a separate call", file=sys.stderr)
            return EXIT_USAGE
        if os_key != "darwin":
            print("sysres.py: --indexed checks Spotlight, which is macOS only", file=sys.stderr)
            return EXIT_UNSUPPORTED
        if len(args.indexed) > 5:
            print("sysres.py: --indexed takes at most 5 folders per run; check the ones the user named",
                  file=sys.stderr)
            return EXIT_USAGE
        return run_indexed(args.indexed, args.json)
    interval = args.interval or 2
    top_n = args.top or 10
    errors: list = []
    try:
        raw = collect_darwin(interval, errors) if os_key == "darwin" else collect_linux(interval, errors)
    except (ProbeError, OSError) as exc:
        print(f"sysres.py: could not measure this machine: {exc}. Check that the named tool or file is "
              "available to this user; rerunning will not help until it is.", file=sys.stderr)
        return EXIT_FAIL
    raw.update(collect_common(errors))
    settings = None
    if args.settings:
        settings = (collect_settings(errors) if os_key == "darwin"
                    else {"unsupported": "the settings audit reads macOS settings only"})
    result = build_snapshot(raw, interval, top_n, os_key, errors, settings)
    if args.json:
        json.dump(result, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(render_text(result))
    for e in errors:
        print(f"sysres.py: not measured: {e['probe']}: {e['error']}", file=sys.stderr)
    return EXIT_PARTIAL if errors else EXIT_OK


if __name__ == "__main__":
    if sys.platform == "win32":  # the console code page is not UTF-8; the refusal must still print
        for _stream in (sys.stdout, sys.stderr):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("sysres.py: interrupted", file=sys.stderr)
        sys.exit(130)
    except BrokenPipeError:
        sys.exit(EXIT_OK)  # the reader closed the pipe early (such as `| head`); it has what it asked for
