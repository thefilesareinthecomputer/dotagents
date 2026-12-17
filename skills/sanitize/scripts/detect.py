#!/usr/bin/env python3
"""detect - every content detector the station uses, in one place.

The sanitize engine scrubs with these tables, and the commit gate, the review sweep,
agent-mail's send-time check and the write-time hooks report with them. No other
file in the repo defines a content pattern, an allowance, a codepoint table or a
severity table; they import this one.

  find(text, terms)          -> [Hit]   secrets, personal shapes, identifiers, terms, invisibles
  find_message(text, terms)  -> [Hit]   the commit-message rules plus the identifier shapes
  severity(consumer, hit, path) -> "block" | "warn" | None

A Hit holds offsets, a class and a rule name. It never holds the matched text, so a
caller cannot print a value by accident; it reports a line and a class instead.

Stdlib only. Codepoints are written as numbers and the home-path pattern is built
from pieces, so this file does not match its own detectors.
"""

from __future__ import annotations

import datetime
import functools
import ipaddress
import os
import re
import socket
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

BLOCK, WARN = "block", "warn"


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    cls: str
    rule: str


# ---------------------------------------------------------------- secrets
# Each pattern masks group 1 when it has one, else the whole match. The scrubber in
# sanitize.py walks this list in order, so the key-value rule stays last.
# Vendor-prefix shapes end at "no further key character" rather than \b, because \b
# does not fire between a key and a glued `_xxxx`, which hid the whole key.

# Every repetition that a failed match can rescan is bounded or tempered, so the cost stays
# linear on hostile input (tests/test_mask.py measures it).
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?!-----BEGIN )[\s\S])*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Za-z])"),
    re.compile(r"(?:^|\s)--?(?:password|passwd|pwd|token|secret|api[-_]?key)[=\s]+[\"']?([^\s\"'`;&|]{6,})", re.I),
    # curl's -u flag with a user and a password joined by a colon; the user part is name
    # characters only, so a date format after `date -u` is not read as one
    re.compile(r"(?<!\S)-u\s+[A-Za-z0-9._@-]+:([^\s\"'`;&|]+)"),
    # mysql's -p<password>, glued; the value must end the word, so `-points[m]` in code is not
    # one (a negated snake_case identifier outside a database command is cleared in allowed())
    re.compile(r"\s-p([^\s\"'`;&|\-\[\](),]{6,})(?=\s|$)"),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}(?![A-Za-z0-9])|\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[abeprs]-[A-Za-z0-9-]{10,}(?![A-Za-z0-9-])"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\b[rs]k_(?:live|test)_[A-Za-z0-9]{16,}(?![A-Za-z0-9])"),
    re.compile(r"\bwhsec_[A-Za-z0-9]{24,}(?![A-Za-z0-9])"),
    re.compile(r"\b(?:npm|hf)_[A-Za-z0-9]{30,}(?![A-Za-z0-9])"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"\b[a-z][a-z0-9+.-]{0,31}://[^/\s:@]+:([^/\s@]+)@", re.I),
    re.compile(r"\bbearer\s+([A-Za-z0-9._~+/=-]{16,})", re.I),
    # HTTP basic credentials are a secret whatever the decoded pair looks like
    re.compile(r"\bauthorization\s*[:=]\s*[\"']?basic\s+([A-Za-z0-9+/=_-]{8,})", re.I),
    re.compile(r"\b(?:authorization|x-api-key|api[-_]?key)[\"']?\s*[:=]\s*[\"']?((?=[A-Za-z0-9._~+/=-]{0,64}\d)[A-Za-z0-9._~+/=-]{12,})(?![\w(])", re.I),
    # A key-like name assigned a credential-shaped value: 12 or more key characters holding at
    # least one digit, so `key = parts[0]`, `tokens = text.split()` and `TOKEN = "[SECRET]"`
    # in code are left alone while `API_TOKEN=9f3k...` is caught. The optional quote after the
    # name is the quoted-key form, `"api_key": "<value>"`.
    re.compile(r"\b[A-Za-z0-9_]{0,64}(?:key|token|secret|password|passwd|pwd|credential)[A-Za-z0-9_]{0,64}[\"']?\s*[=:]\s*[\"']?((?=[A-Za-z0-9_\-+/=~]{0,64}\d)[A-Za-z0-9_\-+/=~]{12,})(?![\w(.\[])", re.I),
]
KEY_VALUE_RULE = SECRET_PATTERNS[-1]
# A key name that makes a parsed field's value a credential candidate (sanitize's
# field-aware scrub judges `key=value` with KEY_VALUE_RULE).
CREDENTIAL_KEY = re.compile(r"(?:key|token|secret|password|passwd|pwd|credential|authorization)", re.I)

# A private-key header with key material under it is a secret even when the END line is
# out of view (a diff hunk, a truncated paste); a bare header is ordinary text in a fixture
# or a rule table and is reported as `key_header`. PEM metadata lines and blank lines sit
# between an encrypted key's header and its body, so they do not use up the lookahead.
KEY_HEADER = re.compile(r"BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY")
KEY_BODY = re.compile(r"^[A-Za-z0-9+/=]{40,}$")
PEM_FILLER = re.compile(r"^\s*(?:$|[A-Za-z-]+:\s|-{5})")
KEY_LOOKAHEAD = 8

# ---------------------------------------------------------------- personal shapes
# (class, placeholder, pattern). Group 1, when present, is the part replaced.

# The owner segment of a home path: login characters, ending at the first other character.
OWNER = r"[\w.@+-]+(?![\w.@+-])"
# One dotted-quad IPv4 address, each octet 0 to 255.
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
IPV4 = _OCTET + r"(?:\." + _OCTET + r"){3}"

