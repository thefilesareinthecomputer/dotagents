#!/usr/bin/env bash
# Claude Code status line - two lines, with a build's step list above them while one is in progress.
# Above:  the `build` skill's step list for the repo's build in progress (slices.py show), when the
#         repo holds a ledger in tasks/build/. Otherwise show open session tasks.
#         The seeded settings rerun this script every 3 seconds (statusLine.refreshInterval), besides
#         on session events, so the list and the counts stay current while a session waits.
# Line 1: [model] <cwd> ⎇ <git branch> [+<files not committed>] [↑<commits not pushed>] <effort>
# Line 2: <context bar> <pct>% <used>/<window> ctx · $<cost> · session <5h%> · weekly <7d%> [· monthly <spend%>]
# Input: statusLine JSON on stdin. Schema: https://code.claude.com/docs/en/statusline
# Every segment is optional and drops out when its field is absent (early
# session, no git repo, non-subscriber…). Rate-limit fields only appear after
# the first API response, so they degrade to "--" until then.

input=$(cat)

j() { printf '%s' "$input" | jq -r "$1 // empty"; }

reset=$'\033[0m'
bold=$'\033[1m'
dim=$'\033[2m'
green=$'\033[32m'
yellow=$'\033[33m'
red=$'\033[31m'
c_dir=$'\033[38;5;110m'      # steel blue
c_branch=$'\033[36m'         # cyan
c_effort=$'\033[38;5;244m'   # gray
c_cost=$'\033[38;5;137m'     # muted tan

# ── Line 1: identity ──
model=$(printf '%s' "$input" | jq -r '.model.display_name // .model.id // "?"')
l1="${dim}[${reset}${bold}${model}${reset}${dim}]${reset}"

# Working dir (basename).
cwd=$(j '.workspace.current_dir'); [ -z "$cwd" ] && cwd=$(j '.cwd')
[ -n "$cwd" ] && l1="$l1 ${c_dir}$(basename "$cwd")${reset}"

# Git, from one call (hidden outside a repo): the branch, or the short SHA on a detached HEAD;
# +N for the files not committed, as `git status` lists them, so an untracked folder counts once;
# ↑N for the commits not pushed, and ↑? when the branch has no upstream to compare with. A clean
# tree level with its upstream shows the branch alone.
branch=""; oid=""; dirty=0; ahead=""; git_state=""
if [ -n "$cwd" ] && [ -d "$cwd" ]; then
  git_state=$(git -C "$cwd" --no-optional-locks status --porcelain=v2 --branch 2>/dev/null)
fi
if [ -n "$git_state" ]; then
  while IFS= read -r row; do
    case "$row" in
      "# branch.oid "*)  oid=${row#"# branch.oid "} ;;
      "# branch.head "*) branch=${row#"# branch.head "} ;;
      "# branch.ab "*)   ahead=${row#"# branch.ab +"}; ahead=${ahead%% *} ;;
      "#"*)              ;;
      ?*)                dirty=$((dirty + 1)) ;;
    esac
  done <<< "$git_state"
  if [ "$branch" = "(detached)" ]; then
    branch=${oid:0:7}; ahead=0
  elif [ -z "$ahead" ]; then
    ahead="?"
  fi
  l1="$l1 ${c_branch}⎇ ${branch}${reset}"
  [ "$dirty" -gt 0 ] && l1="$l1 ${yellow}+${dirty}${reset}"
  [ "$ahead" != 0 ] && l1="$l1 ${yellow}↑${ahead}${reset}"
fi

