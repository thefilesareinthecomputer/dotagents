# The access-control standard

What every rule that allows, asks or refuses access follows, whether it is a harness permission setting or a hook. A hook also follows the hook standard (`skills/tool-design/references/hook/standard.md`), and both follow the shared tooling standard (`tooling.md`). A rule is cited by its id, such as `A2`.

Every hook change and every permission-settings change answers A1 to A7 in its review.

## A1. What is protected, and why

1. Each protected thing is named once, with the reason it is protected: secret values, the station's private data, the gates' own machinery (hooks, git hooks, settings), and actions the user would not get back.
2. A station's private paths live in a gitignored list on that station, never in committed settings or code.

## A2. Native first

1. A rule the harness's permission settings can express goes in the settings: a file tool on a path, a command by its program and leading words, a fetch by its domain.
2. A hook is for what the settings cannot express: the paths inside a shell command's arguments, content, rates, the caller (a subagent or the main session), state, and a refusal that must name its remedy.
3. A hook that covers ground a setting also covers says which gap it closes, with a probe the setting passes and the hook refuses. Without one, the hook retires.
4. An OS-level sandbox, where the harness has one, is the boundary; settings and hooks steer an honest agent. A rule says which of the two it is.

## A3. Deny or ask

1. Deny when no honest call needs it: reading secret values, stepping around a gate, editing what a script installs.
2. Ask when the user may say yes: a change to the harness config, a push, a destructive delete that may be meant.
3. Where no one can answer (a headless run), an ask is a deny.

## A4. Fail closed

1. A rule that cannot be read, a payload that cannot be parsed and a crash in the check all refuse, and say so (T1.1).
2. A command the reader cannot classify is read as the most dangerous thing it could be.

## A5. Use, not mention

1. A rule matches what a call operates on (a file read, written or run, a host fetched), never text that only names it: a commit message, a search pattern, a document being written.
2. Each refused case has a passing mention beside it in the tests.

## A6. One rule, one place

1. The same protection is not held twice with different edges. Where a setting and a hook both cover a path, their edges agree: what one passes as the remedy, the other passes too (T4.4).
2. A permission rule sits in the narrowest scope that holds it, and no scope holds a rule another scope overrides: an allow under a broader ask or deny never applies, and is removed.
3. A path pattern says its anchor: `~/` for the home folder, `//` for the file-system root. A pattern with no prefix is relative to the session's folder, and one with a single `/` to the settings file's.

## A7. Proven before it is relied on

1. A new or changed rule carries adversarial probes as refusal tests, run against the installed version too, and a corpus of real calls for over-blocks.
2. A guard is installed only after its security review passes, and its decisions are read after its first day of real use.