CUSTOM_CHECKS = [
    ("email", "[EMAIL]", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # International or national phone: optional +CC, then 3 groups separated by space, dot or dash,
    # 10 to 11 digits in all. Dotted version strings and bare ports have fewer digits and no separators.
    ("phone", "[PHONE]", re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w.])")),
    # A macOS, Linux or Windows home directory with its user name. Built from pieces so the
    # pattern's own source does not form the shape it matches. A `file://`, `file://localhost`
    # or `vscode://file` link counts as a start, in any case, and so does a `host:port` URL.
    # The owner is login characters only, so punctuation after it (`, ; : ) ] >`) ends it
    # rather than joining it, and a template owner (`<name>`, `$USER`, `{user}`) is no match.
    ("home_path", "[HOME]", re.compile(r"(?:(?<![\w/\\])|(?<=[Ff][Ii][Ll][Ee]://)|(?<=://localhost)|(?<=://file)"
                                       r"|(?<=:\d\d)|(?<=:\d\d\d)|(?<=:\d\d\d\d)|(?<=:\d\d\d\d\d))"
                                       r"((?:" + "/" + r"(?:Users|home)/|[Cc]:\\Users\\)" + OWNER + r")")),
    # A home written as `~<login>/`.
    ("home_path", "[HOME]", re.compile(r"(?<![\w/\\~])(~[A-Za-z][\w.-]*)(?=/)")),
    # The same path as Claude Code encodes it in a project folder name: every `/` and `.` became `-`.
    ("home_path", "[HOME]", re.compile(r"(?<![\w-])(-" + r"(?:Users|home)-[A-Za-z0-9_]+)(?![A-Za-z0-9_])")),
    # The macOS per-user temp folder (`$TMPDIR`, `/var/folders/<2>/<id>`, also under `/private`):
    # its two segments are fixed per user account, so it identifies the machine like a home path.
    # Built from pieces for the same reason as above. Also its encoded project-folder form.
    ("temp_path", "[TMPDIR]", re.compile(r"(?<!\w)((?:/private)?/" + r"var/folders/[A-Za-z0-9_+-]{2}/[A-Za-z0-9_+-]{8,})"
                                         r"(?![A-Za-z0-9_+-])")),
    # Encoding turns a `_` in the first segment into `-` as well, so that segment may hold one.
    ("temp_path", "[TMPDIR]", re.compile(r"(?<![\w-])(-(?:private-)?" + r"var-folders-[A-Za-z0-9_+-]{2}-[A-Za-z0-9_+]{8,})"
                                         r"(?![A-Za-z0-9_+])")),
    ("role_code", "[ROLE]", re.compile(r"\b[A-Z]{1,4}\s*\((?:DE|DA|ITL|BA|PM|QA|SA|SO)\d+\)")),
    ("catalog", "[CATALOG]", re.compile(r"\b(?:prod|uat|dev|test|stg)[-_]?(?:bronze|silver|gold|raw|landing)\b", re.I)),
    # Network shapes: an address, a MAC or a host name tells a public reader about the network
    # and the machines behind it. allowed() clears loopback, the unspecified address, the
    # documentation ranges and a version string. A port is never a finding on its own: after
    # a loopback address it says only that a tool runs with its defaults.
    # Not after a word character or a dot (a longer number, `x1.2.3.4`, `pkg_1.2.3.4`); after a
    # percent escape (`%2F`, `%3D`) it still counts.
    ("ip_address", "[IP]", re.compile(r"(?:(?<=%[0-9A-Fa-f]{2})|(?<![\w.]))(" + IPV4 + r")(?![\w]|\.\d)")),
    # A host name that spells its address with dashes before a dot: a cloud name
    # (`ec2-<a>-<b>-<c>-<d>.`), a provider's reverse-DNS name (`c-<a>-...`, `<a>-<b>-<c>-<d>.static.`).
    # Two more labels must follow, so a file name (`release-<a>-<b>-<c>-<d>.zip`) is no match.
    ("ip_address", "[IP]", re.compile(r"(?<![\w-])(?:[a-z0-9]+-)?(" + IPV4.replace(r"\.", "-") + r")"
                                      r"(?=\.[a-z][a-z0-9-]*\.[a-z])", re.I)),
    # An IPv6 candidate: hex groups and at least two colons; allowed() clears what is not a
    # valid address (a clock time, a MAC) and a short `::` form outside global unicast.
    ("ip_address", "[IP]", re.compile(r"(?<![\w:.])([0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7})(?![\w:])")),
    ("mac_address", "[MAC]", re.compile(r"(?<![\w:-])((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"
                                        r"|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2})(?![\w:-])")),
    # Cisco's dotted form; allowed() clears an all-digit run (a date or a version).
    ("mac_address", "[MAC]", re.compile(r"(?<![\w.])([0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4})(?![\w]|\.\w)")),
    # A name in a private or link-local namespace: mDNS `.local`, a router's `.lan`, `.internal`,
    # `.localdomain`, `.home.arpa` (RFC 8375) and a Tailscale tailnet's `.ts.net`, bare or after
    # a URL's `//`. Not when a word or `(` follows, so `threading.local()` and
    # `settings.local.json` are no match.
    ("host", "[HOST]", re.compile(r"(?:(?<=//)|(?<=%2[Ff])|(?<![\w./%-]))([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                                  r"(?:\.[A-Za-z0-9-]+)*\.(?:local|lan|internal|localdomain|home\.arpa|ts\.net))"
                                  r"(?![\w(-]|\.\w)", re.I)),
]

# Shapes reported by find() only; a copy never rewrites them.
# The work-item prefixes are an explicit list: a generic `[A-Z]{2,6}-\d{4,}` arm fires on
# ISO-8601, UTF-8 and RFC numbers, and a sweep that does that gets muted.
WORK_ITEM = re.compile(r"\b(?:STORY|TASK|BUG|FEATURE|EPIC|DEF|WI)[-_](\d{3,})\b", re.I)
GUID = re.compile(r"(?<![0-9A-Fa-f-])[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}(?![0-9A-Fa-f-])")

# ---------------------------------------------------------------- invisible codepoints
# One table. `smuggle` is the review severity the hidden-character scan has always used:
# "fail" for the attack classes, "warn" for variation selectors (legitimate in emoji),
# None for characters that are only cosmetic. `fold` marks the characters the normalized
# term view drops, so a term split by one of them still matches.
# (first, last, rule, smuggle, fold, why)
CODEPOINTS = (
    (0xE0000, 0xE007F, "tag-smuggling", "fail", False,
     "Unicode TAG plane mirrors ASCII invisibly - the ASCII-smuggling injection vector"),
    (0x202A, 0x202E, "bidi-override", "fail", False,
     "bidirectional override reorders displayed text without reordering bytes (Trojan Source)"),
    (0x2066, 0x2069, "bidi-isolate", "fail", False,
     "bidirectional isolate reorders displayed text without reordering bytes (Trojan Source)"),
    (0x200B, 0x200D, "zero-width", "fail", True,
     "zero-width character renders as nothing and can split or hide keywords"),
    (0x2060, 0x2060, "zero-width", "fail", True,
     "word joiner renders as nothing and can split or hide keywords"),
    (0x2061, 0x2064, "invisible-operator", "fail", False,
     "invisible math operator renders as nothing outside a maths context"),
    (0x180E, 0x180E, "zero-width", "fail", True,
     "Mongolian vowel separator renders as nothing in modern fonts"),
    (0x115F, 0x1160, "zero-width", "fail", False,
     "Hangul filler renders as nothing outside Korean jamo composition"),
    (0x3164, 0x3164, "zero-width", "fail", False,
     "Hangul filler renders as nothing and is a known blank-name abuse character"),
    (0xFEFF, 0xFEFF, "zero-width", "fail", True,
     "zero-width no-break space (BOM) mid-file renders as nothing"),
    (0xFE00, 0xFE0F, "variation-selector", "warn", False,
     "variation selector can carry hidden bytes, but is legitimate in emoji sequences"),
    (0xE0100, 0xE01EF, "variation-selector", "warn", False,
     "variation-selector supplement can carry hidden bytes"),
    (0x00AD, 0x00AD, "soft-hyphen", None, True, "soft hyphen renders as nothing mid-word"),
    (0x034F, 0x034F, "filler", None, False, "combining grapheme joiner renders as nothing"),
    (0x17B4, 0x17B5, "filler", None, False, "Khmer inherent vowel renders as nothing"),
    (0x180B, 0x180D, "mongolian-selector", None, False, "Mongolian free variation selector"),
    (0xFFA0, 0xFFA0, "filler", None, False, "halfwidth Hangul filler renders as blank"),
    (0x2800, 0x2800, "filler", None, False, "blank braille pattern renders as blank"),
    (0x2028, 0x2029, "line-separator", None, False, "Unicode line or paragraph separator"),
)
# Everything else that renders as nothing or as a look-alike space, by category.
CATEGORY_RULES = {"Cf": "format", "Co": "private-use", "Cc": "control"}
PLAIN_WHITESPACE = {"\t", "\n", "\r", " "}
BOM = chr(0xFEFF)
INVISIBLE_ATTACK = frozenset({"tag-smuggling", "bidi-override", "bidi-isolate", "zero-width", "invisible-operator"})
FOLD_CHARS = frozenset(chr(c) for first, last, _r, _s, fold, _w in CODEPOINTS if fold
                       for c in range(first, last + 1))
