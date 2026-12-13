"""relay 카드의 단계 자세히(relay 객체): 되돌림 · 까닭 한 줄 · 테스트 증거(tested/reported) · 조용한 시간 · 남은 단계."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import pmap  # noqa: E402

# 실제 relay 기록(20261206-1300-wwi-rex-light)에서 경로만 바꿔 옮긴 진행.md
HEAD = ("- 12:57:01 시작 — 저장소 /w · 브랜치 feat/x · base b916237be5 · 테스트 먼저 agy gemini-4-neon-high"
        " · 구현 opencode opencode-go/deepseek-v4.1-flash → agy gemini-4-neon-high · 리뷰 agy claude-opus-5-5-high")
UNTIL_IMPL = [
    HEAD,
    "- 12:57:01 테스트 0 시작",
    "- 12:57:23 테스트 0 통과",
    "- 12:57:28 테스트 먼저 시작(agy gemini-4-neon-high)",
    "- 13:03:25 테스트 먼저 끝 — SUCCESS, 356초",
    "- 13:03:25 테스트 먼저 시작",
    "- 13:03:46 테스트 먼저 실패",
    "- 13:03:46 구현 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
]
FULL = UNTIL_IMPL + [
    "- 13:10:04 opencode 구현 끝 — SUCCESS, 377초",
    "- 13:10:04 테스트 1 시작",
    "- 13:10:25 테스트 1 통과",
    "- 13:10:31 리뷰 1 agy claude-opus-5-5-high 사용량 0% — 다음 담당으로",
    "- 13:10:35 리뷰 1 시작(agy gemini-4-neon-high)",
    "- 13:15:11 리뷰 1 끝 — 지적 있음 {'high': 1, 'mid': 3}",
    "- 13:15:11 반영1 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
    "- 13:18:31 opencode 반영1 끝 — SUCCESS, 200초",
    "- 13:18:31 테스트 2 시작",
    "- 13:18:56 테스트 2 통과",
    "- 13:19:04 리뷰 2 시작(agy gemini-4-neon-high · 앞 지적 확인 + 이번 diff 만)",
    "- 13:22:15 리뷰 2 끝 — 지적 있음 {'mid': 1, 'low': 2}",
    "- 13:22:16 반영2 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
    "- 13:23:41 opencode 반영2 끝 — SUCCESS, 85초",
    "- 13:23:41 테스트 3 시작",
    "- 13:24:06 테스트 3 통과",
    "- 13:24:16 리뷰 3 시작(agy gemini-4-neon-high · 앞 지적 확인 + 이번 diff 만)",
    "- 13:25:06 리뷰 3 끝 — 지적 없음 {}",
    "- 13:25:07 끝 — 끝남",
]
REVIEW_1 = "\n".join([
    "- [mid] rex/wwi_rex.py:902-918 — 창에 있던 세션이 끝나면 탭 이름이 되돌려지지 않는다",
    "- [high] [rex/wwi_rex.py:1171-1175](file:///w/rex/wwi_rex.py#L1171) — `apply_labels` 뒤 `window_labels` 를 갱신하지 않는다",
    "- [low] rex/wwi_rex.py:13 — import 가 두 번",
])
REVIEW_2 = "- [low] a.py:1 — 이름\n- [mid] rex/wwi_rex.py:1243 — 시그널이 오면 복구가 끊긴다\n"


def _test_file(run, n, code=0, body=""):
    (run / f"테스트-{n}.txt").write_text(f"$ python3 -m unittest\nexit={code}\n\n{body}\n", encoding="utf-8")


class RelayStepsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wwi-relay-steps-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        (self.run_dir / "지시서.md").write_text("# 탭 이름\n\n## 테스트 명령\n`python3 -m unittest`\n", encoding="utf-8")

    def write(self, lines):
        (self.run_dir / "진행.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def steps(self, **kw):
        return pmap.relay_steps(str(self.run_dir), **kw)

    def test_finished_run_returned_reviews_with_reason(self):
        self.write(FULL)
        (self.run_dir / "리뷰-1.md").write_text(REVIEW_1, encoding="utf-8")
        (self.run_dir / "리뷰-2.md").write_text(REVIEW_2, encoding="utf-8")
        (self.run_dir / "리뷰-3.md").write_text("NO_FINDINGS\n", encoding="utf-8")
        for n in (0, 1, 2, 3):
            _test_file(self.run_dir, n)
        _test_file(self.run_dir, "먼저", 1)
        r = self.steps()
        self.assertTrue(r["ended"])
        self.assertEqual(r["verdict"], "끝남")
        self.assertNotIn("quiet_mins", r)
        names = [(s["name"], s["attempt"]) for s in r["steps"]]
        self.assertEqual(names, [("테스트 0", 1), ("테스트 먼저", 1), ("구현", 1), ("테스트", 1), ("리뷰", 1),
                                 ("반영", 1), ("테스트", 2), ("리뷰", 2), ("반영", 2), ("테스트", 3), ("리뷰", 3)])
        by = {(s["name"], s["attempt"]): s for s in r["steps"]}
        rv1 = by[("리뷰", 1)]
        self.assertEqual(rv1["state"], "returned")
        self.assertEqual(rv1["reason"], "[high] wwi_rex.py:1171-1175 — `apply_labels` 뒤 `window_labels` 를 갱신하지 않는다")
        self.assertEqual(rv1["model"], "gemini-4-neon-high")  # 사용량 바닥 줄이 아니라 실제로 시작한 담당
        self.assertEqual(rv1["via"], "agy")
        self.assertEqual(rv1["counts"], {"high": 1, "mid": 3})
        self.assertEqual(by[("리뷰", 2)]["state"], "returned")
        self.assertTrue(by[("리뷰", 2)]["reason"].startswith("[mid] wwi_rex.py:1243"))
        self.assertEqual(by[("리뷰", 3)]["state"], "done")
        self.assertNotIn("reason", by[("리뷰", 3)])
        impl = by[("구현", 1)]
        self.assertEqual((impl["via"], impl["model"], impl["result"], impl["secs"]),
                         ("opencode", "deepseek-v4.1-flash", "SUCCESS", 377))
        self.assertEqual(impl["time"], "13:03")
        tf = by[("테스트 먼저", 1)]
        self.assertEqual((tf["result"], tf["tests"], tf["model"]), ("SUCCESS", "실패", "gemini-4-neon-high"))
        self.assertTrue(all(s["state"] in ("done", "returned") for s in r["steps"]))

    def test_evidence_tested_vs_reported(self):
        self.write(FULL)
        for n in (0, 1, 3):
            _test_file(self.run_dir, n)
        (self.run_dir / "테스트-2.txt").write_text("돌리기 전에 멈춤\n", encoding="utf-8")  # exit= 줄 없음
        by = {(s["name"], s["attempt"]): s for s in self.steps()["steps"]}
        self.assertEqual(by[("구현", 1)]["evidence"], "tested")  # 테스트-1.txt 가 돌았다
        self.assertEqual(by[("테스트", 1)]["evidence"], "tested")
        self.assertEqual(by[("반영", 1)]["evidence"], "reported")  # 테스트-2 가 실제로 안 돌았다
        self.assertEqual(by[("테스트", 2)]["evidence"], "reported")
        self.assertEqual(by[("반영", 2)]["evidence"], "tested")
        self.assertEqual(by[("테스트 먼저", 1)]["evidence"], "reported")  # 테스트-먼저.txt 없음
        self.assertEqual(by[("리뷰", 1)]["evidence"], "reported")

    def test_failed_test_sends_back(self):
        self.write([
            HEAD, "- 10:00:00 테스트 0 시작", "- 10:00:05 테스트 0 통과",
            "- 10:00:05 구현 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
            "- 10:05:00 opencode 구현 끝 — SUCCESS, 295초",
            "- 10:05:00 테스트 1 시작", "- 10:05:20 테스트 1 실패",
            "- 10:05:25 리뷰 1 시작(agy claude-opus-5-5-high)",
            "- 10:08:00 리뷰 1 끝 — 지적 있음 {'low': 1}",
            "- 10:08:00 반영1 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
        ])
        _test_file(self.run_dir, 1, 1, "test_x (t.T) ... FAIL\nFAILED (failures=1)")
        (self.run_dir / "리뷰-1.md").write_text("- [low] a.py:1 — 이름\n", encoding="utf-8")
        r = self.steps(working=True)
        by = {(s["name"], s["attempt"]): s for s in r["steps"]}
        t1 = by[("테스트", 1)]
        self.assertEqual(t1["state"], "returned")
        self.assertEqual(t1["reason"], "테스트 1 실패 — test_x (t.T) ... FAIL")
        self.assertEqual(by[("리뷰", 1)]["state"], "done")  # low 만이면 원인이 아니다
        self.assertEqual(by[("반영", 1)]["state"], "working")

    def test_in_progress_quiet_minutes_and_todo(self):
        self.write(UNTIL_IMPL)
        (self.run_dir / "지시서.md").write_text("# 탭 이름\n\n## 화면 확인\n- 열어 본다\n", encoding="utf-8")
        logs = self.run_dir / "logs"
        logs.mkdir()
        (logs / "구현-1.opencode.txt").write_text("…", encoding="utf-8")
        now = time.time()
        old = now - 600
        for p in [self.run_dir / "진행.md", self.run_dir / "지시서.md", logs / "구현-1.opencode.txt"]:
            os.utime(p, (old, old))
        r = self.steps(working=True, now=now)
        self.assertFalse(r["ended"])
        self.assertEqual(r["quiet_mins"], 10)
        self.assertEqual(r["step_mins"], 10)  # 구현 시작 줄이 마지막 줄
        states = [(s["name"], s["attempt"], s["state"]) for s in r["steps"]]
        self.assertEqual(states, [
            ("테스트 0", 1, "done"), ("테스트 먼저", 1, "done"), ("구현", 1, "working"),
            ("테스트", 1, "todo"), ("리뷰", 1, "todo"), ("화면 확인", 1, "todo"),
        ])
        todo_review = r["steps"][4]
        self.assertEqual((todo_review["via"], todo_review["model"]), ("agy", "claude-opus-5-5-high"))
        self.assertNotIn("evidence", r["steps"][2])  # 끝나지 않은 단계는 증거를 말하지 않는다

        # 로그가 방금 바뀌었으면 조용하지 않다
        os.utime(logs / "구현-1.opencode.txt", (now - 30, now - 30))
        self.assertEqual(self.steps(working=True, now=now)["quiet_mins"], 0)

        # 프로세스가 사라진 경우(working=False): 남은 단계 · 조용한 시간 없이 끝나지 않음으로
        r2 = self.steps(working=False, now=now)
        self.assertNotIn("quiet_mins", r2)
        self.assertEqual(r2["steps"][-1]["name"], "구현")
        self.assertEqual(r2["steps"][-1]["state"], "done")
        self.assertEqual(r2["steps"][-1]["result"], "끝나지 않음")

    def test_ended_without_step_end_line(self):
        self.write([
            HEAD, "- 23:11:15 테스트 0 시작", "- 23:11:15 테스트 0 통과",
            "- 23:18:00 구현 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
            "- 23:20:06 opencode 구현 끝 — SUCCESS, 125초",
            "- 23:20:16 리뷰 1 시작(agy gemini-4-neon-high)",
            "- 23:23:43 끝 — 멈춤 — 리뷰 뒤 커밋 안 된 변경이 생김, Claude 가 확인",
        ])
        r = self.steps(working=True)
        self.assertTrue(r["ended"])
        rv = r["steps"][-1]
        self.assertEqual((rv["name"], rv["state"], rv["end"], rv["secs"]), ("리뷰", "done", "23:23:43", 207))
        self.assertTrue(rv["result"].startswith("멈춤 — 리뷰 뒤"))

    def test_agy_fallback_updates_same_step(self):
        self.write([
            HEAD,
            "- 09:00:00 구현 을 OpenCode opencode-go/deepseek-v4.1-flash 로 넘김",
            "- 09:01:00 opencode 구현 끝 — ERROR, 60초",
            "- 09:01:00 opencode opencode-go/deepseek-v4.1-flash 실패 — 다음 담당으로",
            "- 09:01:01 agy 구현 시작(모델 gemini-4-neon-high)",
            "- 09:09:01 agy 구현 끝 — SUCCESS, 480초",
            "- 09:09:02 끝 — 끝남 — 쓸 만한 리뷰 없음",
        ])
        impl = [s for s in self.steps()["steps"] if s["name"] == "구현"]
        self.assertEqual(len(impl), 2)  # 실패한 시도와 넘겨받은 시도
        self.assertEqual((impl[0]["result"], impl[0]["ok"]), ("ERROR", False))
        self.assertEqual((impl[1]["via"], impl[1]["model"], impl[1]["result"]), ("agy", "gemini-4-neon-high", "SUCCESS"))

    def test_cli_card_carries_relay_object(self):
        self.write(UNTIL_IMPL)
        cards = pmap.cli_cards([{"id": "r1", "kind": "relay", "state": "working", "start": time.time() - 60,
                                 "run": str(self.run_dir), "brief": "지시서.md"}], table={})
        self.assertEqual(len(cards), 1)
        rel = cards[0]["relay"]
        self.assertEqual(rel["steps"][2]["name"], "구현")
        self.assertEqual(rel["steps"][2]["state"], "working")
        self.assertIn("quiet_mins", rel)
        self.assertEqual(cards[0]["cells"][2], ["구현", "working"])  # 기존 단계 칸은 그대로

    def test_missing_run_folder(self):
        r = pmap.relay_steps(str(self.tmp / "none"), working=True)
        self.assertEqual(r["steps"][0]["state"], "todo")
        self.assertFalse(r["ended"])


if __name__ == "__main__":
    unittest.main()
