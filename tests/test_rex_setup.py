"""Rex 설치 스크립트(scripts/rex_setup.py) 테스트."""
import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = str(REPO / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import herdr_setup  # noqa: E402

START_MARKER = "-- where-was-i:start (scripts/rex_setup.py 가 관리)"
END_MARKER = "-- where-was-i:end"
INSTALL_DONE_MSG = "⌘⇧I 로 오른쪽 패널 열기 · 닫기 (명령 팔레트: where was i)"
PANEL_ABS = str((REPO / "rex" / "wwi_rex.py").resolve())


class RexSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wwi-rex-setup-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.trash = self.home / ".Trash"
        self.trash.mkdir(parents=True)
        self.rex_dir = self.home / ".config" / "rex"
        self.init_path = self.rex_dir / "init.lua"
        self.lua_path = self.rex_dir / "where-was-i.lua"
        self.claude_dir = self.home / ".claude"
        self.claude_dir.mkdir(parents=True)
        self.claude_settings = self.claude_dir / "settings.json"
        self.rex_setup = importlib.import_module("rex_setup")

    def _patched_env(self, mock_install_hooks=None, mock_uninstall_hooks=None, mock_reload=True):
        stack = contextlib.ExitStack()
        rs = self.rex_setup
        stack.enter_context(patch.object(rs, "REX_DIR", self.rex_dir if isinstance(rs.REX_DIR, Path) else str(self.rex_dir)))
        stack.enter_context(patch.object(rs, "INIT", self.init_path if isinstance(rs.INIT, Path) else str(self.init_path)))
        stack.enter_context(patch.object(rs, "LUA", self.lua_path if isinstance(rs.LUA, Path) else str(self.lua_path)))
        stack.enter_context(patch.object(herdr_setup, "HOME", str(self.home)))
        stack.enter_context(patch.object(herdr_setup, "CLAUDE_DIR", str(self.claude_dir)))
        stack.enter_context(patch.object(herdr_setup, "CLAUDE_SETTINGS", str(self.claude_settings)))
        for attr, val in (("HOME", self.home), ("CLAUDE_DIR", self.claude_dir), ("CLAUDE_SETTINGS", self.claude_settings)):
            if hasattr(rs, attr):
                cur = getattr(rs, attr)
                stack.enter_context(patch.object(rs, attr, val if isinstance(cur, Path) else str(val)))

        if mock_install_hooks is not None:
            stack.enter_context(patch.object(herdr_setup, "install_hooks", mock_install_hooks))
            if hasattr(rs, "install_hooks"):
                stack.enter_context(patch.object(rs, "install_hooks", mock_install_hooks))
        if mock_uninstall_hooks is not None:
            stack.enter_context(patch.object(herdr_setup, "uninstall_hooks", mock_uninstall_hooks))
            if hasattr(rs, "uninstall_hooks"):
                stack.enter_context(patch.object(rs, "uninstall_hooks", mock_uninstall_hooks))
        if mock_reload:
            fake_ok = subprocess.CompletedProcess(["rex", "config", "reload"], 0, stdout="", stderr="")
            stack.enter_context(patch("subprocess.run", return_value=fake_ok))
        return stack

    def test_install_twice_idempotent_backup_and_lua_content(self):
        self.rex_dir.mkdir(parents=True)
        original_init = '-- 원래 Rex 설정\nrex.bind("cmd+t", "tab_new")\n'
        self.init_path.write_text(original_init, encoding="utf-8")

        fake_install_hooks = MagicMock(return_value=True)
        buf = io.StringIO()
        with self._patched_env(mock_install_hooks=fake_install_hooks), contextlib.redirect_stdout(buf):
            res1 = self.rex_setup.install()
            res2 = self.rex_setup.install()

        self.assertIn(res1, (0, None))
        self.assertIn(res2, (0, None))

        # init.lua: 원래 내용 유지 + start~end 블록 한 번만 + 백업 생성
        init_text = self.init_path.read_text(encoding="utf-8")
        self.assertIn('-- 원래 Rex 설정\nrex.bind("cmd+t", "tab_new")', init_text)
        self.assertEqual(init_text.count(START_MARKER), 1)
        self.assertEqual(init_text.count(END_MARKER), 1)
        self.assertIn("dofile(", init_text)
        self.assertIn("where-was-i.lua", init_text)

        backup_path = self.rex_dir / "init.lua.bak-where-was-i"
        self.assertTrue(backup_path.exists(), "init.lua.bak-where-was-i 백업이 생기지 않음")
        self.assertEqual(backup_path.read_text(encoding="utf-8"), original_init)

        # Lua 파일: 패널 절대 경로 · 단축키 · 액션 내용 확인
        self.assertTrue(self.lua_path.exists())
        lua_text = self.lua_path.read_text(encoding="utf-8")
        self.assertIn("-- where was i — Rex 오른쪽 패널 (scripts/rex_setup.py 가 쓴 파일, 고치지 말 것)", lua_text)
        self.assertIn('local WWI_LABEL = "where was i"', lua_text)
        self.assertIn(PANEL_ABS, lua_text)
        self.assertIn('name = "wwi_toggle"', lua_text)
        self.assertIn('title = "where was i 패널 열기 · 닫기"', lua_text)
        self.assertIn('rex.bind("shift+cmd+i", "wwi_toggle")', lua_text)
        self.assertIn('rex.bind("shift+cmd+[KeyI]", "wwi_toggle")', lua_text)

        # 안내 문구와 훅 설치 호출 확인
        self.assertIn(INSTALL_DONE_MSG, buf.getvalue())
        self.assertTrue(fake_install_hooks.called)

    def test_install_skips_hooks_if_already_present(self):
        self.claude_settings.write_text(
            json.dumps(
                {
                    "hooks": {
                        "SessionStart": [
                            {"hooks": [{"type": "command", "command": 'python3 "/repo/wwi_hook.py"', "timeout": 3}]}
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )
        fake_install_hooks = MagicMock(return_value=True)
        with self._patched_env(mock_install_hooks=fake_install_hooks), contextlib.redirect_stdout(io.StringIO()):
            self.rex_setup.install()

        fake_install_hooks.assert_not_called()

    def test_uninstall_removes_only_block_trashes_lua_and_keeps_hooks(self):
        self.rex_dir.mkdir(parents=True)
        original_init = '-- 원래 Rex 설정\nrex.bind("cmd+t", "tab_new")\n'
        self.init_path.write_text(original_init, encoding="utf-8")

        fake_install_hooks = MagicMock(return_value=True)
        fake_uninstall_hooks = MagicMock(return_value=0)
        buf = io.StringIO()
        with self._patched_env(
            mock_install_hooks=fake_install_hooks,
            mock_uninstall_hooks=fake_uninstall_hooks,
        ):
            with contextlib.redirect_stdout(io.StringIO()):
                self.rex_setup.install()
            with contextlib.redirect_stdout(buf):
                res = self.rex_setup.uninstall()

        self.assertIn(res, (0, None))
        after_init = self.init_path.read_text(encoding="utf-8")
        self.assertIn('-- 원래 Rex 설정\nrex.bind("cmd+t", "tab_new")', after_init)
        self.assertNotIn(START_MARKER, after_init)
        self.assertNotIn(END_MARKER, after_init)

        # Lua 파일은 휴지통으로
        self.assertFalse(self.lua_path.exists())
        trashed = [p.name for p in self.trash.iterdir()]
        self.assertTrue(any(name.startswith("where-was-i.lua-") for name in trashed), msg=f"trashed={trashed}")

        # 훅은 지우지 않고 안내만 한다
        fake_uninstall_hooks.assert_not_called()
        self.assertIn("herdr_setup.py uninstall", buf.getvalue())

    def test_install_succeeds_when_rex_not_in_path(self):
        fake_install_hooks = MagicMock(return_value=True)
        buf = io.StringIO()
        with self._patched_env(mock_install_hooks=fake_install_hooks, mock_reload=False), \
                patch.dict(os.environ, {"PATH": ""}, clear=False), \
                contextlib.redirect_stdout(buf):
            res = self.rex_setup.install()

        self.assertIn(res, (0, None))
        self.assertTrue(self.lua_path.exists())
        self.assertTrue(self.init_path.exists())

        # CLI 실행도 PATH 가 비어 있을 때 종료 코드 0 으로 끝난다(임시 HOME 사용)
        cli_home = Path(self.tmp.name) / "cli-home"
        cli_home.mkdir()
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts" / "rex_setup.py"), "install"],
            env={"HOME": str(cli_home), "PATH": ""},
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertTrue((cli_home / ".config" / "rex" / "where-was-i.lua").exists())
        self.assertTrue((cli_home / ".config" / "rex" / "init.lua").exists())

    def test_status_prints_lua_init_and_hooks(self):
        fake_install_hooks = MagicMock(return_value=True)
        buf = io.StringIO()
        with self._patched_env(mock_install_hooks=fake_install_hooks):
            with contextlib.redirect_stdout(io.StringIO()):
                self.rex_setup.install()
            with contextlib.redirect_stdout(buf):
                res = self.rex_setup.status()

        self.assertIn(res, (0, None))
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        self.assertGreaterEqual(len(lines), 3)


if __name__ == "__main__":
    unittest.main()