# The build in progress. The repo's top level is the nearest folder, from the working dir up, that
# holds .git; its ledgers are found by a shell glob, so nothing starts when there is no build. With
# several, the one changed last shows and the rest are counted. The list is the build skill's own
# (slices.py show reads the ledger; this script never draws a step itself).
progress=""
if [ -n "$git_state" ]; then
  top=$cwd
  while [ -n "$top" ] && [ ! -e "$top/.git" ]; do top=${top%/*}; done
  newest=""; others=-1
  if [ -n "$top" ]; then
    for f in "$top"/tasks/build/*.json; do
      slug=${f##*/}; slug=${slug%.json}
      case "$slug" in ""|-*|*[!a-z0-9-]*) continue ;; esac   # a ledger is named for its slug
      [ -f "$f" ] || continue
      others=$((others + 1))
      if [ -z "$newest" ] || [ "$f" -nt "$newest" ]; then newest=$f; fi
    done
  fi
  if [ -n "$newest" ]; then
    slug=${newest##*/}; slug=${slug%.json}
    slices=${STATUSLINE_SLICES:-$HOME/.claude/skills/build/scripts/slices.py}
    # Claude Code passes the terminal's width in COLUMNS and cuts a line that comes within four
    # columns of it, so the list is cut four inside. With no usable width the list keeps its default.
    width=()
    case "${COLUMNS:-}" in
      ''|0*|*[!0-9]*|?????*) ;;   # a leading zero would be read as octal below
      *) [ "$COLUMNS" -ge 24 ] && width=(--width $((COLUMNS - 4))) ;;
    esac
    # A list that cannot be drawn is one line naming the command that says why; the two lines below
    # print either way.
    progress=$(python3 "$slices" --repo "$top" show "$slug" --color "${width[@]}" 2>/dev/null) ||
      progress=$(printf 'build %s: the step list cannot be drawn - run: python3 %q --repo %q show %s' \
                        "$slug" "$slices" "$top" "$slug")
    [ "$others" -gt 0 ] && progress="$progress"$'\n'"  ${dim}(+${others} more builds)${reset}"
  fi
fi

