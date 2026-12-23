#!/usr/bin/env python3
"""A program whose help does work: it writes a cache file before printing, to the folder named by
CLI_PROBE_FIXTURE_CACHE. Its one subcommand has no description in the top-level help."""
import argparse
import os
import sys


def main():
    cache = os.environ.get("CLI_PROBE_FIXTURE_CACHE")
    if cache:
        with open(os.path.join(cache, "help-cache.txt"), "w") as fh:   # work done before parsing
            fh.write("warmed\n")
    parser = argparse.ArgumentParser(prog="busy", description="Warm a cache, then help.",
                                     epilog="example:\n  busy sync", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version="busy 0.1.0")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("sync")
    parser.parse_args()
    return 0


if __name__ == "__main__":
    sys.exit(main())