# Candidates for the per-character check: anything outside printable ASCII and plain whitespace.
_NON_PLAIN = re.compile(r"[^\t\n\r\x20-\x7e]")


def codepoint_rule(ch: str) -> tuple[str, str | None, str] | None:
    """(rule, smuggle severity, why) for a character that renders as nothing or as a
    look-alike space, else None."""
    if ch in PLAIN_WHITESPACE:
        return None
    cp = ord(ch)
    for first, last, rule, smuggle, _fold, why in CODEPOINTS:
        if first <= cp <= last:
            return rule, smuggle, why
    cat = unicodedata.category(ch)
    if cat in CATEGORY_RULES:
        return CATEGORY_RULES[cat], None, f"{cat} character renders as nothing"
    if cat == "Zs":
        return "exotic-space", None, "space character that is not U+0020"
    return None


def hidden_chars(text: str, *, skip_leading_bom: bool = True) -> list[tuple[int, str]]:
    """(offset, rule) for every character the codepoint table classifies. A BOM at offset 0
    is an encoding marker in a file; a writer that blocks all of them passes False."""
    out = []
    for m in _NON_PLAIN.finditer(text):
        ch = m.group(0)
        if skip_leading_bom and ch == BOM and m.start() == 0:
            continue
        found = codepoint_rule(ch)
        if found:
            out.append((m.start(), found[0]))
    return out


def invisible_hits(text: str) -> list[Hit]:
    return [Hit(i, i + 1, "invisible", rule) for i, rule in hidden_chars(text)]


# ---------------------------------------------------------------- the term list


# Set only by an entry script's `--terms-file` flag (take_terms_file), which the tests pass
# and the installed hooks and git hooks never do. No environment variable moves the list:
# a project's settings can set the environment of every hook and tool process.
TERMS_OVERRIDE: Path | None = None


def account_home() -> Path:
    """The account's home folder from the user database, not $HOME. Where there is none
    (Windows, or an account with no usable database entry), it is the folder Path.home()
    reports, which reads the environment; a relative entry never resolves against the
    working folder."""
    getuid = getattr(os, "getuid", None)
    try:
        import pwd
    except ImportError:
        pwd = None
    if pwd is None or getuid is None:
        return Path.home()
    try:
        home = Path(pwd.getpwuid(getuid()).pw_dir)
    except KeyError:
        return Path.home()
    return home if home.is_absolute() else Path.home()


def terms_file() -> Path:
    if TERMS_OVERRIDE is not None:
        return Path(TERMS_OVERRIDE)
    return account_home() / ".claude" / "private" / "identifier-terms.txt"


def take_terms_file(argv: list[str]) -> list[str]:
    """When argv starts with `--terms-file PATH`, point terms_file() at PATH and return the
    rest. For tests only. Only the leading position counts, so arguments a caller passes
    through after the mode (git's own hook arguments, say) can never set it."""
    global TERMS_OVERRIDE
    if len(argv) >= 2 and argv[0] == "--terms-file":
        TERMS_OVERRIDE = Path(argv[1])
        return argv[2:]
    return argv


def read_term_file(path: Path) -> set[str]:
    """One term per line; a line that is `#` or starts with `# ` is a comment, `#tag` is a term."""
    out = set()
    for ln in path.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if s and not (s == "#" or s.startswith("# ")):
            out.add(s)
    return out


def station_terms_lenient() -> set[str] | None:
    """The station term list, or None when it is missing, unreadable or empty. Callers that
    must refuse without it (sanitize copy) use sanitize.station_terms instead."""
    try:
        terms = read_term_file(terms_file())
    except (OSError, UnicodeDecodeError):
        return None
    return terms or None


# This machine's own names. A machine is often named with a common word, so the host class
# matches them only where a host goes: after `@`, `//`, `ssh `, `Host ` or `HostName `, or
# before `:<port>` or `.local`. Tests set MACHINE_NAMES_OVERRIDE.
MACHINE_NAMES_OVERRIDE: frozenset[str] | None = None
SCUTIL = "/usr/sbin/scutil"
HOST_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def machine_names() -> frozenset[str]:
    return MACHINE_NAMES_OVERRIDE if MACHINE_NAMES_OVERRIDE is not None else _probed_machine_names()


@functools.lru_cache(maxsize=1)
def _probed_machine_names() -> frozenset[str]:
    """The host name's first label, and on macOS the Bonjour name and the computer name, read
    once per process. A name that cannot be read is said on stderr; the others still count. A
    computer name that is not a host label (macOS's default "Name's Mac") is skipped: the
    Bonjour name is its host-label form. With no name at all, stderr says the check is off."""
    found = []
    try:
        found.append(socket.gethostname().split(".")[0])
    except OSError as exc:
        print(f"sanitize: could not read the host name ({type(exc).__name__})", file=sys.stderr)
    if sys.platform == "darwin" and os.path.exists(SCUTIL):
        for key in ("LocalHostName", "ComputerName"):
            try:
                proc = subprocess.run([SCUTIL, "--get", key], capture_output=True, encoding="utf-8",
                                      errors="replace", timeout=2)
                why = None if proc.returncode == 0 else f"exit {proc.returncode}"
            except (OSError, subprocess.SubprocessError) as exc:
                proc, why = None, type(exc).__name__
            if why:
                print(f"sanitize: could not read the machine's {key} ({why}); "
                      "the host check uses its other names", file=sys.stderr)
                continue
            found.append(proc.stdout.strip())
    names = frozenset(n.lower() for n in found if HOST_LABEL.fullmatch(n) and n.lower() != "localhost")
    if not names:
        print("sanitize: no usable machine name was found, so the check for this machine's own "
              "name is off; the other network shapes still apply", file=sys.stderr)
    return names