# Ordinary work uses the session's native task list when no build is active.
if [ -z "$progress" ]; then
  list=${CLAUDE_CODE_TASK_LIST_ID:-$(j '.session_id')}
  case "$list" in
    ''|*[!a-zA-Z0-9_-]*) ;;
    *)
      tasks="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/tasks/$list"
      if [ -d "$tasks" ] && [ ! -L "$tasks" ]; then
        files=()
        for f in "$tasks"/[0-9]*.json; do
          if [ -f "$f" ] && [ ! -L "$f" ]; then files+=("$f"); fi
        done
        if [ "${#files[@]}" -gt 0 ]; then
          case "${COLUMNS:-}" in
            ''|0*|*[!0-9]*|?????*) cols=76 ;;
            *) cols=$((COLUMNS > 16 ? COLUMNS - 12 : 4)) ;;
          esac
          progress=$(jq -rs --argjson cols "$cols" '
            def task_text: (.subject // "" | tostring | gsub("[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]"; " ") | .[:$cols]);
            sort_by(.id | tonumber) |
            (map(select(.status == "completed"))) as $done |
            (map(select(.status == "in_progress"))) as $active |
            (map(select(.status == "pending"))) as $next |
            if ($active + $next | length) > 0 then
              "\($done | length)/\(length) tasks",
              ($done[-1:][] | "Done   " + task_text),
              (($active + $next)[:4][] | (if .status == "in_progress" then "Doing  " else "Next   " end) + task_text)
            else empty end' "${files[@]}" 2>/dev/null) ||
            progress="Task list unreadable - check the session task files"
        fi
      fi ;;
  esac
fi

# Reasoning-effort level, when reported.
effort=$(j '.effort.level')
[ -n "$effort" ] && l1="$l1 ${c_effort}${effort}${reset}"

# ── Line 2: telemetry ──
ctx_pct=$(j '.context_window.used_percentage'); [ -z "$ctx_pct" ] && ctx_pct=0
ctx_pct_int=$(printf '%.0f' "$ctx_pct" 2>/dev/null || echo 0)
used_tok=$(j '.context_window.total_input_tokens')
ctx_size=$(j '.context_window.context_window_size')

# Bar color shifts green → yellow → red at 70% / 90%.
if   [ "$ctx_pct_int" -ge 90 ]; then ctx_color=$red
elif [ "$ctx_pct_int" -ge 70 ]; then ctx_color=$yellow
else                                 ctx_color=$green
fi

# Fixed-width bar of filled/empty blocks.
bar_width=16
filled=$(( ctx_pct_int * bar_width / 100 ))
[ "$filled" -gt "$bar_width" ] && filled=$bar_width
[ "$filled" -lt 0 ] && filled=0
bar=""; i=0
while [ "$i" -lt "$filled" ];    do bar="${bar}█"; i=$((i+1)); done
while [ "$i" -lt "$bar_width" ]; do bar="${bar}░"; i=$((i+1)); done

# Humanize a token count: 200000 -> 200k, 1000000 -> 1M.
hum() {
  local n="$1"
  if [ "$n" -ge 1000000 ] 2>/dev/null; then printf '%dM' $((n / 1000000))
  elif [ "$n" -ge 1000 ] 2>/dev/null;    then printf '%dk' $((n / 1000))
  else printf '%s' "$n"; fi
}

# Used/window token counts: "37k/200k ctx" (window-only when used is absent).
tok_seg=""
if [ -n "$used_tok" ] && [ -n "$ctx_size" ] && [ "$ctx_size" -gt 0 ] 2>/dev/null; then
  tok_seg=" ${dim}$(hum "$used_tok")/$(hum "$ctx_size") ctx${reset}"
elif [ -n "$ctx_size" ] && [ "$ctx_size" -gt 0 ] 2>/dev/null; then
  tok_seg=" ${dim}$(hum "$ctx_size") ctx${reset}"
fi

l2="${ctx_color}${bar} ${ctx_pct_int}%${reset}${tok_seg}"

# Session cost, when reported.
cost=$(j '.cost.total_cost_usd')
[ -n "$cost" ] && l2="$l2 ${dim}·${reset} ${c_cost}$(printf '$%.2f' "$cost")${reset}"

# Rate limits (session = 5h window, weekly = 7d window): "--" when absent,
# otherwise a colored integer pct (green < 75% < yellow < 90% < red).
fmt_rl() {
  local v="$1" n c
  if [ -z "$v" ]; then
    printf '%s--%s' "$dim" "$reset"
    return
  fi
  n=$(printf '%.0f' "$v" 2>/dev/null) || n=""
  # Anything that is not a plain percentage (text, inf, an absurd size) shows "?", never a healthy green.
  case "$n" in ''|*[!0-9]*) printf '%s?%s' "$dim" "$reset"; return ;; esac
  [ "${#n}" -gt 6 ] && { printf '%s?%s' "$dim" "$reset"; return; }
  c=$green
  [ "$n" -ge 75 ] && c=$yellow
  [ "$n" -ge 90 ] && c=$red
  printf '%s%s%%%s' "$c" "$n" "$reset"
}
sess_h=$(fmt_rl "$(j '.rate_limits.five_hour.used_percentage')")
week_h=$(fmt_rl "$(j '.rate_limits.seven_day.used_percentage')")
l2="$l2 ${dim}· session${reset} ${sess_h} ${dim}· weekly${reset} ${week_h}"

# Spend limit, for an account behind a gateway that sets one (the monthly enterprise limit is the
# usual case). Shown only when the input carries it, labeled by its period; a weekly or unnamed
# period reads "spend", so the line never shows two "weekly" figures.
spend_pct=$(j '.rate_limits.spend_limit.used_percentage')
if [ -n "$spend_pct" ]; then
  case "$(j '.rate_limits.spend_limit.period')" in
    monthly) spend_label=monthly ;;
    daily)   spend_label=daily ;;
    *)       spend_label=spend ;;
  esac
  l2="$l2 ${dim}· ${spend_label}${reset} $(fmt_rl "$spend_pct")"
fi

[ -n "$progress" ] && printf '%s\n' "$progress"
printf '%s\n%s' "$l1" "$l2"
