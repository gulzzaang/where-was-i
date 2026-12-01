"""Task 2: 훅이 Bash 명령에서 relay · agy · OpenCode · Codex 실행을 알아봐 적는지 검증."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import wwi_hook  # noqa: E402

HOOK_SCRIPT = str(REPO / "wwi_hook.py")


class CliCommandParseTests(unittest.TestCase):
    def test_cli_of_command_relay(self):
        cmd = "cd /x && python3 ~/.claude/tools/relay/relay.py --run /r/a --repo /w"
        got = wwi_hook.cli_of_command(cmd)
        self.assertIsInstance(got, dict)
        self.assertEqual(got["kind"], "relay")
        self.assertEqual(got["run"], "/r/a")
        self.assertEqual(got["repo"], "/w")
        self.assertEqual(got["brief"], "지시서.md")

        # ~ 펼침, --brief 지정, 앞의 환경 변수 · nohup · timeout 건너뛰기
        cmd2 = "FOO=1 nohup timeout 60 python ~/tools/relay/relay.py --run ~/runs/b --repo /w2 --brief spec.md"
        got2 = wwi_hook.cli_of_command(cmd2)
        self.assertIsInstance(got2, dict)
        self.assertEqual(got2["kind"], "relay")
        self.assertEqual(got2["run"], os.path.expanduser("~/runs/b"))
        self.assertEqual(got2["repo"], "/w2")
        self.assertEqual(got2["brief"], "spec.md")

    def test_cli_of_command_agy_opencode_codex(self):
        got_agy = wwi_hook.cli_of_command('agy -p "로그인 구조 조사해 줘" --model gemini-4-neon-high')
        self.assertIsInstance(got_agy, dict)
        self.assertEqual(got_agy["kind"], "agy")
        self.assertEqual(got_agy["prompt"], "로그인 구조 조사해 줘")
        self.assertEqual(got_agy["model"], "gemini-4-neon-high")

        got_oc = wwi_hook.cli_of_command('opencode run -m deepseek-v4.1-flash "pmap 테스트 고쳐"')
        self.assertIsInstance(got_oc, dict)
        self.assertEqual(got_oc["kind"], "opencode")
        self.assertEqual(got_oc["prompt"], "pmap 테스트 고쳐")
        self.assertEqual(got_oc["model"], "deepseek-v4.1-flash")

        got_cx = wwi_hook.cli_of_command('codex exec -m gpt-5.4 "README 오타 고쳐"')
        self.assertIsInstance(got_cx, dict)
        self.assertEqual(got_cx["kind"], "codex")
        self.assertEqual(got_cx["prompt"], "README 오타 고쳐")
        self.assertEqual(got_cx["model"], "gpt-5.4")

        # 모델이 없으면 빈 문자열, codex 뒤에 바로 프롬프트가 와도 인식
        got_cx_plain = wwi_hook.cli_of_command('codex "짧은 수정 부탁"')
        self.assertIsInstance(got_cx_plain, dict)
        self.assertEqual(got_cx_plain["kind"], "codex")
        self.assertEqual(got_cx_plain["prompt"], "짧은 수정 부탁")
        self.assertEqual(got_cx_plain["model"], "")

        # 긴 프롬프트는 160자로 줄인다
        long_prompt = "가" * 220
        got_long = wwi_hook.cli_of_command(f'agy -p "{long_prompt}"')
        self.assertIsInstance(got_long, dict)
        self.assertLessEqual(len(got_long["prompt"]), 160)
        self.assertEqual(got_long["model"], "")

    def test_cli_of_command_ignores_mentions(self):
        # Review Focus 1: 단순 언급 · 파일 보기 · 버전 확인 · 데몬 실행은 CLI 실행으로 잡지 않는다
        ignored = [
            "grep relay.py x",
            "cat ~/.claude/tools/relay/relay.py",
            'echo "agy -p 해 줘"',
            'echo "foo && agy -p 해 줘"',
            "agy --version",
            "opencode serve --service",
            "codex",
            "git status",
        ]
        for cmd in ignored:
            with self.subTest(cmd=cmd):
                self.assertIsNone(wwi_hook.cli_of_command(cmd))

    def test_cli_of_command_relay_env_path(self):
        # WWI_RELAY 로 relay.py 가 아닌 이름 · 경로를 쓸 수 있다
        cmd = "python3 /opt/tools/runner.py --run /r/a --repo /w"
        self.assertIsNone(wwi_hook.cli_of_command(cmd))
        with patch.dict(os.environ, {"WWI_RELAY": "/opt/tools/runner.py"}):
            got = wwi_hook.cli_of_command(cmd)
        self.assertIsInstance(got, dict)
        self.assertEqual(got["kind"], "relay")
        self.assertEqual(got["run"], "/r/a")


class CliHookEventTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-cli-hook-")
        self.home = Path(self.tmp) / "home"
        self.home.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HC_TERMINAL_ID": "t42",
            "WWI_SESSION_PID": str(os.getpid()),
            "WWI_SKIP_LIVE_AGENTS": "1",
        }
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_hook(self, payload):
        return subprocess.run(
            [sys.executable, HOOK_SCRIPT],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            capture_output=True,
            env=self.env,
            timeout=10,
        )

    def test_hook_writes_cli_with_bg(self):
        sid = "sess-cli-bg"
        r = self.run_hook({
            "session_id": sid,
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_use_id": "tu-relay-1",
            "tool_input": {
                "command": "python3 ~/.claude/tools/relay/relay.py --run /r/a --repo /w",
                "run_in_background": True,
            },
        })
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")

        ev_file = self.home / ".cache" / "where-was-i" / "hooks" / "events" / f"{sid}.jsonl"
        events = [json.loads(line) for line in ev_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        pre = [e for e in events if e.get("ev") == "pre_tool"]
        self.assertEqual(len(pre), 1)
        info = pre[0]["info"]
        self.assertEqual(info["act"], "relay 에 맡기는 중")
        self.assertEqual(info["cli"]["kind"], "relay")
        self.assertEqual(info["cli"]["run"], "/r/a")
        self.assertEqual(info["cli"]["repo"], "/w")
        self.assertIs(info["cli"]["bg"], True)

        # 다른 상대 이름과 포그라운드(bg=False), 일반 명령(cli 키 없음)
        cases = [
            ('agy -p "조사"', "agy 에 맡기는 중", "agy"),
            ('opencode run -m m1 "구현"', "OpenCode 에 맡기는 중", "opencode"),
            ('codex exec "리뷰"', "Codex 에 맡기는 중", "codex"),
        ]
        for cmd, expected_act, expected_kind in cases:
            with self.subTest(cmd=cmd):
                info_fg = wwi_hook.summarize_tool_input("Bash", {"command": cmd, "run_in_background": False})
                self.assertEqual(info_fg["act"], expected_act)
                self.assertEqual(info_fg["cli"]["kind"], expected_kind)
                self.assertIs(info_fg["cli"]["bg"], False)

        info_plain = wwi_hook.summarize_tool_input("Bash", {"command": "pytest tests/"})
        self.assertNotIn("cli", info_plain)


if __name__ == "__main__":
    unittest.main()