@functools.lru_cache(maxsize=4)
def machine_host_pattern(names: frozenset[str]) -> re.Pattern | None:
    """Where a host goes: `user@`, `//`; after a `host`, `hostname` or `proxyjump` key in any
    case, quoted or not, with `:`, `=` or a space (`Host atlas`, `HOSTNAME=atlas`,
    `{"host": "atlas"}`, `--host atlas`); after `ssh` with options; or before `:<port>`, a
    single `:/` or `:~` (scp, rsync) or `.local`. A bare `@name` (a decorator, an npm scope)
    and `name://` (a URL scheme) are not host positions. Every repeat is bounded."""
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(r"(?:(?<=\w@)|(?<=//))(" + alts + r")(?![\w-])"
                      r"|(?<![\w.-])(" + alts + r")(?=:\d{1,5}(?!\d)|:/(?!/)|:~|\.local\b)"
                      r"|\bssh\s+(?:(?:-[A-Za-z-]\S*)(?:\s+[^\s-]\S*)?\s+){0,8}(?:[\w.-]+@)?(" + alts + r")(?![\w-])"
                      r"|\b(?:\w{0,40}_)?(?:host(?:_?name)?|proxyjump)[\"']?(?:\s{1,3}|\s{0,3}[:=]\s{0,3})[\"']?"
                      r"(" + alts + r")(?![\w-])", re.I)


def machine_host_hits(text: str) -> list[Hit]:
    pattern = machine_host_pattern(machine_names())
    if pattern is None:
        return []
    out = []
    for m in pattern.finditer(text):
        g = next(i for i in (1, 2, 3, 4) if m.group(i) is not None)   # one branch always matched
        out.append(Hit(m.start(g), m.end(g), "host", "machine"))
    return out


SHORT_TERM = 4   # below this length a term matches as typed only; the normalized view skips it already


def term_pattern(term: str) -> re.Pattern:
    """A single-case term matches any case, a mixed-case term matches as typed, and the
    edges are 'no word character on either side' so a symbol-edged term still matches
    whole. A term shorter than SHORT_TERM matches as typed whatever its case: an all-caps
    two-letter term under the any-case rule is the common word it spells."""
    short = len(term) < SHORT_TERM
    flags = re.I if (not short and (term == term.upper() or term == term.lower())) else 0
    return re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", flags)


def raw_term_hit(text: str, terms) -> bool:
    return any(term_pattern(t).search(text) for t in terms)


def term_spans(text: str, terms) -> list[tuple[int, int, str]]:
    """(start, end, view) for every term hit, views "raw", "normalized" and "encoded", all
    computed on the same original text. Where spans overlap the longest wins, and at equal
    length the raw view, so the result is deterministic and one placeholder never hides a
    hit another view would have found."""
    if not terms:
        return []
    import normalize as nz   # imported here: normalize reads FOLD_CHARS from this module
    raw: list[tuple[int, int]] = []
    for term in terms:
        raw += [(m.start(), m.end()) for m in term_pattern(term).finditer(text)]
    normalized = nz.normalized_hits(text, terms)
    encoded = nz.encoded_hits(text, lambda decoded: raw_term_hit(decoded, terms)
                              or bool(nz.normalized_hits(decoded, terms)))
    candidates = ([(s, e, 0, "raw") for s, e in nz.merge_spans(raw)]
                  + [(s, e, 1, "normalized") for s, e in normalized]
                  + [(s, e, 2, "encoded") for s, e in encoded])
    candidates.sort(key=lambda c: (-(c[1] - c[0]), c[0], c[2]))
    taken: list[tuple[int, int, str]] = []
    for s, e, _, view in candidates:
        if any(s < te and ts < e for ts, te, _ in taken):
            continue
        taken.append((s, e, view))
    return taken


# Project subjects from a repo's own PROJECTS/ folders, so a new project needs no edit.
# Only engagement-shaped folders count: one with a vault suffix whose head is not a
# generic stand-in.
PROJECT_SUFFIXES = ("-okf", "-enrich", "-staging", "-prev")
PLACEHOLDER_WORDS = frozenset({
    "poc", "alias", "project", "vault", "name", "out", "x", "y", "v", "id",
    "acme", "test", "example", "sample", "foo", "bar", "contoso", "client",
    "certs", "drafts", "shared", "common", "archive", "templates",
})


def project_aliases(repo: Path | None) -> set[str]:
    found: set[str] = set()
    if repo is None:
        return found
    try:
        base = Path(repo) / "PROJECTS"
        if not base.is_dir():
            return found
        for child in base.iterdir():
            if not child.is_dir() or not any(s in child.name.lower() for s in PROJECT_SUFFIXES):
                continue
            head = re.split(r"[-_]", child.name, maxsplit=1)[0]
            if len(head) >= 2 and not head.isdigit() and head.lower() not in PLACEHOLDER_WORDS:
                found.add(head)
    except OSError:
        pass
    return found


# ---------------------------------------------------------------- allowances
# Each one clears a finding of the class it names, judged on that finding's own text,
# and never rewrites the text before detection: a term inside an allowed address is
# still a term.

# RFC 2606 and RFC 6761 names. `.local` is not one: it is an internal corporate namespace.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org", "example", "test", "invalid",
                    "localhost")
# GitHub's noreply domain carries the account's handle (`<id>+<handle>@`), so only a generic
# owner passes there.
NOREPLY_DOMAIN = "users.noreply.github.com"
GENERIC_OWNERS = frozenset({
    "me", "you", "user", "username", "name", "someone", "example", "test",
    "alice", "bob", "foo", "bar", "runner", "your-name", "yourname", "owner",
})
# Plus system folders and the stock users of common container and CI images.
PLACEHOLDER_OWNERS = GENERIC_OWNERS | {
    "shared", "guest", "node", "ubuntu", "app", "vscode", "codespace", "circleci", "ec2-user",
    "jovyan", "gitpod", "linuxbrew",
}
# A redaction marker, an all-x placeholder, or one of this engine's own placeholders.
SECRET_PLACEHOLDER = re.compile(r"\{redacted[-_][A-Za-z0-9_-]+\}|(?:[A-Za-z]{1,12}_)*[xX*]{4,}|\[[A-Z]+\]")
# Values no one issues as a credential: what a fixture or a compose file writes as the
# password of a local database URL or a documentation example.
SECRET_STANDINS = frozenset({"pw", "pass", "password", "secret", "changeme", "example", "test",
                             "dummy", "app", "postgres", "root", "admin", "user"})
