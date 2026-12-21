import tempfile
import unittest
from pathlib import Path
import taskedit
import taskpair


class PairTests(unittest.TestCase):
    def test_merge(self):
        base = "first\nunchanged\nlast\n"
        a, b = base.replace("first","A"), base.replace("last","B")
        self.assertEqual(taskpair.merge(base, a, b), "A\nunchanged\nB\n")
        self.assertIsNone(taskpair.merge(base, a, base.replace("first","B")))
        self.assertEqual(taskpair.merge(base, base, b), b)
        self.assertEqual(taskpair.merge(base, a, a), a)

    def test_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tasks.md"
            original = "# Tasks\n## Example\n- [x] ! Old | before\n"
            path.write_text(original)
            taskedit.edit(3, "Old", "before", True, "New", "after", False, path)
            self.assertEqual(path.read_text(), "# Tasks\n## Example\n- [x] New | after\n")
            with self.assertRaises(ValueError):
                taskedit.install(original, original, path)
            for text in ["", "a\nb", "a|b", "<!--"]:
                with self.assertRaises(ValueError):
                    taskedit.edit(3, "New", "after", False, text, "", False, path)
            with self.assertRaises(ValueError):
                taskedit.edit(3, "New", "stale", False, "ok", "", False, path)
