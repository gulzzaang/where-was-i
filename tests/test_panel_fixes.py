"""패널 자료 고침(12-01): 서브에이전트 없이 일한 세션의 카드, 하위 폴더 계획서 경로."""
import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
os.environ.setdefault("WWI_SKIP_LIVE_AGENTS", "1")
import pmap  # noqa: E402


def _turn(ts, said, work=True):
    return {"ts": ts, "time": ts[11:16], "date": ts[:10], "said": said, "short": said, "kind": "", "asked": "",
            "first": "", "last": "끝", "last_time": "", "helpers": [], "files": [], "commits": [], "tests": [],
            "acts": [], "state": "done", "hids": [], "work": work, "acts_full": []}


class BindTurnsWithoutHelpersTests(unittest.TestCase):
    def test_direct_cards_kept_when_no_phases(self):
        # 서브에이전트를 한 번도 안 쓴 세션: phases 가 [] 로 와도 「세션이 직접 한 일」 카드가 m 에 남는다
        m = {"phases": [], "turns": [_turn("2026-12-01T06:17:29.000Z", "계획서 써줘"),
                                     _turn("2026-12-01T07:02:34.000Z", "넓은 보드 빼", work=False),
                                     _turn("2026-12-01T07:09:49.000Z", "필터 넣어")]}
        pmap.bind_turns(m, live_working=False)
        self.assertEqual(len(m["phases"]), 1)
        cards = m["phases"][0]["cards"]
        self.assertEqual(len(cards), 2)
        self.assertEqual(sum(len(c["turns"]) for c in cards), 3)

    def test_direct_cards_kept_when_phases_missing(self):
        m = {"turns": [_turn("2026-12-01T06:17:29.000Z", "고쳐줘")]}
        pmap.bind_turns(m, live_working=True)
        self.assertEqual(len(m["phases"]), 1)
        self.assertEqual(len(m["phases"][0]["cards"]), 1)


class PlanPathTests(unittest.TestCase):
    def test_plan_paths(self):
        yes = ["docs/plans/a.md", "/x/docs/plans/where-was-i/where-was-i-board-plan.md", "/x/plan-board.md",
               "/x/where-was-i-board-plan.md", "/x/구현 계획.md", "/x/plan/a/b.md"]
        no = ["/x/docs/specs/where-was-i/design.md", "/x/explain.md", "/x/planet.md", "/x/plans.txt"]
        for p in yes:
            self.assertTrue(pmap.PLAN_PATH.search(p), p)
        for p in no:
            self.assertFalse(pmap.PLAN_PATH.search(p), p)


if __name__ == "__main__":
    unittest.main()
