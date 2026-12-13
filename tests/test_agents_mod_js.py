"""herdr-mod/here-agents 의 순수 함수(listing.js · tabnames.js) node 테스트를 unittest 로 돌린다."""
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("node"), "node 없음")
class AgentsModNodeTests(unittest.TestCase):
    def test_node_tests_pass(self):
        r = subprocess.run(["node", "--test", str(REPO / "herdr-mod" / "here-agents" / "test")],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
