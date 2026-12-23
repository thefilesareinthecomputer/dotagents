"""A stand-in search tool for the runner tests: prints each corpus file holding a word."""
import pathlib
import sys

for path in sorted(pathlib.Path(".").rglob("*.py")):
    if any(w in path.read_text() for w in sys.argv[2:]):
        print(path)