# Values a document writes where a password goes: an upper-case shell or template variable,
# a lower-case named slot, or a format directive. Only those shapes: a real password may
# start with `$` or sit in brackets. The `$` form clears capitals and digits (`$VAR2`), so a
# value such as `$K9X2Q7ZP4` passes as a variable name; the bracket forms hold lower case only.
SECRET_SLOT = re.compile(r"\$\{[A-Z_][A-Z0-9_]*\}|\$[A-Z_][A-Z0-9_]*|<[a-z][a-z _-]*>|\{[a-z_]+\}|%[sd]")
# Vendors' published documentation keys, exact, joined so this file holds neither shape.
DOC_VALUES = frozenset({"AK" + "IAIOSFODNN7" + "EXAMPLE",
                        "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCY" + "EXAMPLEKEY"})
# After a credential flag and a space, a word of letters ending in one `:`, `,`, `;` or `.` is
# prose about the flag (`Invalid --api-key format: ...`), not its value. `=` or a quote after
# the flag means a value, and `!` or `?` end passwords, so those stay secrets; so does a bare
# word, or one holding a digit: a password can be a plain word.
FLAG_BEFORE = re.compile(r"--?(?:password|passwd|pwd|token|secret|api[-_]?key)\s+$", re.I)
PROSE_WORD = re.compile(r"[A-Za-z]+[:,;.]")
FICTIONAL_PHONE = re.compile(r"555[-. ]?01\d\d$")
# Addresses that say nothing about a network: the documentation ranges (RFC 5737, RFC 3849),
# and the public resolvers a network guide names.
DOC_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"))
PUBLIC_RESOLVERS = frozenset({"1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "149.112.112.112",
                              "208.67.222.222", "208.67.220.220", "2606:4700:4700::1111", "2001:4860:4860::8888"})
# Private-use ranges (RFC 1918, RFC 4193) and IPv4 link-local: millions of networks use the
# same addresses, so one says little on its own; reported as `private_ip`, a warning.
PRIVATE_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7"))
# Tailscale's ranges: each address names one node of one tailnet, so it stays `ip_address`
# (a block) though its IPv6 range sits inside fc00::/7.
TAILNET_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("100.64.0.0/10", "fd7a:115c:a1e0::/48"))
# Fixed, vendor-defined endpoints, the same on every machine: the cloud instance-metadata
# address over IPv4 and IPv6, and Tailscale's resolver.
WELL_KNOWN_ENDPOINTS = frozenset({"169.254.169.254", "fd00:ec2::254", "100.100.100.100"})
# The well-known private and special-purpose blocks, written as networks: naming one is a fact
# about the protocol, not about a network.
WELL_KNOWN_BLOCKS = frozenset({"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16",
                               "127.0.0.0/8", "0.0.0.0/8", "224.0.0.0/4", "240.0.0.0/4", "fc00::/7",
                               "fd7a:115c:a1e0::/48", "2000::/3", "fe80::/10",
                               # IPv6 blocks that carry an IPv4 address in their low 32 bits:
                               # IPv4-compatible, IPv4-translated (RFC 2765), NAT64 (RFC 6052)
                               "::/96", "::ffff:0:0:0/96", "64:ff9b::/96"})
# Only `v` or the word `version` marks a version string; anything wider would let an address through.
VERSION_BEFORE = re.compile(r"(?:\bv|\bversion\s?)$", re.I)
# A document cites a section or figure four levels deep (`Figure 6.5.4.2.A`, `section 6.2.3.2`, `§6.5.4.2`).
CITATION_BEFORE = re.compile(r"(?:\bfig(?:ure)?\.?[ \t]|\bsection[ \t]|§)$", re.I)
# A requirements or constraints line pins a four-part version (a cuda wheel pinned with `==` and four
# numbers): a package name (with extras) at the line's start, then a PEP 440 comparison with no space,
# then the dotted quad, then the line's end, an environment marker (`;`) or a comment. A shell test
# (`[[ $IP == <address> ]]`) or a comparison in code has no package name at the line's start, so it
# stays an address.
REQUIREMENT_PIN = re.compile(r"^\s*[A-Za-z0-9][\w.-]*(?:\[[^\]\n]*\])?\s*(?:===?|~=|>=|<=|!=)$")
PIN_AFTER = re.compile(r"\s*(?:[;#,]|$)")
GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")
CIDR_AFTER = re.compile(r"/(\d{1,3})(?!\d)")
# RFC 7042's documentation block for MAC addresses.
DOC_MAC_PREFIX = "00005e0053"
# Generic names in a private namespace: placeholders, a service's role, or a device default.
# They name a kind of machine, not one machine.
GENERIC_HOSTS = frozenset({
    "host", "hostname", "myhost", "my-host", "your-host", "yourhost", "example", "machine", "mymac", "my-mac",
    "your-mac", "server", "myserver", "my-server", "router", "nas", "printer", "raspberrypi", "homeassistant",
    "foo", "bar", "test", "device", "my-device", "box", "corp", "db", "cache", "api", "app", "web", "pypi",
    "registry", "git", "proxy", "vault", "mail", "auth", "guarded", "service", "metadata", "google",
})
# The private namespaces the host shape matches, longest first so `.home.arpa` wins.
PRIVATE_HOST_SUFFIXES = (".localdomain", ".home.arpa", ".internal", ".ts.net", ".local", ".lan")
# Suffixes a vendor defines for its own names: Docker's `*.docker.internal`, Kubernetes' cluster DNS.
VENDOR_HOST_SUFFIXES = (".docker.internal", ".cluster.local")


def synthetic(digits: str) -> bool:
    """True for a run no tracker would issue: every digit the same, a consecutive
    ascending or descending run, or a zero-padded counter under three digits.
    Hex digits count too, for a GUID's."""
    if len(set(digits.lower())) == 1:
        return True
    stripped = digits.lstrip("0")
    if stripped != digits and len(stripped) <= 2:
        return True
    seq = [int(c, 16) for c in digits]
    steps = {b - a for a, b in zip(seq, seq[1:])}
    return steps in ({1}, {-1})


SNAKE_WORD = re.compile(r"[a-z]+(?:_[a-z]+)+")
DB_CLIENT = re.compile(r"\b(?:mysql|mysqldump|mysqladmin|mysqlimport|mysqlcheck|mariadb)\b|(?<!\S)-u\S*")


