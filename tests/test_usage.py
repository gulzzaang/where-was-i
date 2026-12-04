"""CLI 사용량 수집기(usage.py) 테스트 — 실제 CLI · 실제 파일은 건드리지 않는다."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
USAGE = str(REPO / "usage.py")
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import usage as usage_mod  # noqa: E402

AGY_SAMPLE_LINES = "\n".join([
    "Gemini Models\tWeekly Limit Remaining\t31%\t2026-12-08T06:21:26Z",
    "Gemini Models\tFive Hour Limit Remaining\t94%\t2026-12-04T11:27:30Z",
    "Claude and GPT models\tWeekly Limit Remaining\t0%\t2026-12-10T03:11:08Z",
    "Claude and GPT models\tFive Hour Limit Remaining\tdisabled\t",
]) + "\n"


def _parse_iso_utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise AssertionError(f"ISO UTC 문자열이 아님: {value!r}")
    if not (value.endswith("Z") or value.endswith("+00:00")):
        raise AssertionError(f"UTC 표기(Z 또는 +00:00)가 없음: {value!r}")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() != timedelta(0):
        raise AssertionError(f"UTC 오프셋이 0이 아님: {value!r}")
    return dt


def _write_exec(path: Path, body: str) -> None:
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(0o755)


class _FakeHTTPResponse:
    """urllib.request.urlopen 반환값을 흉내 내는 응답 객체."""

    def __init__(self, payload: dict | bytes):
        if isinstance(payload, bytes):
            self._data = payload
        else:
            self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class UsageTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.bin_dir = self.root / "bin"
        self.home.mkdir()
        self.bin_dir.mkdir()
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.bin_dir}:/usr/bin:/bin",
        }

    def run_usage(self, *args, timeout: int = 15):
        return subprocess.run(
            [sys.executable, USAGE, *args],
            capture_output=True,
            text=True,
            env=self.env,
            timeout=timeout,
        )

    def run_usage_json(self, *args, timeout: int = 15):
        res = self.run_usage(*args, timeout=timeout)
        self.assertEqual(res.returncode, 0, f"stderr={res.stderr!r}\nstdout={res.stdout!r}")
        data = json.loads(res.stdout)
        self.assertIsInstance(data, list)
        return data

    def install_fake_agy(
        self,
        stdout: str = AGY_SAMPLE_LINES,
        returncode: int = 0,
        stderr: str = "",
        log_path: Path | None = None,
        barrier_dir: Path | None = None,
    ) -> None:
        script = f"""
import json, sys, time
from pathlib import Path

log_path = {str(log_path)!r}
if log_path != 'None':
    stdin_data = sys.stdin.read()
    Path(log_path).write_text(json.dumps({{"argv": sys.argv[1:], "stdin": stdin_data}}), encoding="utf-8")

barrier_dir = {str(barrier_dir)!r}
if barrier_dir != 'None':
    bdir = Path(barrier_dir)
    (bdir / "agy.started").write_text("1", encoding="utf-8")
    deadline = time.monotonic() + 3.0
    while not (bdir / "codex.started").exists():
        if time.monotonic() > deadline:
            sys.stderr.write("parallel barrier timeout\\n")
            sys.exit(2)
        time.sleep(0.02)

sys.stdout.write({stdout!r})
sys.stderr.write({stderr!r})
sys.exit({returncode})
"""
        _write_exec(self.bin_dir / "agy", script)

    def install_fake_codex(
        self,
        rate_limits: dict | None = None,
        log_path: Path | None = None,
        barrier_dir: Path | None = None,
        stay_alive_sec: float = 10.0,
        returncode: int | None = None,
    ) -> None:
        if rate_limits is None:
            rate_limits = {
                "primary": {
                    "usedPercent": 17,
                    "windowDurationMins": 300,
                    "resetsAt": 1796377800,
                },
                "secondary": {
                    "usedPercent": 42,
                    "windowDurationMins": 10080,
                    "resetsAt": 1796868000,
                },
            }
        script = f"""
import json, sys, time
from pathlib import Path

if {returncode!r} is not None:
    sys.stderr.write("codex app-server failure\\n")
    sys.exit({returncode!r})

