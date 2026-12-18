"""Use the real sanitizer in process only for copies with the suite's invented terms."""
import contextlib
import io
import subprocess
import sys
import threading
from unittest import mock


def local_copies(staging, terms):
    # Staging copies files concurrently. Serialize the CLI calls because streams
    # and the test term list are process globals. Other commands keep procguard.
    real_run = staging.procguard.run
    copy_lock = threading.Lock()
    prefix = [sys.executable, str(staging.SANITIZE_SCRIPT), "--terms-file", str(terms), "copy"]

    def run_child(argv, **kwargs):
        if argv[:len(prefix)] != prefix:
            return real_run(argv, **kwargs)
        stdout, stderr = io.StringIO(), io.StringIO()
        # Both sanitize and its verifier add their own directory to sys.path.
        scripts = str(staging.SANITIZE_SCRIPT.parent)
        with copy_lock, mock.patch.object(sys, "path", [scripts, *sys.path]), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            import sanitize
            with mock.patch.object(sanitize.detect, "TERMS_OVERRIDE", None):
                rc = sanitize.main(argv[2:])
        return subprocess.CompletedProcess(argv, rc, stdout.getvalue(), stderr.getvalue())

    return mock.patch.object(staging.procguard, "run", run_child)