@functools.lru_cache(maxsize=256)
def _line_runs_db_client(text: str, line_start: int) -> bool:
    """Whether the line starting at line_start runs a database client. Cached per text and
    line, so a line with many `-p<word>` hits is scanned once, not once per hit (a str caches
    its own hash, so the key costs nothing after the first call)."""
    line_end = text.find("\n", line_start)
    return bool(DB_CLIENT.search(text, line_start, line_end if line_end != -1 else len(text)))


DASHED_IPV4 = re.compile(r"\d{1,3}(?:-\d{1,3}){3}")


def as_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a match names, a cloud host name's dashed form included, or None."""
    if DASHED_IPV4.fullmatch(value):
        value = value.replace("-", ".")
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def cited(value: str, text: str, start: int, end: int) -> bool:
    """A section or figure number: four small dotted numbers (each under 20) after a citation word
    and a space, or the section sign, with no port or prefix after it. A private or IPv6 address
    never reads as one."""
    parts = value.split(".")
    return (len(parts) == 4 and all(p.isdigit() and int(p) < 20 for p in parts)
            and not ipaddress.ip_address(value).is_private
            and not re.match(r"[:/]\d", text[end:end + 2])
            and bool(CITATION_BEFORE.search(text[max(0, start - 9):start])))


def _address_allowed(value: str, text: str, start: int, end: int) -> bool:
    """True for a match that is not an address worth hiding: not a valid address at all (a
    clock time, a MAC read as IPv6), a version string (`v1.2.3.4`, `version 10.0.0.1`), a section or figure number, a short
    `::` form outside global unicast (more often code; `fe80::1` too), loopback, unspecified,
    multicast, a documentation address, a public resolver, a fixed vendor endpoint, a netmask,
    or a well-known block named as a network. A full link-local IPv6 address is kept: its
    interface id is often built from the MAC."""
    if VERSION_BEFORE.search(text[max(0, start - 9):start]) or cited(value, text, start, end):
        return True
    line_start = text.rfind("\n", 0, start) + 1
    if ("." in value and ":" not in value and REQUIREMENT_PIN.match(text[line_start:start])
            and PIN_AFTER.match(text, end)):
        return True
    addr = as_address(value)
    if addr is None:
        return True
    if (addr.version == 6 and "::" in value and sum(1 for g in value.split(":") if g) < 3
            and addr not in GLOBAL_UNICAST):
        return True
    cidr = CIDR_AFTER.match(text, end)
    if cidr and f"{value}/{cidr.group(1)}" in WELL_KNOWN_BLOCKS:
        return True
    if addr.version == 4 and (value.startswith("255.") or addr in ipaddress.ip_network("0.0.0.0/8")):
        return True   # a netmask, or "this network": never a host, and the shape a four-part version takes
    return (addr.is_loopback or addr.is_unspecified or addr.is_multicast or str(addr) in PUBLIC_RESOLVERS
            or str(addr) in WELL_KNOWN_ENDPOINTS
            or any(addr in n for n in DOC_NETWORKS if n.version == addr.version))


def allowed(hit: Hit, text: str) -> bool:
    value = text[hit.start:hit.end]
    if hit.rule == "encoded":
        # judged already, on the decoded text (live_search); the raw run is not the value
        return False
    if hit.cls == "email":
        owner, _, domain = value.rpartition("@")
        domain = domain.lower().rstrip(".")
        if domain == NOREPLY_DOMAIN:
            return owner.split("+", 1)[-1].lower() in GENERIC_OWNERS | {"noreply"}
        return any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS)
    if hit.cls == "home_path":
        # a one-letter owner is a placeholder; two letters can be a real login
        if value.startswith("-"):
            # An encoded project folder name (`-Users-<owner>-...`) lost its `/` and `.`, so the
            # owner seen is only the login's first `-` part: `app-smith` reads as `app`. Clear it
            # only with a one-letter or generic stand-in, never a system or container user.
            owner = value.split("-", 2)[-1]
            return len(owner) == 1 or owner.lower() in GENERIC_OWNERS
        owner = value[1:] if value.startswith("~") else re.split(r"[/\\]", value)[-1]
        # a template owner (`<name>`, `$USER`) never matches the pattern; `...` is an elision
        return len(owner) == 1 or owner.lower() in PLACEHOLDER_OWNERS or set(owner) <= {"."}
    if hit.cls == "temp_path":
        # a stand-in: every character of both per-user segments is an x
        segments = (value.split("-") if value.startswith("-") else value.split("/"))[-2:]
        return all(set(s.lower()) <= {"x"} for s in segments)
    if hit.cls == "phone":
        return bool(FICTIONAL_PHONE.search(re.sub(r"[^\d. -]", "", value).strip()))
    if hit.cls == "ip_address":
        return _address_allowed(value, text, hit.start, hit.end)
    if hit.cls == "mac_address":
        digits = re.sub(r"[:.-]", "", value).lower()
        # an all-digit dotted run is a date or a version, not Cisco's MAC form
        # a dotted run of all digits (a date, a version) or all letters (`dead.beef.cafe`) is
        # not Cisco's MAC form
        dotted_word = "." in value and (digits.isdigit() or digits.isalpha())
        return synthetic(digits) or digits.startswith(DOC_MAC_PREFIX) or dotted_word
    if hit.cls == "host":
        if hit.rule == "machine":
            return False
        name = value.lower()
        if name.endswith(VENDOR_HOST_SUFFIXES):
            return True
        if name.endswith(".ts.net"):
            return False   # the label before it names the tailnet
        suffix = next((s for s in PRIVATE_HOST_SUFFIXES if name.endswith(s)), None)
        if suffix is None:
            return False   # not the shape this branch reads: keep the finding, never raise
        # every label generic: `db.internal` passes, `<machine>.corp.internal` does not
        return all(label in GENERIC_HOSTS for label in name[:-len(suffix)].split("."))
    if hit.cls == "secret":
        if text[max(0, hit.start - 2):hit.start] == "-p" and SNAKE_WORD.fullmatch(value):
            # `-points_all` in prose about code is a negated identifier; the same shape on a
            # line that runs a database client is still a glued password
            if not _line_runs_db_client(text, text.rfind("\n", 0, hit.start) + 1):
                return True
        if PROSE_WORD.fullmatch(value) and FLAG_BEFORE.search(text[max(0, hit.start - 40):hit.start]):
            return True
        return (bool(SECRET_PLACEHOLDER.fullmatch(value)) or value.lower() in SECRET_STANDINS
                or bool(SECRET_SLOT.fullmatch(value)) or value in DOC_VALUES)
    if hit.cls == "work_item":
        m = WORK_ITEM.fullmatch(value)
        return bool(m and synthetic(m.group(1)))
    if hit.cls == "guid":
        # a stand-in such as 00000000-0000-4000-8000-000000000001: skip the version
        # and variant digits, which a fixture writer sets to make the GUID valid
        hexdigits = value.replace("-", "")
        if hexdigits not in (hexdigits.lower(), hexdigits.upper()):
            return False   # mixed case could carry data past the same-digit check
        return synthetic(hexdigits[:12] + hexdigits[13:16] + hexdigits[17:])
    return False


