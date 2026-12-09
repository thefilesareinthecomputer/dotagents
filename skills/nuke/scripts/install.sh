#!/bin/sh
# install.sh - install nuke as a standalone command: a real copy, never a link into this repo.
#
# usage: sh install.sh [--prefix DIR] [--check | --dry-run | --uninstall]
#
# examples:
#   sh install.sh                 install into ~/.local (bin/nuke and share/nuke/)
#   sh install.sh --check         exit 1 when the installed copy differs from this folder
#   sh install.sh --dry-run       say what would be written; write nothing
#   sh install.sh --uninstall     remove bin/nuke and share/nuke/
#   sh install.sh --prefix DIR    use DIR instead of ~/.local
#
# The copy runs whether or not this repo is on disk, on another branch or mid-rebase. Files
# are staged, checked against their source checksums, then renamed into place, so a failed
# install leaves the previous copy working. It never uses sudo.

umask 022
SRC=$(cd "$(dirname "$0")" && pwd -P) || { echo "install.sh: cannot find its own folder" >&2; exit 1; }
FILES="nuke nuke.py catalog.json fallback.tsv"
AWK=/usr/bin/awk
[ -x "$AWK" ] || AWK=/bin/awk

usage() { sed -n '2,15s/^# \{0,1\}//p' "$0"; }
die() { echo "install.sh: $1" >&2; exit "${2:-1}"; }

prefix=${HOME:+$HOME/.local}
mode=install
while [ $# -gt 0 ]; do
    case $1 in
        --prefix) [ $# -ge 2 ] || die "--prefix needs a folder" 2; shift; prefix=$1 ;;
        --prefix=*) prefix=${1#--prefix=} ;;
        --check) mode=check ;;
        --dry-run) mode=dry-run ;;
        --uninstall) mode=uninstall ;;
        -h|--help) usage; exit 0 ;;
        --version) "$AWK" -F= '/^NUKE_VERSION=/ { print "nuke install.sh " $2; exit }' "$SRC/nuke"; exit 0 ;;
        *) die "unknown argument $1 (see --help)" 2 ;;
    esac
    shift
