#!/usr/bin/env python3
"""csvtool: export a SQLite table to CSV."""
import argparse
import csv
import sqlite3
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="csvtool")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("db")
    ex.add_argument("table")
    ex.add_argument("--out", default="-")
    a = ap.parse_args(argv)
    con = sqlite3.connect(a.db)
    rows = con.execute(f'SELECT * FROM "{a.table}"')
    out = sys.stdout if a.out == "-" else open(a.out, "w", newline="")
    w = csv.writer(out)
    w.writerow([d[0] for d in rows.description])
    w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
