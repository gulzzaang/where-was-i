"""사용량 줄 mod(herdr-mod/here-usage)의 node 시험을 파이썬 시험에서 같이 돌린다.

mod 의 시험은 herdr-mod/here-usage/test/ 에 있고(설치되지 않는다) `node --test` 로 돈다.
node 가 없는 맥에서는 건너뛴다.
"""
import os
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "herdr-mod" / "here-usage"


@unittest.skipUnless(shutil.which("node"), "node 가 없음")
class UsageModNodeTests(unittest.TestCase):
    def test_node_suite_passes(self):
        res = subprocess.run(
            ["node", "--test", "test/"],
            cwd=str(MOD),
            capture_output=True,
            text=True,
            timeout=300,
            env={**os.environ, "NODE_NO_WARNINGS": "1"},
        )
        tail = (res.stdout + res.stderr)[-4000:]
        self.assertEqual(res.returncode, 0, tail)
        self.assertRegex(res.stdout, r"ℹ fail 0")

    def test_no_features_js_copy_is_committed_in_the_mod(self):
        # features.js 는 설치 때 _shared 에서 복사된다 — mod 폴더에 사본을 두면 등록부가 두 벌이 된다.
        self.assertFalse((MOD / "features.js").exists())

    def test_upstream_licenses_ship_with_the_fork(self):
        names = sorted(p.name for p in (MOD / "LICENSES").iterdir())
        self.assertIn("herdr-usage-limits-MIT.txt", names)
        self.assertIn("herdr-powertools-Apache-2.0.txt", names)
        self.assertIn("herdr-over9k-MIT.txt", names)
        self.assertTrue((REPO / "THIRD_PARTY.md").exists())


if __name__ == "__main__":
    unittest.main()
