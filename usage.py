#!/usr/bin/env python3
"""where was i — CodexBar 없이 CLI 사용량을 모은다.

네 CLI(codex · claude · antigravity · opencodego)의 사용량을 병렬로 모아
CodexBar `usage --json` 과 같은 모양의 JSON 배열을 stdout 으로 낸다.
쓰는 법:
  python3 usage.py                      네 제공자 모두
  python3 usage.py --provider claude    한 제공자만(테스트 · 확인용)
"""

from __future__ import annotations

import argparse
import calendar
import json
import math
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
PROVIDERS = ("codex", "claude", "antigravity", "opencodego")


class UsageError(Exception):
    """제공자 하나를 읽지 못했을 때 — 한국어 한 줄로 바꿔 error 에 넣는다."""


def _one_line(message):
    """오류 문구를 한 줄로 만든다."""
    return " ".join(str(message or "").split())


def _iso(dt):
    """datetime → ISO UTC 문자열(끝은 Z)."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_from_epoch(seconds):
    """epoch 초 → ISO UTC 문자열."""
    return _iso(datetime.fromtimestamp(float(seconds), timezone.utc))


def _parse_iso(value):
    """ISO 문자열 → UTC datetime(모르면 None)."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _window(used_percent, window_minutes, resets_at):
    """공통 창 모양 W."""
    return {
        "usedPercent": used_percent,
        "windowMinutes": window_minutes,
        "resetsAt": resets_at,
    }


def _search_path():
    """PATH 에 /opt/homebrew/bin 과 ~/.local/bin 을 더한다(herdr 가 부를 때 PATH 가 짧을 수 있다)."""
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    for extra in ("/opt/homebrew/bin", os.path.join(HOME, ".local", "bin")):
        if extra not in parts:
            parts.append(extra)
    return os.pathsep.join(parts)


def _which(name):
    return shutil.which(name, path=_search_path())


def _child_env():
    """자식 프로세스에도 보강된 PATH 를 넘긴다 — 래퍼 · 하위 도구가 원래 PATH 를 물려받지 않게."""
    env = dict(os.environ)
    env["PATH"] = _search_path()
    return env


def _percent(used, limit):
    """한도 대비 사용률(%) — 0~100 으로 자르고 소수 한 자리로 맞춘다."""
    if not (limit > 0) or not math.isfinite(used):
        return 0
    value = max(0.0, min(100.0, used / limit * 100.0))
    return round(value, 1)


# ── codex: app-server JSON-RPC ──────────────────────────────────────────────

def _wait_rpc(queue_in, message_id, deadline):
    """id 가 message_id 인 응답을 고른다 — id 가 없는 알림 줄은 건너뛴다."""
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise UsageError("codex 사용량 응답이 제한 시간 안에 오지 않았습니다")
        try:
            line = queue_in.get(timeout=remaining)
        except queue.Empty:
            raise UsageError("codex 사용량 응답이 제한 시간 안에 오지 않았습니다")
        if line is None:
            raise UsageError("codex app-server 가 응답 전에 끝났습니다")
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("id") != message_id:
            continue
        if msg.get("error") is not None:
            raise UsageError("codex 사용량을 읽지 못했습니다")
        if "result" in msg:
            return msg


def _codex_window(raw, label):
    if not isinstance(raw, dict):
        return None
    minutes = raw.get("windowDurationMins")
    if minutes is None:
        minutes = raw.get("windowMinutes")
    if minutes is None:
        return None
    resets = raw.get("resetsAt")
    if isinstance(resets, (int, float)) and not isinstance(resets, bool):
        resets = _iso_from_epoch(resets)
    elif isinstance(resets, str):
        parsed = _parse_iso(resets)
        resets = _iso(parsed) if parsed else None
    else:
        resets = None
    used = raw.get("usedPercent")
    if not isinstance(used, (int, float)) or isinstance(used, bool):
        raise UsageError(f"codex {label} 사용률 값을 읽지 못했습니다")
    return _window(max(0.0, min(100.0, float(used))), minutes, resets)


