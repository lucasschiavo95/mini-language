import random
from pathlib import Path
import tempfile
import unittest

from mini_runtime.runtime.policy.capabilities import Policy


class GeneratedPathTests(unittest.TestCase):
    def test_seeded_traversal_cannot_escape_roots(self):
        rng = random.Random(20261221)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            allowed, outside = root / "allowed", root / "outside"
            allowed.mkdir()
            outside.mkdir()
            policy = Policy(read=(str(allowed),), write=(str(allowed),))
            for _ in range(200):
                prefix = [rng.choice(("a", "b", "ç")) for _ in range(rng.randrange(5))]
                target = allowed.joinpath(*prefix, *(".." for _ in range(len(prefix) + 1)),
                                          "outside", "file.txt")
                for mode in ("read", "write"):
                    with self.subTest(target=target, mode=mode), self.assertRaises(ValueError):
                        policy.path(target, mode)
            self.assertEqual(list(outside.iterdir()), [])