barrier_dir = {str(barrier_dir)!r}
if barrier_dir != 'None':
    bdir = Path(barrier_dir)
    (bdir / "codex.started").write_text("1", encoding="utf-8")
    deadline = time.monotonic() + 3.0
    while not (bdir / "agy.started").exists():
        if time.monotonic() > deadline:
            sys.stderr.write("parallel barrier timeout\\n")
            sys.exit(2)
        time.sleep(0.02)

received = []
log_path = {str(log_path)!r}
def save_log():
    if log_path != 'None':
        Path(log_path).write_text(json.dumps({{"argv": sys.argv[1:], "messages": received}}), encoding="utf-8")

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    msg = json.loads(line)
    received.append(msg)
    save_log()
    method = msg.get("method")
    if method == "initialize":
        send({{"jsonrpc": "2.0", "method": "server/ready", "params": {{"ok": True}}}})
        send({{"jsonrpc": "2.0", "id": msg.get("id"), "result": {{"serverInfo": {{"name": "fake-codex"}}}}}})
    elif method == "initialized":
        send({{"jsonrpc": "2.0", "method": "account/notice", "params": {{"step": "after-initialized"}}}})
    elif method == "account/rateLimits/read":
        send({{"jsonrpc": "2.0", "method": "account/updated", "params": {{"noise": True}}}})
        send({{"jsonrpc": "2.0", "id": 999, "result": {{"unrelated": True}}}})
        send({{"jsonrpc": "2.0", "id": msg.get("id"), "result": {{"rateLimits": {rate_limits!r}}}}})
        break

