"""CLI 사용량 수집기(usage.py) 테스트 — 실제 CLI · 실제 파일은 건드리지 않는다."""
from __future__ import annotations

import calendar
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
USAGE = str(REPO / "usage.py")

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


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    y, m0 = divmod(total, 12)
    return y, m0 + 1


def _month_bounds(now: datetime, anchor: datetime) -> tuple[datetime, datetime]:
    def anchored(year: int, month: int) -> datetime:
        day = min(anchor.day, calendar.monthrange(year, month)[1])
        return datetime(
            year, month, day,
            anchor.hour, anchor.minute, anchor.second,
            tzinfo=timezone.utc,
        )

    sy, sm = now.year, now.month
    start = anchored(sy, sm)
    if start > now:
        sy, sm = _add_months(sy, sm, -1)
        start = anchored(sy, sm)
    ey, em = _add_months(sy, sm, 1)
    return start, anchored(ey, em)


def _start_of_utc_week(now: datetime) -> datetime:
    monday = now - timedelta(days=now.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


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


class OpenCodeGoUsageTests(UsageTestBase):
    def _create_session_message_db(self, rows: list[tuple[str, str, int, dict]]) -> Path:
        db_path = self.opencode_db_path()
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute(
                "CREATE TABLE session_message (id TEXT PRIMARY KEY, type TEXT, time_created INTEGER, data TEXT)"
            )
            for mid, mtype, created_ms, data in rows:
                conn.execute(
                    "INSERT INTO session_message (id, type, time_created, data) VALUES (?, ?, ?, ?)",
                    (mid, mtype, created_ms, json.dumps(data)),
                )
            conn.commit()
        finally:
            conn.close()
        return db_path

    def test_session_message_calculates_5h_weekly_monthly_percents_and_ignores_other_providers(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        week_start = _start_of_utc_week(now)
        week_end = week_start + timedelta(days=7)

        # anchor 는 (now - 15일) 기준 두 달 전으로 잡아 month_start 가 항상 주 시작 · 5시간 창보다 충분히 앞서게 둔다
        ref = now - timedelta(days=15)
        ay, am = _add_months(ref.year, ref.month, -2)
        anchor = datetime(ay, am, min(ref.day, 28), ref.hour, ref.minute, ref.second, tzinfo=timezone.utc)
        month_start, month_end = _month_bounds(now, anchor)

        def sm_row(mid: str, dt: datetime, cost: float, provider: str = "opencode-go", mtype: str = "assistant"):
            ms = int(dt.timestamp() * 1000)
            return (
                mid,
                mtype,
                ms,
                {
                    "time": {"created": ms},
                    "cost": cost,
                    "model": {"providerID": provider, "id": "glm-5"},
                },
            )

        # 5시간 창 안: now - 30분(단, 월요일 00:30 UTC 이전이면 주 시작 10초 뒤)
        t_5h = max(now - timedelta(minutes=30), week_start + timedelta(seconds=10))
        db_rows = [
            # 월 구간 이전 anchor 기록 (50달러지만 현재 월 구간에는 포함되지 않는다)
            sm_row("m-anchor", anchor, 50.0),
            # 5시간 · 주 · 월 모두 포함 ($3 -> 5시간 25%)
            sm_row("m-5h", t_5h, 3.0),
            # 다른 providerID 와 user 역할은 더하지 않는다
            sm_row("m-other-provider", t_5h, 99.0, provider="anthropic"),
            sm_row("m-user-role", t_5h, 99.0, provider="opencode-go", mtype="user"),
        ]

        expected_5h_cost = 3.0
        expected_week_cost = 3.0
        expected_month_cost = 3.0

        # 주 구간 안이지만 5시간 창 밖의 시각이 존재하면 $6 추가 (주 30%)
        t_week = now - timedelta(hours=6)
        if t_week >= week_start and t_week >= month_start:
            db_rows.append(sm_row("m-week", t_week, 6.0))
            expected_week_cost += 6.0
            expected_month_cost += 6.0

        # 현재 월 구간 안이지만 현재 주 이전의 시각이 존재하면 $12 추가 (월 35%)
        t_month = month_start + timedelta(hours=1)
        if t_month < week_start and t_month < now - timedelta(hours=5):
            db_rows.append(sm_row("m-month", t_month, 12.0))
            expected_month_cost += 12.0

        self._create_session_message_db(db_rows)

        rows = self.run_usage_json("--provider", "opencodego")

        self.assertEqual(len(rows), 1)
        item = rows[0]
        self.assertEqual(item["provider"], "opencodego")
        self.assertEqual(item["source"], "local")
        usage = item["usage"]
        _parse_iso_utc(usage["updatedAt"])

        self.assertAlmostEqual(usage["primary"]["usedPercent"], expected_5h_cost / 12.0 * 100.0, places=1)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assert_iso_utc_close(usage["primary"]["resetsAt"], t_5h + timedelta(hours=5))

        self.assertAlmostEqual(usage["secondary"]["usedPercent"], expected_week_cost / 30.0 * 100.0, places=1)
        self.assertEqual(usage["secondary"]["windowMinutes"], 10080)
        self.assert_iso_utc_close(usage["secondary"]["resetsAt"], week_end)

        self.assertAlmostEqual(usage["tertiary"]["usedPercent"], expected_month_cost / 60.0 * 100.0, places=1)
        self.assertEqual(usage["tertiary"]["windowMinutes"], 43200)
        self.assert_iso_utc_close(usage["tertiary"]["resetsAt"], month_end)

    def test_empty_5h_window_sets_resets_at_null_and_clamps_percent_to_100(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        # 5시간 창 바깥(10시간 전)에 월 한도($60) 초과 비용($75)을 둔다
        t_old = now - timedelta(hours=10)
        ms = int(t_old.timestamp() * 1000)
        self._create_session_message_db([
            (
                "m-big",
                "assistant",
                ms,
                {
                    "time": {"created": ms},
                    "cost": 75.0,
                    "model": {"providerID": "opencode-go", "id": "glm-5"},
                },
            )
        ])

        rows = self.run_usage_json("--provider", "opencodego")

        self.assertEqual(len(rows), 1)
        usage = rows[0]["usage"]
        self.assertEqual(usage["primary"]["usedPercent"], 0)
        self.assertEqual(usage["primary"]["windowMinutes"], 300)
        self.assertIsNone(usage["primary"]["resetsAt"])
        self.assertEqual(usage["tertiary"]["usedPercent"], 100)

    def test_legacy_message_part_deduplicates_with_session_message_and_opens_readonly(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        t_recent = now - timedelta(minutes=20)
        ms = int(t_recent.timestamp() * 1000)

        db_path = self.opencode_db_path()
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("CREATE TABLE message (id TEXT PRIMARY KEY, time_created INTEGER, data TEXT)")
            conn.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, time_created INTEGER, data TEXT)")
            conn.execute("CREATE TABLE session_message (id TEXT PRIMARY KEY, type TEXT, time_created INTEGER, data TEXT)")

            # m1 은 legacy message/part 와 session_message 둘 다에 있어 한 번만(part 의 3.0) 센다
            conn.execute(
                "INSERT INTO message (id, time_created, data) VALUES (?, ?, ?)",
                ("m1", ms, json.dumps({"providerID": "opencode-go", "role": "assistant", "cost": 1.0, "time": {"created": ms}})),
            )
            conn.execute(
                "INSERT INTO part (id, message_id, time_created, data) VALUES (?, ?, ?, ?)",
                ("p1", "m1", ms, json.dumps({"type": "step-finish", "cost": 3.0, "time": {"created": ms}})),
            )
            conn.execute(
                "INSERT INTO session_message (id, type, time_created, data) VALUES (?, ?, ?, ?)",
                ("m1", "assistant", ms, json.dumps({"cost": 3.0, "model": {"providerID": "opencode-go"}, "time": {"created": ms}})),
            )
            # m2 는 session_message 에만 있는 3.0 -> 합계 6.0 (5시간 한도 12 기준 50%)
            conn.execute(
                "INSERT INTO session_message (id, type, time_created, data) VALUES (?, ?, ?, ?)",
                ("m2", "assistant", ms, json.dumps({"cost": 3.0, "model": {"providerID": "opencode-go"}, "time": {"created": ms}})),
            )
            conn.commit()
        finally:
            conn.close()

        # 읽기 전용 권한으로 두고 열어도 성공해야 한다
        db_path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        self.addCleanup(lambda: db_path.chmod(0o644) if db_path.exists() else None)

        rows = self.run_usage_json("--provider", "opencodego")

        self.assertEqual(len(rows), 1)
        usage = rows[0]["usage"]
        self.assertAlmostEqual(usage["primary"]["usedPercent"], 50.0, places=1)

    def test_missing_db_or_no_opencode_go_rows_omits_provider(self):
        # db 파일이 없을 때
        self.assertEqual(self.run_usage_json("--provider", "opencodego"), [])

        # db 는 있지만 opencode-go 기록이 없을 때
        now_ms = int(time.time() * 1000)
        self._create_session_message_db([
            (
                "m-other",
                "assistant",
                now_ms,
                {"cost": 5.0, "model": {"providerID": "openai"}, "time": {"created": now_ms}},
            )
        ])
        self.assertEqual(self.run_usage_json("--provider", "opencodego"), [])


class CollectorIntegrationTests(UsageTestBase):
    def _seed_opencode(self):
        now_ms = int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp() * 1000)
        db_path = self.opencode_db_path()
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("CREATE TABLE session_message (id TEXT PRIMARY KEY, type TEXT, time_created INTEGER, data TEXT)")
            conn.execute(
                "INSERT INTO session_message (id, type, time_created, data) VALUES (?, ?, ?, ?)",
                ("m-ok", "assistant", now_ms, json.dumps({
                    "cost": 1.2,
                    "model": {"providerID": "opencode-go", "id": "glm-5"},
                    "time": {"created": now_ms},
                })),
            )
            conn.commit()
        finally:
            conn.close()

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
        self._seed_opencode()
        # claude-usage.json 을 깨진 JSON 으로 두어 제공자 함수가 예외를 내게 만든다
        self.write_claude_file("{broken-json")

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity", "opencodego"})
        for ok_name in ("codex", "antigravity", "opencodego"):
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
        self._seed_opencode()

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity", "opencodego"})
        for ok_name in ("codex", "claude", "opencodego"):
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
        self._seed_opencode()

        rows = self.run_usage_json()

        by_provider = {r["provider"]: r for r in rows}
        self.assertEqual(set(by_provider.keys()), {"codex", "claude", "antigravity", "opencodego"})
        for name in ("codex", "claude", "antigravity", "opencodego"):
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
