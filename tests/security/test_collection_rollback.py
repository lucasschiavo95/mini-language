import unittest
from unittest.mock import patch

from mini_runtime.runtime.collections_ops import execute_collection


class CollectionRollbackTests(unittest.TestCase):
    def test_rejected_dictionary_updates_restore_and_raise(self):
        for key in ("existing", "new"):
            with self.subTest(key=key):
                target = {"existing": 1}
                stack = [target, key, 2]
                with patch("mini_runtime.runtime.collections_ops.validate_scalar_update",
                           side_effect=ValueError("limite")):
                    with self.assertRaisesRegex(ValueError, "limite"):
                        execute_collection("SET_INDEX", (), stack, [])
                self.assertEqual(target, {"existing": 1})
