---
paths:
  - "**/tests/**"
  - "**/test/**"
  - "**/test_*"
  - "**/test-*"
  - "**/*_test.*"
  - "**/*-test.*"
  - "**/*.test.*"
  - "**/test.*"
---

# Test suites

A suite is designed as a whole and reworked as it grows, never accumulated one test at a time.
The cost of a slow or sloppy suite is paid on every run by every session after this one.

## Speed

- A suite runs in seconds; a large one in under a minute.
- A slower suite carries a written reason at the top of the file, and it is still optimized.
- Measure before and after a change to a suite: `time` the run and report both figures.

## Design

- Build shared fixtures once: `setUpClass`, `setUpModule` or a module-level fixture, never the same setup in every test.
- Integration tests over unit tests: test each behavior a caller would notice through the code's real seams, against a small real fixture, in-process where the code allows. Unit tests only for pure logic with many edge inputs; never one per function.
- A subprocess or end-to-end run covers the entry point once per behavior, not once per input.
- Run independent slow cases in parallel, and group cases that share an expensive call so the call happens once.
- No repeated identical calls, and no sleeps: wait on the event, the file or the process, with a deadline.
- Find the cause of slowness and fix it: interpreter start-up through a version-manager shim, polling loops, real network, model loads.
  Raising a timeout is never the fix.
- A global change a suite needs (an environment variable, `PATH`) is made in a fixture and undone after it, not at import time.

## What a test proves

- Every check has a test that shows it failing on bad input: malformed output, an unknown name, an empty selection, a missing dependency.
  A test that passes on garbage is a broken test.
- An assertion names the exact expected value or message, not just "no error".
- A timing assertion takes the best of a few runs and leaves headroom, so load on the machine cannot fail it.

## Before saying done

- Read the suite as its next maintainer: duplicated setup, slow paths, cases that prove nothing.
- Fix them in the same change, or name each one in the report with why it stays.
