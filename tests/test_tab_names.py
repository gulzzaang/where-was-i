"""herdr-mod/where-was-i-agents/tabnames.js 와 main.js 탭 이름 연동 테스트."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
AGENTS_DIR = REPO / "herdr-mod" / "where-was-i-agents"
TABNAMES_JS = AGENTS_DIR / "tabnames.js"
AGENTS_MAIN_JS = AGENTS_DIR / "main.js"


@unittest.skipUnless(shutil.which("node"), "node 없음")
class TabNamesJsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wwi-tabnames-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _call(self, fn_name, *args):
        self.assertTrue(TABNAMES_JS.exists(), f"tabnames.js 없음: {TABNAMES_JS}")
        # Node 18 은 package.json 의 type:module 이 없으면 .js 를 CJS 로 읽으므로 임시 .mjs 로 불러온다
        mjs = Path(self.tmp) / "tabnames.mjs"
        shutil.copyfile(TABNAMES_JS, mjs)
        runner = (
            'import fs from "node:fs";\n'
            f"import * as mod from {json.dumps(mjs.as_uri())};\n"
            'const { fn, args } = JSON.parse(fs.readFileSync(0, "utf8"));\n'
            'if (typeof mod[fn] !== "function") {\n'
            '  console.error("missing export:", fn);\n'
            "  process.exit(2);\n"
            "}\n"
            "process.stdout.write(JSON.stringify(mod[fn](...args)));\n"
        )
        res = subprocess.run(
            ["node", "--input-type=module", "-e", runner],
            input=json.dumps({"fn": fn_name, "args": list(args)}, ensure_ascii=False),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, msg=f"node 실패:\nstdout={res.stdout}\nstderr={res.stderr}")
        return json.loads(res.stdout)

    def test_working_agent_sets_busy_tab_name(self):
        tabs = [{"id": "tab-1", "name": "1", "named": False}]
        agents = [{"address": "t1", "tab": "tab-1", "status": "working", "app": "claude-code", "title": "제목"}]
        info = {"t1": {"name": "사이드바 정리"}}

        got = self._call("planTabNames", tabs, agents, info, {})
        self.assertEqual(got, [{"id": "tab-1", "name": "▶ 작업 중 · 사이드바 정리"}])

    def test_blocked_takes_priority_over_working(self):
        tabs = [{"id": "tab-1", "name": "1", "named": False}]
        working = {"address": "t1", "tab": "tab-1", "status": "working", "app": "claude-code", "title": "일하는중"}
        blocked = {"address": "t2", "tab": "tab-1", "status": "blocked", "app": "claude-code", "title": "막힘"}
        info = {"t1": {"name": "작업세션"}, "t2": {"name": "승인세션"}}

        for ordered in ([working, blocked], [blocked, working]):
            got = self._call("planTabNames", tabs, ordered, info, {})
            self.assertEqual(got, [{"id": "tab-1", "name": "? 허락 기다림 · 승인세션"}])

    def test_preserves_human_named_tab(self):
        tabs = [
            {"id": "tab-1", "name": "내 작업실", "named": True},
            {"id": "tab-2", "name": "사람이 고친 이름", "named": True},
            {"id": "tab-3", "name": "직접 붙인 이름", "named": True},
        ]
        agents = [
            {"address": "t1", "tab": "tab-1", "status": "working", "app": "claude-code", "title": "작업1"},
            {"address": "t2", "tab": "tab-2", "status": "blocked", "app": "claude-code", "title": "작업2"},
            {"address": "t3", "tab": "tab-3", "status": "idle", "app": "claude-code", "title": "작업3"},
        ]
        info = {"t1": {"name": "작업1"}, "t2": {"name": "작업2"}, "t3": {"name": "작업3"}}
        ours = {
            "tab-2": "▶ 작업 중 · 옛작업2",
            "tab-3": "▶ 작업 중 · 옛작업3",
        }

        got = self._call("planTabNames", tabs, agents, info, ours)
        self.assertEqual(got, [])

    def test_idle_reverts_only_ours_tab(self):
        tabs = [
            {"id": "tab-1", "name": "▶ 작업 중 · 끝난작업", "named": True},
            {"id": "tab-2", "name": "2", "named": False},
            {"id": "tab-3", "name": "? 허락 기다림 · 완료작업", "named": True},
        ]
        agents = [
            {"address": "t1", "tab": "tab-1", "status": "idle", "app": "claude-code", "title": "끝난작업"},
            {"address": "t2", "tab": "tab-2", "status": "idle", "app": "claude-code", "title": "안건드림"},
            {"address": "t3", "tab": "tab-3", "status": "done", "app": "claude-code", "title": "완료작업"},
        ]
        info = {"t1": {"name": "끝난작업"}, "t2": {"name": "안건드림"}, "t3": {"name": "완료작업"}}
        ours = {
            "tab-1": "▶ 작업 중 · 끝난작업",
            "tab-3": "? 허락 기다림 · 완료작업",
        }

        got = self._call("planTabNames", tabs, agents, info, ours)
        self.assertEqual(
            got,
            [
                {"id": "tab-1", "name": ""},
                {"id": "tab-3", "name": ""},
            ],
        )

    def test_missing_agent_reverts_ours_tab(self):
        tabs = [
            {"id": "tab-1", "name": "▶ 작업 중 · 사라진세션", "named": True},
            {"id": "tab-2", "name": "사람이 바꾼 이름", "named": True},
        ]
        ours = {
            "tab-1": "▶ 작업 중 · 사라진세션",
            "tab-2": "▶ 작업 중 · 옛세션",
        }

        got = self._call("planTabNames", tabs, [], {}, ours)
        self.assertEqual(got, [{"id": "tab-1", "name": ""}])

    def test_unchanged_name_returns_empty(self):
        tabs = [{"id": "tab-1", "name": "▶ 작업 중 · 그대로", "named": True}]
        agents = [{"address": "t1", "tab": "tab-1", "status": "working", "app": "claude-code", "title": "그대로"}]
        info = {"t1": {"name": "그대로"}}
        ours = {"tab-1": "▶ 작업 중 · 그대로"}

        got = self._call("planTabNames", tabs, agents, info, ours)
        self.assertEqual(got, [])

    def test_truncates_name_over_24_chars_with_ellipsis(self):
        exact_24 = "가" * 24
        long_25 = "나" * 25
        tabs = [
            {"id": "tab-24", "name": "1", "named": False},
            {"id": "tab-25", "name": "2", "named": False},
        ]
        agents = [
            {"address": "t1", "tab": "tab-24", "status": "working", "app": "claude-code", "title": "t1"},
            {"address": "t2", "tab": "tab-25", "status": "working", "app": "claude-code", "title": "t2"},
        ]
        info = {"t1": {"name": exact_24}, "t2": {"name": long_25}}

        got = self._call("planTabNames", tabs, agents, info, {})
        self.assertEqual(
            got,
            [
                {"id": "tab-24", "name": f"▶ 작업 중 · {exact_24}"},
                {"id": "tab-25", "name": f"▶ 작업 중 · {'나' * 23}…"},
            ],
        )

    def test_falls_back_to_title_or_dash_and_accepts_missing_app_with_info(self):
        tabs = [
            {"id": "tab-title", "name": "1", "named": False},
            {"id": "tab-dash", "name": "2", "named": False},
            {"id": "tab-noapp-info", "name": "3", "named": False},
            {"id": "tab-noapp-noinfo", "name": "4", "named": False},
        ]
        agents = [
            {"address": "t1", "tab": "tab-title", "status": "working", "app": "claude-code", "title": "터미널 제목"},
            {"address": "t2", "tab": "tab-dash", "status": "working", "app": "claude-code", "title": ""},
            {"address": "t3", "tab": "tab-noapp-info", "status": "working", "app": None, "title": "예비"},
            {"address": "t4", "tab": "tab-noapp-noinfo", "status": "working", "app": None, "title": "무시"},
        ]
        info = {
            "t3": {"name": "인포이름"},
        }

        got = self._call("planTabNames", tabs, agents, info, {})
        self.assertEqual(
            got,
            [
                {"id": "tab-title", "name": "▶ 작업 중 · 터미널 제목"},
                {"id": "tab-dash", "name": "▶ 작업 중 · -"},
                {"id": "tab-noapp-info", "name": "▶ 작업 중 · 인포이름"},
            ],
        )

    def test_ignores_codex_agent(self):
        tabs = [{"id": "tab-1", "name": "1", "named": False}]
        agents = [
            {"address": "t1", "tab": "tab-1", "status": "working", "app": "codex", "title": "코덱스 작업"},
        ]
        info = {"t1": {"name": "코덱스"}}

        got = self._call("planTabNames", tabs, agents, info, {})
        self.assertEqual(got, [])

    def test_next_ours_adds_removes_and_drops_human_renamed_or_missing_tabs(self):
        ours = {
            "tab-keep": "▶ 작업 중 · 유지",
            "tab-upgrade": "▶ 작업 중 · 승격전",
            "tab-clear": "▶ 작업 중 · 되돌림",
            "tab-human": "▶ 작업 중 · 원래우리것",
            "tab-closed": "▶ 작업 중 · 닫힌탭",
        }
        tabs = [
            {"id": "tab-keep", "name": "▶ 작업 중 · 유지", "named": True},
            {"id": "tab-upgrade", "name": "▶ 작업 중 · 승격전", "named": True},
            {"id": "tab-clear", "name": "▶ 작업 중 · 되돌림", "named": True},
            {"id": "tab-human", "name": "사람이 바꾼 탭", "named": True},
            {"id": "tab-new", "name": "5", "named": False},
        ]
        changes = [
            {"id": "tab-upgrade", "name": "? 허락 기다림 · 승격후"},
            {"id": "tab-clear", "name": ""},
            {"id": "tab-new", "name": "▶ 작업 중 · 새작업"},
        ]

        got = self._call("nextOurs", ours, tabs, changes)
        self.assertEqual(
            got,
            {
                "tab-keep": "▶ 작업 중 · 유지",
                "tab-upgrade": "? 허락 기다림 · 승격후",
                "tab-new": "▶ 작업 중 · 새작업",
            },
        )


class AgentsModTabNamesWiringTests(unittest.TestCase):
    def test_agents_main_js_wires_tab_names(self):
        src = AGENTS_MAIN_JS.read_text(encoding="utf-8")
        self.assertIn('from "./tabnames.js"', src)
        self.assertIn("tab.rename", src)
        self.assertIn("tabNames", src)


if __name__ == "__main__":
    unittest.main()
