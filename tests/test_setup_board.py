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
SCRIPTS_DIR = str(REPO / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import herdr_setup  # noqa: E402


EXPECTED_BOARD_BLOCK = {
    "id": "board",
    "type": "block",
    "content": {"mod": "where-was-i-board"},
    "size": {"weight": 1.4},
    "min": 90,
}

EXPECTED_BOARD_KEYS = [
    ("layout:main-progress", "cmd-alt-w", "where-was-i-board.next"),
    ("layout:main-progress", "cmd-alt-b", "layout.toggle:board"),
]


class OldKeyTests(unittest.TestCase):
    def test_add_missing_keys_drops_old_wide_key(self):
        # 넓은 보드를 뺀 뒤 update 하면 예전에 넣은 ⌘⌥A 를 걷는다(다른 뜻으로 바꾼 키는 그대로)
        tmp = tempfile.mkdtemp(prefix="wwi-oldkey-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        keys = os.path.join(tmp, "keys.json")
        with open(keys, "w", encoding="utf-8") as f:
            json.dump({"layout:main-progress": {"cmd-alt-a": "where-was-i-board.wide"},
                       "layout:main": {"cmd-alt-a": "something.else"}}, f)
        with patch.object(herdr_setup, "KEYS", keys):
            self.assertTrue(herdr_setup._add_missing_keys())
        with open(keys, encoding="utf-8") as f:
            k = json.load(f)
        self.assertNotIn("cmd-alt-a", k["layout:main-progress"])
        self.assertEqual(k["layout:main"]["cmd-alt-a"], "something.else")
        self.assertEqual(k["layout:main-progress"]["cmd-alt-w"], "where-was-i-board.next")


class SetupBoardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-setup-board-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _sidebar_layout(self, children):
        return {
            "id": "root",
            "children": [
                {"id": "sidebar-lists", "children": children},
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
            ],
        }

    def test_add_board_block_inserts_before_agents(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}, "size": {"weight": 1}, "min": 90},
            {"id": "agents", "type": "block", "content": {"mod": "agents"}, "size": {"weight": 1}, "min": 90},
        ])
        res = herdr_setup.add_board_block(layout)
        self.assertEqual(res, "added")
        children = layout["children"][0]["children"]
        self.assertEqual([c["id"] for c in children], ["spaces", "board", "agents"])
        self.assertEqual(children[1], EXPECTED_BOARD_BLOCK)
        self.assertEqual(children[1]["size"], {"weight": 1.4})
        self.assertIsNot(children[1], herdr_setup.BOARD_BLOCK)

    def test_add_board_block_is_idempotent_on_spike_layout(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
            {"id": "board", "type": "block", "content": {"mod": "where-was-i-board"}, "size": {"weight": 1.4}, "min": 90},
            {"id": "agents-original", "type": "block", "content": {"mod": "agents"}},
        ])
        res = herdr_setup.add_board_block(layout)
        self.assertEqual(res, "exists")
        self.assertEqual(len(layout["children"][0]["children"]), 3)

        # id 가 달라도 content.mod 가 where-was-i-board 면 이미 있는 것으로 본다
        renamed = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
            {"id": "custom-board", "type": "block", "content": {"mod": "where-was-i-board"}},
            {"id": "agents-original", "type": "block", "content": {"mod": "agents"}},
        ])
        self.assertEqual(herdr_setup.add_board_block(renamed), "exists")
        self.assertEqual(len(renamed["children"][0]["children"]), 3)

    def test_add_board_block_twice_adds_once(self):
        layout = self._sidebar_layout([
            {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
            {"id": "agents", "type": "block", "content": {"mod": "agents"}},
        ])
        first = herdr_setup.add_board_block(layout)
        second = herdr_setup.add_board_block(layout)
        self.assertEqual(first, "added")
        self.assertEqual(second, "exists")
        children = layout["children"][0]["children"]
        board_blocks = [c for c in children if c.get("id") == "board"]
        self.assertEqual(len(board_blocks), 1)
        self.assertEqual(len(children), 3)

    def test_add_board_block_finds_host_without_id(self):
        # id 없는 컨테이너가 먼저 있어도 agents 블록의 진짜 부모를 찾는다
        layout = {
            "id": "root",
            "children": [
                {"children": [{"type": "block", "content": {"mod": "spaces"}}]},
                {
                    "id": "sidebar-lists",
                    "children": [
                        {"id": "spaces", "type": "block", "content": {"mod": "spaces"}},
                        {"type": "block", "content": {"mod": "agents"}},
                    ],
                },
            ],
        }
        res = herdr_setup.add_board_block(layout)
        self.assertEqual(res, "added")
        children = layout["children"][1]["children"]
        self.assertEqual([c.get("id") for c in children], ["spaces", "board", None])
        self.assertEqual(children[1]["content"]["mod"], "where-was-i-board")

    def test_add_board_block_without_host_returns_false(self):
        layout = {
            "id": "root",
            "children": [
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
            ],
        }
        before = json.dumps(layout, sort_keys=True, ensure_ascii=False)
        res = herdr_setup.add_board_block(layout)
        self.assertEqual(res, "no-host")
        self.assertEqual(json.dumps(layout, sort_keys=True, ensure_ascii=False), before)

    def test_copy_mod_replaces_pmap_and_skips_same(self):
        src = Path(self.tmp) / "src"
        dst = Path(self.tmp) / "dst"
        src.mkdir()
        (src / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }', encoding="utf-8")
        (src / "main.js").write_text('const P = "__WWI_PMAP__";\n', encoding="utf-8")

        pmap_path = "/tmp/fake-repo/pmap.py"
        changed1 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(changed1, ["mod.json", "main.js"])
        self.assertEqual((dst / "mod.json").read_text(encoding="utf-8"), '{ "place": "none", "title": "세션 보드" }')
        self.assertEqual((dst / "main.js").read_text(encoding="utf-8"), f'const P = "{pmap_path}";\n')

        past = time.time() - 100
        os.utime(dst / "mod.json", (past, past))
        os.utime(dst / "main.js", (past, past))

        changed2 = herdr_setup.copy_mod(str(src), str(dst), pmap_path)
        self.assertEqual(changed2, [])
        self.assertEqual(os.path.getmtime(dst / "mod.json"), past)
        self.assertEqual(os.path.getmtime(dst / "main.js"), past)

    def test_ours_has_board_keys(self):
        for entry in EXPECTED_BOARD_KEYS:
            self.assertIn(entry, herdr_setup.OURS)
        self.assertEqual(herdr_setup.BOARD_SRC, os.path.join(herdr_setup.REPO, "herdr-mod", "where-was-i-board"))
        self.assertEqual(herdr_setup.BOARD_DST, os.path.join(herdr_setup.APP, "mods", "where-was-i-board"))
        self.assertEqual(herdr_setup.BOARD_BLOCK, EXPECTED_BOARD_BLOCK)

    def test_install_continues_when_board_host_missing(self):
        home = Path(self.tmp) / "home"
        app_dir = home / ".config" / "herdr-app"
        layouts_dir = app_dir / "layouts"
        layouts_dir.mkdir(parents=True)
        layout_path = layouts_dir / "main-progress.json"
        layout_path.write_text(json.dumps({
            "id": "root",
            "children": [
                {"id": "work-body", "children": [{"id": "main", "type": "block", "content": {"mod": "terminal"}}]},
            ],
        }), encoding="utf-8")

        panel_src = Path(self.tmp) / "panel-src"
        board_src = Path(self.tmp) / "board-src"
        panel_src.mkdir()
        board_src.mkdir()
        (panel_src / "mod.json").write_text('{"place":"none"}', encoding="utf-8")
        (panel_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")
        (board_src / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }', encoding="utf-8")
        (board_src / "main.js").write_text('const P = "__WWI_PMAP__";', encoding="utf-8")

        panel_dst = app_dir / "mods" / "where-was-i"
        board_dst = app_dir / "mods" / "where-was-i-board"
        keys_path = app_dir / "keys.json"
        claude_dir = home / ".claude"
        claude_dir.mkdir(parents=True)
        settings_path = claude_dir / "settings.json"

        def fake_subproc(cmd, *args, **kwargs):
            if "--self-check" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="[]\n", stderr="")

        buf = io.StringIO()
        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_SRC", str(panel_src)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "BOARD_SRC", str(board_src)), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CLAUDE_DIR", str(claude_dir)), \
                patch.object(herdr_setup, "CLAUDE_SETTINGS", str(settings_path)), \
                patch.object(herdr_setup, "check"), \
                patch.object(herdr_setup, "install_hooks", return_value=True), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")) as mock_app, \
                patch.object(herdr_setup.subprocess, "run", side_effect=fake_subproc), \
                contextlib.redirect_stdout(buf):
            herdr_setup.install()

        out = buf.getvalue()
        self.assertIn("보드 자리를 못 찾아 건너뜀", out)
        self.assertNotIn("⌘⌥A", out)
        self.assertIn("⌘⌥W", out)
        self.assertIn("⌘⌥B", out)
        # 오른쪽 패널은 정상적으로 들어간다
        saved_layout = json.loads(layout_path.read_text(encoding="utf-8"))
        self.assertIsNotNone(herdr_setup.find(saved_layout, "where-was-i"))
        # 보드 mod 검사(herdr-app check BOARD_DST)가 호출된다
        self.assertIn(("check", str(board_dst)), [c.args for c in mock_app.call_args_list])

    def test_uninstall_trashes_board_mod(self):
        home = Path(self.tmp) / "home"
        trash = home / ".Trash"
        trash.mkdir(parents=True)
        app_dir = home / ".config" / "herdr-app"
        panel_dst = app_dir / "mods" / "where-was-i"
        board_dst = app_dir / "mods" / "where-was-i-board"
        panel_dst.mkdir(parents=True)
        board_dst.mkdir(parents=True)
        (board_dst / "mod.json").write_text('{ "place": "none", "title": "세션 보드" }', encoding="utf-8")
        layout_path = app_dir / "layouts" / "main-progress.json"
        layout_path.parent.mkdir(parents=True)
        layout_path.write_text("{}", encoding="utf-8")
        keys_path = app_dir / "keys.json"
        cache_dir = home / ".cache" / "where-was-i"

        with patch.object(herdr_setup, "HOME", str(home)), \
                patch.object(herdr_setup, "APP", str(app_dir)), \
                patch.object(herdr_setup, "MOD_DST", str(panel_dst)), \
                patch.object(herdr_setup, "BOARD_DST", str(board_dst)), \
                patch.object(herdr_setup, "LAYOUT", str(layout_path)), \
                patch.object(herdr_setup, "KEYS", str(keys_path)), \
                patch.object(herdr_setup, "CACHE", str(cache_dir)), \
                patch.object(herdr_setup, "app", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")), \
                patch.object(herdr_setup, "uninstall_hooks", return_value=0), \
                contextlib.redirect_stdout(io.StringIO()):
            herdr_setup.uninstall()

        self.assertFalse(board_dst.exists())
        trashed = [p.name for p in trash.iterdir()]
        self.assertTrue(any(name.startswith("where-was-i-board-") for name in trashed), msg=f"trashed={trashed}")


if __name__ == "__main__":
    unittest.main()