def collect_codex():
    """`codex app-server` 에 JSON-RPC 로 물어 rateLimits 를 받는다."""
    path = _which("codex")
    if not path:
        return None
    deadline = time.monotonic() + 20
    proc = subprocess.Popen(
        [path, "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=_child_env(),
        text=True,
        bufsize=1,
    )
    lines = queue.Queue()

    def read_lines():
        try:
            for line in proc.stdout:
                lines.put(line)
        except (ValueError, OSError):
            pass
        finally:
            lines.put(None)

    reader = threading.Thread(target=read_lines, daemon=True)
    reader.start()

    def send(message):
        proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        proc.stdin.flush()

    try:
        send({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "where-was-i-usage", "version": "1"}},
        })
        _wait_rpc(lines, 1, deadline)
        send({"jsonrpc": "2.0", "method": "initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read"})
        reply = _wait_rpc(lines, 2, deadline)
    finally:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass

    rate_limits = (reply.get("result") or {}).get("rateLimits")
    if not isinstance(rate_limits, dict):
        raise UsageError("codex 사용량 응답에 rateLimits 가 없습니다")

    primary = _codex_window(rate_limits.get("primary"), "5시간")
    secondary = _codex_window(rate_limits.get("secondary"), "주간")
    if primary is None and secondary is None:
        return None
    return {
        "provider": "codex",
        "source": "app-server",
        "usage": {
            "primary": primary,
            "secondary": secondary,
            "tertiary": None,
            "updatedAt": _iso(datetime.now(timezone.utc)),
        },
    }


# ── claude: 상태줄이 남긴 파일 ──────────────────────────────────────────────

def _claude_path():
    return os.path.join(HOME, ".cache", "where-was-i", "claude-usage.json")


def _claude_window(raw, window_minutes, now_ts):
    if not isinstance(raw, dict):
        return None
    used = raw.get("used_percentage")
    if not isinstance(used, (int, float)) or isinstance(used, bool):
        return None
    resets_raw = raw.get("resets_at")
    if isinstance(resets_raw, (int, float)) and not isinstance(resets_raw, bool):
        resets = _iso_from_epoch(resets_raw)
        if float(resets_raw) < now_ts:
            used = 0
    else:
        resets = None
    return _window(max(0.0, min(100.0, float(used))), window_minutes, resets)


def collect_claude():
    """`~/.cache/where-was-i/claude-usage.json` 을 읽는다."""
    path = _claude_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fp:
            payload = json.load(fp)
    except (OSError, ValueError) as exc:
        raise UsageError(f"Claude 사용량 파일을 읽지 못했습니다 ({_one_line(exc)})")
    if not isinstance(payload, dict):
        raise UsageError("Claude 사용량 파일 모양이 올바르지 않습니다")

    now_ts = time.time()
    limits = payload.get("rate_limits")
    if not isinstance(limits, dict):
        limits = {}
    primary = _claude_window(limits.get("five_hour"), 300, now_ts)
    secondary = _claude_window(limits.get("seven_day"), 10080, now_ts)

    updated_raw = payload.get("updated")
    if isinstance(updated_raw, (int, float)) and not isinstance(updated_raw, bool):
        updated = _iso_from_epoch(updated_raw)
    else:
        updated = _iso(datetime.now(timezone.utc))

    if primary is None and secondary is None:
        return None
    return {
        "provider": "claude",
        "source": "statusline",
        "usage": {
            "primary": primary,
            "secondary": secondary,
            "tertiary": None,
            "updatedAt": updated,
        },
    }


# ── antigravity: `agy usage` ────────────────────────────────────────────────

AGY_BUNDLES = {"Gemini Models": "gemini", "Claude and GPT models": "3p"}
AGY_WINDOWS = {
    "Weekly Limit Remaining": ("weekly", 10080),
    "Five Hour Limit Remaining": ("5h", 300),
}
AGY_ORDER = (
    ("gemini", "5h", "antigravity-quota-summary-gemini-5h", "Gemini 5-hour"),
    ("gemini", "weekly", "antigravity-quota-summary-gemini-weekly", "Gemini weekly"),
    ("3p", "5h", "antigravity-quota-summary-3p-5h", "Claude/GPT 5-hour"),
    ("3p", "weekly", "antigravity-quota-summary-3p-weekly", "Claude/GPT weekly"),
)


def _agy_window(remaining, resets_raw, window_minutes):
    if isinstance(remaining, str) and remaining.strip().lower() == "disabled":
        return False, _window(0, window_minutes, None)
    try:
        left = float(str(remaining).strip().rstrip("%"))
    except ValueError:
        return False, _window(0, window_minutes, None)
    used = max(0.0, min(100.0, 100.0 - left))
    parsed = _parse_iso(resets_raw.strip() if isinstance(resets_raw, str) else "")
    return True, _window(used, window_minutes, _iso(parsed) if parsed else None)


