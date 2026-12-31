"""Manage the lifetime of a subprocess and its ordinary descendants."""
from contextlib import contextmanager
import os
import signal

from mini_runtime.lazy import LazyModule

subprocess = LazyModule("subprocess")


@contextmanager
def managed_process(argv, stdout, stderr):
    if os.name == "nt":
        from mini_runtime.runtime.processes.windows import WindowsJobProcess
        child = WindowsJobProcess(argv, stdout, stderr)
        try:
            yield child
        finally:
            child.close()
    elif os.name == "posix":
        # The input belongs to Mini and may carry the messages of an editor.
        child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                 shell=False, start_new_session=True)
        try:
            yield child
        finally:
            # The group can outlive its leader.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=2)
    else:
        raise ValueError("Isolamento de processos indisponível nesta plataforma")