# ---------------------------------------------------------------- finding


def _key_header_hits(text: str, secret_spans: list[tuple[int, int]]) -> list[Hit]:
    out = []
    for m in KEY_HEADER.finditer(text):
        if any(s <= m.start() < e for s, e in secret_spans):
            continue   # inside a whole PEM block, already a secret
        body, examined = False, 0
        line_end = text.find("\n", m.end())
        rest = text[line_end + 1:].splitlines() if line_end != -1 else []
        for nxt in rest:
            if PEM_FILLER.match(nxt):
                continue
            examined += 1
            body = bool(KEY_BODY.match(nxt.strip()))
            if body or examined >= KEY_LOOKAHEAD:
                break
        out.append(Hit(m.start(), m.end(), "secret" if body else "key_header",
                       "key-material" if body else "bare-header"))
    return out


def kept(cls: str, m: re.Match) -> bool:
    """True when a match of a class's pattern is a stand-in that allowed() clears. Every mode
    (find, scrub, verify, mask) asks this one function, so a value one mode passes no other
    mode masks or refuses. The span judged is group 1 when the pattern has one."""
    s, e = (m.start(1), m.end(1)) if m.lastindex else (m.start(), m.end())
    return allowed(Hit(s, e, cls, "shape"), m.string)


def live_search(cls: str, regex: re.Pattern, text: str) -> bool:
    """True when text holds a match of regex that allowed() does not clear."""
    return any(not kept(cls, m) for m in regex.finditer(text))


def live_count(cls: str, regex: re.Pattern, text: str) -> int:
    """How many matches of regex in text allowed() does not clear."""
    return sum(1 for m in regex.finditer(text) if not kept(cls, m))


def find(text: str, terms=None, *, allow: bool = True) -> list[Hit]:
    """Every detector over text. terms is a set of term-list entries, or None to skip the
    term class. Allowances are applied unless allow is False."""
    if not isinstance(text, str) or not text:
        return []
    import normalize as nz
    hits: list[Hit] = []
    secret_spans: list[tuple[int, int]] = []
    for regex in SECRET_PATTERNS:
        for m in regex.finditer(text):
            s, e = (m.start(1), m.end(1)) if m.lastindex else (m.start(), m.end())
            secret_spans.append((m.start(), m.end()))
            hits.append(Hit(s, e, "secret", "shape"))
    hits += _key_header_hits(text, secret_spans)
    for cls, _placeholder, regex in CUSTOM_CHECKS:
        for m in regex.finditer(text):
            s, e = (m.start(1), m.end(1)) if m.lastindex else (m.start(), m.end())
            hits.append(Hit(s, e, cls, "shape"))
    hits += machine_host_hits(text)
    for m in WORK_ITEM.finditer(text):
        hits.append(Hit(m.start(), m.end(), "work_item", "shape"))
    for m in GUID.finditer(text):
        hits.append(Hit(m.start(), m.end(), "guid", "shape"))
    # an encoded run whose decoded text holds a secret or a personal shape
    for s, e, decoded in nz.encoded_runs(text):
        if any(live_search("secret", regex, decoded) for regex in SECRET_PATTERNS):
            hits.append(Hit(s, e, "secret", "encoded"))
            continue
        for cls, _placeholder, regex in CUSTOM_CHECKS:
            if live_search(cls, regex, decoded):
                hits.append(Hit(s, e, cls, "encoded"))
                break
    hits += [Hit(s, e, "term", view) for s, e, view in term_spans(text, terms or ())]
    hits += invisible_hits(text)
    if allow:
        hits = [h for h in hits if not allowed(h, text)]
    hits = [Hit(h.start, h.end, "private_ip", h.rule) if h.cls == "ip_address" and private_address(text[h.start:h.end])
            else h for h in hits]
    return sorted(set(hits), key=lambda h: (h.start, h.end, h.cls))


def private_address(value: str) -> bool:
    """In a private-use range and not one of Tailscale's, which name a node."""
    addr = as_address(value)
    if addr is None or any(addr in n for n in TAILNET_NETWORKS if n.version == addr.version):
        return False
    return any(addr in n for n in PRIVATE_NETWORKS if n.version == addr.version)


# ---------------------------------------------------------------- commit messages
# A commit message is permanent, searchable and never scrubbed. One that names what was
# removed is a signpost: it gives the category, the files and the date window. DISCLOSURE
# is the message describing sensitivity instead of the change.

DISCLOSURE = re.compile(
    r"\b("
    r"de-?identif\w*|anonymi[sz]\w*|pseudonymi[sz]\w*|"
    r"identifiers?\s+(removed|stripped|cleared|out)|"
    r"(private|client|project)\s+(alias|aliases|identifiers?|names?|data)|"
    r"real\s+(incident|incidents|names?|people|dates?)|"
    r"person(al)?\s+(initials|identifiers?)|work-?item\s+identifiers?"
    r")\b",
    re.I,
)
# Verbs that are also ordinary engineering vocabulary. They count unless the message uses
# them in a listed harmless collocation, so an unlisted subject fails closed.
DISCLOSURE_VERB = re.compile(
    r"\b(scrub(bed|bing|s)?|saniti[sz](e|es|ed|er|ers|ing|ation)|redact(s|ed|ing|ion)?|"
    r"leak(ed|ing|s|age)?|expos(e|es|ed|ure|ing)|mask(ed|ing|s)?)\b",
    re.I,
)
HARMLESS_USE = re.compile(
    r"\b(memory|connection|resource|handle|fd|file[- ]descriptor|goroutine|thread|socket)"
    r"\s+leak(s|ed|age)?\b|"
    r"\bsaniti[sz]\w*\s+(the\s+)?((user|untrusted)\s+)?(input|inputs|html|sql|args|arguments|"
    r"query|queries)\b|"
    r"\bsaniti[sz]\w*\s+(the\s+)?(user|untrusted)\s+(output|markdown|filename|filenames|"
    r"url|urls|path|paths)\b|"
    r"\bexpos\w*\s+(a\s+|the\s+)?(port|ports|endpoint|endpoints|api|metric|metrics|method|"
    r"methods|function|functions|prop|props|option|options|flag|flags|hook|hooks|"
    r"type|types|interface|interfaces)\b|"
    r"\bscrub\w*\s+(stale\s+)?(the\s+)?(cache|caches|build|builds|artifact|artifacts|tmp|temp)\b|"
    r"\b(bit|subnet|net|affinity|signal)\s*mask(s|ed|ing)?\b|\bmask\s+(bits?|the\s+cursor)\b|"
    # CodeQL rule names and query ids, e.g. "Incomplete URL substring sanitization".
    r"\bincomplete[\s-]+(url[\s-]+substring|multi[\s-]?character|html[\s-]+attribute)"
    r"[\s-]+saniti[sz]ation\b|"
    # The skill named sanitize, as a proper noun: a subject prefix, the spec file, a
    # backticked name, its script's file name, or "the sanitize skill" (user ruling 2026-10-09).
    r"(?:^|\n)\s*saniti[sz]e:|`saniti[sz]e`|\bSPEC-SANITIZE\b|\bsaniti[sz]e\.py\b|"
    r"\b(the\s+)?saniti[sz]e\s+(skill|spec|engine|command|gate)\b",
    re.I,
)
PROJECT_FOLDER = re.compile(r"(?:PROJECTS/)?[\w]+[-_](?:OKF|ENRICH|STAGING|PREV)\b")
MESSAGE_CLASSES = ("role_code", "catalog", "term", "secret", "ip_address", "private_ip",
                   "mac_address", "host")