done
[ -n "$prefix" ] || die "HOME is not set; pass --prefix DIR" 2
case $prefix in /*) ;; *) prefix=$(pwd -P)/$prefix ;; esac
BIN=$prefix/bin
SHARE=$prefix/share/nuke
VERSION=$("$AWK" -F= '/^NUKE_VERSION=/ { print $2; exit }' "$SRC/nuke")

sha256() {
    if [ -x /usr/bin/shasum ]; then /usr/bin/shasum -a 256 "$1" | "$AWK" '{print $1}'
    elif [ -x /usr/bin/sha256sum ]; then /usr/bin/sha256sum "$1" | "$AWK" '{print $1}'
    elif [ -x /bin/sha256sum ]; then /bin/sha256sum "$1" | "$AWK" '{print $1}'
    elif [ -x /usr/bin/openssl ]; then /usr/bin/openssl dgst -sha256 "$1" | "$AWK" '{print $NF}'
    else return 1
    fi
}

manifest() {   # the MANIFEST for the files in $1
    echo "version $VERSION"
    for f in $FILES; do
        h=$(sha256 "$1/$f") || die "no checksum tool found (shasum, sha256sum or openssl)"
        echo "$h  $f"
    done
}

for f in $FILES; do [ -f "$SRC/$f" ] || die "missing $SRC/$f; run this from the nuke skill's scripts folder"; done

# the shell stop's name list must match the catalog; check it before writing, when a Python is
# at hand (a stale list never blocks --check or --uninstall)
if [ "$mode" = install ] || [ "$mode" = dry-run ]; then
    checked=
    for py in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3 "$(command -v python3 2>/dev/null)"; do
        [ -n "$py" ] && [ -x "$py" ] || continue
        if "$py" -I "$SRC/make_fallback.py" --check >/dev/null 2>&1; then checked=1; break; fi
        "$py" -I -c 'import sys' >/dev/null 2>&1 || continue
        die "fallback.tsv is out of date with catalog.json; run: python3 $SRC/make_fallback.py"
    done
    [ -n "$checked" ] || echo "install.sh: could not check fallback.tsv against catalog.json because no Python ran; installing anyway" >&2
fi

case $mode in
check)
    want=$(manifest "$SRC")
    if [ ! -f "$SHARE/MANIFEST" ] || [ ! -f "$BIN/nuke" ]; then
        echo "install.sh: nuke is not installed in $prefix" >&2; exit 1
    fi
    have=$(cat "$SHARE/MANIFEST")
    actual=$(manifest "$SHARE")
    drift=""
    [ "$have" = "$want" ] || drift="$drift the install is from another version of these files;"
    [ "$actual" = "$have" ] || drift="$drift installed files changed since install;"
    [ "$(sha256 "$BIN/nuke")" = "$(sha256 "$SRC/nuke")" ] || drift="$drift $BIN/nuke differs;"
    if [ -n "$drift" ]; then echo "install.sh: drift in $prefix:$drift run install.sh to update" >&2; exit 1; fi
    echo "install.sh: $prefix holds nuke $VERSION, matching $SRC"
    exit 0 ;;
uninstall)
    if [ -f "$BIN/nuke" ] && ! grep -q '^NUKE_VERSION=' "$BIN/nuke"; then
        die "$BIN/nuke is not nuke's launcher; left alone"
    fi
    if [ -e "$SHARE" ] && ! head -n 1 "$SHARE/MANIFEST" 2>/dev/null | grep -q '^version '; then
        die "$SHARE has no nuke MANIFEST; left alone"
    fi
    rm -f "$BIN/nuke" && rm -rf "$SHARE" || die "could not remove $BIN/nuke or $SHARE"
    echo "install.sh: removed $BIN/nuke and $SHARE"
    exit 0 ;;
dry-run)
    echo "install.sh: would write $BIN/nuke and $SHARE/ ($FILES MANIFEST), nuke $VERSION"
    exit 0 ;;
esac

if [ -e "$SHARE" ] && ! head -n 1 "$SHARE/MANIFEST" 2>/dev/null | grep -q '^version '; then
    die "$SHARE exists and is not a nuke install; choose another --prefix"
fi
mkdir -p "$BIN" "$prefix/share" || die "cannot create $BIN or $prefix/share"
stage=$prefix/share/nuke.new.$$
old=$prefix/share/nuke.old.$$
trap 'rm -rf "$stage" "$BIN/nuke.new.$$"' EXIT
trap 'exit 130' INT TERM HUP
rm -rf "$stage"
mkdir "$stage" || die "cannot create $stage"
for f in $FILES; do cp "$SRC/$f" "$stage/$f" || die "could not copy $f (disk full?)"; done
chmod 755 "$stage/nuke" "$stage/nuke.py"
manifest "$stage" > "$stage/MANIFEST" || die "could not write the MANIFEST"
[ "$(manifest "$SRC")" = "$(cat "$stage/MANIFEST")" ] || die "the staged copy does not match its source; nothing was changed"
cp "$SRC/nuke" "$BIN/nuke.new.$$" && chmod 755 "$BIN/nuke.new.$$" || die "could not stage $BIN/nuke"
[ "$(sha256 "$BIN/nuke.new.$$")" = "$(sha256 "$SRC/nuke")" ] || die "the staged launcher does not match its source"

# swap: the old copy moves aside before the new one takes its name, and goes only after
if [ -d "$SHARE" ]; then mv "$SHARE" "$old" || die "could not move the old copy aside"; fi
if ! mv "$stage" "$SHARE"; then
    [ -d "$old" ] && mv "$old" "$SHARE"
    die "could not put the new copy in place; the old one was restored"
fi
mv -f "$BIN/nuke.new.$$" "$BIN/nuke" || die "could not replace $BIN/nuke"
rm -rf "$old"
echo "install.sh: installed nuke $VERSION: $BIN/nuke, $SHARE"
case ":${PATH:-}:" in *":$BIN:"*) ;; *) echo "install.sh: $BIN is not on PATH; run $BIN/nuke by its full path, or add it to PATH" ;; esac
