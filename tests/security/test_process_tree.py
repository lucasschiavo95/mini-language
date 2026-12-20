from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
from threading import Event
import time
import unittest

from mini_runtime.runtime.io_runtime import process


class ProcessTreeTests(unittest.TestCase):
    def test_cancel_stops_descendant(self):
        with tempfile.TemporaryDirectory() as directory:
            ready, marker = Path(directory) / "ready", Path(directory) / "marker"
            grandchild = ("from pathlib import Path; import time; "
                          f"Path({str(ready)!r}).touch(); time.sleep(2); Path({str(marker)!r}).touch()")
            parent = ("import subprocess,sys,time; "
                      f"subprocess.Popen([sys.executable,'-c',{grandchild!r}]); time.sleep(20)")
            cancel = Event()
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(process, [sys.executable, "-c", parent], 15, cancel)
                deadline = time.monotonic() + 8
                while not ready.exists() and not future.done() and time.monotonic() < deadline:
                    time.sleep(0.05)
                cancel.set()
                self.assertTrue(ready.exists(), "O processo descendente não iniciou")
                with self.assertRaisesRegex(ValueError, "cancelado"):
                    future.result(timeout=5)
            time.sleep(2.2)
            self.assertFalse(marker.exists())

    def test_output_limit_and_timeout(self):
        with self.assertRaisesRegex(ValueError, "Tempo limite"):
            process([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.2)
        with self.assertRaisesRegex(ValueError, "Saída"):
            process([sys.executable, "-c", "print('x' * 1000001)"], timeout=10)