time.sleep({stay_alive_sec!r})
"""
        _write_exec(self.bin_dir / "codex", script)

    def write_claude_file(self, payload) -> Path:
        path = self.home / ".cache" / "where-was-i" / "claude-usage.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def opencode_db_path(self) -> Path:
        path = self.home / ".local" / "share" / "opencode" / "opencode.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def assert_iso_utc_exact(self, actual: str, expected_dt: datetime):
        parsed = _parse_iso_utc(actual)
        self.assertEqual(parsed.replace(microsecond=0), expected_dt.replace(microsecond=0))

    def assert_iso_utc_close(self, actual: str, expected_dt: datetime, delta_sec: float = 2.0):
        parsed = _parse_iso_utc(actual)
        diff = abs((parsed - expected_dt).total_seconds())
        self.assertLessEqual(diff, delta_sec, f"actual={actual!r}, expected={expected_dt.isoformat()}")


class AntigravityUsageTests(UsageTestBase):
    def test_parses_agy_four_lines_into_extra_rate_windows_and_summary(self):
        log_path = self.root / "agy-call.json"
        self.install_fake_agy(stdout=AGY_SAMPLE_LINES, log_path=log_path)

        rows = self.run_usage_json("--provider", "antigravity")

        self.assertEqual(len(rows), 1)
        item = rows[0]
        self.assertEqual(item["provider"], "antigravity")
        self.assertEqual(item["source"], "cli")
        usage = item["usage"]
        _parse_iso_utc(usage["updatedAt"])
        self.assertIsNone(usage["tertiary"])

        extra = usage["extraRateWindows"]
        self.assertEqual(len(extra), 4)
        expected = [
            ("antigravity-quota-summary-gemini-5h", "Gemini 5-hour", True, 6, 300, datetime(2026, 12, 4, 11, 27, 30, tzinfo=timezone.utc)),
            ("antigravity-quota-summary-gemini-weekly", "Gemini weekly", True, 69, 10080, datetime(2026, 12, 8, 6, 21, 26, tzinfo=timezone.utc)),
            ("antigravity-quota-summary-3p-5h", "Claude/GPT 5-hour", False, 0, 300, None),
            ("antigravity-quota-summary-3p-weekly", "Claude/GPT weekly", True, 100, 10080, datetime(2026, 12, 10, 3, 11, 8, tzinfo=timezone.utc)),
        ]
        for idx, (eid, title, known, used, mins, resets) in enumerate(expected):
            entry = extra[idx]
            self.assertEqual(entry["id"], eid)
            self.assertEqual(entry["title"], title)
            self.assertIs(entry["usageKnown"], known)
            win = entry["window"]
            self.assertEqual(win["usedPercent"], used)
            self.assertEqual(win["windowMinutes"], mins)
            if resets is None:
                self.assertIsNone(win["resetsAt"])
            else:
                self.assert_iso_utc_exact(win["resetsAt"], resets)

        # primary 는 gemini weekly, secondary 는 3p weekly 와 같은 값
        self.assertEqual(usage["primary"]["usedPercent"], 69)
        self.assertEqual(usage["primary"]["windowMinutes"], 10080)
        self.assert_iso_utc_exact(usage["primary"]["resetsAt"], datetime(2026, 12, 8, 6, 21, 26, tzinfo=timezone.utc))

        self.assertEqual(usage["secondary"]["usedPercent"], 100)
        self.assertEqual(usage["secondary"]["windowMinutes"], 10080)
        self.assert_iso_utc_exact(usage["secondary"]["resetsAt"], datetime(2026, 12, 10, 3, 11, 8, tzinfo=timezone.utc))

        # agy usage 인자 및 stdin=DEVNULL 확인
        call = json.loads(log_path.read_text(encoding="utf-8"))
        self.assertEqual(call["argv"], ["usage"])
        self.assertEqual(call["stdin"], "")


class ClaudeUsageTests(UsageTestBase):
    def test_expired_window_resets_used_percent_to_zero_and_active_stays(self):
        now_ts = int(time.time())
        updated_ts = now_ts - 60
        expired_reset = now_ts - 3600
        active_reset = now_ts + 7200
        self.write_claude_file({
            "updated": updated_ts,
            "rate_limits": {
                "five_hour": {"used_percentage": 52, "resets_at": expired_reset},
                "seven_day": {"used_percentage": 33, "resets_at": active_reset},
            },
        })

        rows = self.run_usage_json("--provider", "claude")

        self.assertEqual(len(rows), 1)
        item = rows[0]
        self.assertEqual(item["provider"], "claude")
        self.assertEqual(item["source"], "statusline")
        usage = item["usage"]
        self.assertIsNone(usage["tertiary"])
        self.assert_iso_utc_exact(usage["updatedAt"], datetime.fromtimestamp(updated_ts, timezone.utc))

        self.assertEqual(usage["primary"]["usedPercent"], 0)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assert_iso_utc_exact(usage["primary"]["resetsAt"], datetime.fromtimestamp(expired_reset, timezone.utc))

        self.assertEqual(usage["secondary"]["usedPercent"], 33)
        self.assertEqual(usage["secondary"]["windowMinutes"], 10080)
        self.assert_iso_utc_exact(usage["secondary"]["resetsAt"], datetime.fromtimestamp(active_reset, timezone.utc))

    def test_both_active_windows_keep_used_percent(self):
        now_ts = int(time.time())
        updated_ts = now_ts - 30
        five_reset = now_ts + 1800
        seven_reset = now_ts + 86400
        self.write_claude_file({
            "updated": updated_ts,
            "rate_limits": {
                "five_hour": {"used_percentage": 52, "resets_at": five_reset},
                "seven_day": {"used_percentage": 33, "resets_at": seven_reset},
            },
        })

        rows = self.run_usage_json("--provider", "claude")

        self.assertEqual(len(rows), 1)
        usage = rows[0]["usage"]
        self.assertEqual(usage["primary"]["usedPercent"], 52)
        self.assertEqual(usage["secondary"]["usedPercent"], 33)

    def test_missing_claude_file_omits_provider(self):
        rows = self.run_usage_json("--provider", "claude")
        self.assertEqual(rows, [])


class CodexUsageTests(UsageTestBase):
    def test_jsonrpc_handshake_skips_notifications_and_reads_id2_rate_limits(self):
        log_path = self.root / "codex-rpc.json"
        self.install_fake_codex(log_path=log_path, stay_alive_sec=10.0)

        t0 = time.monotonic()
        rows = self.run_usage_json("--provider", "codex", timeout=10)
        elapsed = time.monotonic() - t0

        # 응답을 받은 뒤 app-server 프로세스를 종료하므로 10초를 기다리지 않는다
        self.assertLess(elapsed, 5.0)
        self.assertEqual(len(rows), 1)
        item = rows[0]
        self.assertEqual(item["provider"], "codex")
        self.assertEqual(item["source"], "app-server")
        usage = item["usage"]
        _parse_iso_utc(usage["updatedAt"])
        self.assertIsNone(usage["tertiary"])

        self.assertEqual(usage["primary"]["usedPercent"], 17)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assert_iso_utc_exact(usage["primary"]["resetsAt"], datetime.fromtimestamp(1796377800, timezone.utc))

        self.assertEqual(usage["secondary"]["usedPercent"], 42)
        self.assertEqual(usage["secondary"]["windowMinutes"], 10080)
        self.assert_iso_utc_exact(usage["secondary"]["resetsAt"], datetime.fromtimestamp(1796868000, timezone.utc))

        # JSON-RPC 호출 순서와 형식 확인
        call = json.loads(log_path.read_text(encoding="utf-8"))
        self.assertEqual(call["argv"], ["app-server"])
        msgs = call["messages"]
        self.assertEqual(len(msgs), 3)
        self.assertEqual(msgs[0], {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "where-was-i-usage", "version": "1"}},
        })
        self.assertEqual(msgs[1], {"jsonrpc": "2.0", "method": "initialized"})
        self.assertEqual(msgs[2], {"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read"})

    def test_null_secondary_window_is_preserved(self):
        self.install_fake_codex(
            rate_limits={
                "primary": {
                    "usedPercent": 1,
                    "windowDurationMins": 43200,
                    "resetsAt": 1798013770,
                },
                "secondary": None,
            },
            stay_alive_sec=5.0,
        )

        rows = self.run_usage_json("--provider", "codex", timeout=10)

        self.assertEqual(len(rows), 1)
        usage = rows[0]["usage"]
        self.assertEqual(usage["primary"]["usedPercent"], 1)
        self.assertEqual(usage["primary"]["windowMinutes"], 43200)
        self.assert_iso_utc_exact(usage["primary"]["resetsAt"], datetime.fromtimestamp(1798013770, timezone.utc))
        self.assertIsNone(usage["secondary"])
        self.assertIsNone(usage["tertiary"])


OPENCODE_SAMPLE_RESPONSE = {
    "usage": {
        "rolling": {"status": "ok", "percent": 1, "resetsAt": "2026-12-04T10:30:33.000Z"},
        "weekly": {"status": "ok", "percent": 9, "resetsAt": "2026-12-07T00:00:00.000Z"},
        "monthly": {"status": "ok", "percent": 8, "resetsAt": "2026-12-25T02:57:07.000Z"},
    }
}
OPENCODE_EXPIRED_MSG = "opencode 로그인이 만료됨 — opencode 를 한 번 쓰면 갱신됩니다"
OPENCODE_UNREADABLE_MSG = "opencode 로그인 정보를 읽지 못함"
OPENCODE_MISSING_USAGE_MSG = "OpenCode Go 응답에 사용량이 없음"
OPENCODE_USAGE_URL = "https://opencode.ai/zen/go/v1/usage"


class OpenCodeGoUsageTests(UsageTestBase):
    def _create_credential_db(
        self,
        rows: list[tuple[str, int, str | dict]],
        db_path: Path | None = None,
    ) -> Path:
        path = db_path or self.opencode_db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(
                "CREATE TABLE credential (integration_id TEXT, active INTEGER, value TEXT)"
            )
            for integration_id, active, value in rows:
                raw_value = value if isinstance(value, str) else json.dumps(value)
                conn.execute(
                    "INSERT INTO credential (integration_id, active, value) VALUES (?, ?, ?)",
                    (integration_id, active, raw_value),
                )
            conn.commit()
        finally:
            conn.close()
        return path

    @contextlib.contextmanager
    def _isolated_opencode_env(self, xdg_data_home: str | None = None, urlopen_side_effect=None):
        env_updates = {"HOME": str(self.home)}
        if xdg_data_home is not None:
            env_updates["XDG_DATA_HOME"] = xdg_data_home

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(usage_mod, "HOME", str(self.home)))
            env_patch = patch.dict(os.environ, env_updates, clear=False)
            stack.enter_context(env_patch)
            if xdg_data_home is None:
                os.environ.pop("XDG_DATA_HOME", None)

            mock_urlopen = stack.enter_context(
                patch("urllib.request.urlopen", side_effect=urlopen_side_effect)
            )
            if hasattr(usage_mod, "urlopen"):
                stack.enter_context(
                    patch.object(usage_mod, "urlopen", new=mock_urlopen)
                )
            yield mock_urlopen

    def test_oauth_usage_parses_windows_and_sends_expected_request(self):
        secret = "test-oauth-access-token-value"
        future_ms = int((time.time() + 3600) * 1000)
        self._create_credential_db([
            ("opencode", 1, {"type": "oauth", "access": secret, "expires": future_ms}),
        ])

        captured = {}

        def fake_urlopen(req, *args, **kwargs):
            captured["req"] = req
            captured["timeout"] = kwargs.get("timeout", args[0] if args else None)
            return _FakeHTTPResponse(OPENCODE_SAMPLE_RESPONSE)

        with self._isolated_opencode_env(urlopen_side_effect=fake_urlopen):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        item = rows[0]
        self.assertEqual(item["provider"], "opencodego")
        self.assertEqual(item["source"], "api")
        usage = item["usage"]
        _parse_iso_utc(usage["updatedAt"])

        self.assertEqual(usage["primary"]["usedPercent"], 1)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assertEqual(usage["primary"]["resetsAt"], "2026-12-04T10:30:33Z")

        self.assertEqual(usage["secondary"]["usedPercent"], 9)
        self.assertEqual(usage["secondary"]["windowMinutes"], 10080)
        self.assertEqual(usage["secondary"]["resetsAt"], "2026-12-07T00:00:00Z")

        self.assertEqual(usage["tertiary"]["usedPercent"], 8)
        self.assertEqual(usage["tertiary"]["windowMinutes"], 43200)
        self.assertEqual(usage["tertiary"]["resetsAt"], "2026-12-25T02:57:07Z")

        req = captured["req"]
        self.assertEqual(req.full_url, OPENCODE_USAGE_URL)
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(captured["timeout"], 15)
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertTrue(
            headers.get("authorization") == f"Bearer {secret}",
            "Authorization 헤더에 기대한 Bearer 토큰이 들어가지 않았음",
        )
        self.assertEqual(headers.get("accept"), "application/json")
        self.assertEqual(headers.get("user-agent"), "where-was-i-usage")

        dumped = json.dumps(rows, ensure_ascii=False)
        self.assertFalse(secret in dumped, "결과 JSON 에 키가 포함되면 안 됨")

    def test_opencode_go_key_takes_precedence_over_opencode_oauth(self):
        go_key = "test-opencode-go-api-key"
        oauth_token = "test-fallback-oauth-token"
        future_ms = int((time.time() + 3600) * 1000)

        self._create_credential_db([
            ("opencode", 1, {"type": "oauth", "access": oauth_token, "expires": future_ms}),
            ("opencode-go", 1, {"type": "key", "key": go_key}),
        ])

        seen_auth = []

        def fake_urlopen(req, *args, **kwargs):
            headers = {k.lower(): v for k, v in req.header_items()}
            seen_auth.append(headers.get("authorization"))
            return _FakeHTTPResponse(OPENCODE_SAMPLE_RESPONSE)

        with self._isolated_opencode_env(urlopen_side_effect=fake_urlopen):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(len(seen_auth), 1)
        self.assertTrue(
            seen_auth[0] == f"Bearer {go_key}",
            "opencode-go key 행이 opencode oauth 행보다 우선되어야 함",
        )

        # active = 0 인 opencode-go 행은 무시하고 active = 1 인 opencode oauth 행을 쓴다
        self._create_credential_db([
            ("opencode-go", 0, {"type": "key", "key": go_key}),
            ("opencode", 1, {"type": "oauth", "access": oauth_token, "expires": future_ms}),
        ])
        seen_auth.clear()

        with self._isolated_opencode_env(urlopen_side_effect=fake_urlopen):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(len(seen_auth), 1)
        self.assertTrue(
            seen_auth[0] == f"Bearer {oauth_token}",
            "비활성 opencode-go 행은 건너뛰고 활성 opencode 행을 써야 함",
        )

    def test_expired_oauth_returns_expiry_error_without_calling_api(self):
        secret = "test-expired-oauth-secret"
        past_ms = int((time.time() - 3600) * 1000)
        self._create_credential_db([
            ("opencode", 1, {"type": "oauth", "access": secret, "expires": past_ms}),
        ])

        with self._isolated_opencode_env() as mock_urlopen:
            rows = usage_mod.collect(["opencodego"])

        mock_urlopen.assert_not_called()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "opencodego")
        self.assertIn("error", rows[0])
        self.assertEqual(rows[0]["error"]["message"], OPENCODE_EXPIRED_MSG)
        dumped = json.dumps(rows, ensure_ascii=False)
        self.assertFalse(secret in dumped, "만료 오류 결과 JSON 에 키가 포함되면 안 됨")

    def test_http_401_and_403_return_expiry_error_without_leaking_token(self):
        secret = "test-secret-must-not-leak-401"
        future_ms = int((time.time() + 3600) * 1000)
        self._create_credential_db([
            ("opencode", 1, {"type": "oauth", "access": secret, "expires": future_ms}),
        ])

        for code in (401, 403):
            with self.subTest(code=code):
                hdrs = Message()
                hdrs["X-Debug-Echo"] = f"Bearer {secret}"
                err = urllib.error.HTTPError(
                    OPENCODE_USAGE_URL,
                    code,
                    f"Unauthorized Bearer {secret}",
                    hdrs,
                    io.BytesIO(f"invalid token {secret}".encode("utf-8")),
                )

                with self._isolated_opencode_env(urlopen_side_effect=err):
                    rows = usage_mod.collect(["opencodego"])

                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["provider"], "opencodego")
                self.assertIn("error", rows[0])
                self.assertEqual(rows[0]["error"]["message"], OPENCODE_EXPIRED_MSG)
                dumped = json.dumps(rows, ensure_ascii=False)
                self.assertFalse(secret in dumped, "HTTP 오류 결과 JSON 에 키가 포함되면 안 됨")

    def test_http_other_error_returns_status_code_without_leaking_token(self):
        secret = "test-secret-must-not-leak-500"
        self._create_credential_db([
            ("opencode-go", 1, {"type": "key", "key": secret}),
        ])

        hdrs = Message()
        err = urllib.error.HTTPError(
            OPENCODE_USAGE_URL,
            500,
            f"Internal Server Error {secret}",
            hdrs,
            io.BytesIO(f"server error {secret}".encode("utf-8")),
        )

        with self._isolated_opencode_env(urlopen_side_effect=err):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "opencodego")
        self.assertIn("error", rows[0])
        self.assertEqual(rows[0]["error"]["message"], "OpenCode Go API 오류 HTTP 500")
        dumped = json.dumps(rows, ensure_ascii=False)
        self.assertFalse(secret in dumped, "HTTP 500 결과 JSON 에 키가 포함되면 안 됨")

    def test_missing_db_or_credential_omits_provider(self):
        # 1. db 파일이 없을 때
        with self._isolated_opencode_env() as mock_urlopen:
            self.assertEqual(usage_mod.collect(["opencodego"]), [])
            mock_urlopen.assert_not_called()

        # 2. db 는 있지만 credential 표가 없고 옛 session_message 표만 있을 때
        db_path = self.opencode_db_path()
        now_ms = int(time.time() * 1000)
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute(
                "CREATE TABLE session_message (id TEXT PRIMARY KEY, type TEXT, time_created INTEGER, data TEXT)"
            )
            conn.execute(
                "INSERT INTO session_message (id, type, time_created, data) VALUES (?, ?, ?, ?)",
                (
                    "m-legacy",
                    "assistant",
                    now_ms,
                    json.dumps({
                        "cost": 3.0,
                        "model": {"providerID": "opencode-go"},
                        "time": {"created": now_ms},
                    }),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        with self._isolated_opencode_env() as mock_urlopen:
            self.assertEqual(usage_mod.collect(["opencodego"]), [])
            mock_urlopen.assert_not_called()

        # 3. credential 표는 있지만 대상 행이 없을 때(빈 표 · 비활성 · 다른 integration_id)
        self._create_credential_db([])
        with self._isolated_opencode_env() as mock_urlopen:
            self.assertEqual(usage_mod.collect(["opencodego"]), [])
            mock_urlopen.assert_not_called()

        self._create_credential_db([
            ("opencode", 0, {"type": "key", "key": "inactive-key"}),
            ("anthropic", 1, {"type": "key", "key": "other-provider-key"}),
        ])
        with self._isolated_opencode_env() as mock_urlopen:
            self.assertEqual(usage_mod.collect(["opencodego"]), [])
            mock_urlopen.assert_not_called()

    def test_optional_weekly_monthly_and_percent_clamping(self):
        self._create_credential_db([
            ("opencode-go", 1, {"type": "key", "key": "test-clamp-key"}),
        ])

        payload_high = {
            "usage": {
                "rolling": {"status": "ok", "percent": 145, "resetsAt": "2026-12-04T10:30:33.000Z"},
            }
        }
        with self._isolated_opencode_env(
            urlopen_side_effect=lambda req, *a, **kw: _FakeHTTPResponse(payload_high)
        ):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        usage = rows[0]["usage"]
        self.assertEqual(usage["primary"]["usedPercent"], 100)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assertEqual(usage["primary"]["resetsAt"], "2026-12-04T10:30:33Z")
        self.assertIsNone(usage["secondary"])
        self.assertIsNone(usage["tertiary"])

        payload_low = {
            "usage": {
                "rolling": {"status": "ok", "percent": -10, "resetsAt": "2026-12-04T10:30:33.000Z"},
            }
        }
        with self._isolated_opencode_env(
            urlopen_side_effect=lambda req, *a, **kw: _FakeHTTPResponse(payload_low)
        ):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(rows[0]["usage"]["primary"]["usedPercent"], 0)

    def test_missing_rolling_returns_missing_usage_error(self):
        self._create_credential_db([
            ("opencode-go", 1, {"type": "key", "key": "test-missing-rolling-key"}),
        ])

        with self._isolated_opencode_env(
            urlopen_side_effect=lambda req, *a, **kw: _FakeHTTPResponse({"usage": {}})
        ):
            rows = usage_mod.collect(["opencodego"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "opencodego")
        self.assertIn("error", rows[0])
        self.assertEqual(rows[0]["error"]["message"], OPENCODE_MISSING_USAGE_MSG)

    def test_opencode_token_xdg_data_home_readonly_and_invalid_values(self):
        self.assertTrue(hasattr(usage_mod, "_opencode_token"), "_opencode_token 함수가 정의되어 있어야 함")

        # 절대 경로 XDG_DATA_HOME 우선 + 읽기 전용 db
        xdg_dir = self.root / "custom-xdg"
        xdg_db = xdg_dir / "opencode" / "opencode.db"
        xdg_key = "test-xdg-key"
        self._create_credential_db([("opencode-go", 1, {"type": "key", "key": xdg_key})], db_path=xdg_db)
        xdg_db.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        self.addCleanup(lambda: xdg_db.chmod(0o644) if xdg_db.exists() else None)

        with self._isolated_opencode_env(xdg_data_home=str(xdg_dir)):
            token = usage_mod._opencode_token()
        self.assertTrue(token == xdg_key, "절대 경로 XDG_DATA_HOME 의 db 에서 키를 읽어야 함")

        # 상대 경로 XDG_DATA_HOME 은 무시하고 ~/.local/share 를 쓴다
        default_key = "test-default-share-key"
        self._create_credential_db([("opencode-go", 1, {"type": "key", "key": default_key})])
        with self._isolated_opencode_env(xdg_data_home="relative/xdg/path"):
            token = usage_mod._opencode_token()
        self.assertTrue(token == default_key, "상대 경로 XDG_DATA_HOME 은 무시하고 기본 경로를 써야 함")

        # 잘못된 type · 빈 값 · 공백 · 제어문자 · 깨진 JSON 은 모두 읽기 실패 RuntimeError
        bad_cases = [
            ("unknown-type", {"type": "cookie", "key": "bad-cookie-secret"}),
            ("empty-key", {"type": "key", "key": ""}),
            ("space-in-key", {"type": "key", "key": "bad space secret"}),
            ("newline-in-key", {"type": "key", "key": "bad\nsecret"}),
            ("null-byte-in-key", {"type": "key", "key": "bad\x00secret"}),
            ("broken-json", "{not-json"),
        ]
        for label, bad_value in bad_cases:
            with self.subTest(case=label):
                self._create_credential_db([("opencode-go", 1, bad_value)])
                with self._isolated_opencode_env():
                    with self.assertRaises(RuntimeError) as ctx:
                        usage_mod._opencode_token()
                self.assertEqual(str(ctx.exception), OPENCODE_UNREADABLE_MSG)

        # oauth 만료 시 _opencode_token() 이 만료 RuntimeError 를 직접 던진다
        past_ms = int((time.time() - 60) * 1000)
        self._create_credential_db([
            ("opencode", 1, {"type": "oauth", "access": "expired-token-direct", "expires": past_ms}),
        ])
        with self._isolated_opencode_env():
            with self.assertRaises(RuntimeError) as ctx:
                usage_mod._opencode_token()
        self.assertEqual(str(ctx.exception), OPENCODE_EXPIRED_MSG)


class CollectorIntegrationTests(UsageTestBase):
    def _seed_claude(self):
        now_ts = int(time.time())
        self.write_claude_file({
            "updated": now_ts - 10,
            "rate_limits": {
                "five_hour": {"used_percentage": 20, "resets_at": now_ts + 3600},
                "seven_day": {"used_percentage": 10, "resets_at": now_ts + 86400},
            },
        })

    def test_provider_error_keeps_other_providers_and_returns_korean_error_line(self):
        self.install_fake_agy()
        self.install_fake_codex(stay_alive_sec=5.0)
        # claude-usage.json 을 깨진 JSON 으로 두어 제공자 함수가 예외를 내게 만든다
        self.write_claude_file("{broken-json")

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity"})
        for ok_name in ("codex", "antigravity"):
            self.assertIn("usage", by_provider[ok_name])
            self.assertNotIn("error", by_provider[ok_name])

        err_entry = by_provider["claude"]
        self.assertIn("error", err_entry)
        msg = err_entry["error"]["message"]
        self.assertIsInstance(msg, str)
        self.assertTrue(msg.strip())
        self.assertNotIn("\n", msg)
        self.assertRegex(msg, r"[가-힣]")

    def test_failing_cli_provider_returns_error_without_blocking_others(self):
        self.install_fake_agy(stdout="", stderr="agy crashed\nsecond line", returncode=1)
        self.install_fake_codex(stay_alive_sec=5.0)
        self._seed_claude()

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity"})
        for ok_name in ("codex", "claude"):
            self.assertIn("usage", by_provider[ok_name])
            self.assertNotIn("error", by_provider[ok_name])

        msg = by_provider["antigravity"]["error"]["message"]
        self.assertIsInstance(msg, str)
        self.assertTrue(msg.strip())
        self.assertNotIn("\n", msg)
        self.assertRegex(msg, r"[가-힣]")

    def test_collects_all_providers_in_parallel_and_filters_with_provider_flag(self):
        barrier_dir = self.root / "barrier"
        barrier_dir.mkdir()
        self.install_fake_agy(barrier_dir=barrier_dir)
        self.install_fake_codex(barrier_dir=barrier_dir, stay_alive_sec=5.0)
        self._seed_claude()

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity"})
        for name in ("codex", "claude", "antigravity"):
            self.assertIn("usage", by_provider[name])

        # --provider claude 는 다른 바깥 명령을 부르지 않고 claude 만 낸다
        agy_log = self.root / "agy-should-not-run.json"
        codex_log = self.root / "codex-should-not-run.json"
        self.install_fake_agy(log_path=agy_log)
        self.install_fake_codex(log_path=codex_log)

        only_claude = self.run_usage_json("--provider", "claude")
        self.assertEqual([r["provider"] for r in only_claude], ["claude"])
        self.assertFalse(agy_log.exists())
        self.assertFalse(codex_log.exists())


if __name__ == "__main__":
    unittest.main()
