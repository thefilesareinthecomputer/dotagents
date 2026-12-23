#!/usr/bin/env bash
# Antigravity CLI status line - two lines, native to agy's statusLine JSON schema.
# Line 1: [model] <cwd> ⎇ <git branch> [+<dirty>] [↑<ahead>] [<effort>] [<cycle_mode>]
# Line 2: <compaction bar> <pct>% compact [(<used>/<window>)] [· [~]$<cost>] [· <bucket> <left> (<reset>)] [· <N> agents] [· <N> tasks]
# Input: statusLine JSON on stdin. Schema: https://antigravity.google/docs/cli/statusline
# Notes on Antigravity's schema (verified agy 1.6.3, 2026-12-23):
# - .context_window.used_percentage is aligned with the model's auto-compaction ceiling,
#   while .context_window.context_window_size stays at raw model capacity.
# - .context_window.current_usage holds active turn tokens; .total_input_tokens is cumulative.
# - .quota maps bucket IDs (e.g. gemini-5h, gemini-weekly) to remaining_fraction / remaining_amount
#   and reset_in_seconds. Missing or disabled buckets drop out cleanly.
# - .cost.total_usd is estimated spend in USD (not Claude Code's .cost.total_cost_usd).

input=$(cat)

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

# Parse the full payload in a single jq invocation, sanitizing strings against control/ANSI escapes.
# On invalid or non-object JSON, fall back to safe defaults and exit 0 (agy disables after 30 failures).
parsed=$(printf '%s' "$input" | jq -r '
  def clean:
    if type == "string" then
      gsub("\u001b\\][^\u0007\u001b]*(\u0007|\u001b\\\\)"; "") |
      gsub("\u001b\\[[0-9;?]*[A-Za-z]"; "") |
      gsub("[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]"; " ") |
      gsub("  +"; " ") |
      sub("^ "; "") | sub(" $"; "")
    else "" end;
  def num:
    if type == "number" and (isnan | not) and (isinfinite | not) then . else null end;

  (if type == "object" then . else {} end) |
  ((.model.display_name // .model.id // "?") | clean | if . == "" then "?" else . end) as $model |
  (((.model.id // "") + " " + (.model.display_name // "")) | ascii_downcase) as $mlow |
  ((.model.effort // "") | clean) as $raw_eff |
  (if $raw_eff != "" and (($model | ascii_downcase) | contains("(" + ($raw_eff | ascii_downcase) + ")"))
   then "" else $raw_eff end) as $effort |
  ((.workspace.current_dir // .cwd // "") | clean) as $cwd |
  ((.cycle_mode // "") | clean) as $mode |
  ((.context_window.used_percentage | num) // 0 | if . < 0 then 0 else round end) as $ctx_pct |
  ((.context_window.context_window_size | num) // 0 | if . < 0 then 0 else floor end) as $ctx_size |
  (if (.context_window.current_usage | type) == "object" then
     ((.context_window.current_usage.input_tokens | num) // 0) +
     ((.context_window.current_usage.cache_creation_input_tokens | num) // 0) +
     ((.context_window.current_usage.cache_read_input_tokens | num) // 0)
   else 0 end) as $cur_raw |
  (if $cur_raw > 0 then $cur_raw else ((.context_window.total_input_tokens | num) // 0) end |
   if . < 0 then 0 else floor end) as $used_tok |
  ((.cost.total_usd | num) | if . != null and . >= 0 then tostring else "" end) as $cost_usd |
  (if .cost.estimated == true then "1" else "0" end) as $cost_est |
  ([.subagents[]? | select(type == "object" and .status == "running")] | length) as $agents |
  ((.task_count | num) // 0 | if . < 0 then 0 else floor end) as $tasks |

  "M\t\($model)",
  "E\t\($effort)",
  "D\t\($cwd)",
  "C\t\($mode)",
  "P\t\($ctx_pct)\t\($used_tok)\t\($ctx_size)",
  (if $cost_usd != "" then "$\t\($cost_est)\t\($cost_usd)" else empty end),
  "A\t\($agents)\t\($tasks)",
  (
    if (.quota | type) == "object" then
      [
        .quota | to_entries[] |
        select((.value | type) == "object" and (.value.disabled != true)) |
        ((.value.remaining_fraction | num) | if . != null and . >= 0 and . <= 1.0001 then . else null end) as $frac |
        ((.value.remaining_amount | num) | if . != null and . >= 0 then floor else null end) as $amt |
        select($frac != null or $amt != null) |
        ((.value.reset_in_seconds | num) | if . != null and . > 0 then floor else 0 end) as $reset |
        (.key | clean | gsub("[^A-Za-z0-9_-]"; "")) as $k |
        select($k != "") |
        ($k | ascii_downcase) as $lk |
        {
          key: $k,
          lk: $lk,
          kind: (if $frac != null then "pct" else "amt" end),
          val: (if $frac != null then (($frac * 100) | round) else $amt end),
          reset: $reset,
          rank: (
            if ($lk | contains("5h")) then 1
            elif (($lk | contains("daily")) or ($lk | contains("day")) or ($lk | contains("24h"))) then 2
            elif (($lk | contains("weekly")) or ($lk | contains("week")) or ($lk | contains("7d"))) then 3
            else 4 end
          ),
          label: (
            if ($lk | contains("5h")) then "5h"
            elif (($lk | contains("daily")) or ($lk | contains("day")) or ($lk | contains("24h"))) then "daily"
            elif (($lk | contains("weekly")) or ($lk | contains("week")) or ($lk | contains("7d"))) then "weekly"
            else $k end
          )
        }
      ] as $all |
      (
        if ($mlow | test("claude|sonnet|opus|haiku")) then
          [$all[] | select(.lk | test("^(claude|3p)"))]
        elif ($mlow | test("gpt|openai")) then
          [$all[] | select(.lk | test("^(gpt|openai|3p)"))]
        else
          [$all[] | select(.lk | startswith("gemini"))]
        end
      ) as $fam |
      (if ($fam | length) > 0 then $fam else $all end) |
      sort_by([.rank, .lk])[] |
      "Q\t\(.label)\t\(.kind)\t\(.val)\t\(.reset)"
    else empty end
  )
' 2>/dev/null) || parsed=""

model="?"
effort=""
cwd=""
cycle_mode=""
ctx_pct_int=0
used_tok=0
ctx_size=0
cost_usd=""
cost_est=0
running_agents=0
bg_tasks=0
quota_rows=""

while IFS=$'\t' read -r tag f1 f2 f3 f4; do
  case "$tag" in
    M) [ -n "$f1" ] && model="$f1" ;;
    E) effort="$f1" ;;
    D) cwd="$f1" ;;
    C) cycle_mode="$f1" ;;
    P) ctx_pct_int="${f1:-0}"; used_tok="${f2:-0}"; ctx_size="${f3:-0}" ;;
    '$') cost_est="${f1:-0}"; cost_usd="$f2" ;;
    A) running_agents="${f1:-0}"; bg_tasks="${f2:-0}" ;;
    Q) quota_rows="${quota_rows}${f1}"$'\t'"${f2}"$'\t'"${f3}"$'\t'"${f4}"$'\n' ;;
  esac
done <<< "$parsed"

# ── Line 1: identity ──
l1="${dim}[${reset}${bold}${model}${reset}${dim}]${reset}"

[ -n "$cwd" ] && l1="$l1 ${c_dir}$(basename "$cwd")${reset}"

# Git, from one call (hidden outside a repo): branch or short SHA on detached HEAD,
# +N uncommitted entries, ↑N unpushed commits (↑? when no upstream).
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

[ -n "$effort" ] && l1="$l1 ${c_effort}${effort}${reset}"
[ -n "$cycle_mode" ] && l1="$l1 ${dim}${cycle_mode}${reset}"

# ── Line 2: compaction context, cost, active quota buckets, background work ──
case "$ctx_pct_int" in ''|*[!0-9]*) ctx_pct_int=0 ;; esac
if   [ "$ctx_pct_int" -ge 90 ]; then ctx_color=$red
elif [ "$ctx_pct_int" -ge 70 ]; then ctx_color=$yellow
else                                 ctx_color=$green
fi

bar_width=16
filled=$(( ctx_pct_int * bar_width / 100 ))
[ "$filled" -gt "$bar_width" ] && filled=$bar_width
[ "$filled" -lt 0 ] && filled=0
bar=""; i=0
while [ "$i" -lt "$filled" ];    do bar="${bar}█"; i=$((i+1)); done
while [ "$i" -lt "$bar_width" ]; do bar="${bar}░"; i=$((i+1)); done

hum() {
  local n="$1"
  if [ "$n" -ge 1000000 ] 2>/dev/null; then printf '%dM' $((n / 1000000))
  elif [ "$n" -ge 1000 ] 2>/dev/null;    then printf '%dk' $((n / 1000))
  else printf '%s' "$n"; fi
}

tok_seg=""
if [ "$used_tok" -gt 0 ] 2>/dev/null && [ "$ctx_size" -gt 0 ] 2>/dev/null; then
  tok_seg=" ${dim}($(hum "$used_tok")/$(hum "$ctx_size"))${reset}"
elif [ "$ctx_size" -gt 0 ] 2>/dev/null; then
  tok_seg=" ${dim}($(hum "$ctx_size"))${reset}"
fi

l2="${ctx_color}${bar} ${ctx_pct_int}% compact${reset}${tok_seg}"

if [ -n "$cost_usd" ]; then
  cost_fmt=$(LC_NUMERIC=C printf '$%.2f' "$cost_usd" 2>/dev/null) || cost_fmt=""
  if [ -n "$cost_fmt" ]; then
    [ "$cost_est" = "1" ] && cost_fmt="~${cost_fmt}"
    l2="$l2 ${dim}·${reset} ${c_cost}${cost_fmt}${reset}"
  fi
fi

fmt_reset() {
  local s="$1"
  [ -z "$s" ] && return
  case "$s" in *[!0-9]*) return ;; esac
  [ "$s" -le 0 ] && return
  if   [ "$s" -ge 86400 ]; then printf ' (%dd)' $((s / 86400))
  elif [ "$s" -ge 3600 ];  then printf ' (%dh)' $((s / 3600))
  elif [ "$s" -ge 60 ];    then printf ' (%dm)' $((s / 60))
  else                          printf ' (<1m)'
  fi
}

if [ -n "$quota_rows" ]; then
  while IFS=$'\t' read -r q_label q_kind q_val q_reset; do
    [ -z "$q_label" ] && continue
    reset_txt=$(fmt_reset "$q_reset")
    if [ "$q_kind" = "pct" ]; then
      case "$q_val" in ''|*[!0-9]*) continue ;; esac
      qc=$green
      [ "$q_val" -le 25 ] && qc=$yellow
      [ "$q_val" -le 10 ] && qc=$red
      l2="$l2 ${dim}· ${q_label}${reset} ${qc}${q_val}% left${reset}${dim}${reset_txt}${reset}"
    else
      case "$q_val" in ''|*[!0-9]*) continue ;; esac
      qc=$green
      [ "$q_val" -eq 0 ] && qc=$red
      l2="$l2 ${dim}· ${q_label}${reset} ${qc}${q_val} left${reset}${dim}${reset_txt}${reset}"
    fi
  done <<< "$quota_rows"
fi

if [ "$running_agents" -gt 0 ] 2>/dev/null; then
  if [ "$running_agents" -eq 1 ]; then a_word="agent"; else a_word="agents"; fi
  l2="$l2 ${dim}· ${running_agents} ${a_word}${reset}"
fi

if [ "$bg_tasks" -gt 0 ] 2>/dev/null; then
  if [ "$bg_tasks" -eq 1 ]; then t_word="task"; else t_word="tasks"; fi
  l2="$l2 ${dim}· ${bg_tasks} ${t_word}${reset}"
fi

printf '%s\n%s' "$l1" "$l2"