def collect_antigravity():
    """`agy usage` 의 탭 구분 줄을 창 목록으로 바꾼다."""
    path = _which("agy")
    if not path:
        return None
    try:
        res = subprocess.run(
            [path, "usage"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=_child_env(),
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise UsageError("agy 사용량이 제한 시간 안에 끝나지 않았습니다")
    if res.returncode != 0:
        raise UsageError(f"agy 사용량을 읽지 못했습니다 (종료 코드 {res.returncode})")

    found = {}
    for line in res.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        bundle = AGY_BUNDLES.get(fields[0].strip())
        window = AGY_WINDOWS.get(fields[1].strip())
        if not bundle or not window:
            continue
        found[(bundle, window[0])] = (fields[2].strip(), fields[3].strip() if len(fields) > 3 else "")
    if not found:
        return None

    extra = []
    summary = {}
    for bundle, key, window_id, title in AGY_ORDER:
        if (bundle, key) not in found:
            continue
        remaining, resets_raw = found[(bundle, key)]
        window_minutes = 300 if key == "5h" else 10080
        known, window = _agy_window(remaining, resets_raw, window_minutes)
        item = {
            "id": window_id,
            "title": title,
            "usageKnown": known,
            "window": window,
        }
        extra.append(item)
        summary[(bundle, key)] = window

    if not extra:
        return None
    return {
        "provider": "antigravity",
        "source": "cli",
        "usage": {
            "primary": summary.get(("gemini", "weekly")),
            "secondary": summary.get(("3p", "weekly")),
            "tertiary": None,
            "updatedAt": _iso(datetime.now(timezone.utc)),
            "extraRateWindows": extra,
        },
    }


# ── opencodego: 로컬 sqlite ────────────────────────────────────────────────

OPENCODE_LIMITS = {"5h": 12.0, "week": 30.0, "month": 60.0}


def _opencode_db_path():
    return os.path.join(HOME, ".local", "share", "opencode", "opencode.db")


def _json_object(text):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _number(value):
    """숫자(정수 · 실수)면 float, 아니면 None — bool 은 숫자로 보지 않는다."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def _created_at(data, fallback):
    """data.time.created → float, 없거나 time 이 객체가 아니면 fallback(time_created)."""
    raw = data.get("time")
    created = _number(raw.get("created")) if isinstance(raw, dict) else None
    if created is None:
        created = _number(fallback)
    return created


def _tables(conn):
    return {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _opencode_rows(conn):
    """opencode-go assistant 메시지의 (created_ms, cost) 를 옛 표 · 새 표에서 모은다."""
    tables = _tables(conn)
    rows = []
    legacy_ids = set()

    if "message" in tables:
        messages = []
        for message_id, time_created, data_raw in conn.execute(
            "SELECT id, time_created, data FROM message"
        ):
            data = _json_object(data_raw)
            if not data:
                continue
            if data.get("providerID") != "opencode-go" or data.get("role") != "assistant":
                continue
            created = _created_at(data, time_created)
            cost = _number(data.get("cost"))
            messages.append((message_id, created, cost))

        if "part" in tables and messages:
            # 대상 메시지의 part 만 읽는다 — 무관한 행의 data 를 파싱하지 않는다.
            parts = {}
            message_ids = list({message_id for message_id, _created, _cost in messages})
            for start in range(0, len(message_ids), 500):
                chunk = message_ids[start:start + 500]
                placeholders = ",".join("?" for _ in chunk)
                for message_id, time_created, data_raw in conn.execute(
                    f"SELECT message_id, time_created, data FROM part WHERE message_id IN ({placeholders})",
                    chunk,
                ):
                    if isinstance(data_raw, str) and data_raw.startswith(('{"type":"tool",', '{"type":"text",')):
                        continue
                    data = _json_object(data_raw)
                    if not data or data.get("type") != "step-finish":
                        continue
                    cost = _number(data.get("cost"))
                    if cost is None:
                        continue
                    created = _created_at(data, time_created)
                    parts.setdefault(message_id, []).append((created, cost))

            for message_id, created, cost in messages:
                message_parts = parts.get(message_id)
                if message_parts:
                    for part_created, part_cost in message_parts:
                        use_created = created if part_created is None else part_created
                        if use_created is not None and use_created > 0 and part_cost >= 0:
                            rows.append((use_created, part_cost))
                            legacy_ids.add(message_id)
                elif cost is not None and created is not None and created > 0 and cost >= 0:
                    rows.append((created, cost))
                    legacy_ids.add(message_id)
        else:
            for message_id, created, cost in messages:
                if cost is not None and created is not None and created > 0 and cost >= 0:
                    rows.append((created, cost))
                    legacy_ids.add(message_id)

    if "session_message" in tables:
        for message_id, mtype, time_created, data_raw in conn.execute(
            "SELECT id, type, time_created, data FROM session_message"
        ):
            if mtype not in ("assistant", "compaction"):
                continue
            data = _json_object(data_raw)
            if not data:
                continue
            model = data.get("model")
            if not isinstance(model, dict) or model.get("providerID") != "opencode-go":
                continue
            cost = _number(data.get("cost"))
            if cost is None or cost < 0:
                continue
            created = _created_at(data, time_created)
            if created is None or created <= 0:
                continue
            if message_id in legacy_ids:
                continue
            rows.append((created, cost))

    return rows


def _month_bounds(now, anchor_ms):
    """anchor 의 일 · 시각을 매달 반복한 한 달 구간(UTC)."""
    anchor = datetime.fromtimestamp(anchor_ms / 1000.0, timezone.utc)

    def anchored(year, month):
        day = min(anchor.day, calendar.monthrange(year, month)[1])
        return datetime(
            year, month, day,
            anchor.hour, anchor.minute, anchor.second, anchor.microsecond,
            tzinfo=timezone.utc,
        )

    year, month = now.year, now.month
    start = anchored(year, month)
    if start > now:
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
        start = anchored(year, month)
    end_year, end_month = (year, month + 1) if month < 12 else (year + 1, 1)
    return start, anchored(end_year, end_month)


def _start_of_utc_week(now):
    monday = now - timedelta(days=now.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


def collect_opencodego():
    """`~/.local/share/opencode/opencode.db` 를 읽기 전용으로 열어 cost 를 모은다."""
    path = _opencode_db_path()
    if not os.path.exists(path):
        return None
    from urllib.parse import quote

    try:
        conn = sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise UsageError(f"OpenCode Go 사용량 db 를 열지 못했습니다 ({_one_line(exc)})")
    try:
        conn.execute("PRAGMA busy_timeout = 250")
        rows = _opencode_rows(conn)
    except sqlite3.Error as exc:
        raise UsageError(f"OpenCode Go 사용량 db 를 읽지 못했습니다 ({_one_line(exc)})")
    finally:
        conn.close()

    if not rows:
        return None

    now = datetime.now(timezone.utc)
    now_ms = int(now.timestamp() * 1000)
    five_ms = 5 * 60 * 60 * 1000
    session_start = now_ms - five_ms

    week_start = _start_of_utc_week(now)
    week_end = week_start + timedelta(days=7)
    week_start_ms = int(week_start.timestamp() * 1000)
    week_end_ms = int(week_end.timestamp() * 1000)

    anchor_ms = min(created for created, _cost in rows)
    month_start, month_end = _month_bounds(now, anchor_ms)
    month_start_ms = int(month_start.timestamp() * 1000)
    month_end_ms = int(month_end.timestamp() * 1000)

    session_cost = 0.0
    week_cost = 0.0
    month_cost = 0.0
    oldest_session = None
    for created, cost in rows:
        if session_start <= created < now_ms:
            session_cost += cost
            oldest_session = created if oldest_session is None else min(oldest_session, created)
        if week_start_ms <= created < week_end_ms:
            week_cost += cost
        if month_start_ms <= created < month_end_ms:
            month_cost += cost

    if oldest_session is not None:
        session_resets = _iso_from_epoch((oldest_session + five_ms) / 1000.0)
    else:
        session_resets = None

    return {
        "provider": "opencodego",
        "source": "local",
        "usage": {
            "primary": _window(_percent(session_cost, OPENCODE_LIMITS["5h"]), 300, session_resets),
            "secondary": _window(_percent(week_cost, OPENCODE_LIMITS["week"]), 10080, _iso(week_end)),
            "tertiary": _window(_percent(month_cost, OPENCODE_LIMITS["month"]), 43200, _iso(month_end)),
            "updatedAt": _iso(now),
        },
    }


COLLECTORS = {
    "codex": collect_codex,
    "claude": collect_claude,
    "antigravity": collect_antigravity,
    "opencodego": collect_opencodego,
}


def collect(names):
    """고른 제공자를 병렬로 모은다 — 하나가 실패해도 나머지는 낸다."""
    results = {}
    with ThreadPoolExecutor(max_workers=len(names) or 1) as pool:
        futures = {name: pool.submit(COLLECTORS[name]) for name in names}
        for name in names:
            try:
                value = futures[name].result()
            except Exception as exc:  # noqa: BLE001 — 제공자 하나의 실패만 담는다
                message = _one_line(str(exc)) or "알 수 없는 오류"
                if not any("\uac00" <= ch <= "\ud7a3" for ch in message):
                    message = f"{name} 사용량을 읽지 못했습니다 ({message})"
                results[name] = {"provider": name, "error": {"message": message}}
                continue
            if value is not None:
                results[name] = value
    return [results[name] for name in names if name in results]


def main(argv=None):
    parser = argparse.ArgumentParser(description="CLI 사용량을 모아 JSON 으로 낸다")
    parser.add_argument("--provider", choices=PROVIDERS, help="이 제공자만 낸다")
    args = parser.parse_args(argv)
    names = [args.provider] if args.provider else list(PROVIDERS)

    rows = collect(names)
    sys.stdout.write(json.dumps(rows, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
