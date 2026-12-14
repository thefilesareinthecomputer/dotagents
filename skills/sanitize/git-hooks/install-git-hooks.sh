#!/bin/sh
# Purpose: install, check or remove the station's git hooks in git's global hooks folder.
# Radius: one folder (default ~/.config/git/hooks) and one key of the global git config
# (core.hooksPath); every repo on the machine runs what it installs.
#
#   sh install-git-hooks.sh              copy the hooks in and point core.hooksPath there
#   sh install-git-hooks.sh --check      exit 1 naming each difference from this folder
#   sh install-git-hooks.sh --force      also replace a core.hooksPath set to something else
#   sh install-git-hooks.sh --uninstall  unset core.hooksPath when it points at the folder
#   --dir DIR                            install into DIR instead (tests, dry runs)
#
# It copies `dispatch`, links every githooks(5) name to it, and writes the absolute path of this
# skill's `scripts/sanitize.py` into `sanitize-gate`, which the dispatcher reads. A copy, not a
# link: a half-edited source file is never live in every repo at once. A core.hooksPath still on
# the old station folder (~/.agents/hooks) is replaced without --force, since it was this
# installer's own. A repo that sets its own core.hooksPath (husky, lefthook) keeps it, and the
# content check does not run there; repo-device-sync runs the same check before every push.
set -eu

src=$(cd "$(dirname "$0")" && pwd -P)
gate="$(cd "$src/../scripts" && pwd -P)/sanitize.py"
dir="${HOME}/.config/git/hooks"
mode=install
while [ $# -gt 0 ]; do
  case "$1" in
    --check) mode=check ;;
    --uninstall) mode=uninstall ;;
    --force) mode=force ;;
    --dir) shift; dir="${1:?--dir needs a folder}" ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "usage: sh $0 [--check | --force | --uninstall] [--dir DIR]" >&2; exit 2 ;;
  esac
  shift
done

# Every githooks(5) name but push-to-checkout and proc-receive (see dispatch).
NAMES="applypatch-msg commit-msg fsmonitor-watchman p4-changelist p4-post-changelist p4-pre-submit
p4-prepare-changelist post-applypatch post-checkout post-commit post-index-change post-merge
post-receive post-rewrite post-update pre-applypatch pre-auto-gc pre-commit pre-merge-commit
pre-push pre-rebase pre-receive prepare-commit-msg reference-transaction sendemail-validate update"

hooks_path() {
  current=$(git config --global --get core.hooksPath 2>/dev/null || true)
  case "$current" in
    "~/"*) current="$HOME/${current#"~/"}" ;;
  esac
}
hooks_path

check() {
  hooks_path
  problems=0
  say() { echo "git hooks: $*"; problems=$((problems + 1)); }
  [ "$current" = "$dir" ] || say "core.hooksPath is ${current:-unset}, not $dir"
  if [ ! -f "$dir/dispatch" ] || [ -L "$dir/dispatch" ]; then
    say "$dir/dispatch is missing"
  elif ! cmp -s "$src/dispatch" "$dir/dispatch"; then
    say "$dir/dispatch differs from $src/dispatch"
  fi
  for n in $NAMES; do
    [ "$(readlink "$dir/$n" 2>/dev/null || true)" = "dispatch" ] || say "$dir/$n is not a link to dispatch"
  done
  [ "$(head -n 1 "$dir/sanitize-gate" 2>/dev/null || true)" = "$gate" ] || say "$dir/sanitize-gate does not name $gate"
  if [ "$problems" -gt 0 ]; then
    echo "git hooks: $problems difference(s); run sh $src/install-git-hooks.sh to fix" >&2
    return 1
  fi
  echo "git hooks: installed in $dir"
}

case "$mode" in
  check) check; exit $? ;;
  uninstall)
    if [ "$current" = "$dir" ]; then
      git config --global --unset core.hooksPath
      echo "core.hooksPath removed; $dir left in place"
    else
      echo "core.hooksPath is ${current:-unset}, not $dir; left alone"
    fi
    exit 0
    ;;
esac

old_station="$HOME/.agents/hooks"
if [ -n "$current" ] && [ "$current" != "$dir" ] && [ "$current" != "$old_station" ] && [ "$mode" != force ]; then
  echo "refusing to replace the global core.hooksPath ($current); ask the user to rerun this with --force from their own terminal to replace it" >&2
  exit 1
fi

mkdir -p "$dir"
cp "$src/dispatch" "$dir/dispatch.new" && chmod 755 "$dir/dispatch.new" && mv "$dir/dispatch.new" "$dir/dispatch"
for n in $NAMES; do
  ln -sfn dispatch "$dir/$n"
done
printf '%s\n' "$gate" > "$dir/sanitize-gate"
git config --global core.hooksPath "$dir"
check
