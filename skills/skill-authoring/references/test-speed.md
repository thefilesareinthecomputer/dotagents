# Making a slow suite fast

A suite runs in seconds, a large one in under a minute (`specs/claude-code/rules/tests.md`).
Find the cause, fix it at the source, and measure before and after.
Each cause below was found in this repo, with the fix that removed it.

## Contents

- Read a run without trimming it
- Find the cause before changing anything
- Causes and fixes
- Proving a speed-up kept the test honest

## Read a run without trimming it

`python3 tests/run_all.py --failures-only` prints only the failing suites, every failing case by name and the last lines of each, then the totals and the path of a log holding every suite's full output.
A clean run is two lines. Never pipe a test run into `tail`, `grep` or another filter: the dropped lines name what failed, and the `test_output_guard.py` hook refuses it.
To search a single suite's output, send it whole to a file (`> /tmp/<name>.log 2>&1`) and search the file.

## Find the cause before changing anything

1. Time the suite alone: `python3 tests/run_all.py --serial --only <suite>`.
   Serial times are the comparable ones; parallel times are contended.
2. List the slow cases: `python3 -m unittest discover -s <dir> -t <dir> --durations 0`.
   Look for a few cases that hold most of the time, and for a flat cost spread over every case.
3. Profile the slowest case: `python3 -m cProfile -s cumtime -m unittest <module>.<Class>.<test>`.
   Read down the cumulative column to the first frame that is not unittest plumbing.
   `select.poll` or `subprocess.communicate` at the top means the time is spent waiting on child processes.
4. Fix the cause the profile names. Raising a timeout or skipping a case is never the fix.

## Causes and fixes

### A floor on a timeout flag makes a timeout case wait the floor

A CLI that refuses `--timeout` under 30 s forces every timeout case to wait 30 real seconds.
Keep the floor, which is a user-facing rule, and test around it:

- Call the spawn function in-process with a 1 s deadline to prove the kill path.
- Call `main()` in-process with the spawn function patched to return the timeout result, to prove the exit code and the report field.
  Assert the value `--timeout` passes reaches the spawn call; patching the spawn function otherwise hides a lost or mangled deadline.
- Keep one CLI case that passes a value under the floor and checks the refusal message.

The `task` harness suites went from 151, 81 and 73 s to 23, 28 and 23 s this way.

### The station's git hooks run on every fixture commit

A global `core.hooksPath` runs the station's commit hooks on every `git commit` a test makes, and on every commit the code under test makes.
Here that cost 0.42 s per commit against 0.02 s without hooks.
Run git in the suite without the global and system config, in a module fixture that is undone afterwards:

```python
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.com"}

def setUpModule():
    patch = mock.patch.dict(os.environ, GIT_ENV)
    patch.start()
    unittest.addModuleCleanup(patch.stop)     # runs even when module setup fails partway
```

Leave out the suites that test the git hooks themselves.

### An unreaped child of the test looks alive

A process the test started and that has died stays a zombie until the test reaps it, and `kill(pid, 0)` keeps succeeding on a zombie.
Code that waits for such a process to exit then waits out its whole grace period.
Reap the planted process on a thread (`threading.Thread(target=proc.wait, daemon=True).start()`), as the system reaps a real daemon.
This removed 5 s from each of three cases.

### A read-only fixture rebuilt for every case

Move the build to `setUpClass` only after reading every case in the class for writes; a case that adds a file or re-ingests leaks into the shared fixture.
Move the writing cases to their own class that keeps a fresh fixture each.

### An interpreter start per call

A test that runs a Python CLI as a subprocess for each query pays interpreter start-up and module import every time (about 0.12 s per call for a large engine here, plus about 0.05 s through a version-manager shim).
Load the script once with `importlib.util.spec_from_file_location` and call its `main()` with stdout and stderr captured.
When the profile shows the subprocesses are started by the product itself, the fix is a product change, not a test change; record it as the open cause.

A suite that already calls `subprocess.run([*RUN, ...])` in many places can keep its call sites: a `run_cli` helper with the same signature runs `main()` in-process and returns a `CompletedProcess`. The helper must do four things, or cases leak into each other:

- patch `os.environ` to the case's env with `clear=True`, since children started by `main()` inherit it;
- clear every per-process cache the script keeps (a module-level `_CACHE`, `lru_cache`, a global set by a flag);
- stop the script installing signal handlers in the test runner;
- turn `SystemExit` from argparse into the exit code.

Keep the process-lifecycle cases (signals, Ctrl-C, process groups) on the real entry point.

### A costly check the product keeps for the life of a process

A command that runs an expensive check before it acts, and remembers the answer per process, pays for the check in every case that starts it as a subprocess: here a seeder ran a 13 s checker before each `apply`, eight cases, about 100 s.
Run the command in-process, so its own cache holds across cases.
Test the check itself against a stand-in in a temp copy (it refuses when the check fails, when the checker is missing, and it does not keep a failure as a pass), keep one end-to-end case that runs the real check, and say at the top of the test file that the other cases do not.
This is the one cache the in-process helper above leaves alone on purpose; a case that needs the check to run again clears it for itself.

### A suite that reaches a real local service

A client that asks a local daemon for something (a model's window, a status) does it in every case, and the answer depends on whether the machine runs that daemon.
Point the client at a closed loopback port in the module fixture (`127.0.0.1:9`), so every ask is refused at once and the code's fallback applies on every machine. A case that tests the client itself starts its own fake server.

### Product code that starts its subprocesses one at a time

A profile of one end-to-end case can show the product, not the test, waiting: here a stager ran one sanitizer process per file in sequence.
Run independent calls in parallel, then check their results in the original order, so the first error reported is the one a sequential run would report.

### A fixed sleep used to order two events

A case that sleeps "long enough" for event A to happen before event B is slow, and flaky under load.
Gate B on the evidence of A instead:

- A fake that must finish after A happens polls for a file A writes (`wait_for: <path>`), with a deadline after which the call fails, so a gate that never opens fails the test.
- A lock the test holds is released a moment after the run is seen blocked on it. Wrap the lock call in-process so its first refusal sets an event, then release from a thread.

### Wall-clock limits that fail under load

A check that some input stays linear ("this must finish in 2 s") fails when other suites or another build share the machine, and even CPU time inflates under heavy load.
Measure the cost in units of a fixed workload timed just before it in the same process, so load slows both alike:

```python
def cpu_units(fn) -> float:
    rng, d, h = random.Random(1), {}, []
    start = time.process_time()
    for i in range(200_000):
        k = rng.randrange(50_000)
        d[k] = d.get(k, 0) + i
        heapq.heappush(h, (d[k], k))
        if len(h) > 1000:
            heapq.heappop(h)
    unit = time.process_time() - start
    start = time.process_time()
    fn()
    return (time.process_time() - start) / unit
```

Measure the real cost in units, set the limit at about three times that, and keep it far below what the regression the check guards against would cost.
The ratio held steady at load averages of 10 to 20.

## Proving a speed-up kept the test honest

A faster test that stops proving its claim is a broken test.

- A kill check that asserts no tagged process is left must also show the process existed: watch for it while the call runs, then assert it was seen.
  Run it once against a fake that starts nothing and confirm the check reports nothing seen.
- After moving a case in-process, keep one end-to-end case per behavior through the real entry point.
- Run the full suite in parallel several times (`python3 tests/run_all.py`) and treat a flaky case as a defect.
