import json
from pathlib import Path
import tempfile
import unittest
import collect


class RoadmapTests(unittest.TestCase):
    def test_choice_and_privacy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("b", "a", "unsafe"):
                path = root / (name + ".roadmap.json")
                path.write_text(json.dumps(dict(schema=1, title=name, family=["Role", 1])))
                path.chmod(0o666 if name == "unsafe" else 0o600)
            (root / "link.roadmap.json").symlink_to(root / "a.roadmap.json")
            projects = collect.roadmaps(folder)
            self.assertEqual([p["title"] for p in projects], ["a", "b"])
            self.assertEqual(projects[0]["family"], ["Role"])