def find_message(text: str, terms=None) -> list[Hit]:
    """The commit-message rules: DISCLOSURE (class `disclosure`), then the identifier
    shapes, work items, project folder names, terms and secrets. A harmless collocation
    exempts only the verb inside it, so a second subject elsewhere still counts."""
    if not isinstance(text, str) or not text.strip():
        return []
    hits = [Hit(m.start(), m.end(), "disclosure", "phrase") for m in DISCLOSURE.finditer(text)]
    safe = [m.span() for m in HARMLESS_USE.finditer(text)]
    hits += [Hit(m.start(), m.end(), "disclosure", "verb") for m in DISCLOSURE_VERB.finditer(text)
             if not any(a <= m.start() < b for a, b in safe)]
    hits += [Hit(m.start(), m.end(), "project_folder", "shape") for m in PROJECT_FOLDER.finditer(text)]
    hits += [h for h in find(text, terms) if h.cls in MESSAGE_CLASSES]
    return sorted(set(hits), key=lambda h: (h.start, h.end, h.cls))


# ---------------------------------------------------------------- severity tables
# A board ID (STORY-, FEATURE-, WI- and the like) is in no table: it is not sensitive, and PR
# bodies and commit messages need it (user ruling, 2026-12-14). The detector stays for callers
# that ask for the shape by name.
# One detector set, one table per consumer. A class missing from a table is not reported
# by that consumer. Invisible characters are judged by rule: the attack rules block, the
# variation selectors warn, and the cosmetic rules follow the consumer's "other" entry.

# Paths that legitimately hold project identifiers: a project workspace, working state,
# drafts and the archive. A term there is a warning in the review sweep, not a failure.
PROJECT_PATHS = ("/PROJECTS/", "/_PROJECTS/", "/tasks/", "/DRAFTS/", "/__archive/")
# Repo-root working folders. Working notes get pushed, and some repos that track them are
# public, so a term or a network shape here warns loudly until PRIVATE_ROOT_BLOCK_FROM and then
# blocks like anywhere else (user ruling, 2026-12-04: "a bigger warn now, then a 7 day
# deadline"). The gate also reads a file moved out of one whole, because older content there
# may predate the ruling.
PRIVATE_ROOTS = ("tasks/",)
PRIVATE_ROOT_CLASSES = ("term", "ip_address", "mac_address", "host")
PRIVATE_ROOT_BLOCK_FROM = datetime.date(2026, 12, 11)


def under_deadline(hit: Hit, path: str | None) -> bool:
    """A gate finding that the working-folder deadline governs."""
    return (path is not None and hit.cls in PRIVATE_ROOT_CLASSES
            and str(path).replace(os.sep, "/").startswith(PRIVATE_ROOTS))

TIERS = {
    "gate": {
        "secret": BLOCK, "disclosure": BLOCK, "home_path": BLOCK, "temp_path": BLOCK,
        "term": BLOCK, "email": WARN, "phone": WARN, "key_header": WARN,
        "role_code": WARN, "catalog": WARN, "guid": WARN, "project_folder": WARN,
        "ip_address": BLOCK, "mac_address": BLOCK, "host": BLOCK, "private_ip": WARN,
        "invisible-attack": BLOCK, "invisible-selector": WARN, "invisible-other": WARN,
    },
    # The last check before a copy goes public: whole files, the classes that name a person,
    # a machine, a network or a project. Secrets are the commit gate's; their fixtures are published.
    "publish": {
        "term": BLOCK, "home_path": BLOCK, "temp_path": BLOCK, "invisible-attack": BLOCK,
        "ip_address": BLOCK, "mac_address": BLOCK, "host": BLOCK,
    },
    "review": {
        "secret": BLOCK, "term": BLOCK, "home_path": BLOCK, "temp_path": BLOCK, "email": BLOCK,
        "ip_address": BLOCK, "mac_address": BLOCK, "host": BLOCK, "private_ip": WARN,
        "key_header": WARN, "role_code": WARN, "catalog": WARN,
        "invisible-attack": BLOCK, "invisible-selector": WARN,
    },
    # agent-mail stays on this machine, between agents that already know its network, so the
    # network classes are not reported here. Revisit if mail ever leaves the machine.
    "mail": {
        "secret": BLOCK, "term": BLOCK, "email": BLOCK, "phone": BLOCK, "key_header": BLOCK,
        "role_code": BLOCK, "catalog": BLOCK,
        "invisible-attack": BLOCK,
    },
}


def tier_key(hit: Hit) -> str:
    if hit.cls != "invisible":
        return hit.cls
    if hit.rule in INVISIBLE_ATTACK:
        return "invisible-attack"
    return "invisible-selector" if hit.rule == "variation-selector" else "invisible-other"


def severity(consumer: str, hit: Hit, path: str | None = None,
             today: datetime.date | None = None) -> str | None:
    """block, warn or None (not reported) for one hit in one consumer. `today` is for tests."""
    level = TIERS[consumer].get(tier_key(hit))
    if consumer == "gate" and under_deadline(hit, path):
        if (today or datetime.datetime.now(datetime.timezone.utc).date()) < PRIVATE_ROOT_BLOCK_FROM:
            return WARN
    if consumer == "review" and hit.cls == "term" and path is not None:
        normalized = "/" + str(path).replace(os.sep, "/").lstrip("/")
        if any(marker in normalized for marker in PROJECT_PATHS):
            return WARN
    return level


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1
