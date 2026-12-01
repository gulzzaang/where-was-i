"""비동기 서브에이전트(12-01): 새 Claude Code 는 Agent 도구 응답을 구조로 준다 — 띄운 것을 「끝남」으로 적지 않는다."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import wwi_hook  # noqa: E402


class AsyncAgentResultTests(unittest.TestCase):
    def test_structured_async_launch_is_async(self):
        resp = {"isAsync": True, "status": "async_launched", "agentId": "a2919f05faa0309d3",
                "description": "패널 시험용 짧은 조사", "prompt": "읽기만 하세요", "outputFile": "/tmp/x.output"}
        self.assertEqual(wwi_hook.summarize_tool_result("Agent", {}, resp), "async")

    def test_status_only_async_launch_is_async(self):
        self.assertEqual(wwi_hook.summarize_tool_result("Agent", {}, {"status": "async_launched"}), "async")

    def test_old_text_async_launch_is_async(self):
        self.assertEqual(wwi_hook.summarize_tool_result("Agent", {}, "Async agent launched successfully."), "async")

    def test_finished_agent_is_done(self):
        resp = {"status": "completed", "content": [{"type": "text", "text": "요약입니다"}]}
        self.assertEqual(wwi_hook.summarize_tool_result("Agent", {}, resp), "done")


if __name__ == "__main__":
    unittest.main()
