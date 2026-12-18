"""Wait until a disposable child has installed its signal handlers."""
import select
import subprocess
import sys


def start_child(script, code, started, env=None):
    script.write_text(code + "\n")
    p = subprocess.Popen([sys.executable, str(script)], start_new_session=True,
                         env=env, stdout=subprocess.PIPE)
    started.append(p)
    with p.stdout as stream:
        if not select.select([stream], [], [], 5)[0] or stream.read(1) != b"R":
            raise AssertionError(f"{script.name} did not signal readiness, check the child fixture")
    return p
