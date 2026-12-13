import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
PMAP_SCRIPT = str(REPO / "pmap.py")
PANEL_MAIN_JS = REPO / "herdr-mod" / "here" / "main.js"
SCRIPTS_DIR = str(REPO / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import herdr_setup  # noqa: E402


BASE_CHANGED_MSG = "herdr 기본 Agents 목록이 바뀌었음 — here-agents 를 다시 맞춰야 함"


def _git(cwd, *args):
    res = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


class UpdateConstantsTests(unittest.TestCase):
    def test_update_constants_defined(self):
        self.assertEqual(herdr_setup.AUTO_FLAG, os.path.join(herdr_setup.CACHE, "auto-update.on"))
        self.assertEqual(herdr_setup.UPDATE_STAMP, os.path.join(herdr_setup.CACHE, "update.stamp"))
        self.assertEqual(herdr_setup.UPDATE_LOG, os.path.join(herdr_setup.CACHE, "update.log"))
        self.assertEqual(herdr_setup.UPDATE_WARN, os.path.join(herdr_setup.CACHE, "update.warn"))


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-update-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

        self.home = Path(self.tmp) / "home"
        self.trash = self.home / ".Trash"
        self.app_dir = self.home / ".config" / "herdr-app"
        self.cache_dir = self.home / ".cache" / "where-was-i"
        self.claude_dir = self.home / ".claude"
        self.trash.mkdir(parents=True)
        self.app_dir.mkdir(parents=True)
        self.cache_dir.mkdir(parents=True)
        self.claude_dir.mkdir(parents=True)

        # 임시 git 원격(bare) + 푸시용 클론 + 작업본 클론 구성
        self.bare = Path(self.tmp) / "remote.git"
        self.pusher = Path(self.tmp) / "pusher"
        self.work = Path(self.tmp) / "work"
        subprocess.run(["git", "init", "--bare", str(self.bare)], capture_output=True, text=True, check=True)
        _git(self.bare, "symbolic-ref", "HEAD", "refs/heads/main")
        subprocess.run(["git", "clone", str(self.bare), str(self.pusher)], capture_output=True, text=True, check=True)
        self._config_git(self.pusher)

        # 초기 파일 작성 및 push
        (self.pusher / "pmap.py").write_text("# stub pmap\n", encoding="utf-8")
        (self.pusher / "wwi_hook.py").write_text("# stub hook\n", encoding="utf-8")
        panel_src = self.pusher / "herdr-mod" / "here"
        agents_src = self.pusher / "herdr-mod" / "here-agents"
        usage_src = self.pusher / "herdr-mod" / "here-usage"
        panel_src.mkdir(parents=True)
        agents_src.mkdir(parents=True)
        usage_src.mkdir(parents=True)
        (panel_src / "mod.json").write_text('{"place": "none", "title": "Here"}\n', encoding="utf-8")
        (panel_src / "main.js").write_text('const P = "__WWI_PMAP__"; // panel v1\n', encoding="utf-8")
        (agents_src / "mod.json").write_text('{ "place": "none", "title": "Agents" }\n', encoding="utf-8")
        (agents_src / "main.js").write_text('const P = "__WWI_PMAP__"; // agents v1\n', encoding="utf-8")
        (usage_src / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }\n', encoding="utf-8")
        (usage_src / "main.js").write_text("export default class CliUsage {} // usage v1\n", encoding="utf-8")
        _git(self.pusher, "add", ".")
        _git(self.pusher, "commit", "-m", "init")
        _git(self.pusher, "push", "-u", "origin", "main")

        subprocess.run(["git", "clone", str(self.bare), str(self.work)], capture_output=True, text=True, check=True)
        self._config_git(self.work)

        # 임시 설치 상태 구성(패널 · 합친 Agents 목록 · 레이아웃 · 단축키 · 훅이 이미 깔린 상태)
        self.panel_dst = self.app_dir / "mods" / "here"
        self.agents_dst = self.app_dir / "mods" / "here-agents"
        self.usage_dst = self.app_dir / "mods" / "here-usage"
        self.board_dst = self.app_dir / "mods" / "where-was-i-board"
        self.panel_dst.mkdir(parents=True)
        self.agents_dst.mkdir(parents=True)
        self.usage_dst.mkdir(parents=True)
        pmap_str = str(self.work / "pmap.py")
        (self.panel_dst / "mod.json").write_text('{"place": "none", "title": "Here"}\n', encoding="utf-8")
        (self.panel_dst / "main.js").write_text(f'const P = "{pmap_str}"; // panel v1\n', encoding="utf-8")
        (self.agents_dst / "mod.json").write_text('{ "place": "none", "title": "Agents" }\n', encoding="utf-8")
        (self.agents_dst / "main.js").write_text(f'const P = "{pmap_str}"; // agents v1\n', encoding="utf-8")
        (self.usage_dst / "mod.json").write_text('{ "place": "none", "title": "CLI 사용량" }\n', encoding="utf-8")
        (self.usage_dst / "main.js").write_text("export default class CliUsage {} // usage v1\n", encoding="utf-8")

        self.layout_path = self.app_dir / "layouts" / "main-progress.json"
        self.layout_path.parent.mkdir(parents=True)
        self.layout_path.write_text(json.dumps({
            "id": "root",
            "children": [
                {
                    "id": "sidebar-lists",
                    "children": [
                        {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
                        {"id": "agents", "type": "block", "content": {"mod": "here-agents"}, "size": {"weight": 1.6}},
                    ],
                },
                {
                    "id": "work-body",
                    "children": [
                        {"id": "main", "type": "block", "content": {"mod": "terminal"}},
                        {"id": "here", "type": "block", "content": {"mod": "here"}},
                    ],
                },
            ],
        }, ensure_ascii=False), encoding="utf-8")

        self.keys_path = self.app_dir / "keys.json"
        self.keys_path.write_text(json.dumps({
            "global": {"cmd-shift-i": "layout.toggle:here"},
            "layout:main": {"cmd-alt-i": "layout.switch:main-progress"},
            "layout:main-progress": {
                "cmd-alt-i": "layout.switch:main",
                "cmd-alt-w": "here-agents.next",
            },
        }, ensure_ascii=False), encoding="utf-8")

        self.settings_path = self.claude_dir / "settings.json"
        self.settings_path.write_text(json.dumps({
            "hooks": {
                "SessionStart": [
                    {"hooks": [{"type": "command", "command": f'python3 "{self.work / "wwi_hook.py"}"', "timeout": 3}]}
                ]
            }
        }, ensure_ascii=False), encoding="utf-8")

        self.auto_flag = self.cache_dir / "auto-update.on"
        self.update_stamp = self.cache_dir / "update.stamp"
        self.update_log = self.cache_dir / "update.log"
        self.update_warn = self.cache_dir / "update.warn"

        patches = [
            patch.object(herdr_setup, "HOME", str(self.home)),
            patch.object(herdr_setup, "APP", str(self.app_dir)),
            patch.object(herdr_setup, "REPO", str(self.work)),
            patch.object(herdr_setup, "HOOK_SCRIPT", str(self.work / "wwi_hook.py")),
            patch.object(herdr_setup, "MOD_SRC", str(self.work / "herdr-mod" / "here")),
            patch.object(herdr_setup, "MOD_DST", str(self.panel_dst)),
            patch.object(herdr_setup, "AGENTS_SRC", str(self.work / "herdr-mod" / "here-agents"), create=True),
            patch.object(herdr_setup, "AGENTS_DST", str(self.agents_dst), create=True),
            patch.object(herdr_setup, "USAGE_SRC", str(self.work / "herdr-mod" / "here-usage"), create=True),
            patch.object(herdr_setup, "USAGE_DST", str(self.usage_dst), create=True),
            patch.object(herdr_setup, "AGENTS_BASE", str(self.work / "herdr-mod" / "here-agents" / "BASE.sha256"), create=True),
            patch.object(herdr_setup, "HERDR_AGENTS_JS", str(self.app_dir / "mods" / "agents" / "main.js"), create=True),
            patch.object(herdr_setup, "BOARD_DST", str(self.board_dst), create=True),
            patch.object(herdr_setup, "LAYOUT", str(self.layout_path)),
            patch.object(herdr_setup, "KEYS", str(self.keys_path)),
            patch.object(herdr_setup, "CACHE", str(self.cache_dir)),
            patch.object(herdr_setup, "CLAUDE_DIR", str(self.claude_dir)),
            patch.object(herdr_setup, "CLAUDE_SETTINGS", str(self.settings_path)),
            patch.object(herdr_setup, "AUTO_FLAG", str(self.auto_flag), create=True),
            patch.object(herdr_setup, "UPDATE_STAMP", str(self.update_stamp), create=True),
            patch.object(herdr_setup, "UPDATE_LOG", str(self.update_log), create=True),
            patch.object(herdr_setup, "UPDATE_WARN", str(self.update_warn), create=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        p_install = patch.object(herdr_setup, "install")
        p_install_hooks = patch.object(herdr_setup, "install_hooks", return_value=True)
        p_check = patch.object(herdr_setup, "check")
        p_base_changed = patch.object(herdr_setup, "agents_base_changed", return_value=False, create=True)
        self.mock_install = p_install.start()
        self.mock_install_hooks = p_install_hooks.start()
        self.mock_check = p_check.start()
        self.mock_base_changed = p_base_changed.start()
        self.addCleanup(p_base_changed.stop)
        self.addCleanup(p_check.stop)
        self.addCleanup(p_install_hooks.stop)
        self.addCleanup(p_install.stop)

    def _config_git(self, repo):
        _git(repo, "config", "user.name", "Test User")
        _git(repo, "config", "user.email", "test@example.com")

    def _push_agents_main_js_change(self, content):
        (self.pusher / "herdr-mod" / "here-agents" / "main.js").write_text(content, encoding="utf-8")
        _git(self.pusher, "add", "herdr-mod/here-agents/main.js")
        _git(self.pusher, "commit", "-m", "update agents main.js")
        _git(self.pusher, "push", "origin", "main")
        return _git(self.pusher, "rev-parse", "HEAD")

    def test_can_pull_reasons(self):
        self.assertEqual(herdr_setup.can_pull(str(self.work)), (True, ""))

        # 고친 파일이 있음
        dirty = self.work / "scratch.txt"
        dirty.write_text("wip", encoding="utf-8")
        self.assertEqual(herdr_setup.can_pull(str(self.work)), (False, "고친 파일이 있음"))
        dirty.unlink()

        # 올리지 않은 커밋이 있음
        (self.work / "local.txt").write_text("ahead", encoding="utf-8")
        _git(self.work, "add", "local.txt")
        _git(self.work, "commit", "-m", "local commit")
        self.assertEqual(herdr_setup.can_pull(str(self.work)), (False, "올리지 않은 커밋이 있음"))

        # 따라가는 원격 브랜치 없음
        _git(self.work, "checkout", "-b", "no-upstream")
        self.assertEqual(herdr_setup.can_pull(str(self.work)), (False, "따라가는 원격 브랜치 없음"))

    def test_update_quiet_writes_results_to_log(self):
        # 뒤에서(--quiet) 돌 때도 결과는 update.log 에 남는다
        self._push_agents_main_js_change('const P = "__WWI_PMAP__"; // agents v2\n')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = herdr_setup.update(str(self.work), quiet=True)
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue(), "")
        log = self.update_log.read_text(encoding="utf-8")
        self.assertIn("바뀐 mod 파일", log)
        self.assertIn("main.js", log)

        # 건너뛴 이유도 남는다
        (self.work / "untracked.txt").write_text("작업 중", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            rc_skip = herdr_setup.update(str(self.work), quiet=True)
        self.assertEqual(rc_skip, 0)
        self.assertIn("건너뜀 — 고친 파일이 있음", self.update_log.read_text(encoding="utf-8"))

    def test_update_skips_dirty_worktree(self):
        self._push_agents_main_js_change('const P = "__WWI_PMAP__"; // agents v2\n')
        head_before = _git(self.work, "rev-parse", "HEAD")
        (self.work / "untracked.txt").write_text("작업 중", encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work))

        self.assertEqual(rc, 0)
        self.assertEqual(_git(self.work, "rev-parse", "HEAD"), head_before)

    def test_update_skips_when_ahead(self):
        self._push_agents_main_js_change('const P = "__WWI_PMAP__"; // agents v2\n')
        (self.work / "ahead.txt").write_text("로컬 커밋", encoding="utf-8")
        _git(self.work, "add", "ahead.txt")
        _git(self.work, "commit", "-m", "ahead commit")
        head_before = _git(self.work, "rev-parse", "HEAD")

        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work))

        self.assertEqual(rc, 0)
        self.assertEqual(_git(self.work, "rev-parse", "HEAD"), head_before)

    def test_update_pulls_and_copies_only_changed(self):
        remote_head = self._push_agents_main_js_change('const P = "__WWI_PMAP__"; // agents v2\n')
        past = time.time() - 100
        for p in (
            self.panel_dst / "mod.json",
            self.panel_dst / "main.js",
            self.agents_dst / "mod.json",
            self.agents_dst / "main.js",
        ):
            os.utime(p, (past, past))
        # 이전 실패 경고가 있었으면 성공 시 지워져야 함
        self.update_warn.write_text("이전 실패 경고\n", encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work))

        self.assertEqual(rc, 0)
        self.assertEqual(_git(self.work, "rev-parse", "HEAD"), remote_head)
        new_js = (self.agents_dst / "main.js").read_text(encoding="utf-8")
        self.assertIn("// agents v2", new_js)
        self.assertIn(str(self.work / "pmap.py"), new_js)
        self.assertNotIn("__WWI_PMAP__", new_js)
        self.assertGreater(os.path.getmtime(self.agents_dst / "main.js"), past)
        self.assertEqual(os.path.getmtime(self.agents_dst / "mod.json"), past)
        self.assertEqual(os.path.getmtime(self.panel_dst / "main.js"), past)
        self.assertEqual(os.path.getmtime(self.panel_dst / "mod.json"), past)
        self.assertFalse(self.update_warn.exists())
        self.mock_install.assert_not_called()
        self.mock_check.assert_not_called()

    def test_update_twice_is_noop(self):
        self._push_agents_main_js_change('const P = "__WWI_PMAP__"; // agents v2\n')
        with contextlib.redirect_stdout(io.StringIO()):
            rc1 = herdr_setup.update(str(self.work))
        self.assertEqual(rc1, 0)

        watched = [
            self.panel_dst / "mod.json",
            self.panel_dst / "main.js",
            self.agents_dst / "mod.json",
            self.agents_dst / "main.js",
            self.layout_path,
            self.keys_path,
            self.settings_path,
        ]
        past = time.time() - 50
        for p in watched:
            os.utime(p, (past, past))

        with contextlib.redirect_stdout(io.StringIO()):
            rc2 = herdr_setup.update(str(self.work))

        self.assertEqual(rc2, 0)
        for p in watched:
            self.assertEqual(os.path.getmtime(p), past, msg=f"{p.name} should not be rewritten on second update")

    def test_update_migrates_old_board_dir_layout_and_keys(self):
        # 예전 보드 설치 상태에서 update 를 돌리면 BOARD_DST 를 휴지통으로 보내고 레이아웃 · 단축키를 새 방식으로 옮긴다
        self.board_dst.mkdir(parents=True)
        (self.board_dst / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }\n', encoding="utf-8")
        self.layout_path.write_text(json.dumps({
            "id": "root",
            "children": [
                {
                    "id": "sidebar-lists",
                    "children": [
                        {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
                        {"id": "board", "type": "block", "content": {"mod": "where-was-i-board"}, "size": {"weight": 1.4}, "min": 90},
                        {"id": "agents-original", "type": "block", "content": {"mod": "agents"}, "size": {"weight": 1}, "min": 90},
                    ],
                },
                {
                    "id": "work-body",
                    "children": [
                        {"id": "main", "type": "block", "content": {"mod": "terminal"}},
                        {"id": "here", "type": "block", "content": {"mod": "here"}},
                    ],
                },
            ],
        }, ensure_ascii=False), encoding="utf-8")
        self.keys_path.write_text(json.dumps({
            "global": {"cmd-shift-i": "layout.toggle:here"},
            "layout:main": {"cmd-alt-i": "layout.switch:main-progress"},
            "layout:main-progress": {
                "cmd-alt-i": "layout.switch:main",
                "cmd-alt-w": "where-was-i-board.next",
                "cmd-alt-b": "layout.toggle:board",
            },
        }, ensure_ascii=False), encoding="utf-8")

        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work))

        self.assertEqual(rc, 0)
        self.assertFalse(self.board_dst.exists())
        trashed = [p.name for p in self.trash.iterdir()]
        self.assertTrue(any(name.startswith("where-was-i-board-") for name in trashed), msg=f"trashed={trashed}")

        saved_layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        children = saved_layout["children"][0]["children"]
        self.assertEqual([c["content"]["mod"] for c in children], ["spaces", "here-agents"])
        self.assertEqual(children[1]["id"], "agents-original")
        self.assertEqual(children[1]["size"], {"weight": 1.6})

        saved_keys = json.loads(self.keys_path.read_text(encoding="utf-8"))
        self.assertEqual(saved_keys["layout:main-progress"]["cmd-alt-w"], "here-agents.next")
        self.assertNotIn("cmd-alt-b", saved_keys["layout:main-progress"])

    def test_update_warns_when_agents_base_changed(self):
        self.mock_base_changed.return_value = True
        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work), quiet=True)
        self.assertEqual(rc, 0)
        log = self.update_log.read_text(encoding="utf-8")
        self.assertIn(BASE_CHANGED_MSG, log)

    def test_update_pull_failure_writes_warn(self):
        shutil.rmtree(self.bare)

        with contextlib.redirect_stdout(io.StringIO()):
            rc = herdr_setup.update(str(self.work))

        self.assertEqual(rc, 1)
        self.assertTrue(self.update_warn.exists())
        self.assertTrue(self.update_warn.read_text(encoding="utf-8").strip())

    def test_auto_update_on_off_status(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc_on = herdr_setup.auto_update("on")
        self.assertEqual(rc_on, 0)
        self.assertTrue(self.auto_flag.exists())

        buf_on = io.StringIO()
        with contextlib.redirect_stdout(buf_on):
            rc_st_on = herdr_setup.auto_update("status")
        self.assertEqual(rc_st_on, 0)
        self.assertIn("켜짐", buf_on.getvalue())

        with contextlib.redirect_stdout(io.StringIO()):
            rc_off = herdr_setup.auto_update("off")
        self.assertEqual(rc_off, 0)
        self.assertFalse(self.auto_flag.exists())

        buf_off = io.StringIO()
        with contextlib.redirect_stdout(buf_off):
            rc_st_off = herdr_setup.auto_update("status")
        self.assertEqual(rc_st_off, 0)
        self.assertIn("꺼짐", buf_off.getvalue())

    def test_maybe_auto_update_respects_hour(self):
        self.auto_flag.write_text("1", encoding="utf-8")
        now = 1_800_000_000.0
        self.update_stamp.write_text("1", encoding="utf-8")
        os.utime(self.update_stamp, (now - 1800, now - 1800))

        with patch.object(herdr_setup.subprocess, "Popen") as mock_popen:
            res_recent = herdr_setup.maybe_auto_update(now=now)
            self.assertFalse(res_recent)
            mock_popen.assert_not_called()

            os.utime(self.update_stamp, (now - 7200, now - 7200))
            res_old = herdr_setup.maybe_auto_update(now=now)
            self.assertTrue(res_old)
            mock_popen.assert_called_once()
            cmd = mock_popen.call_args.args[0]
            self.assertIn("update", cmd)
            self.assertIn("--quiet", cmd)
            self.assertTrue(mock_popen.call_args.kwargs.get("start_new_session"))

    def test_maybe_auto_update_off_by_default(self):
        self.assertFalse(self.auto_flag.exists())
        with patch.object(herdr_setup.subprocess, "Popen") as mock_popen:
            self.assertFalse(herdr_setup.maybe_auto_update())
            mock_popen.assert_not_called()

    def test_pmap_includes_update_warn_and_panel_uses_exact_prefix(self):
        # 임시 HOME 에 레거시 세션 하나 + update.warn 생성 후 pmap.py map 출력 확인
        sid = "sess-warn"
        sdir = self.home / ".claude" / "sessions"
        pdir = self.home / ".claude" / "projects" / "-tmp-warn"
        sdir.mkdir(parents=True)
        pdir.mkdir(parents=True)
        (pdir / f"{sid}.jsonl").write_text(json.dumps({
            "type": "user",
            "timestamp": "2026-12-01T06:00:00.000Z",
            "message": {"content": "경고 확인 테스트"},
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        (sdir / f"{os.getpid()}.json").write_text(json.dumps({
            "pid": os.getpid(),
            "sessionId": sid,
            "cwd": "/tmp/warn",
            "status": "idle",
            "name": "경고",
            "nameSource": "user",
        }), encoding="utf-8")
        self.update_warn.write_text("원격 받기 실패 첫 줄\n둘째 줄\n", encoding="utf-8")

        env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "WWI_SKIP_LIVE_AGENTS": "1",
        }
        res = subprocess.run(
            [sys.executable, PMAP_SCRIPT, "map", "--session", sid],
            text=True,
            capture_output=True,
            env=env,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        mp = json.loads(res.stdout)
        self.assertEqual(mp.get("update_warn"), "원격 받기 실패 첫 줄")

        # update.warn 이 사라지면 경고도 사라진다
        self.update_warn.unlink()
        res2 = subprocess.run(
            [sys.executable, PMAP_SCRIPT, "map", "--session", sid],
            text=True,
            capture_output=True,
            env=env,
            timeout=15,
        )
        self.assertEqual(res2.returncode, 0, msg=res2.stderr)
        mp2 = json.loads(res2.stdout)
        self.assertFalse(mp2.get("update_warn"))

        # 오른쪽 패널 경고 문구(지시서 원문 그대로)
        panel_src = PANEL_MAIN_JS.read_text(encoding="utf-8")
        self.assertIn("update_warn", panel_src)
        self.assertIn("자동 업데이트 실패 · ", panel_src)


if __name__ == "__main__":
    unittest.main()


# 12-13: 설치 · 지우기 시험이 진짜 ~/.zshrc 를 건드리지 않게 모듈 전체에서 임시 파일로 돌린다
_ZSHRC_TMP = tempfile.mkdtemp(prefix="here-zshrc-")
_zshrc_patch = patch.object(herdr_setup, "_zshrc", lambda: os.path.join(_ZSHRC_TMP, ".zshrc"))


def setUpModule():
    _zshrc_patch.start()


def tearDownModule():
    _zshrc_patch.stop()
