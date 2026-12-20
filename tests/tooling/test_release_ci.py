import unittest

from tools.check_release_ci import approved


class ReleaseCITests(unittest.TestCase):
    def test_requires_success_for_exact_commit(self):
        self.assertFalse(approved([], "abc"))
        for run in (
            {"headSha": "other", "status": "completed", "conclusion": "success"},
            {"headSha": "abc", "status": "in_progress", "conclusion": ""},
            {"headSha": "abc", "status": "completed", "conclusion": "failure"},
        ):
            self.assertFalse(approved([run], "abc"))
        self.assertTrue(approved([{"headSha": "abc", "status": "completed",
                                   "conclusion": "success"}], "abc"))
