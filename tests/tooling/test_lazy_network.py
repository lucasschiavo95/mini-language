import subprocess
import sys
import unittest


class LazyNetworkTests(unittest.TestCase):
    def test_policy_does_not_load_http_on_startup(self):
        code = ("import sys; import mini_runtime.runtime.policy.capabilities; "
                "assert 'urllib.request' not in sys.modules")
        subprocess.run([sys.executable, "-c", code], check=True)
