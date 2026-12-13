#!/usr/bin/env python3
"""where was i 프로토타입 — Claude Code 훅 기록과 대화 기록 파일을 함께 읽어 세션 하나의 지도 자료(JSON)를 만든다.

훅 기록(토큰 0)으로 herdr 칸 ↔ 세션 짝짓기 · 도우미 시작/끝 · 도구/질문/권한 대기 상태를 정확히 잡고,
AI 중간 글과 설치 전 세션은 대화 기록 파일(JSONL)에서 이어 채운다.
쓰는 법:
  python3 pmap.py list                     떠 있는 Claude 세션 목록(JSON)
  python3 pmap.py map --terminal t29       herdr 칸 번호로 세션 지도
  python3 pmap.py map --session <id>       세션 id 로 지도
  python3 pmap.py flow --terminal t29 [--limit 30] [--events 400]   지시(프롬프트)마다 시간 · 토큰 · 도구 · 서브에이전트(최근 것 먼저)
  python3 pmap.py board                    herdr 칸마다 한 줄(컨텍스트 % · 작업 폴더 · 브랜치 포함)
"""

import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ahead  # noqa: E402  남은 일을 뽑고 고르는 순수 함수
import flow  # noqa: E402  지시별 흐름(flow) · 컨텍스트 %
import history  # noqa: E402  세션을 넘어 지난 기록(되풀이 지적 · 일지 · 지난 세션 찾기)

HOME = os.path.expanduser("~")
CLAUDE = os.path.join(HOME, ".claude")
KST = timezone(timedelta(hours=9))
CACHE = os.path.join(HOME, ".cache", "where-was-i")
HOOK_DIR = os.path.join(CACHE, "hooks")
HOOK_SESSIONS = os.path.join(HOOK_DIR, "sessions")
HOOK_EVENTS = os.path.join(HOOK_DIR, "events")
RUNNING_SEC = 120
SESSION_ALIVE = True  # main() 이 정한다: 세션이 아직 떠 있는지  # 도우미 기록이 이 안에 바뀌었으면 「일하는 중」

TEST_FILE = re.compile(r"(_test\.|\.test\.|\.spec\.|/tests?/|test_[^/]*\.py$)")
TEST_CMD = re.compile(r"(go test|pytest|unittest|vitest|jest|pnpm (run )?test|npm (run )?test|gradlew? .*test|make test)")
FAIL_OUT = re.compile(r"(\bFAIL\b|\bfailed\b|FAILED|Error Trace|panic:|AssertionError|✗)")
PASS_OUT = re.compile(r"((^|\n)ok\s|\bPASS\b|\bpassed\b|BUILD SUCCESSFUL|Ran \d+ tests?[\s\S]*\nOK\b)")
TNUM = re.compile(r"(?:^|[\s(])(?:\d+[A-Z]?\s+)?(?:Task\s*|T)(\d+(?:[-~][^\s]*)?[a-d가-힣]?)(?=[\s:·,)]|$)")
REVIEW = re.compile(r"(검토|review|리뷰)", re.I)
FIX = re.compile(r"(고침|고치기|고쳐|반영|fix)", re.I)
RESEARCH = re.compile(r"(조사|파악|설계|대조|Explore|찾기)", re.I)
PLAN_DESC = re.compile(r"계획서")
# plans/ 아래 하위 폴더(docs/plans/<주제>/…)와 「…-plan.md」 이름도 계획서로 본다(12-01)
PLAN_PATH = re.compile(r"(plans?/(?:[^/]+/)*|plan-|-plan(?=\.md$)|계획)[^/]*\.md$")
ST_VERSION = 3  # 세션 캐시 꼴 판 — 바뀌면 처음부터 한 번 다시 읽는다


def hangul(s):
    s = str(s or "")
    h = len(re.findall(r"[가-힣]", s))
    return h >= 8 and h >= len(re.findall(r"[A-Za-z]", s)) * 0.4


def clean_md(s, n=420):
    """표 · 머리표 · 굵게를 걷고 읽기 쉬운 줄글로."""
    out = []
    for line in str(s or "").splitlines():
        L = line.strip()
        if not L or L.startswith("|") or re.match(r"^[-:| ]+$", L) or L.startswith("```"):
            continue
        L = re.sub(r"^#+\s*", "", L)
        L = re.sub(r"^[-*]\s+", "· ", L)
        L = re.sub(r"\*\*|`", "", L)
        out.append(L)
    t = " ".join(out)
    return t if len(t) <= n else t[: n - 1] + "…"


def present(act):
    """끝난 동작 이름을 진행 중 문구로 바꾼다(past 의 반대)."""
    s = str(act).replace("고침", "고치는 중").replace("돌림", "돌리는 중").replace("읽음", "읽는 중").replace("씀", "쓰는 중")
    return re.sub(r"실행$", "실행 중", s)


def past(now):
    return (str(now).replace("돌리는 중", "돌림").replace("실행 중", "실행").replace("고치는 중", "고침").replace("쓰는 중", "씀")
            .replace("읽는 중", "읽음").replace("커밋하는 중", "커밋").replace("보고하고 끝냄", "보고"))


SHORT_OK = re.compile(r"^(ㅇㅇ|ㄱㄱ|ㅇㅋ|ㄱ|응|ㅇ|네|예|그래|좋아|좋다|진행|고고|ok|오케이|넵|ㄴㄴ|아니|ㅇㅇ\s*ㄱㄱ)", re.I)


def is_short(said):
    t = str(said or "").strip()
    return len(t) <= 15 or (len(t) <= 30 and bool(SHORT_OK.match(t)))


def ask_context(txt):
    """AI 글에서 마지막 물음과 그 둘레의 선택지를 꺼낸다."""
    lines = [l.strip() for l in str(txt or "").splitlines() if l.strip()]
    qi = None
    for i in range(len(lines) - 1, -1, -1):
        if re.search(r"(\?|까요|여쭤|골라 주|정해 주)", lines[i]):
            qi = i
            break
    if qi is None:
        return ""
    def opt(l):
        return re.match(r"^(\*\*|- \*\*|[①-⑨]|[A-D][.)]|\d+[.)]|- )", l) and not re.match(r"^[│┌└├|]", l)
    opts = [l for l in lines[qi + 1: qi + 7] if opt(l)] or [l for l in lines[max(0, qi - 6): qi] if opt(l)]
    def lab(l):
        l = re.sub(r"^(- |\d+[.)]\s*)", "", l)
        l = re.sub(r"\*\*|`", "", l)
        return short(re.split(r"[:：—]| \(", l)[0], 40)
    q = re.sub(r"\*\*|`|^#+\s*|^여쭤볼 것[:：]?\s*", "", lines[qi])
    return short(q + (" — " + " / ".join(lab(o) for o in opts[:4]) if opts else ""), 300)


def kst(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KST)
    except Exception:
        return None


def hm(ts):
    d = kst(ts)
    return d.strftime("%H:%M") if d else ""


def md(ts):
    d = kst(ts)
    return d.strftime("%m-%d") if d else ""


def short(s, n=140):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def first_sentence(s, n=140):
    s = re.sub(r"[#*`>|]", "", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    m = re.match(r"(.+?[.!?。]|.+?(니다|어요|해요|했다|한다)\.?)(\s|$)", s)
    return short(m.group(1) if m else s, n)


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def iter_jsonl(path):
    try:
        with open(path, errors="ignore") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except Exception:
                    continue
    except FileNotFoundError:
        return


# ── 훅 기록 읽기 ──────────────────────────────────────────

def safe_sid(sid):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(sid or ""))[:120]


def _apply_hook_tool(ev, ts, tool, info):
    """훅 PreToolUse 한 건을 ev(scan_lines 와 같은 모양)에 반영한다."""
    info = info if isinstance(info, dict) else {}
    if ts:
        ev["first"] = ev["first"] or ts
        ev["last"] = ts
    ev["tools"] = ev.get("tools", 0) + 1
    before = ev.get("now", "")
    act = info.get("act") or ""
    if tool in ("Edit", "Write", "MultiEdit"):
        base = info.get("file") or ""
        fl = ev.setdefault("files", [])
        if base and base not in fl and len(fl) < 40:
            fl.append(base)
        if info.get("test"):
            ev["test_write"] = ev.get("test_write") or ts
        elif ev.get("fail") or ev.get("test_write"):
            ev["impl"] = ev.get("impl") or ts
    elif tool == "Bash":
        step = info.get("step")
        if isinstance(step, list) and len(step) == 2:
            ev["steps"] = ev.get("steps") or {"plan": [], "now": 0}
            if step[0] == "plan" and isinstance(step[1], list):
                ev["steps"]["plan"] = step[1]
            elif step[0] == "now":
                ev["steps"]["now"] = step[1]
            else:
                ev["steps"]["now"] = 999
        if info.get("edit") and (ev.get("fail") or ev.get("test_write")):
            ev["impl"] = ev.get("impl") or ts
    if act:
        ev["now"] = act
        if act != before or not ev.get("acts"):
            acts = ev.setdefault("acts", [])
            if not acts or acts[-1][1] != act:
                acts.append([ts, act])
                del acts[:-12]


def _apply_hook_result(ev, ts, res):
    if ts:
        ev["last"] = ts
    if res == "commit":
        ev["commit"] = ts or ev.get("commit")
        ev["commits"] = ev.get("commits", 0) + 1
    elif res == "fail":
        if not ev.get("pass"):
            ev["fail"] = ev.get("fail") or ts
        ev["tests"] = "실패"
    elif res == "pass":
        ev["pass"] = ts
        ev["tests"] = "통과"


def read_hook_state(sid):
    """세션의 훅 사건 파일(~/.cache/where-was-i/hooks/events/<sid>.jsonl)을 이어 읽어 상태를 만든다."""
    if not sid:
        return None
    ssid = safe_sid(sid)
    ev_path = os.path.join(HOOK_EVENTS, ssid + ".jsonl")
    if not os.path.exists(ev_path):
        return None
    os.makedirs(CACHE, exist_ok=True)
    cpath = os.path.join(CACHE, ssid + ".hookstate.json")
    hst = load_state(cpath, {})
    lines, off, reset = read_new_lines(ev_path, hst.get("offset", 0))
    if reset:
        hst = {}
    if not lines and hst.get("has_hooks"):
        hst.setdefault("clis", [])
        return hst
    hst["has_hooks"] = True
    hst["offset"] = off
    hst.setdefault("subagents", {})
    hst.setdefault("agent_tools", {})
    hst.setdefault("main_ev", new_ev())
    hst.setdefault("clis", [])

    for d in lines:
        ts = d.get("ts") or ""
        ev = d.get("ev") or ""
        if ts:
            hst["first_ts"] = hst.get("first_ts") or ts
            hst["last_ts"] = ts
        if ev == "session_start":
            if d.get("term"):
                hst["terminal"] = d["term"]
            if d.get("cwd"):
                hst["cwd"] = d["cwd"]
            if d.get("tr"):
                hst["transcript"] = d["tr"]
            hst["ended"] = False
            hst["status"] = "idle"
            hst["status_ts"] = ts
            hst["permission"] = None
            hst["asked"] = None
        elif ev == "session_end":
            hst["ended"] = True
            hst["status"] = "ended"
            hst["status_ts"] = ts
            hst["permission"] = None
            for sub in hst["subagents"].values():
                if sub.get("running"):
                    sub["running"] = False
                    sub["ended_at"] = sub.get("ended_at") or ts
        elif ev == "prompt":
            hst["ended"] = False
            hst["status"] = "busy"
            hst["status_ts"] = ts
            hst["asked"] = None
            hst["permission"] = None
            hst["pending_tool"] = None
            hst["last_prompt"] = d.get("said") or ""
            hst["last_prompt_ts"] = ts
            hst["now"] = "생각하는 중"
            hst["now_ts"] = ts
            hst["main_ev"] = new_ev()
        elif ev == "pre_tool":
            tool = d.get("tool") or ""
            info = d.get("info") or {}
            aid = d.get("aid") or ""
            tid = d.get("id") or ""
            cli = info.get("cli")
            if isinstance(cli, dict) and tid:
                hst["clis"].append({"id": tid, "ts": ts, **cli, "fg_done": None})
            if aid:
                sub = hst["subagents"].setdefault(aid, {
                    "agent_id": aid, "agent_type": "", "started_at": ts, "ended_at": None,
                    "running": True, "transcript": "", "last_msg": "", "now": "", "now_ts": ts,
                    "ev": new_ev(),
                })
                if not sub.get("ended_at"):
                    sub["running"] = True
                _apply_hook_tool(sub["ev"], ts, tool, info)
                if info.get("act"):
                    sub["now"] = info["act"]
                    sub["now_ts"] = ts
            else:
                hst["permission"] = None
                if tool == "AskUserQuestion":
                    hst["status"] = "asking"
                    hst["status_ts"] = ts
                    hst["asked"] = info.get("q") or "질문"
                else:
                    hst["status"] = "busy"
                    hst["status_ts"] = ts
                    hst["asked"] = None
                    _apply_hook_tool(hst["main_ev"], ts, tool, info)
                    if info.get("act"):
                        hst["now"] = info["act"]
                        hst["now_ts"] = ts
                    detail = info.get("brief") or info.get("file") or tool
                    hst["pending_tool"] = {"id": tid, "tool": tool, "desc": f"{tool}({detail})" if detail and detail != tool else tool}
                    if tool == "Agent" and tid:
                        hst["agent_tools"][tid] = {
                            "ts": ts, "desc": info.get("desc") or "", "atype": info.get("atype") or "",
                            "model": info.get("model") or "", "done_ts": None,
                        }
        elif ev == "post_tool":
            tool = d.get("tool") or ""
            res = d.get("res") or ""
            aid = d.get("aid") or ""
            tid = d.get("id") or ""
            if tid:
                for c in hst["clis"]:
                    if c.get("id") == tid:
                        if c.get("bg") is False:
                            c["fg_done"] = ts
                        break
            if aid:
                sub = hst["subagents"].get(aid)
                if sub:
                    _apply_hook_result(sub["ev"], ts, res)
            else:
                hst["permission"] = None
                if tool == "AskUserQuestion":
                    hst["asked"] = None
                    hst["status"] = "busy"
                    hst["status_ts"] = ts
                if tool == "Agent" and tid in hst["agent_tools"] and res != "async":
                    hst["agent_tools"][tid]["done_ts"] = ts
                if tool == "Agent" and tid in hst["agent_tools"] and d.get("spawned"):
                    hst["agent_tools"][tid]["spawned"] = d["spawned"]
                _apply_hook_result(hst["main_ev"], ts, res)
        elif ev == "tool_fail":
            hst["permission"] = None
            if (d.get("tool") or "") == "AskUserQuestion":
                hst["asked"] = None
        elif ev == "sub_start":
            aid = d.get("aid") or ""
            if aid:
                sub = hst["subagents"].setdefault(aid, {
                    "agent_id": aid, "agent_type": "", "started_at": ts, "ended_at": None,
                    "running": True, "transcript": "", "last_msg": "", "now": "시작함", "now_ts": ts,
                    "ev": new_ev(),
                })
                sub["agent_type"] = d.get("atype") or sub.get("agent_type") or ""
                sub["started_at"] = sub.get("started_at") or ts
                sub["ended_at"] = None
                sub["running"] = True
                sub["now_ts"] = ts
                sub["ev"]["first"] = sub["ev"].get("first") or ts
                sub["ev"]["last"] = ts
        elif ev == "sub_stop":
            aid = d.get("aid") or ""
            if aid:
                sub = hst["subagents"].setdefault(aid, {
                    "agent_id": aid, "agent_type": "", "started_at": ts, "ended_at": ts,
                    "running": False, "transcript": "", "last_msg": "", "now": "끝", "now_ts": ts,
                    "ev": new_ev(),
                })
                sub["agent_type"] = d.get("atype") or sub.get("agent_type") or ""
                sub["ended_at"] = ts
                sub["running"] = False
                if d.get("tr"):
                    sub["transcript"] = d["tr"]
                if d.get("last"):
                    sub["last_msg"] = d["last"]
                sub["now"] = "끝"
                sub["now_ts"] = ts
                sub["ev"]["last"] = ts
        elif ev == "permission":
            hst["status"] = "asking"
            hst["status_ts"] = ts
            hst["permission"] = d.get("msg") or "권한 확인 기다리는 중"
        elif ev == "notify":
            kind = d.get("kind") or ""
            if kind == "permission_prompt":
                hst["status"] = "asking"
                hst["status_ts"] = ts
                pt = hst.get("pending_tool") or {}
                desc = pt.get("desc") or ""
                msg = d.get("msg") or ""
                if desc:
                    hst["permission"] = short(f"권한 확인 기다리는 중 · {desc}", 160)
                else:
                    hst["permission"] = short(msg or "권한 확인 기다리는 중", 160)
            elif kind == "elicitation_dialog":
                hst["status"] = "asking"
                hst["status_ts"] = ts
                hst["asked"] = hst.get("asked") or short(d.get("msg") or "입력을 기다리는 중", 160)
            elif kind == "idle_prompt":
                if not hst.get("asked") and not hst.get("permission"):
                    hst["status"] = "idle"
                    hst["status_ts"] = ts
        elif ev == "stop":
            hst["status"] = "idle"
            hst["status_ts"] = ts
            hst["permission"] = None
            hst["asked"] = None
            if d.get("last"):
                hst["last_stop_msg"] = d["last"]
                hst["last_stop_ts"] = ts

    hst["clis"] = (hst.get("clis") or [])[-20:]
    save_state(cpath, hst)
    return hst


def hook_session_status(hst):
    if not hst:
        return ""
    if hst.get("ended"):
        return "ended"
    if hst.get("permission") or hst.get("asked") or hst.get("status") == "asking":
        return "waiting"
    if hst.get("status") == "busy" or any(x.get("running") for x in (hst.get("subagents") or {}).values()):
        return "busy"
    if hst.get("status") == "idle":
        return "idle"
    return ""


# ── 프로세스 표 · 세션이 띄운 CLI ──────────────────────────
# pmap 한 번 실행에 ps 는 한 번만 읽고, 그 표로 relay · agy · opencode · codex 자손을 찾는다.

_PROC_CACHE = None
_PY_COMM = re.compile(r"^python[0-9.]*$")
_PS_LINE = re.compile(
    r"^\s*(\d+)\s+(\d+)\s+("
    r"[A-Z][a-z]{2}\s+[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\s+\d{4}"
    r"|\d{4}년\s*\d{1,2}월\s*\d{1,2}일(?:\s+\S+)?\s*\d{1,2}시\s*\d{1,2}분\s*\d{1,2}초"
    r")\s+(\S+)\s*(.*)$"
)


def reset_proc_cache():
    global _PROC_CACHE
    _PROC_CACHE = None


def _parse_lstart(lstart):
    """ps lstart → epoch. 영어(`Tue Dec  1 16:52:10 2026`)와 한글(`2026년 12월 1일 화요일 18시 45분 28초`) 둘 다."""
    s = " ".join(str(lstart or "").split())
    m = re.match(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일.*?(\d{1,2})시\s*(\d{1,2})분\s*(\d{1,2})초", s)
    try:
        if m:
            return datetime(*(int(x) for x in m.groups())).timestamp()
        return datetime.strptime(s, "%a %b %d %H:%M:%S %Y").timestamp()
    except ValueError:
        return 0.0


def _parse_ps(ps_text):
    table = {}
    for line in (ps_text or "").splitlines():
        m = _PS_LINE.match(line)
        if not m:
            continue
        pid, ppid, lstart, comm, args = m.groups()
        table[int(pid)] = {
            "pid": int(pid), "ppid": int(ppid), "start": float(_parse_lstart(lstart)),
            "comm": os.path.basename(comm), "args": args,
        }
    return table


def proc_table(ps_text=None):
    """`ps -axo pid=,ppid=,lstart=,comm=,args=` 한 번으로 만든 프로세스 표(이 실행 안에서 한 번만 읽는다)."""
    global _PROC_CACHE
    if ps_text is not None:
        return _parse_ps(ps_text)
    if _PROC_CACHE is None:
        try:
            out = subprocess.run(
                ["ps", "-axo", "pid=,ppid=,lstart=,comm=,args="],
                capture_output=True, text=True, timeout=3,
            ).stdout
        except Exception:
            out = ""
        _PROC_CACHE = _parse_ps(out)
    return _PROC_CACHE


def descendants(table, pid):
    kids = {}
    for p in (table or {}).values():
        kids.setdefault(p.get("ppid"), []).append(p)
    out, stack = [], list(kids.get(pid, []))
    while stack:
        p = stack.pop()
        out.append(p)
        stack.extend(kids.get(p.get("pid"), []))
    return out


def cli_kind_of_proc(p):
    """프로세스 하나가 어떤 CLI 인지(relay · agy · opencode · codex). opencode serve 데몬은 None."""
    comm = str(p.get("comm") or "").lower()
    args = str(p.get("args") or "")
    argv0 = os.path.basename(args.split()[0]).lower() if args.split() else ""
    names = (comm, argv0)
    # macOS 의 ps comm 은 16자에서 잘린다(예: `/opt/homebrew/Ce`) → args 앞부분도 함께 본다
    relay_name = os.path.basename(_relay_py_path())
    if relay_name in args and (any(_PY_COMM.match(n) for n in names) or any("python" in n for n in names)):
        return "relay"
    if any(n in ("agy", "antigravity", "antigravity-cli") for n in names):
        return "agy"
    if any(n == "opencode" for n in names):
        if re.search(r"(?:^|\s)serve(?:\s|$)", args):
            return None
        return "opencode"
    if any(n == "codex" for n in names):
        return "codex"
    return None


def under_claude(table, pid, claude_pids):
    """이 프로세스의 조상 중에 살아 있는 Claude 세션 PID 가 있는지."""
    seen = set()
    try:
        cur = int(pid)
    except (TypeError, ValueError):
        return False
    while cur in (table or {}) and cur not in seen:
        seen.add(cur)
        ppid = table[cur].get("ppid")
        if ppid in (claude_pids or set()):
            return True
        cur = ppid
    return False


def _cli_model(args):
    m = re.search(r"(?:^|\s)(?:-m|--model)\s+(\S+)", str(args or ""))
    return m.group(1) if m else ""


def _cli_prompt(kind, args):
    s = str(args or "")
    if kind == "agy":
        m = re.search(r'(?:^|\s)(?:-p|--prompt)\s+(?:"([^"]*)"|(\S+))', s)
        return (m.group(1) or m.group(2)) if m else ""
    toks = s.split()
    out, i = [], 1
    while i < len(toks):
        t = toks[i]
        if t in ("-m", "--model"):
            i += 2
            continue
        if t.startswith("-") or t in ("run", "exec"):
            i += 1
            continue
        out.append(t)
        i += 1
    return out[-1] if out else ""


def _relay_run_of_args(args):
    m = re.search(r"(?:^|\s)--run\s+(\S+)", str(args or ""))
    return m.group(1) if m else ""


RELAY_END_LINE = re.compile(r"^-\s*\d{2}:\d{2}:\d{2}\s+끝\s*—")


def relay_lines(run, brief="지시서.md"):
    """relay 지시 폴더의 진행.md 줄. 폴더가 없거나 못 읽으면 빈 목록."""
    try:
        with open(os.path.join(os.path.expanduser(str(run or "")), "진행.md"), encoding="utf-8",
                  errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def relay_ended(run):
    return any(RELAY_END_LINE.match(line.strip()) for line in relay_lines(run))


RELAY_STAGES = ["테스트 0", "테스트 먼저", "구현", "테스트", "리뷰", "반영"]


def _relay_stage_of(rest):
    r = str(rest or "").strip()
    # 첫 줄 `시작 — … · 테스트 먼저 … · 구현 opencode … · 리뷰 …` 은 단계 줄이 아니다
    if r.startswith("시작"):
        return ""
    if r.startswith("테스트 0"):
        return "테스트 0"
    if r.startswith("테스트 먼저"):
        return "테스트 먼저"
    if r.startswith("화면 확인"):
        return "화면 확인"
    if r.startswith("리뷰") or re.search(r"(?:^|\s)리뷰\s*\d", r):
        return "리뷰"
    if r.startswith("반영") or re.search(r"(?:^|\s)반영\s*\d", r):
        return "반영"
    if r.startswith("구현") or re.search(r"(?:^|\s)구현(?:\s|끝|을|$)", r):
        return "구현"
    if re.match(r"^테스트\s*\d", r) or re.search(r"(?:^|\s)테스트\s*\d", r):
        return "테스트"
    return ""


def _relay_result(run):
    """결과.md 에서 마지막 테스트 통과/실패와 리뷰 지적 수를 한 줄로."""
    try:
        with open(os.path.join(os.path.expanduser(str(run or "")), "결과.md"), encoding="utf-8",
                  errors="replace") as f:
            txt = f.read()
    except OSError:
        return ""
    section, test_line, review_line = "", "", ""
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("## "):
            section = s[3:].strip()
            continue
        if not s.startswith("-"):
            continue
        if section.startswith("테스트") and ("통과" in s or "실패" in s):
            test_line = s
        elif section.startswith("리뷰") and "지적" in s:
            review_line = s
    parts = []
    if test_line:
        parts.append("테스트 통과" if "통과" in test_line else "테스트 실패")
    if review_line:
        parts.append("리뷰 지적 없음" if "지적 없음" in review_line else "리뷰 지적 있음")
    return " · ".join(parts)


def relay_status(run, brief="지시서.md"):
    """relay 지시 폴더의 지시서 · 진행.md · 결과.md 를 읽어 제목 · 단계 칸 · 지금 · 끝남 · 결과 한 줄을 만든다."""
    run = os.path.expanduser(str(run or ""))
    title = ""
    try:
        with open(os.path.join(run, brief), encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
    except OSError:
        pass
    if not title:
        title = os.path.basename(run.rstrip("/")) or run

    lines = relay_lines(run)
    has_ui = any("화면 확인" in line for line in lines)
    stages = RELAY_STAGES + (["화면 확인"] if has_ui else [])
    ended, seen, last = False, set(), ""
    for line in lines:
        s = line.strip()
        if RELAY_END_LINE.match(s):
            ended = True
            continue
        m = re.match(r"^-\s*\d{2}:\d{2}:\d{2}\s*(.*)$", s)
        if not m:
            continue
        st = _relay_stage_of(m.group(1))
        if st in stages:
            seen.add(st)
            last = st

    cells = []
    for st in stages:
        if ended:
            state = "done"
        elif st == last:
            state = "working"
        elif st in seen:
            state = "done"
        else:
            state = "todo"
        cells.append([st, state])
    return {
        "title": title, "cells": cells, "now": ("" if ended else last),
        "ended": ended, "result": (_relay_result(run) if ended else ""),
    }


# ── relay 단계 자세히(패널 카드의 relay 객체) ─────────────
# 진행.md 한 줄씩: 단계 시작 · 끝 · 담당 모델, 리뷰가 되돌려 보낸 까닭, 테스트가 실제로 돌았는지(증거).
_RL_LINE = re.compile(r"^-\s*(\d{2}:\d{2}:\d{2})\s+(.*)$")
_RL_SECS = re.compile(r"(\d+)초")
_RL_FINDING = re.compile(r"^\s*[-*]\s*\[(high|mid|low)\]\s*(.*)$", re.I)
_RL_QA_FAIL = re.compile(r"^\s*[-*]\s*\[실패\]\s*(.*)$")
_RL_COUNTS = re.compile(r"\{([^}]*)\}")


def _rl_who(s):
    """`agy gemini-4-neon-high` · `opencode-go/deepseek-v4.1-flash` · `모델 X` → (via, model)."""
    s = re.sub(r"^모델\s+", "", str(s or "").split(" · ")[0].strip())
    via = ""
    m = re.match(r"^(agy|opencode|OpenCode)\s+(\S+)", s)
    if m:
        via, s = m.group(1).lower(), m.group(2)
    elif "/" in s or s.startswith("opencode"):
        via = "opencode"
    return via, s.split("/")[-1]


def _rl_counts(rest):
    m = _RL_COUNTS.search(rest or "")
    out = {}
    if m:
        for k, v in re.findall(r"'([^']+)'\s*:\s*(\d+)", m.group(1)):
            out[k] = int(v)
    return out


def _rl_secs(a, b):
    try:
        ta = datetime.strptime(a, "%H:%M:%S")
        tb = datetime.strptime(b, "%H:%M:%S")
    except (TypeError, ValueError):
        return None
    d = int((tb - ta).total_seconds())
    return d + 86400 if d < 0 else d


def _rl_test_ran(run, n):
    """테스트-<n>.txt 가 있고 exit= 줄이 있나(relay 가 실제로 돌린 테스트)."""
    try:
        with open(os.path.join(run, f"테스트-{n}.txt"), encoding="utf-8", errors="replace") as f:
            head = f.read(4000)
        return bool(re.search(r"(?m)^exit=", head))
    except OSError:
        return False


def _rl_review_reason(run, n):
    """리뷰-<n>.md 에서 한 줄 — [high] 먼저, 없으면 [mid], 없으면 첫 지적. 위치는 파일 이름만."""
    try:
        with open(os.path.join(run, f"리뷰-{n}.md"), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return ""
    found = [m for m in (_RL_FINDING.match(x) for x in lines) if m]
    if not found:
        return ""
    pick = next((m for sev in ("high", "mid") for m in found if m.group(1).lower() == sev), found[0])
    body = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", pick.group(2).strip())  # [위치](file://…) → 위치
    lm = re.match(r"^(\S+)\s+—\s+(.*)$", body)
    if lm:
        body = os.path.basename(lm.group(1).rstrip("/")) + " — " + lm.group(2)
    return short(f"[{pick.group(1).lower()}] {body}", 140)


def _rl_test_reason(run, n):
    try:
        with open(os.path.join(run, f"테스트-{n}.txt"), encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except OSError:
        return f"테스트 {n} 실패"
    for line in txt.splitlines():
        if FAIL_OUT.search(line):
            return short(f"테스트 {n} 실패 — {line.strip()}", 140)
    return f"테스트 {n} 실패"


def _rl_qa_reason(run, n):
    try:
        with open(os.path.join(run, f"화면-{n}.md"), encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _RL_QA_FAIL.match(line)
                if m:
                    return short("[실패] " + m.group(1).strip(), 140)
    except OSError:
        pass
    return f"화면 확인 {n} 실패"


def _rl_shots(run, n):
    d = os.path.join(run, f"화면-{n}-사진")
    try:
        return any(not x.startswith(".") for x in os.listdir(d))
    except OSError:
        return False


def _rl_last_write(run):
    """지시 폴더(와 logs/)에서 가장 최근에 바뀐 파일의 시각 — 모델이 기록을 흘려 쓰는 중이면 조용하지 않다."""
    best = 0.0
    for d in [run, os.path.join(run, "logs")] + glob.glob(os.path.join(run, "화면-*-사진")):
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_file():
                            best = max(best, e.stat().st_mtime)
                    except OSError:
                        continue
        except OSError:
            continue
    return best


def relay_steps(run, brief="지시서.md", working=False, now=None):
    """relay 지시 폴더 → {steps: [...], ended, verdict, quiet_mins?, step_mins?}.
    step = {name, attempt, model, via, state: done|working|todo|returned, time, start, end, secs,
            result?, tests?, evidence?: tested|reported, reason?}"""
    run = os.path.expanduser(str(run or ""))
    now = time.time() if now is None else now
    lines = relay_lines(run)
    steps, ended, verdict, header = [], False, "", ""
    last_line_t = ""

    def open_step(name, attempt, t, model="", via=""):
        # 같은 단계를 다른 담당으로 다시 시작(사용량 바닥 · 실패 뒤 다음 담당)하면 그 단계를 이어 쓴다
        for s in reversed(steps):
            if s["name"] == name and s["attempt"] == attempt and not s.get("end"):
                if model:
                    s["model"], s["via"] = model, via
                return s
        s = {"name": name, "attempt": attempt, "model": model, "via": via, "state": "working",
             "time": t[:5], "start": t, "end": "", "secs": None}
        steps.append(s)
        return s

    def find_step(name, attempt):
        return next((s for s in reversed(steps) if s["name"] == name and s["attempt"] == attempt), None)

    def close_step(s, t, result="", secs=None, ok=None):
        if not s:
            return
        s["end"] = t
        if result:
            s["result"] = result
        s["secs"] = secs if secs is not None else _rl_secs(s["start"], t)
        if ok is not None:
            s["ok"] = ok

    for line in lines:
        m = _RL_LINE.match(line.strip())
        if not m:
            continue
        t, rest = m.group(1), m.group(2).strip()
        last_line_t = t
        if re.match(r"^끝\s*—", rest):
            ended, verdict = True, rest.split("—", 1)[1].strip()
            continue
        if rest.startswith("시작"):
            header = rest
            continue
        if "다음 담당으로" in rest or "멈춘다" in rest:
            continue  # 담당 바꿈 알림(단계 아님)
        mm = re.match(r"^테스트 (0|\d+|먼저) (시작|통과|실패)(?:\((.*)\))?$", rest)
        if mm:
            n, what, who = mm.group(1), mm.group(2), mm.group(3)
            if n == "먼저":
                if what == "시작" and who:
                    via, model = _rl_who(who)
                    open_step("테스트 먼저", 1, t, model, via)
                elif what == "시작":
                    s = find_step("테스트 먼저", 1) or open_step("테스트 먼저", 1, t)
                    s["end"] = ""  # 쓴 테스트를 돌리는 중
                else:
                    s = find_step("테스트 먼저", 1)
                    if s:
                        s["tests"] = what
                        close_step(s, t, s.get("result") or "", None, s.get("ok"))
                continue
            name = "테스트 0" if n == "0" else "테스트"
            att = 1 if n == "0" else int(n)
            if what == "시작":
                open_step(name, att, t)
            else:
                s = find_step(name, att)
                close_step(s, t, what, None, what == "통과")
                if s:
                    s["tests"] = what
            continue
        mm = re.match(r"^테스트 먼저 끝\s*—\s*(\w+)", rest)
        if mm:
            s = find_step("테스트 먼저", 1)
            if s:
                sm = _RL_SECS.search(rest)
                close_step(s, t, mm.group(1), int(sm.group(1)) if sm else None, mm.group(1) == "SUCCESS")
            continue
        if rest.startswith("테스트 먼저") and "건너뜀" in rest:
            s = open_step("테스트 먼저", 1, t)
            close_step(s, t, "건너뜀", 0)
            continue
        mm = re.match(r"^(구현|반영(\d+)) 을 OpenCode (\S+) 로 넘김", rest) or \
            re.match(r"^agy (구현|반영(\d+)) 시작\(모델 ([^)]+)\)", rest)
        if mm:
            via = "opencode" if "OpenCode" in rest else "agy"
            name, att = ("구현", 1) if mm.group(1) == "구현" else ("반영", int(mm.group(2)))
            open_step(name, att, t, mm.group(3).split("/")[-1], via)
            continue
        mm = re.match(r"^(?:opencode|agy) (구현|반영(\d+)) 끝\s*—\s*(\w+)", rest)
        if mm:
            name, att = ("구현", 1) if mm.group(1) == "구현" else ("반영", int(mm.group(2)))
            sm = _RL_SECS.search(rest)
            close_step(find_step(name, att), t, mm.group(3), int(sm.group(1)) if sm else None,
                       mm.group(3) == "SUCCESS")
            continue
        mm = re.match(r"^(리뷰|화면 확인) (\d+) 시작\((.*)\)$", rest)
        if mm:
            via, model = _rl_who(mm.group(3))
            open_step(mm.group(1), int(mm.group(2)), t, model, via)
            continue
        mm = re.match(r"^(리뷰|화면 확인) (\d+) (끝|실패|건너뜀)\s*(?:—\s*(.*))?$", rest)
        if mm:
            kind, att, what, tail = mm.group(1), int(mm.group(2)), mm.group(3), (mm.group(4) or "")
            s = find_step(kind, att) or open_step(kind, att, t)
            if what == "끝":
                res = re.sub(r"\s*\{[^}]*\}\s*$", "", tail).strip()
                counts = _rl_counts(tail)
                close_step(s, t, res, None)
                if counts:
                    s["counts"] = counts
            else:
                close_step(s, t, f"{kind} {what}" if what == "실패" else "건너뜀", None, False if what == "실패" else None)
            continue
        mm = re.match(r"^리뷰 (\d+)\s*—\s*(.*)$", rest)
        if mm:  # 담당 모두 사용량 바닥 → Claude 리뷰로 넘김
            s = find_step("리뷰", int(mm.group(1))) or open_step("리뷰", int(mm.group(1)), t)
            close_step(s, t, "Claude 리뷰로 넘김" if "Claude" in mm.group(2) else short(mm.group(2), 40), None)
            continue

    if ended:  # 단계 끝 줄 없이 relay 가 끝났다(리뷰 뒤 변경 생김 등) — 끝 줄 시각 · 판정으로 닫는다
        for s in steps:
            if not s.get("end"):
                close_step(s, last_line_t, s.get("result") or short(verdict, 60))

    # 되돌림: 반영k 가 있으면 그 바퀴(k)의 리뷰 · 테스트 · 화면 확인 중 원인을 returned 로
    fixes = {s["attempt"] for s in steps if s["name"] == "반영"}
    for k in sorted(fixes):
        causes = []
        rv = find_step("리뷰", k)
        if rv and (rv.get("counts", {}).get("high") or rv.get("counts", {}).get("mid")):
            causes.append((rv, _rl_review_reason(run, k)))
        ts_ = find_step("테스트", k)
        if ts_ and ts_.get("tests") == "실패":
            causes.append((ts_, _rl_test_reason(run, k)))
        qa = find_step("화면 확인", k)
        if qa and ("실패" in (qa.get("result") or "") and qa.get("result") != "화면 확인 실패"):
            causes.append((qa, _rl_qa_reason(run, k)))
        if not causes and rv:
            causes.append((rv, _rl_review_reason(run, k)))
        for s, why in causes:
            s["returned"] = True
            if why:
                s["reason"] = why

    # 증거: 테스트 단계는 출력 파일(exit=)이 있으면 tested. 구현 · 반영은 뒤따른 테스트가 돌았으면 tested.
    for s in steps:
        if not s.get("end"):
            continue
        if s["name"] == "테스트 0":
            s["evidence"] = "tested" if _rl_test_ran(run, 0) else "reported"
        elif s["name"] == "테스트":
            s["evidence"] = "tested" if _rl_test_ran(run, s["attempt"]) else "reported"
        elif s["name"] == "테스트 먼저":
            s["evidence"] = "tested" if _rl_test_ran(run, "먼저") else "reported"
        elif s["name"] == "구현":
            s["evidence"] = "tested" if _rl_test_ran(run, 1) else "reported"
        elif s["name"] == "반영":
            s["evidence"] = "tested" if _rl_test_ran(run, s["attempt"] + 1) else "reported"
        elif s["name"] == "화면 확인":
            s["evidence"] = "tested" if _rl_shots(run, s["attempt"]) else "reported"
        else:
            s["evidence"] = "reported"

    live = working and not ended
    for s in steps:
        if s.pop("returned", False):
            s["state"] = "returned"
        elif s.get("end") or not live:
            s["state"] = "done"
        else:
            s["state"] = "working"
        if not s.get("end") and not live:
            s["result"] = s.get("result") or "끝나지 않음"  # 프로세스가 끝 줄 없이 사라졌다

    out = {"steps": steps, "ended": ended, "verdict": verdict}
    if live:
        # 아직 안 한 단계 — 지금 단계 뒤 정해진 순서(반영은 리뷰 결과에 달려 있어 넣지 않는다)
        has_tests = any(s["name"] in ("테스트 0", "테스트") for s in steps)
        has_tester = "테스트 먼저 안 함" not in header and bool(header or steps)
        has_review = "리뷰 안 함" not in header
        has_ui = False
        try:
            with open(os.path.join(run, brief or "지시서.md"), encoding="utf-8", errors="replace") as f:
                has_ui = bool(re.search(r"(?m)^##\s*화면 확인", f.read()))
        except OSError:
            pass
        hm_ = re.search(r"테스트 먼저 (agy|opencode) (\S+)", header)
        im_ = re.search(r"구현 (agy|opencode) (\S+)", header)
        rm_ = re.search(r"리뷰 (agy|opencode) (\S+)", header)
        loop = len(fixes) + 1
        seq = []
        if has_tests or not steps:
            seq.append(("테스트 0", 1, None))
        if has_tester:
            seq.append(("테스트 먼저", 1, hm_))
        seq.append(("구현", 1, im_))
        tail = []
        if has_tests:
            tail.append(("테스트", loop, None))
        if has_review:
            tail.append(("리뷰", loop, rm_))
        if has_ui:
            tail.append(("화면 확인", loop, None))
        cur = steps[-1] if steps else None
        if cur is None:
            todo = seq + tail
        elif cur["name"] in ("테스트 0", "테스트 먼저"):
            names = [x[0] for x in seq]
            todo = (seq[names.index(cur["name"]) + 1:] if cur["name"] in names else seq[-1:]) + tail
        elif cur["name"] in ("구현", "반영"):
            todo = tail
        else:
            names = [x[0] for x in tail]
            todo = tail[names.index(cur["name"]) + 1:] if cur["name"] in names else []
        for name, att, who in todo:
            item = {"name": name, "attempt": att, "model": "", "via": "", "state": "todo", "time": "",
                    "start": "", "end": "", "secs": None}
            if who:
                item["via"], item["model"] = who.group(1), who.group(2).split("/")[-1]
            steps.append(item)
        last_w = _rl_last_write(run)
        if last_w:
            out["quiet_mins"] = int(max(0, now - last_w) // 60)
        cur_w = next((s for s in steps if s["state"] == "working"), None)
        try:
            prog_m = os.path.getmtime(os.path.join(run, "진행.md"))
        except OSError:
            prog_m = 0
        if cur_w and prog_m and last_line_t:
            gap = _rl_secs(cur_w["start"], last_line_t) or 0
            out["step_mins"] = int((max(0, now - prog_m) + gap) // 60)
    return out


CLI_LABELS = {"relay": "relay", "agy": "agy", "opencode": "OpenCode", "codex": "Codex"}
CLI_HELPER_KINDS = {"relay": "Relay", "agy": "Antigravity", "opencode": "OpenCode", "codex": "Codex"}


def cli_label(c, now_text):
    """왼쪽 목록 둘째 줄 · 카드의 「<상대> 에 맡김 · <지금>」."""
    name = CLI_LABELS.get(c.get("kind"), c.get("kind") or "")
    text = now_text or short(c.get("prompt") or "", 40) or "일하는 중"
    return f"{name} 에 맡김 · {text}"


def _epoch_iso(ep):
    try:
        return datetime.fromtimestamp(float(ep), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    except (TypeError, ValueError, OSError):
        return ""


def _epoch_hm(ep):
    try:
        return datetime.fromtimestamp(float(ep), KST).strftime("%H:%M")
    except (TypeError, ValueError, OSError):
        return ""


def _agy_watch_path():
    return os.path.expanduser(os.environ.get("WWI_AGY_WATCH") or os.path.join(
        CLAUDE, "tools", "agy-watch", "agy_watch.py"))


def _relay_py_path():
    return os.path.expanduser(os.environ.get("WWI_RELAY") or os.path.join(
        CLAUDE, "tools", "relay", "relay.py"))


def _watch_py_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "watch.py")


def _pick_opencode(table, pid, start):
    """OpenCode CLI 프로세스에 맞는 DB 세션 — cwd 와 시작 시각으로 찾는다(엉뚱한 세션을 붙이지 않는다)."""
    cwd = ""
    if pid:
        cwd, _ = _lsof_info(str(pid))
    sessions = opencode_sessions(table=table)
    cands = [o for o in sessions
             if not str(o.get("title") or "").startswith("relay ")
             and (not cwd or o.get("cwd") == cwd)]
    if start:
        near = [o for o in cands
                if o.get("created") and -5 <= float(o["created"]) - float(start) <= 300]
        # 시작 시각 창 안에 없으면 이 실행의 세션이 아직 없다 — 같은 cwd 의 예전 세션을 붙이지 않는다
        if near:
            cands = near
        else:
            return None
    if not cands:
        return None
    if start:
        return min(cands, key=lambda o: abs(float(o.get("created") or start) - float(start)))
    return cands[0]


def _cli_record_of(kind, table, pid, start=None):
    """직접 CLI 가 열어 둔 기록(agy 대화 · codex rollout · OpenCode 세션)을 찾는다.
    끝난 뒤에도 카드가 마지막 말 · 탭 보기를 유지하도록 세션 캐시에 남긴다."""
    if not pid or kind == "relay":
        return {}
    try:
        if kind == "agy":
            a = next((x for x in antigravity_procs(table) if str(x.get("pid")) == str(pid)), None)
            return {"conv": a["conv_id"], "transcript": a.get("transcript") or ""} if a else {}
        if kind == "codex":
            x = next((x for x in codex_procs(table) if str(x.get("pid")) == str(pid)), None)
            return {"rollout": x["rollout"]} if x else {}
        if kind == "opencode":
            pick = _pick_opencode(table, pid, start)
            return {"session": pick["id"], "db": pick.get("db") or OPENCODE_DB} if pick else {}
    except Exception:
        return {}
    return {}


def _direct_cli_state(c, table=None):
    """직접 부른 CLI 의 지금 · 모델 · 한 일 · 마지막 말 · 탭 보기 인자(기존 읽기 코드 재사용)."""
    kind = c.get("kind")
    pid = c.get("pid")
    alive = c.get("state") == "working"
    rec = c.get("rec") or {}
    got = {"now": "", "model": "", "cells": [], "done_text": "", "watch": None, "label": CLI_LABELS.get(kind, "")}
    name = f'{got["label"]} · {short(c.get("prompt") or "", 30)}'[:40]
    title = first_sentence(c.get("prompt") or "", 70) or got["label"]
    try:
        if kind == "agy":
            conv_id = rec.get("conv") or ""
            tr = rec.get("transcript") or (agy_transcript_of(conv_id) if conv_id else None)
            if not tr and pid:
                conv = next((a for a in antigravity_procs(table) if str(a.get("pid")) == str(pid)), None)
                if conv:
                    conv_id, tr = conv.get("conv_id") or "", conv.get("transcript")
            if not tr:
                return got
            mp = build_antigravity_map(tr, alive, sid=conv_id)
            got["watch"] = {"argv": ["python3", _watch_py_path(), "--cli", "agy", "--conv", conv_id,
                                     "--title", title], "name": name}
        elif kind == "codex":
            roll = rec.get("rollout") or ""
            if not roll or not os.path.exists(roll):
                cx = next((x for x in codex_procs(table) if pid and str(x.get("pid")) == str(pid)), None)
                roll = cx["rollout"] if cx else ""
            if not roll or not os.path.exists(roll):
                return got
            mp = build_codex_map(roll, alive)
            got["watch"] = {"argv": ["python3", _watch_py_path(), "--cli", "codex", "--rollout", roll,
                                     "--title", title], "name": name}
        elif kind == "opencode":
            oc_id = rec.get("session") or ""
            dbp = rec.get("db") or OPENCODE_DB
            if not oc_id:
                pick = _pick_opencode(table, pid, c.get("start"))
                if pick:
                    oc_id, dbp = pick["id"], pick.get("db") or OPENCODE_DB
            if not oc_id:
                return got
            mp = build_opencode_map(dbp, oc_id, alive)
            if not (mp.get("phases") or mp.get("turns")):
                return got
            got["watch"] = {"argv": ["python3", _watch_py_path(), "--cli", "opencode", "--session", oc_id,
                                     "--db", dbp, "--title", title], "name": name}
        else:
            return got
    except Exception:
        return got
    card = ((mp.get("phases") or [{}])[-1].get("cards") or [{}])[-1] if mp.get("phases") else {}
    now = (mp.get("now") or [{}])[0].get("now") if mp.get("now") else ("끝" if not alive else "")
    got.update(
        now=now or "", model=card.get("helpers", [{}])[0].get("model", "") if card else "",
        cells=card.get("cells") or [[now or "끝", "working" if alive else "done"]],
        done_text=card.get("done_text") or mp.get("last_words") or "",
    )
    return got


def _cli_prompt_title(prompt):
    """CLI 에 준 지시의 첫 문장. `"$(cat 지시서.md)"` 처럼 셸 치환이면 그 파일의 첫 제목 줄을 읽는다(명령 원문을 이름으로 쓰지 않게)."""
    p = (prompt or "").strip()
    m = re.search(r"\$\(\s*cat\s+['\"]?([^\s'\")]+)['\"]?\s*\)", p)
    if m:
        path = os.path.expanduser(m.group(1))
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip().lstrip("#").strip()
                    if line:
                        return first_sentence(line, 70)
        except OSError:
            pass
        return f"{os.path.basename(path)} 지시"
    if p.startswith(("$(", '"$(', "'$(", "`")):
        return ""
    return first_sentence(p, 70)


def cli_cards(clis, table=None):
    """CLI 하나마다 패널 카드 하나. relay 는 단계 칸 · 결과 한 줄, 직접 CLI 는 그 CLI 기록을 쓴다."""
    out = []
    for c in clis or []:
        kind = c.get("kind") or ""
        state = c.get("state") or "working"
        start_ts = _epoch_iso(c.get("start"))
        time_text = f'{_epoch_hm(c.get("start"))} ~ {"" if state == "working" else _epoch_hm(c.get("end"))}'
        watch = None
        relay_obj = None
        if kind == "relay":
            st = relay_status(c.get("run") or "", c.get("brief") or "지시서.md")
            if c.get("run"):
                try:
                    relay_obj = relay_steps(c.get("run"), c.get("brief") or "지시서.md", state == "working")
                except Exception:  # 단계 자세히는 덤 — 깨져도 카드는 그린다
                    relay_obj = None
            now_text = (st["now"] + " 중") if st["now"] else ""
            title = st["title"]
            cells = st["cells"]
            done_text = st["result"] if c.get("state") == "done" else ""
            model = ""
            ap = _agy_watch_path()
            if os.path.exists(ap) and c.get("run"):
                watch = {
                    "argv": ["python3", ap, "--run", c.get("run"), "--repo", c.get("repo") or "",
                             "--title", title],
                    "name": ("relay · " + title)[:40],
                }
        else:
            d = _direct_cli_state(c, table)
            now_text = d.get("now") or ""
            title = _cli_prompt_title(c.get("prompt") or "") or f'{CLI_LABELS.get(kind, kind)} 작업'
            cells = d.get("cells") or [[now_text or ("끝" if state == "done" else "일하는 중"), state]]
            done_text = d.get("done_text") or ""
            model = d.get("model") or c.get("model") or ""
            watch = d.get("watch") if os.path.exists(_watch_py_path()) else None
        out.append({
            "key": "cli:" + str(c.get("id") or ""),
            "title": title,
            "state": state,
            "time": time_text,
            "start_ts": start_ts,
            "cells": cells,
            "done_text": done_text,
            "now_text": now_text,
            "helpers": [{
                "kind": CLI_HELPER_KINDS.get(kind, kind), "name": CLI_LABELS.get(kind, kind),
                "model": model, "state": state,
                "now": now_text or ("끝" if state == "done" else "일하는 중"),
            }],
            "cli": {
                "kind": kind, "run": c.get("run") or "", "repo": c.get("repo") or "",
                "pid": c.get("pid"), "bg": bool(c.get("bg")), "watch": watch,
            },
        })
        if relay_obj is not None:
            out[-1]["relay"] = relay_obj
    return out


def match_clis(sid, hook_clis, table, claude_pid, now):
    """훅이 적은 CLI 기록과 claude PID 아래 실제 프로세스를 짝지어 카드 자료를 만든다.
    짝을 한 번이라도 봤거나(캐시) 포그라운드 post_tool · relay 진행.md 가 있으면 증거로 친다."""
    table = table or {}
    cli_procs = [p for p in (descendants(table, claude_pid) if claude_pid else []) if cli_kind_of_proc(p)]
    relay_pids = {p["pid"] for p in cli_procs if cli_kind_of_proc(p) == "relay"}

    def under_any_relay(p):
        # 자기 자신은 빼고 조상을 본다 — relay 프로세스 자신은 카드가 될 수 있다
        cur, seen_ = table.get(p.get("pid"), {}).get("ppid"), set()
        while cur in table and cur not in seen_:
            seen_.add(cur)
            if cur in relay_pids:
                return True
            cur = table[cur].get("ppid")
        return False

    os.makedirs(CACHE, exist_ok=True)
    cpath = os.path.join(CACHE, safe_sid(sid) + ".clis.json")
    st = load_state(cpath, {})
    seen = st.get("seen") or {}
    ended_at = st.get("ended") or {}
    out, matched = [], set()

    for c in hook_clis or []:
        kind = c.get("kind") or ""
        if kind not in ("relay", "agy", "opencode", "codex"):
            continue
        cid = c.get("id") or ""
        if not cid:
            continue
        pair = None
        if kind == "relay":
            run = c.get("run") or ""
            for p in cli_procs:
                if p["pid"] in matched:
                    continue
                if cli_kind_of_proc(p) == "relay" and run and _relay_run_of_args(p.get("args")) == run:
                    pair = p
                    break
        else:
            hook_ms = _iso_ms(c.get("ts"))
            cands = [p for p in cli_procs
                     if p["pid"] not in matched
                     and cli_kind_of_proc(p) == kind and not under_any_relay(p)
                     and -2000 <= (p.get("start", 0) * 1000 - hook_ms) <= 30000]
            if cands:
                pair = min(cands, key=lambda p: p.get("start", 0))

        cached = seen.get(cid) or {}
        rec = cached.get("rec") or {}
        children = []
        if pair:
            pid = pair["pid"]
            matched.add(pid)
            if not rec:
                rec = _cli_record_of(kind, table, pid, pair.get("start"))
            seen[cid] = {"pid": pid, "kind": kind, "start": pair.get("start"), "args": pair.get("args") or "",
                         "rec": rec}
            ended_at.pop(cid, None)
            if kind == "relay":
                for q in descendants(table, pid):
                    ck = cli_kind_of_proc(q)
                    if ck and ck != "relay":
                        children.append({"kind": ck, "model": _cli_model(q.get("args")), "pid": q["pid"]})
                        matched.add(q["pid"])
            state = "working"
            if kind == "relay" and relay_ended(c.get("run")):
                state, pair = "done", None
            end = None
        elif cid in seen:
            pid = seen[cid].get("pid")
            state, end = "done", ended_at.setdefault(cid, now)
            pair = None
        elif c.get("fg_done"):
            pid = None
            state = "done"
            end = (_iso_ms(c.get("fg_done")) or 0) / 1000.0
            pair = None
        elif kind == "relay" and os.path.exists(os.path.join(os.path.expanduser(str(c.get("run") or "")), "진행.md")):
            pid = None
            state, end = "done", now
            pair = None
        else:
            continue

        start = seen.get(cid, {}).get("start") or ((_iso_ms(c.get("ts")) or 0) / 1000.0)
        out.append({
            "id": cid, "kind": kind, "state": state,
            "start": float(start or 0), "end": end, "pid": pid,
            "run": c.get("run") or "", "repo": c.get("repo") or "",
            "brief": c.get("brief") or "지시서.md",
            "prompt": c.get("prompt") or "", "model": c.get("model") or "",
            "bg": bool(c.get("bg")), "children": children, "rec": rec,
        })

    # 훅 기록에 없는 자손 CLI(스크립트 속)도 카드로 — relay 자손은 relay 카드의 「지금 담당」이다
    for p in cli_procs:
        pid = p["pid"]
        if pid in matched or under_any_relay(p):
            continue
        kind = cli_kind_of_proc(p)
        args = str(p.get("args") or "")
        rm = re.search(r"(?:^|\s)--repo\s+(\S+)", args) if kind == "relay" else None
        out.append({
            "id": "pid:%d" % pid, "kind": kind, "state": "working",
            "start": p.get("start", 0), "end": None, "pid": pid,
            "run": _relay_run_of_args(args) if kind == "relay" else "",
            "repo": rm.group(1) if rm else "", "brief": "",
            "prompt": _cli_prompt(kind, p.get("args")), "model": _cli_model(p.get("args")),
            "bg": False, "children": [],
        })

    seen = {k: v for k, v in list(seen.items())[-20:]}
    ended_at = {k: v for k, v in ended_at.items() if k in seen}
    if seen or ended_at:  # CLI 가 없을 때는 빈 캐시 파일을 쓰지 않는다
        save_state(cpath, {"seen": seen, "ended": ended_at})
    out.sort(key=lambda x: (x.get("start") or 0, x.get("pid") or 0))
    return out


# ── 세션 찾기 ─────────────────────────────────────────────

def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def terminal_of(pid):
    try:
        out = subprocess.run(["ps", "eww", "-p", str(pid)], capture_output=True, text=True, timeout=3).stdout
        m = re.search(r"\bHC_TERMINAL_ID=(\S+)", out)
        return m.group(1) if m else None
    except Exception:
        return None


def transcript_of(sid):
    hits = glob.glob(os.path.join(CLAUDE, "projects", "*", sid + ".jsonl"))
    return max(hits, key=os.path.getmtime) if hits else None


def list_sessions():
    out = []
    by_sid = {}
    for f in glob.glob(os.path.join(CLAUDE, "sessions", "*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        pid = d.get("pid")
        if not pid or not pid_alive(pid):
            continue
        sid = d.get("sessionId")
        tr = transcript_of(sid) if sid else None
        item = {
            "pid": str(pid),
            "session": sid,
            "name": d.get("name") or "",
            "named": d.get("nameSource") == "user",
            "status": d.get("status") or "",
            "cwd": d.get("cwd") or "",
            "terminal": terminal_of(pid),
            "updated": (tr and os.path.getmtime(tr)) or (d.get("updatedAt") or 0) / 1000,
            "transcript": tr,
            "hooked": False,
        }
        out.append(item)
        if sid:
            by_sid[sid] = item

    # 훅이 기록한 세션 정보도 함께 읽는다(~/.claude/sessions 가 없는 옛 Claude Code 에서도 동작)
    now_t = time.time()
    for f in glob.glob(os.path.join(HOOK_SESSIONS, "*.json")):
        try:
            hm_ = json.load(open(f))
        except Exception:
            continue
        sid = hm_.get("session_id")
        if not sid or hm_.get("ended"):
            continue
        pid = hm_.get("pid")
        if pid and not pid_alive(pid):
            continue
        hst = read_hook_state(sid)
        if hst and hst.get("ended"):
            continue
        ev_path = os.path.join(HOOK_EVENTS, safe_sid(sid) + ".jsonl")
        ev_mtime = os.path.getmtime(ev_path) if os.path.exists(ev_path) else 0
        last_t = max(hm_.get("updated_at") or 0, ev_mtime)
        if not pid and now_t - last_t > 6 * 3600:
            continue
        tr = hm_.get("transcript_path") or (hst and hst.get("transcript")) or transcript_of(sid)
        term = hm_.get("terminal") or (hst and hst.get("terminal")) or (terminal_of(pid) if pid else None)
        hstatus = hook_session_status(hst)
        tr_mtime = os.path.getmtime(tr) if tr and os.path.exists(tr) else 0
        updated = max(tr_mtime, last_t)
        if sid in by_sid:
            cur = by_sid[sid]
            if not cur.get("terminal") and term:
                cur["terminal"] = term
            if not cur.get("transcript") and tr:
                cur["transcript"] = tr
            if hstatus and (not cur.get("status") or hstatus == "waiting"):
                cur["status"] = hstatus
            cur["updated"] = max(cur.get("updated") or 0, updated)
            cur["hooked"] = True
        else:
            item = {
                "pid": str(pid or ""),
                "session": sid,
                "name": "",
                "named": False,
                "status": hstatus,
                "cwd": hm_.get("cwd") or (hst and hst.get("cwd")) or "",
                "terminal": term,
                "updated": updated,
                "transcript": tr,
                "hooked": True,
            }
            out.append(item)
            by_sid[sid] = item

    # 시험용: 이 맥에 실제로 떠 있는 다른 에이전트(codex · agy · opencode · copilot)는 훑지 않는다
    if os.environ.get("WWI_SKIP_LIVE_AGENTS") == "1":
        out.sort(key=lambda s: -(s["updated"] or 0))
        return out
    # Claude 세션이 띄운 CLI 는 독립 세션 행으로 넣지 않는다 — 그 세션 줄에 붙는다
    claude_pids = set()
    for s in out:
        try:
            claude_pids.add(int(s.get("pid")))
        except (TypeError, ValueError):
            pass
    table = proc_table()
    for c in codex_procs(table):
        if under_claude(table, c.get("pid"), claude_pids):
            continue
        out.append({"session": "codex:" + os.path.basename(c["rollout"]), "name": "", "named": False,
                    "status": "", "cwd": c.get("cwd") or "", "terminal": c["terminal"], "agent": "codex",
                    "updated": os.path.getmtime(c["rollout"]), "transcript": c["rollout"]})
    for a in antigravity_procs(table):
        if under_claude(table, a.get("pid"), claude_pids):
            continue
        out.append({"session": "agy:" + a["conv_id"], "name": a.get("name") or "", "named": False,
                    "status": a.get("status") or "", "cwd": a.get("cwd") or "", "terminal": a["terminal"],
                    "agent": "antigravity", "updated": a["updated"], "transcript": a["transcript"]})
    for o in opencode_sessions(table=table, claude_pids=claude_pids):
        out.append({"session": "opencode:" + o["id"], "name": o.get("title") or "", "named": bool(o.get("title")),
                    "status": o.get("status") or "", "cwd": o.get("cwd") or "", "terminal": o.get("terminal"),
                    "agent": "opencode", "updated": o["updated"], "transcript": o["db"]})
    for cp in copilot_sessions(table):
        out.append({"session": "copilot:" + cp["id"], "name": cp.get("name") or "", "named": False,
                    "status": cp.get("status") or "", "cwd": cp.get("cwd") or "", "terminal": cp.get("terminal"),
                    "agent": "copilot", "updated": cp["updated"], "transcript": cp["events"],
                    "working_hint": bool(cp.get("working"))})
    out.sort(key=lambda s: -(s["updated"] or 0))
    return out


# ── 도우미 하나 읽기 ──────────────────────────────────────

def helper_kind(desc, agent_type):
    if REVIEW.search(desc):
        return "검토"
    if FIX.search(desc):
        return "고침"
    if agent_type in ("Explore", "Plan") or RESEARCH.search(desc):
        return "조사"
    if PLAN_DESC.search(desc):
        return "계획"
    return "구현"


def read_helper(jsonl):
    return scan_lines(iter_jsonl(jsonl))


def new_ev():
    return {"first": None, "last": None, "test_write": None, "fail": None, "impl": None, "pass": None,
            "commit": None, "steps": None, "now": "", "last_text": "", "tools": 0, "_pending": {}, "acts": [],
            "files": [], "commits": 0, "tests": "", "plan_path": ""}


def scan_lines(lines, ev=None):
    """기록 줄들에서 흔적을 모은다: 테스트 작성 · 실패 · 구현 · 통과 · 커밋 · 마지막 행동. ev 를 주면 이어서 쌓는다."""
    ev = ev or new_ev()
    pending = ev.setdefault("_pending", {})
    for d in lines:
        ts = d.get("timestamp")
        if ts:
            ev["first"] = ev["first"] or ts
            ev["last"] = ts
        m = d.get("message") or {}
        content = m.get("content")
        if not isinstance(content, list):
            continue
        for b in content:
            t = b.get("type")
            if t == "text" and d.get("type") == "assistant" and b.get("text", "").strip():
                ev["last_text"] = b["text"]
            elif t == "tool_use":
                ev["tools"] += 1
                before = ev["now"]
                name, inp = b.get("name"), b.get("input") or {}
                if name in ("Edit", "Write", "MultiEdit"):
                    p = inp.get("file_path", "")
                    base = os.path.basename(p)
                    if name == "Write" and PLAN_PATH.search(p):
                        ev["plan_path"] = p
                    fl = ev.setdefault("files", [])
                    if base and base not in fl and len(fl) < 40:
                        fl.append(base)
                    if TEST_FILE.search(p):
                        ev["test_write"] = ev["test_write"] or ts
                        ev["now"] = f"테스트 파일 {base} 쓰는 중"
                    elif re.search(r"report|보고", base, re.I):
                        ev["now"] = "보고서 쓰는 중"
                    else:
                        if ev["fail"] or ev["test_write"]:
                            ev["impl"] = ev["impl"] or ts
                        ev["now"] = f"{base} 고치는 중"
                elif name == "Bash":
                    c = inp.get("command", "")
                    sm = re.search(r":\s*wwi-step\s+(plan|now|done)\s*(.*?)(?:&&|;|\n|$)", c)
                    if sm:
                        ev["steps"] = ev["steps"] or {"plan": [], "now": 0}
                        if sm.group(1) == "plan":
                            ev["steps"]["plan"] = re.findall(r'"([^"]+)"', sm.group(2))
                        elif sm.group(1) == "now":
                            try:
                                ev["steps"]["now"] = int(sm.group(2).split()[0])
                            except Exception:
                                pass
                        else:
                            ev["steps"]["now"] = 999
                    if "git commit" in c:
                        pending[b.get("id")] = ("commit", ts)
                        ev["now"] = "커밋하는 중"
                    elif TEST_CMD.search(c):
                        pending[b.get("id")] = ("test", ts)
                        ev["now"] = "테스트 실행 중"
                    elif re.search(r"\b(sed -i|apply_patch|python3? .*write|cat >)", c):
                        if ev["fail"] or ev["test_write"]:
                            ev["impl"] = ev["impl"] or ts
                        ev["now"] = "파일 고치는 중"
                    else:
                        ev["now"] = "명령 실행 중"
                elif name in ("Read", "Grep", "Glob"):
                    ev["now"] = "코드 읽는 중"
                elif name == "SubagentHandback":
                    ev["now"] = "보고하고 끝냄"
                    ev["report"] = str(inp.get("message") or "")[:1200]
                if ev["now"] and (ev["now"] != before or not ev["acts"]):
                    acts = ev.setdefault("acts", [])
                    if not acts or acts[-1][1] != ev["now"]:
                        acts.append([ts, ev["now"]])
                        del acts[:-12]
            elif t == "tool_result":
                kind = pending.pop(b.get("tool_use_id"), None)
                if not kind:
                    continue
                out = text_of(b.get("content"))
                if kind[0] == "commit":
                    ev["commit"] = ts or kind[1]
                    ev["commits"] = ev.get("commits", 0) + 1
                elif kind[0] == "test":
                    if FAIL_OUT.search(out):
                        if not ev["pass"]:
                            ev["fail"] = ev["fail"] or ts
                        ev["tests"] = "실패"
                    elif PASS_OUT.search(out):
                        ev["pass"] = ts
                        ev["tests"] = "통과"
    return ev


def helper_cells(kind, ev, running):
    """도우미 하나의 칸 목록 [이름, 상태, 시각, 출처]."""
    if ev["steps"] and ev["steps"]["plan"]:
        plan, now = ev["steps"]["plan"], ev["steps"]["now"]
        return [[p, "done" if i + 1 < now or now == 999 else ("working" if i + 1 == now and running else ("done" if i + 1 == now else "todo")), "", "알림"]
                for i, p in enumerate(plan)]
    if kind in ("검토", "조사", "계획"):
        return [[kind, "working" if running else "done", hm(ev["last"]) if not running else "", "짐작"]]
    names = ["테스트 작성", "실패 확인", "구현", "통과", "커밋"]
    times = [ev["test_write"], ev["fail"], ev["impl"], ev["pass"], ev["commit"]]
    # 뒤 칸이 끝났으면 앞 칸도 끝
    done = [bool(t) for t in times]
    for i in range(len(done) - 2, -1, -1):
        if done[i + 1]:
            done[i] = True
    if not any(done) and not running:
        return [["끝", "done", hm(ev["last"]), "짐작"]]
    cells = []
    cur_set = False
    for i, n in enumerate(names):
        if done[i]:
            cells.append([n, "done", hm(times[i]), "짐작"])
        elif running and not cur_set:
            cells.append([n, "working", "", "짐작"])
            cur_set = True
        else:
            cells.append([n, "todo" if running else "done", "", "짐작"])
    return cells


# ── 세션 지도 ─────────────────────────────────────────────

def task_key(desc):
    m = TNUM.search(" " + desc)
    return ("T" + m.group(1)) if m else None


def read_new_lines(path, offset):
    """offset 뒤에 붙은 온전한 줄만 읽는다(기록 파일은 뒤에 붙기만 한다)."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return [], offset, False
    reset = size < offset
    if reset:
        offset = 0
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    cut = data.rfind(b"\n")
    if cut < 0:
        return [], offset, reset
    lines = []
    for raw in data[: cut + 1].splitlines():
        try:
            lines.append(json.loads(raw))
        except Exception:
            continue
    return lines, offset + cut + 1, reset


def load_state(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def save_state(path, st):
    with open(path + ".tmp", "w") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


RELEVANT = {"Skill", "Write", "AskUserQuestion", "Agent", "TaskCreate", "TaskUpdate", "TodoWrite", "ExitPlanMode", "Bash"}


commit_message = history.commit_message  # 커밋 글 꺼내기는 history 와 같이 쓴다


def open_turn(st, ts, said, asked, kind):
    turns = st.setdefault("turns", [])
    turns.append({"ts": ts, "said": said, "asked": asked, "kind": kind, "first": "", "last": "", "last_ts": None,
                  "helpers": [], "ev": None})
    del turns[:-300]


def turn_out(tn, live):
    ev = tn.get("ev") or {}
    last = clean_md(tn.get("last", ""), 600)
    sents = re.findall(r".+?(?:[.!?。]|니다|어요|해요)(?=\s|$)", last)
    acts = [past(a[1]) for a in (ev.get("acts") or [])][-4:]
    return {"ts": tn["ts"], "time": hm(tn["ts"]), "date": md(tn["ts"]), "said": tn["said"], "short": is_short(tn["said"]),
            "kind": tn.get("kind", ""), "asked": tn.get("asked", ""), "first": tn.get("first", ""),
            "last": short(" ".join(sents[:2]) if sents else last, 200), "last_time": hm(tn.get("last_ts")),
            "helpers": tn.get("helpers", []), "files": ev.get("files", []), "commits": ev.get("commits", 0),
            "tests": ev.get("tests", ""), "acts": acts, "state": "working" if live else "done",
            "hids": tn.get("hids", []), "work": bool(ev.get("files") or ev.get("commits") or ev.get("tests")),
            "acts_full": [[a[0], past(a[1])] for a in (ev.get("acts") or [])][-6:]}


def iter_new_lines(path, st, chunk=4 << 20):
    """offset 뒤의 온전한 줄을 4MB 씩 나눠 읽는다(큰 기록도 메모리를 적게)."""
    off = st.get("offset", 0)
    with open(path, "rb") as f:
        f.seek(off)
        buf = b""
        while True:
            part = f.read(chunk)
            if not part:
                break
            buf += part
            cut = buf.rfind(b"\n")
            if cut < 0:
                continue
            for raw in buf[: cut + 1].splitlines():
                try:
                    yield json.loads(raw)
                except Exception:
                    continue
            off += cut + 1
            st["offset"] = off
            buf = buf[cut + 1:]


def update_main(tr, st):
    """세션 기록의 새 줄만 읽어 지도에 쓸 사건만 모은다."""
    try:
        if os.path.getsize(tr) < st.get("offset", 0):
            st.clear()
    except OSError:
        return st
    lines = iter_new_lines(tr, st)
    st.setdefault("events", [])
    seen = set(st.get("seen", []))
    agent_ids = set(e[2] for e in st["events"] if e[0] == "agent")
    done_ids = []
    for d in lines:
        ts = d.get("timestamp")
        if ts:
            st["first_ts"] = st.get("first_ts") or ts
            st["last_ts"] = ts
        m = d.get("message") or {}
        content = m.get("content")
        att = d.get("attachment") if d.get("type") == "attachment" else None
        if isinstance(att, dict) and "<task-notification>" in str(att.get("prompt") or ""):
            for m3 in re.finditer(r"<tool-use-id>([^<]+)</tool-use-id>[\s\S]{0,800}?<status>(\w+)</status>", str(att["prompt"])):
                if m3.group(1) in agent_ids:
                    st.setdefault("ended", {})[m3.group(1)] = m3.group(2)
                    if m3.group(2) == "completed":
                        done_ids.append(m3.group(1))
        if d.get("type") in ("user", "attachment"):
            note = content if isinstance(content, str) else ""
            if isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result" and b.get("tool_use_id") in agent_ids:
                        r = text_of(b.get("content"))
                        if "Async agent launched" not in r and "launched successfully" not in r:
                            done_ids.append(b.get("tool_use_id"))
                            st.setdefault("ended", {})[b.get("tool_use_id")] = "completed"
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") and b.get("tool_use_id") == (st.get("plan_mode") or {}).get("id"):
                        r = text_of(b.get("content")).lstrip()
                        if r.startswith(("The user doesn't want", "User rejected", "[Request interrupted")):
                            st.pop("plan_mode", None)
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in (st.get("tasks") or {}).get("pending", {}):
                        ahead.on_task_result(st["tasks"], b.get("tool_use_id"), text_of(b.get("content")))
                    elif b.get("type") == "text":
                        note += b.get("text", "")
            for m3 in re.finditer(r"<tool-use-id>([^<]+)</tool-use-id>[\s\S]{0,800}?<status>completed</status>", note):
                if m3.group(1) in agent_ids:
                    done_ids.append(m3.group(1))
            if done_ids:
                w = st.setdefault("waiting_after", [])
                w.extend(i for i in done_ids if i not in w and i not in st.get("after", {}))
                done_ids.clear()
        if d.get("type") == "user" and isinstance(content, str) and not d.get("isMeta"):
            x = content.lstrip()
            if x and not x.startswith(("<", "[SYSTEM", "Another Claude", "Caveat:", "[Request interrupted", "This session is being continued", "The user doesn")) and not d.get("isCompactSummary"):
                st["asked"] = None
                st["prompt"], st["prompt_ts"], st["seg"] = x[:400], ts, new_ev()
                open_turn(st, ts, x[:400], ask_context(st.get("last_ai", "")), "")
            continue
        # 선택 상자 답(AskUserQuestion 결과)도 지시 하나로
        if d.get("type") == "user" and isinstance(content, list) and st.get("pending_ask"):
            for b in content:
                if b.get("type") == "tool_result" and b.get("tool_use_id") == st["pending_ask"]["id"]:
                    r = text_of(b.get("content"))
                    picks = re.findall(r'"([^"]{1,200})"="([^"]{1,300})"', r)
                    pick = " / ".join(a for _, a in picks) or short(r, 200)
                    pa = st.pop("pending_ask")
                    if picks or not r.lstrip().startswith(("The user doesn", "User rejected", "[Request interrupted")):
                        open_turn(st, ts, pick, pa["q"], "pick")
        st["seg"] = scan_lines([d], st.get("seg"))
        if st.get("turns"):
            st["turns"][-1]["ev"] = scan_lines([d], st["turns"][-1].get("ev"))
        if not isinstance(content, list):
            continue
        for b in content:
            t = b.get("type")
            if t == "text" and d.get("type") == "assistant" and b.get("text", "").strip():
                txt = b["text"]
                if hangul(txt):
                    st["words"], st["words_ts"] = txt[:1200], ts
                    st["last_ai"] = txt[-1500:]
                    if st.get("turns"):
                        tn = st["turns"][-1]
                        if not tn["first"]:
                            tn["first"] = first_sentence(clean_md(txt, 400), 160)
                        tn["last"], tn["last_ts"] = txt[:1200], ts
                    # 도우미가 끝난 뒤 세션이 처음 쓴 한국어 글 = 그 도우미 일의 쉬운 설명
                    for aid in st.get("waiting_after", []):
                        st.setdefault("after", {})[aid] = txt[:1500]
                    st["waiting_after"] = []
                elif not st.get("words"):
                    st["words"], st["words_ts"] = txt[:1200], ts
            if t != "tool_use" or b.get("name") not in RELEVANT or b.get("id") in seen:
                continue
            name, inp = b.get("name"), b.get("input") or {}
            if name == "Bash" and "git commit" not in (inp.get("command") or ""):
                continue
            seen.add(b.get("id"))
            if name == "Skill" and inp.get("skill") in ("superpowers:writing-plans", "superpowers:brainstorming"):
                st["events"].append(["phase", ts, "설계 · 계획" if "brainstorm" in inp["skill"] else "계획", "", ""])
            elif name == "Write" and PLAN_PATH.search(inp.get("file_path", "")):
                c = inp.get("content", "")
                m2 = re.search(r"^#\s+(.+)$", c, re.M)
                goal = re.search(r"\*\*Goal:\*\*\s*(.+)", c)
                st["events"].append(["phase", ts, short(m2.group(1) if m2 else os.path.basename(inp["file_path"]), 60),
                                     inp["file_path"], first_sentence(goal.group(1), 160) if goal else "", ahead.plan_steps(c)])
            elif name == "AskUserQuestion":
                qs = inp.get("questions") or []
                st["asked"] = short(qs[0].get("question") if qs else "질문", 120)
                q0 = qs[0] if qs else {}
                labs = [o.get("label", "") for o in (q0.get("options") or [])][:4]
                st["pending_ask"] = {"id": b.get("id"), "q": short((q0.get("question") or "질문") + (" — " + " / ".join(labs) if labs else ""), 300)}
            elif name == "Agent":
                agent_ids.add(b.get("id"))
                if st.get("turns"):
                    st["turns"][-1]["helpers"].append(inp.get("description") or "")
                    st["turns"][-1].setdefault("hids", []).append(b.get("id"))
                st["events"].append(["agent", ts, b.get("id"), inp.get("description") or "", inp.get("subagent_type") or "",
                                     first_sentence(re.sub(r"^너는[^.]*?\.\s*", "", inp.get("prompt") or ""), 150),
                                     inp.get("model") or ""])
            elif name in ("TaskCreate", "TaskUpdate", "TodoWrite"):
                ahead.on_task_tool(st.setdefault("tasks", ahead.new_tasks()), b.get("id"), name, inp, ts)
            elif name == "ExitPlanMode":
                st["plan_mode"] = {"id": b.get("id"), "ts": ts, "steps": ahead.plan_steps(inp.get("plan") or "")}
            elif name == "Bash" and "git commit" in (inp.get("command") or ""):
                msg = commit_message(inp.get("command"))
                if msg:
                    st.setdefault("commits", []).append([ts, msg])
                    del st["commits"][:-100]
    st["seen"] = list(seen)
    return st


def update_helper(path, hst):
    """도우미 기록도 새 줄만 읽어 흔적을 이어 쌓는다."""
    lines, off, reset = read_new_lines(path, hst.get("offset", 0))
    ev = new_ev() if reset or "ev" not in hst else hst["ev"]
    hst["ev"], hst["offset"] = scan_lines(lines, ev), off
    return hst


def model_name(mid):
    m = re.search(r"(opus|sonnet|haiku|fable)", str(mid or ""), re.I)
    return m.group(1).capitalize() if m else ""


def _merge_ev(base_ev, hook_ev):
    """대화 기록의 ev 와 훅의 ev 를 합친 새 dict 를 만든다(원본 캐시는 건드리지 않음)."""
    ev = dict(base_ev)
    ev["files"] = list(base_ev.get("files") or [])
    ev["acts"] = [list(a) for a in (base_ev.get("acts") or [])]
    if not hook_ev:
        return ev
    for k in ("first", "test_write", "fail", "impl"):
        if not ev.get(k) and hook_ev.get(k):
            ev[k] = hook_ev[k]
    for k in ("last", "pass", "commit"):
        if hook_ev.get(k) and (not ev.get(k) or hook_ev[k] > ev[k]):
            ev[k] = hook_ev[k]
    if hook_ev.get("steps") and not ev.get("steps"):
        ev["steps"] = hook_ev["steps"]
    if hook_ev.get("tests") and not ev.get("tests"):
        ev["tests"] = hook_ev["tests"]
    if hook_ev.get("commits", 0) > ev.get("commits", 0):
        ev["commits"] = hook_ev["commits"]
    for fn in hook_ev.get("files") or []:
        if fn and fn not in ev["files"] and len(ev["files"]) < 40:
            ev["files"].append(fn)
    if hook_ev.get("acts"):
        if not ev["acts"] or (hook_ev.get("last") or "") > (ev.get("last") or ""):
            merged = ev["acts"] + [list(a) for a in hook_ev["acts"] if not ev["acts"] or a[0] > ev["acts"][-1][0]]
            ev["acts"] = merged[-12:]
    return ev


def _agent_id_from_meta(meta, mf_path):
    if meta.get("agentId"):
        return str(meta["agentId"])
    base = os.path.basename(mf_path)
    m = re.match(r"^agent-(.+)\.meta\.json$", base)
    return m.group(1) if m else ""


def build_map(sid, tr, hook_state=None):
    os.makedirs(CACHE, exist_ok=True)
    mpath, hpath = os.path.join(CACHE, safe_sid(sid) + ".main.json"), os.path.join(CACHE, safe_sid(sid) + ".helpers.json")
    if tr and os.path.exists(tr):
        st0 = load_state(mpath, {})
        if st0.get("v") != ST_VERSION:
            st0 = {}
        st = update_main(tr, st0)
        st["v"] = ST_VERSION
        dirty = True
    else:
        st = load_state(mpath, {})
        dirty = False
    st.setdefault("events", [])
    hcache = load_state(hpath, {})

    sub_dir = tr[:-6] + "/subagents" if tr and tr.endswith(".jsonl") else None
    metas = {}
    if sub_dir and os.path.isdir(sub_dir):
        for mf in glob.glob(os.path.join(sub_dir, "*.meta.json")):
            try:
                meta = json.load(open(mf))
            except Exception:
                continue
            meta["_jsonl"] = mf[:-10] + ".jsonl"
            meta["_agent_id"] = _agent_id_from_meta(meta, mf)
            if meta.get("toolUseId"):
                metas[meta["toolUseId"]] = meta

    phases = [{"name": "처음", "start": None, "items": [], "goal": "", "src": "", "steps": None, "plan_ts": None}]

    def new_phase(name, ts, src="", goal="", steps=None):
        cur = phases[-1]
        st_ = kst(cur["start"]) if cur["start"] else None
        if (not cur["items"] and cur["name"] == "처음") or (st_ and kst(ts) and (kst(ts) - st_) < timedelta(minutes=30) and not cur["items"]):
            cur.update(name=name, start=cur["start"] or ts, src=src or cur["src"], goal=goal or cur["goal"], steps=steps or cur.get("steps"),
                       plan_ts=ts if src else cur.get("plan_ts"))
            return
        phases.append({"name": name, "start": ts, "items": [], "goal": goal, "src": src, "steps": steps, "plan_ts": ts if src else None})

    for e in st["events"]:
        if e[0] == "phase":
            new_phase(e[2], e[1], e[3], e[4], e[5] if len(e) > 5 else None)
        elif e[0] == "agent":
            _, ts, bid, desc, atype, job, model = (e + [""])[:7]
            meta = metas.get(bid) or {}
            kind = helper_kind(desc, atype or meta.get("agentType"))
            if kind == "계획" or PLAN_DESC.search(desc):
                label = re.sub(r"\s*(구현\s*)?계획서\s*(작성|쓰기)?\s*", " ", desc).strip() or "계획"
                new_phase(short(label, 40), ts)
            phases[-1]["items"].append({"id": bid, "name": desc, "kind": kind, "key": task_key(desc), "job": job, "start": ts,
                                        "jsonl": meta.get("_jsonl"), "agent_id": meta.get("_agent_id") or "",
                                        "model": model_name(model or meta.get("pickedEffortModel"))})

    hook_subs = (hook_state or {}).get("subagents") or {}
    hook_agent_tools = (hook_state or {}).get("agent_tools") or {}
    matched_aids = set()

    def find_hook_sub(h):
        aid = h.get("agent_id") or ""
        if aid and aid in hook_subs:
            return aid, hook_subs[aid]
        jpath = h.get("jsonl") or ""
        if jpath:
            for k, sub in hook_subs.items():
                if sub.get("transcript") and sub["transcript"] == jpath:
                    return k, sub
        return "", None

    now_t = time.time()
    running_helpers = []
    for ph in phases:
        for h in ph["items"]:
            if h["jsonl"] and os.path.exists(h["jsonl"]):
                hst = hcache.get(h["jsonl"], {})
                if "plan_path" not in (hst.get("ev") or {}):
                    hst = {}  # 계획서 경로를 모으기 전 캐시 → 처음부터 다시
                if hst.get("mtime") != os.path.getmtime(h["jsonl"]):
                    hst = update_helper(h["jsonl"], hst)
                    hst["mtime"] = os.path.getmtime(h["jsonl"])
                    hcache[h["jsonl"]] = hst
                ev = hst["ev"]
            else:
                ev = new_ev()
                ev["first"] = ev["last"] = h["start"]
            ended = (st.get("ended") or {}).get(h["id"])
            if not h.get("agent_id") and (hook_agent_tools.get(h["id"]) or {}).get("spawned"):
                h["agent_id"] = hook_agent_tools[h["id"]]["spawned"]  # meta 가 쌓이기 전에도 훅 기록과 잇는다
            h_aid, hsub = find_hook_sub(h)
            if hsub:
                matched_aids.add(h_aid)
                ev = _merge_ev(ev, hsub.get("ev"))
                if hsub.get("ended_at"):
                    ended = ended or "completed"
                    if not ev["last"] or hsub["ended_at"] > ev["last"]:
                        ev["last"] = hsub["ended_at"]
                    if not ev["last_text"] and hsub.get("last_msg"):
                        ev["last_text"] = hsub["last_msg"]
                elif hsub.get("running") and hsub.get("now") and (not ev["last"] or (hsub.get("now_ts") or "") >= (ev["last"] or "")):
                    ev["now"] = hsub["now"]
            hat = hook_agent_tools.get(h["id"])
            if hat and hat.get("done_ts"):
                ended = ended or "completed"
            # 끝 알림이 없고 보고도 안 했으면 일하는 중(오래 걸리는 명령으로 기록이 한동안 안 바뀌어도).
            # 훅이 도우미 시작을 잡았으면 meta/jsonl 이 덜 쌓였어도 바로 「일하는 중」으로 본다.
            # 세션이 이미 꺼졌거나 6시간 넘게 기록이 안 바뀌었으면 멈춘 것으로 본다.
            fresh = bool(h["jsonl"]) and os.path.exists(h["jsonl"]) and now_t - os.path.getmtime(h["jsonl"]) < 6 * 3600
            if hsub and hsub.get("running") and not hsub.get("ended_at"):
                hts = kst(hsub.get("now_ts") or hsub.get("started_at"))
                if hts and now_t - hts.timestamp() < 6 * 3600:
                    fresh = True
            running = (not ended) and ev["now"] != "보고하고 끝냄" and fresh and SESSION_ALIVE
            h["ended"] = ended or ""
            h["after"] = (st.get("after") or {}).get(h["id"], "")
            h["report"] = ev.get("report", "")
            h["plan_path"] = ev.get("plan_path", "")
            stopped = ended and ended != "completed"
            h.update(running=running, end=ev["last"],
                     now=(f"멈춤({ended})" if stopped else (ev["now"] or ("일하는 중" if running else "끝"))),
                     said=first_sentence(re.sub(r"(?mi)^\W*(상태|status|결과)\s*[:：].*$", "", ev.get("report") or "").strip() or ev["last_text"], 160), cells=helper_cells(h["kind"], ev, running))
            if running:
                running_helpers.append(h)

    # 대화 기록이 아직 flush 되지 않은 방금 뜬 도우미도 훅으로 바로 보여 준다
    if SESSION_ALIVE:
        for aid, sub in hook_subs.items():
            if aid in matched_aids or not sub.get("running") or sub.get("ended_at"):
                continue
            hts = kst(sub.get("now_ts") or sub.get("started_at"))
            if hts and now_t - hts.timestamp() >= 6 * 3600:
                continue
            ev = _merge_ev(new_ev(), sub.get("ev"))
            atype = sub.get("agent_type") or ""
            kind = helper_kind("", atype)
            h = {
                "id": "hook:" + aid, "agent_id": aid,
                "name": atype or "서브에이전트", "kind": kind, "key": None,
                "job": "", "start": sub.get("started_at"), "end": ev.get("last"),
                "jsonl": sub.get("transcript") or None, "model": "",
                "ended": "", "after": "", "report": "", "running": True,
                "now": sub.get("now") or ev.get("now") or "일하는 중",
                "said": "", "cells": helper_cells(kind, ev, True),
            }
            phases[-1]["items"].append(h)
            running_helpers.append(h)

    save_state(hpath, hcache)
    first_ts = st.get("first_ts") or (hook_state and hook_state.get("first_ts"))
    last_ts = st.get("last_ts") or (hook_state and hook_state.get("last_ts"))
    if hook_state and hook_state.get("last_ts") and (not last_ts or hook_state["last_ts"] > last_ts):
        last_ts = hook_state["last_ts"]
    last_words, last_words_ts, asked = st.get("words", ""), st.get("words_ts"), st.get("asked")
    if hook_state and hook_state.get("last_stop_msg") and (not last_words_ts or (hook_state.get("last_stop_ts") or "") > last_words_ts):
        if hangul(hook_state["last_stop_msg"]) or not last_words:
            last_words, last_words_ts = hook_state["last_stop_msg"], hook_state.get("last_stop_ts")
    last_prompt, last_prompt_ts = st.get("prompt", ""), st.get("prompt_ts")
    if hook_state and hook_state.get("last_prompt") and (not last_prompt_ts or (hook_state.get("last_prompt_ts") or "") > last_prompt_ts):
        last_prompt, last_prompt_ts = hook_state["last_prompt"], hook_state.get("last_prompt_ts")
    main_ev = _merge_ev(st.get("seg") or new_ev(), hook_state.get("main_ev") if hook_state else None)

    # 할 일 카드로 묶기: 같은 덩어리 안 같은 번호
    out_phases = []
    for ph in phases:
        if not ph["items"]:
            continue
        cards, by_key = [], {}
        for h in ph["items"]:
            k = h["key"]
            if k and k in by_key:
                by_key[k]["helpers"].append(h)
                continue
            card = {"key": k, "title": re.sub(r"^\s*\d*[A-Z]?\s*(Task\s*|T)\S+\s*", "", h["name"]).strip() or h["name"],
                    "helpers": [h]}
            if k:
                by_key[k] = card
            cards.append(card)
        for c in cards:
            hs = c["helpers"]
            c["start"] = hs[0]["start"]
            c["end"] = max((x["end"] or "") for x in hs)
            c["running"] = any(x["running"] for x in hs)
            c["cells"] = []
            for x in hs:
                c["cells"] += x["cells"]
            c["state"] = "working" if c["running"] else "done"
            aft = next((x["after"] for x in reversed(hs) if x.get("after")), "")
            if aft:
                cm = clean_md(aft, 600)
                sents = re.findall(r".+?(?:[.!?。]|니다|어요|해요)(?=\s|$)", cm)
                c["done_text"] = short(" ".join(sents[:2]) if sents else cm, 150)
            else:
                c["done_text"] = hs[-1]["said"]
            c["after"] = clean_md(aft, 520)
            # 이름에서 번호 뗀 뒤 구현 도우미 이름을 제목으로
            impl = next((x for x in hs if x["kind"] not in ("검토",)), hs[0])
            c["title"] = re.sub(r"^\s*\d*[A-Z]?\s*(Task\s*|T)\S+\s*", "", impl["name"]).strip() or impl["name"]
        total = len(cards)
        done = sum(1 for c in cards if c["state"] == "done")
        out_phases.append({
            "start_ts": ph["start"] or ph["items"][0]["start"],
            "name": ph["name"], "date": md(ph["start"] or ph["items"][0]["start"]),
            "goal": ph["goal"], "src": ph["src"], "total": total, "done": done,
            "state": "working" if any(c["running"] for c in cards) else "done",
            "cards": [{
                "key": c["key"], "title": c["title"], "state": c["state"],
                "time": f'{hm(c["start"])} ~ {"" if c["running"] else hm(c["end"])}',
                "cells": c["cells"], "done_text": c["done_text"], "after": c.get("after", ""),
                "hids": [x["id"] for x in c["helpers"]], "start_ts": c["start"],
                "helpers": [{
                    "kind": x["kind"], "name": x["name"], "job": x["job"], "model": x.get("model", ""), "report": clean_md(x.get("report", ""), 320), "state": "working" if x["running"] else "done",
                    "time": f'{hm(x["start"])} ~ {"" if x["running"] else hm(x["end"])}',
                    "cells": x["cells"], "now": x["now"], "said": x["said"],
                    "agent_id": x.get("agent_id") or "",  # 패널의 「탭으로 보기」 링크가 쓴다(12-01)
                } for x in c["helpers"]],
            } for c in cards],
        })

    pc0 = json.dumps(st.get("plan_cache"), sort_keys=True)
    ahead_out = session_ahead(st, phases)
    if dirty or json.dumps(st.get("plan_cache"), sort_keys=True) != pc0:
        save_state(mpath, st)  # 한 번 지을 때 한 번만 쓴다

    status = "working" if running_helpers or (last_ts and now_t - (kst(last_ts).timestamp()) < 60) else "idle"
    if asked:
        status = "asking"
    started = kst(first_ts)
    days = (datetime.now(KST).date() - started.date()).days + 1 if started else 0
    return {
        "session": sid, "transcript": tr,
        "source": "hook+log" if hook_state else "log",
        "started": md(first_ts), "days": days, "helpers": sum(len(p["items"]) for p in phases),
        "status": status, "asked": asked,
        "last_words": first_sentence(last_words, 200), "last_words_at": hm(last_words_ts),
        "now": [{"name": h["name"], "now": h["now"],
                 "mins": int((now_t - kst(h["start"]).timestamp()) // 60) if kst(h["start"]) else 0}
                for h in running_helpers],
        "phases": out_phases,
        "ahead": ahead_out,
        "built": datetime.now(KST).strftime("%H:%M:%S"),
        "turns": [turn_out(tn, False) for tn in (st.get("turns") or [])],
        "direct": {"prompt": (first_sentence(last_prompt, 90) if not is_short(last_prompt) or not (st.get("turns") or [{}])[-1].get("asked")
                              else "「" + last_prompt.strip()[:20] + "」 → " + short((st.get("turns") or [{}])[-1].get("asked", ""), 120)),
                   "since": hm(last_prompt_ts), "since_ts": last_prompt_ts,
                   "ev": main_ev},
    }


def session_ahead(st, phases):
    """가장 최근 계획 덩어리(계획서가 있는 덩어리, 없으면 마지막 덩어리)의 계획 · 할 일 목록에서 남은 일을 고른다.
    계획서는 수정 시각이 바뀔 때만 다시 읽는다. 그 뒤에 「계획서 검토」 같은 덩어리가 생겨도 계획을 잃지 않는다."""
    def plan_of(ph):
        return ph.get("src") or next((h.get("plan_path") for h in ph["items"] if h.get("plan_path")), "")
    at = next((i for i in range(len(phases) - 1, -1, -1) if plan_of(phases[i]) or phases[i].get("steps")), len(phases) - 1)
    cur = phases[at]
    since = cur.get("start")
    path = plan_of(cur)
    steps = None
    if path and os.path.exists(path):
        pc, mt = st.get("plan_cache") or {}, os.path.getmtime(path)
        if pc.get("path") != path or pc.get("mtime") != mt:
            try:
                txt = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                txt = ""
            pc = st["plan_cache"] = {"path": path, "mtime": mt, "steps": ahead.plan_steps(txt)}
        steps = pc.get("steps")
    if not steps:
        steps = cur.get("steps")
    plan = {"source": "계획서", "steps": steps} if steps else None
    pm = st.get("plan_mode") or {}
    ref = cur.get("plan_ts") or since  # 계획서를 쓴 시각(합쳐진 덩어리는 시작이 더 이르다)
    if pm.get("steps") and (not ref or (pm.get("ts") or "") >= ref):
        plan = {"source": "계획 모드", "steps": pm["steps"]}
    helpers = [{"key": h.get("key"), "running": h.get("running", False), "ended": h.get("ended", "")}
               for ph in phases[at:] for h in ph["items"]]
    tasks = ahead.task_list(st.get("tasks") or ahead.new_tasks(), since)
    commits = [c[1] for c in (st.get("commits") or []) if isinstance(c, list) and (not since or (c[0] or "") >= since)]
    return ahead.build_ahead(plan, tasks, helpers, commits)


def cached_map(sid, tr, hook_state=None):
    return build_map(sid, tr, hook_state=hook_state)


def direct_card(tn, live=False):
    """세션이 도우미 없이 직접 한 지시 → 카드 하나."""
    title = tn["said"] if not tn["short"] else (tn.get("first") or tn.get("asked") or tn["said"])
    acts = tn.get("acts_full") or []
    if live:
        cells = [[a[1], "done", hm(a[0]), "기록"] for a in acts[:-1]] + ([[acts[-1][1], "working", hm(acts[-1][0]), "기록"]] if acts else [["일하는 중", "working", "", "기록"]])
    else:
        cells = [[a[1], "done", hm(a[0]), "기록"] for a in acts] or [["답", "done", tn.get("last_time", ""), "기록"]]
    return {"key": None, "title": first_sentence(title, 70), "state": "working" if live else "done",
            "time": f'{tn["time"]} ~ {"" if live else tn.get("last_time", "")}', "cells": cells,
            "done_text": tn.get("last", ""), "after": "", "hids": [], "start_ts": tn.get("ts"), "direct": True,
            "helpers": [{"kind": "세션", "name": "세션이 직접", "job": first_sentence(title, 150), "model": "", "report": "",
                         "state": "working" if live else "done", "time": tn["time"], "cells": cells,
                         "now": (cells[-1][0] if live else "끝"), "said": ""}],
            "turns": []}


def bind_turns(m, live_working):
    """대화(지시)를 그때의 작업 카드에 묶는다.
    작업을 시작시킨 지시 → 그 카드, 세션이 직접 일한 지시 → 새 「세션이 직접 한 일」 카드,
    일 없이 묻고 답한 지시 → 그때 가장 최근에 시작된 카드(없으면 다음 카드)."""
    # 서브에이전트가 없어 phases 가 비어 있어도 여기서 만든 「세션이 직접 한 일」 카드가 m 에 남게 한다(12-01)
    phases = m["phases"] = m.get("phases") or []
    turns = m.get("turns") or []
    for p in phases:
        for c in p["cards"]:
            c.setdefault("turns", [])
    by_hid = {}
    for p in phases:
        for c in p["cards"]:
            for h in c.get("hids", []):
                by_hid[h] = c
    starts = [kst(p.get("start_ts")) for p in phases]

    def phase_of(ts):
        t, idx = kst(ts), 0
        for i, st_ in enumerate(starts):
            if st_ and t and st_ <= t:
                idx = i
        return idx

    timeline = sorted([(kst(c.get("start_ts")) or datetime.min.replace(tzinfo=KST), c) for p in phases for c in p["cards"]],
                      key=lambda x: x[0])
    pre = []
    for i, tn in enumerate(turns):
        last = i == len(turns) - 1
        card = next((by_hid[h] for h in tn.get("hids", []) if h in by_hid), None)
        if not card and (tn.get("work") or (last and live_working)):
            card = direct_card(tn, live=last and live_working)
            if not phases:
                phases.append({"name": "지시", "start_ts": tn.get("ts"), "date": tn["date"], "goal": "", "src": "",
                               "total": 0, "done": 0, "state": "done", "cards": []})
                starts.append(kst(tn.get("ts")))
            ph = phases[phase_of(tn.get("ts"))]
            ph["cards"].append(card)
            ph["total"] += 1
            if card["state"] == "done":
                ph["done"] += 1
            else:
                ph["state"] = "working"
            timeline.append((kst(tn.get("ts")) or datetime.min.replace(tzinfo=KST), card))
            timeline.sort(key=lambda x: x[0])
        if not card:
            t = kst(tn.get("ts"))
            before = [c for (ct, c) in timeline if t and ct <= t]
            card = before[-1] if before else None
        if card is None:
            pre.append(tn)
        else:
            card["turns"].append(tn)
    if pre:
        first = timeline[0][1] if timeline else None
        if first is None:
            first = direct_card(pre[-1])
            phases.append({"name": "지시", "start_ts": pre[0].get("ts"), "date": pre[0]["date"], "goal": "", "src": "",
                           "total": 1, "done": 1, "state": "done", "cards": [first]})
        first["turns"] = pre + first["turns"]
    for p in phases:
        p["cards"].sort(key=lambda c: c.get("start_ts") or "")
        for c in p["cards"]:
            c["turns"].sort(key=lambda t: t.get("ts") or "")


def overlay_live(m, live, hook_state=None):
    """세션 파일과 훅의 지금 상태(busy · waiting · idle)를 덧씌운다."""
    if live == "busy":
        m["status"] = "working"
    elif live == "waiting":
        m["status"] = "asking"
        m["asked"] = m.get("asked") or "확인 · 허락을 기다리는 중"
    elif live in ("idle", "shell", ""):
        m["status"] = "asking" if m.get("asked") else "idle"

    if hook_state and SESSION_ALIVE:
        if hook_state.get("permission"):
            m["status"] = "asking"
            m["asked"] = hook_state["permission"]
        elif hook_state.get("asked"):
            m["status"] = "asking"
            m["asked"] = hook_state["asked"]
        elif hook_state.get("status") == "busy":
            m["status"] = "working"
            m["asked"] = None
            if hook_state.get("now"):
                d_ = m.setdefault("direct", {})
                dev = dict(d_.get("ev") or {})
                if not dev.get("last") or (hook_state.get("now_ts") or "") >= (dev.get("last") or ""):
                    dev["now"] = hook_state["now"]
                    d_["ev"] = dev
        elif hook_state.get("status") == "idle":
            helper_running = any(h for h in (m.get("now") or []) if h.get("name") != "세션이 직접")
            if helper_running:
                m["status"] = "working"
            else:
                m["asked"] = None
                m["status"] = "idle"

    if m.get("turns") and m["status"] == "working":
        m["turns"][-1]["state"] = "working"
    d = m.get("direct") or {}
    if m["status"] == "working" and not m.get("now"):
        ev = d.get("ev") or {}
        since = kst(d.get("since_ts"))
        m["now"] = [{"name": "세션이 직접", "now": ev.get("now") or "생각하는 중",
                     "mins": int((datetime.now(KST) - since).total_seconds() // 60) if since else 0}]
    return
    if m["status"] != "working" or m.get("now"):
        return
    ev = d.get("ev") or {}
    acts = (ev.get("acts") or [])[-6:]
    if acts:
        cells = [[past(a[1]), "done", hm(a[0]), "기록"] for a in acts[:-1]] + [[acts[-1][1], "working", hm(acts[-1][0]), "기록"]]
    else:
        cells = [["생각하는 중", "working", "", "기록"]]
    since = kst(d.get("since_ts"))
    mins = int((datetime.now(KST) - since).total_seconds() // 60) if since else 0
    card = {"key": None, "title": "세션이 직접 하는 일", "state": "working", "time": f'{d.get("since", "")} ~',
            "cells": cells, "done_text": "", "direct": True,
            "helpers": [{"kind": "세션", "name": "세션이 직접", "job": d.get("prompt", ""), "state": "working",
                         "time": f'{d.get("since", "")} ~', "cells": cells, "now": ev.get("now") or "생각하는 중", "said": ""}]}
    m["now"] = [{"name": "세션이 직접", "now": ev.get("now") or "생각하는 중", "mins": mins}]
    if not m["phases"]:
        m["phases"].append({"name": "지금", "start_ts": d.get("since_ts"), "date": md(d.get("since_ts")), "goal": "", "src": "", "total": 0, "done": 0, "state": "working", "cards": []})
    ph = m["phases"][-1]
    ph["cards"].append(card)
    ph["total"] += 1
    ph["state"] = "working"


# ── Codex ─────────────────────────────────────────────────
# Codex 기록: ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl
# 요청 하나 = task_started … task_complete(또는 turn_aborted). 도우미는 없다.

CODEX_DIR = os.path.join(HOME, ".codex", "sessions")


def codex_procs(table=None):
    """떠 있는 codex 프로세스와 그 기록 파일(열어 둔 rollout)."""
    out = []
    table = proc_table() if table is None else table
    for p in (table or {}).values():
        if cli_kind_of_proc(p) != "codex":
            continue
        pid = str(p["pid"])
        roll = None
        try:
            lf = subprocess.run(["lsof", "-p", pid, "-Fn"], capture_output=True, text=True, timeout=3).stdout
            hits = [l[1:] for l in lf.splitlines() if l.startswith("n") and "/.codex/sessions/" in l and l.endswith(".jsonl")]
            roll = hits[-1] if hits else None
        except Exception:
            pass
        if roll:
            out.append({"pid": pid, "rollout": roll, "terminal": terminal_of(pid)})
    return out


def codex_cmd(inp):
    m = re.search(r'"cmd"\s*:\s*"((?:[^"\\]|\\.)*)"', str(inp or ""))
    if m:
        try:
            return json.loads('"' + m.group(1) + '"')
        except Exception:
            return m.group(1)
    return str(inp or "")[:200]


def codex_act(cmd):
    c = cmd.strip()
    if "apply_patch" in c or re.search(r"\b(cat\s*>|tee |sed -i|perl -pi)", c):
        return "파일 고침"
    if "git commit" in c:
        return "커밋"
    if TEST_CMD.search(c):
        return "테스트 실행"
    if re.match(r"(sed -n|cat |rg |grep |ls|find |head |tail |nl )", c):
        return "코드 읽음"
    return "명령 실행"


def build_codex_map(path, alive):
    turns, model, sid, first_ts, last_ts = [], "", "", None, None
    cur, pending = None, {}
    words, words_ts = "", None
    codex_steps = []  # 마지막 update_plan(Codex 가 적은 단계 · 상태)
    for d in iter_jsonl(path):
        ts = d.get("timestamp")
        if ts:
            first_ts = first_ts or ts
            last_ts = ts
        t, p = d.get("type"), d.get("payload") or {}
        pt = p.get("type")
        if t == "session_meta":
            sid = p.get("id") or sid
        elif t == "event_msg" and pt == "thread_settings_applied":
            model = ((p.get("thread_settings") or {}).get("model")) or model
        elif t == "event_msg" and pt == "task_started":
            cur = {"start": ts, "end": None, "prompt": "", "acts": [], "answer": "", "state": "working",
                   "fail": None, "pass": None, "first": "", "asked": ask_context(turns[-1]["answer"] if turns else "")}
            turns.append(cur)
        elif t == "event_msg" and pt == "item_completed" and cur is not None:
            it = p.get("item") or {}
            if it.get("type") == "UserMessage" and not cur["prompt"]:
                cur["prompt"] = text_of(it.get("content"))
        elif t == "response_item" and pt in ("function_call", "custom_tool_call") and p.get("name") == "update_plan":
            got = ahead.codex_plan(p.get("arguments") if pt == "function_call" else p.get("input"))
            if got:
                codex_steps = got
        elif t == "response_item" and pt == "custom_tool_call" and cur is not None:
            cmd = codex_cmd(p.get("input"))
            act = codex_act(cmd)
            pending[p.get("call_id")] = act
            if not cur["acts"] or cur["acts"][-1][1] != act:
                cur["acts"].append([ts, act])
        elif t == "response_item" and pt == "custom_tool_call_output" and cur is not None:
            act = pending.pop(p.get("call_id"), "")
            if act == "테스트 실행":
                out = text_of(p.get("output"))
                if FAIL_OUT.search(out):
                    cur["fail"] = cur["fail"] or ts
                elif PASS_OUT.search(out):
                    cur["pass"] = ts
        elif t == "response_item" and pt == "message" and p.get("role") == "assistant":
            txt = text_of(p.get("content"))
            if txt.strip() and (hangul(txt) or not words):
                words, words_ts = txt[:1200], ts
            if cur is not None and txt.strip() and not cur["first"]:
                cur["first"] = first_sentence(clean_md(txt, 400), 160)
        elif t == "event_msg" and pt in ("task_complete", "turn_aborted") and cur is not None:
            cur["end"] = ts
            cur["state"] = "done" if pt == "task_complete" else "aborted"
            cur["answer"] = str(p.get("last_agent_message") or "")[:1500]
            cur = None
    mname = model or "Codex"
    cards = []
    for i, tn in enumerate(turns):
        running = tn["state"] == "working" and alive
        acts = tn["acts"][-6:]
        if running:
            cells = [[past(a[1]), "done", hm(a[0]), "기록"] for a in acts[:-1]] + ([[present(acts[-1][1]), "working", hm(acts[-1][0]), "기록"]] if acts else [["생각하는 중", "working", "", "기록"]])
        else:
            cells = [[a[1], "done", hm(a[0]), "기록"] for a in acts] or [["답", "done", hm(tn["end"]), "기록"]]
        ans = clean_md(tn["answer"], 600)
        sents = re.findall(r".+?(?:[.!?。]|니다|어요|해요)(?=\s|$)", ans)
        state = "working" if running else "done"
        title = first_sentence(tn["prompt"], 70) or f"요청 {i + 1}"
        now = (cells[-1][0] if running else ("멈춤(중단)" if tn["state"] == "aborted" else "끝"))
        cards.append({
            "key": None, "title": title, "state": state,
            "time": f'{hm(tn["start"])} ~ {"" if running else hm(tn["end"])}', "cells": cells,
            "done_text": short(" ".join(sents[:2]) if sents else ans, 150), "after": ans,
            "helpers": [{"kind": "Codex", "name": mname, "job": first_sentence(tn["prompt"], 150), "model": mname,
                         "report": "", "state": state, "time": f'{hm(tn["start"])} ~', "cells": cells,
                         "now": now, "said": ""}],
        })
    working = [c for c in cards if c["state"] == "working"]
    started = kst(first_ts)
    cturns = []
    for tn, cd in zip(turns, cards):
        cturns.append({"ts": tn["start"], "time": hm(tn["start"]), "date": md(tn["start"]), "said": tn["prompt"][:400], "short": is_short(tn["prompt"]),
                       "kind": "", "asked": tn.get("asked", ""), "first": tn.get("first", ""), "last": cd["done_text"],
                       "last_time": hm(tn["end"]), "helpers": [], "files": [], "commits": sum(1 for a in tn["acts"] if a[1] == "커밋"),
                       "tests": "실패" if tn["fail"] and not tn["pass"] else ("통과" if tn["pass"] else ""),
                       "acts": [a[1] for a in tn["acts"]][-4:], "state": cd["state"]})
    return {
        "turns": cturns,
        "session": "codex:" + (sid or os.path.basename(path)), "transcript": path, "agent": "codex",
        "first_ts": first_ts, "last_ts": last_ts,
        "started": md(first_ts), "days": (datetime.now(KST).date() - started.date()).days + 1 if started else 0,
        "helpers": 0, "status": "working" if working else "idle", "asked": None,
        "last_words": first_sentence(words, 200), "last_words_at": hm(words_ts),
        "now": [{"name": "Codex", "now": working[-1]["cells"][-1][0],
                 "mins": int((datetime.now(KST) - kst(turns[-1]["start"])).total_seconds() // 60) if kst(turns[-1]["start"]) else 0}] if working else [],
        "phases": [{"name": f"Codex · {mname}", "date": md(first_ts), "goal": "", "src": "", "total": len(cards),
                    "done": sum(1 for c in cards if c["state"] == "done"), "state": "working" if working else "done",
                    "cards": cards}] if cards else [],
        "ahead": ahead.build_ahead(None, codex_steps, [], [], task_source="Codex 계획"),
        "built": datetime.now(KST).strftime("%H:%M:%S"),
    }


# ── 다른 에이전트 공통 유틸 · 카드 변환 ───────────────────

def _ms_iso(ms):
    if not ms:
        return None
    try:
        val = float(ms)
        if val > 1e12:
            val /= 1000.0
        return datetime.fromtimestamp(val, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    except Exception:
        return None


def _iso_ms(ts):
    """ISO 시각(예: 훅이 적은 `2026-12-01T06:18:06.890Z`)을 밀리초로. 못 읽으면 0."""
    if not ts:
        return 0
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return int(d.timestamp() * 1000)
    except Exception:
        return 0


def _lsof_info(pid):
    """lsof 한 번으로 프로세스의 cwd 와 열어 둔 파일 경로 목록을 가져온다."""
    cwd, files = "", []
    try:
        lf = subprocess.run(["lsof", "-p", str(pid), "-Fn"], capture_output=True, text=True, timeout=3).stdout
        cur_fd = ""
        for line in lf.splitlines():
            if line.startswith("f"):
                cur_fd = line[1:]
            elif line.startswith("n"):
                p = line[1:]
                if cur_fd == "cwd" and not cwd:
                    cwd = p
                files.append(p)
    except Exception:
        pass
    return cwd, files


def _unwrap_arg(v):
    """Antigravity transcript.jsonl 의 JSON 문자열 감싸기('\"...\"')를 풀어낸다."""
    if isinstance(v, str):
        s = v.strip()
        if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            try:
                out = json.loads(s)
                if isinstance(out, str):
                    return out
            except Exception:
                pass
        return v
    return "" if v is None else str(v)


def _format_model(mid, fallback):
    s = str(mid or "").strip()
    if not s or s.lower() == "auto":
        return fallback
    if len(s) > 36:
        s = s[:35] + "…"
    return s


def _turns_to_map(agent_key, agent_label, session_key, transcript, model_label, turns, alive,
                  first_ts, last_ts, words, words_ts, asked=None, source="log", helpers_count=0):
    """Codex · Antigravity · OpenCode · Copilot 공통 턴 목록을 지도 JSON 으로 바꾼다."""
    mname = _format_model(model_label, agent_label)
    cards = []
    for i, tn in enumerate(turns):
        running = tn.get("state") == "working" and alive
        acts = (tn.get("acts") or [])[-6:]
        if running:
            cells = [[past(a[1]), "done", hm(a[0]), "기록"] for a in acts[:-1]] + (
                [[present(acts[-1][1]),
                  "working", hm(acts[-1][0]), "기록"]] if acts else [["생각하는 중", "working", "", "기록"]])
        else:
            cells = [[a[1], "done", hm(a[0]), "기록"] for a in acts] or [["답", "done", hm(tn.get("end")), "기록"]]
        ans = clean_md(tn.get("answer", ""), 600)
        sents = re.findall(r".+?(?:[.!?。]|니다|어요|해요)(?=\s|$)", ans)
        state = "working" if running else "done"
        prompt = tn.get("prompt") or ""
        title = first_sentence(prompt if not is_short(prompt) else (tn.get("first") or tn.get("asked") or prompt), 70) or f"요청 {i + 1}"
        now = (cells[-1][0] if running else ("멈춤(중단)" if tn.get("state") == "aborted" else "끝"))
        cards.append({
            "key": None, "title": title, "state": state,
            "time": f'{hm(tn.get("start"))} ~ {"" if running else hm(tn.get("end"))}', "cells": cells,
            "done_text": short(" ".join(sents[:2]) if sents else ans, 150), "after": ans,
            "helpers": [{"kind": agent_label, "name": mname, "job": first_sentence(prompt, 150), "model": mname,
                         "report": "", "state": state, "time": f'{hm(tn.get("start"))} ~', "cells": cells,
                         "now": now, "said": ""}],
        })
    working = [c for c in cards if c["state"] == "working"]
    started = kst(first_ts)
    cturns = []
    for tn, cd in zip(turns, cards):
        prompt = tn.get("prompt") or ""
        acts_list = tn.get("acts") or []
        commits = tn.get("commits") if isinstance(tn.get("commits"), int) else sum(1 for a in acts_list if a[1] == "커밋")
        cturns.append({
            "ts": tn.get("start"), "time": hm(tn.get("start")), "date": md(tn.get("start")),
            "said": prompt[:400], "short": is_short(prompt),
            "kind": "", "asked": tn.get("asked", ""), "first": tn.get("first", ""), "last": cd["done_text"],
            "last_time": hm(tn.get("end")), "helpers": tn.get("helpers") or [], "files": tn.get("files") or [],
            "commits": commits,
            "tests": "실패" if tn.get("fail") and not tn.get("pass") else ("통과" if tn.get("pass") else ""),
            "acts": [a[1] for a in acts_list][-4:], "state": cd["state"],
        })
    status = "asking" if (asked and alive) else ("working" if working else "idle")
    return {
        "turns": cturns,
        "session": session_key, "transcript": transcript, "agent": agent_key, "source": source,
        "first_ts": first_ts, "last_ts": last_ts,
        "started": md(first_ts), "days": (datetime.now(KST).date() - started.date()).days + 1 if started else 0,
        "helpers": helpers_count, "status": status, "asked": asked if alive else None,
        "last_words": first_sentence(words, 200), "last_words_at": hm(words_ts),
        "now": [{"name": agent_label, "now": working[-1]["cells"][-1][0],
                 "mins": int((datetime.now(KST) - kst(turns[-1].get("start"))).total_seconds() // 60) if turns and kst(turns[-1].get("start")) else 0}] if working else [],
        "phases": [{"name": f"{agent_label} · {mname}", "date": md(first_ts), "goal": "", "src": "", "total": len(cards),
                    "done": sum(1 for c in cards if c["state"] == "done"), "state": "working" if working else "done",
                    "cards": cards}] if cards else [],
        "built": datetime.now(KST).strftime("%H:%M:%S"),
    }


def _finalize_external_map(m, s):
    for p_ in m.get("phases") or []:
        for c_, t_ in zip(p_["cards"], m.get("turns") or []):
            c_["turns"] = [t_]
    m.pop("turns", None)
    m.update(name=s.get("name") or "", named=bool(s.get("named")), terminal=s.get("terminal"), cwd=s.get("cwd"))
    return m


# ── Antigravity (agy) ─────────────────────────────────────
# 기록: ~/.gemini/antigravity-cli/brain/<conv-id>/.system_generated/logs/transcript.jsonl
#       (또는 ~/.gemini/antigravity, ~/.gemini/antigravity-ide)

AGY_ROOTS = [
    os.path.join(HOME, ".gemini", "antigravity-cli"),
    os.path.join(HOME, ".gemini", "antigravity"),
    os.path.join(HOME, ".gemini", "antigravity-ide"),
]
AGY_CONV_RE = re.compile(r"(.*/\.gemini/antigravity[^/]*)/(?:conversations/([0-9a-f-]+)\.db|brain/([0-9a-f-]+))")


def agy_transcript_of(conv_id):
    for root in AGY_ROOTS:
        p = os.path.join(root, "brain", conv_id, ".system_generated", "logs", "transcript.jsonl")
        if os.path.exists(p):
            return p
    return None


def antigravity_procs(table=None):
    """떠 있는 agy / antigravity 프로세스와 열어 둔 대화 기록(transcript.jsonl)을 찾는다."""
    out = []
    seen_conv = set()
    table = proc_table() if table is None else table
    for p in (table or {}).values():
        pid = str(p["pid"])
        if cli_kind_of_proc(p) != "agy":
            continue
        cwd, files = _lsof_info(pid)
        conv_id, tr = None, None
        for fp in files:
            m = AGY_CONV_RE.search(fp)
            if m:
                base_dir = m.group(1)
                cid = m.group(2) or m.group(3)
                cand = os.path.join(base_dir, "brain", cid, ".system_generated", "logs", "transcript.jsonl")
                if os.path.exists(cand):
                    conv_id, tr = cid, cand
                    break
                if not conv_id:
                    conv_id, tr = cid, cand
        if not conv_id or conv_id in seen_conv:
            continue
        seen_conv.add(conv_id)
        updated = os.path.getmtime(tr) if tr and os.path.exists(tr) else time.time()
        out.append({
            "pid": pid, "conv_id": conv_id, "transcript": tr,
            "terminal": terminal_of(pid), "cwd": cwd, "updated": updated,
            "status": "busy" if tr and os.path.exists(tr) and time.time() - updated < 30 else "idle",
        })
    return out


def _agy_user_text(raw):
    s = str(raw or "")
    m = re.search(r"<USER_REQUEST>\s*([\s\S]*?)\s*</USER_REQUEST>", s)
    if m:
        return m.group(1).strip()
    s = re.sub(r"<ADDITIONAL_METADATA>[\s\S]*?</ADDITIONAL_METADATA>", "", s)
    s = re.sub(r"<USER_SETTINGS_CHANGE>[\s\S]*?</USER_SETTINGS_CHANGE>", "", s)
    return s.strip()


def _agy_model_label(mid):
    s = str(mid or "").strip()
    if not s:
        return "Antigravity"
    # gemini-4-neon-high -> Gemini 4 Neon
    parts = [p for p in re.split(r"[-_]+", s) if p and p.lower() not in ("high", "medium", "low", "default")]
    return " ".join(p.capitalize() if not p.isdigit() else p for p in parts[:4]) or s


def build_antigravity_map(path, alive, sid=""):
    turns, model, first_ts, last_ts = [], "", None, None
    cur, pending = None, []
    words, words_ts = "", None
    last_step_kind = ""
    helpers_count = 0
    for d in iter_jsonl(path):
        ts = d.get("created_at") or d.get("timestamp")
        if ts:
            first_ts = first_ts or ts
            last_ts = ts
        t, src = d.get("type"), d.get("source")
        if t == "USER_INPUT" and src == "USER_EXPLICIT":
            txt = _agy_user_text(d.get("content"))
            if not txt:
                continue
            if cur is not None and cur["state"] == "working":
                cur["end"] = cur["end"] or ts
                cur["state"] = "done"
            prev_ans = turns[-1]["answer"] if turns else ""
            cur = {"start": ts, "end": None, "prompt": txt, "acts": [], "answer": "", "state": "working",
                   "fail": None, "pass": None, "first": "", "asked": ask_context(prev_ans),
                   "files": [], "helpers": [], "commits": 0, "asking": None}
            turns.append(cur)
            pending.clear()
            last_step_kind = "user"
        elif t == "PLANNER_RESPONSE":
            if d.get("model"):
                model = d["model"]
            txt = str(d.get("content") or "").strip()
            tcalls = d.get("tool_calls") or []
            if txt:
                if hangul(txt) or not words:
                    words, words_ts = txt[:1200], ts
                if cur is not None:
                    if not cur["first"]:
                        cur["first"] = first_sentence(clean_md(txt, 400), 160)
                    cur["answer"] = txt[:1500]
                    cur["end"] = ts
            if cur is not None and tcalls:
                cur["end"] = ts
                asked_here = None
                for tc in tcalls:
                    tname = str(tc.get("name") or "")
                    args = tc.get("args") or {}
                    act = ""
                    pkind = ""
                    if tname in ("edit_file", "write_file", "replace_file_content", "multi_replace_file_content"):
                        p = _unwrap_arg(args.get("Path") or args.get("TargetFile") or "")
                        base = os.path.basename(p)
                        if base and base not in cur["files"] and len(cur["files"]) < 40:
                            cur["files"].append(base)
                        act = f"테스트 파일 {base} 씀" if TEST_FILE.search(p) else (f"{base} 고침" if base else "파일 고침")
                    elif tname == "run_command":
                        cmd = _unwrap_arg(args.get("CommandLine") or "")
                        if "git commit" in cmd:
                            act, pkind = "커밋", "commit"
                        elif TEST_CMD.search(cmd):
                            act, pkind = "테스트 실행", "test"
                        elif re.search(r"\b(sed -i|apply_patch|cat\s*>)", cmd):
                            act = "파일 고침"
                        else:
                            act = "명령 실행"
                    elif tname in ("read_file", "view_file", "grep_search", "find_by_name", "list_dir", "view_file_outline", "view_code_item"):
                        act = "코드 읽음"
                    elif tname in ("search_web", "read_url_content"):
                        act = "웹 조사"
                    elif tname == "invoke_subagent":
                        role = _unwrap_arg(args.get("Role") or args.get("TypeName") or "서브에이전트")
                        helpers_count += 1
                        cur["helpers"].append(short(role, 40))
                        act = f"서브에이전트({short(role, 20)})"
                    elif tname == "ask_question":
                        raw_q = str(args.get("questions") or "")
                        qm = re.search(r'"question"\s*:\s*"([^"]{1,200})"', raw_q)
                        asked_here = short(qm.group(1) if qm else "질문 선택 기다리는 중", 160)
                        act = "질문함"
                    elif tname:
                        act = f"{tname}"
                    pending.append(pkind)
                    if act and (not cur["acts"] or cur["acts"][-1][1] != act):
                        cur["acts"].append([ts, act])
                if asked_here:
                    cur["asking"] = asked_here
                    last_step_kind = "ask"
                else:
                    last_step_kind = "tool"
            elif txt and not tcalls:
                if cur is not None:
                    cur["state"] = "done"
                    cur["end"] = ts
                    cur["asking"] = None
                last_step_kind = "reply"
        elif t == "GENERIC" and cur is not None:
            pkind = pending.pop(0) if pending else ""
            out_txt = str(d.get("content") or "")
            if pkind == "commit" and "Command exited with code 0" in out_txt:
                cur["commits"] += 1
            elif pkind == "test":
                if FAIL_OUT.search(out_txt):
                    if not cur["pass"]:
                        cur["fail"] = cur["fail"] or ts
                elif PASS_OUT.search(out_txt):
                    cur["pass"] = ts
                elif "Command exited with code" in out_txt and "Command exited with code 0" not in out_txt:
                    if not cur["pass"]:
                        cur["fail"] = cur["fail"] or ts
                elif "Command exited with code 0" in out_txt:
                    cur["pass"] = ts
            cur["end"] = ts
            last_step_kind = "result"

    asked = None
    if turns:
        recent = os.path.exists(path) and (time.time() - os.path.getmtime(path) < 600)
        if alive and last_step_kind == "ask":
            turns[-1]["state"] = "working"
            asked = turns[-1].get("asking") or "질문 답 기다리는 중"
        elif alive and last_step_kind in ("user", "tool", "result") and recent:
            turns[-1]["state"] = "working"
        else:
            turns[-1]["state"] = "done"

    conv_id = sid or os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))
    return _turns_to_map(
        "antigravity", "Antigravity", "agy:" + conv_id, path, _agy_model_label(model),
        turns, alive, first_ts, last_ts, words, words_ts, asked=asked, source="log", helpers_count=helpers_count,
    )


# ── OpenCode ──────────────────────────────────────────────
# 기록: ~/.local/share/opencode/opencode.db (SQLite, session_v2 + session_message)

OPENCODE_DB = os.path.join(HOME, ".local", "share", "opencode", "opencode.db")


def _open_ro_sqlite(db_path):
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2)


def opencode_sessions(db_path=None, table=None, claude_pids=None):
    """OpenCode DB(session_v2)와 떠 있는 opencode TUI 프로세스를 연결해 세션 목록을 만든다."""
    dbp = db_path or OPENCODE_DB
    if not os.path.exists(dbp):
        return []
    # 떠 있는 대화형 opencode 프로세스(serve 데몬 제외 · Claude 세션 아래 제외)의 cwd ↔ herdr 칸
    term_by_cwd = {}
    table = proc_table() if table is None else table
    try:
        for p in (table or {}).values():
            pid = str(p["pid"])
            if cli_kind_of_proc(p) != "opencode":
                continue
            if claude_pids and under_claude(table, p["pid"], claude_pids):
                continue
            term = terminal_of(pid)
            cwd, _ = _lsof_info(pid)
            if cwd and term:
                term_by_cwd.setdefault(cwd, []).append((pid, term))
    except Exception:
        pass

    out = []
    now_t = time.time()
    try:
        con = _open_ro_sqlite(dbp)
        cur = con.cursor()
        rows = cur.execute(
            "SELECT id, directory, title, time_created, time_updated, time_busy, time_idle "
            "FROM session_v2 WHERE parent_id IS NULL ORDER BY time_updated DESC LIMIT 12"
        ).fetchall()
        con.close()
    except Exception:
        return out

    used_terms = set()
    for sid, directory, title, t_cr, t_upd, t_busy, t_idle in rows:
        # relay 가 띄운 OpenCode 세션(제목 `relay …`)은 늘 독립 세션 행에서 뺀다
        if str(title or "").startswith("relay "):
            continue
        cr_sec = (t_cr or 0) / 1000.0 if (t_cr or 0) > 1e12 else float(t_cr or 0)
        upd_sec = (t_upd or 0) / 1000.0 if (t_upd or 0) > 1e12 else float(t_upd or 0)
        busy = (t_busy or 0) > (t_idle or 0)
        term = None
        if directory and directory in term_by_cwd:
            for _pid, cand in term_by_cwd[directory]:
                if cand not in used_terms:
                    term = cand
                    used_terms.add(cand)
                    break
        # 떠 있는 터미널과 매칭되거나, 일하는 중이거나, 24시간 내 활동한 세션만 노출
        if not term and not busy and (now_t - upd_sec > 24 * 3600):
            continue
        out.append({
            "id": sid, "title": title or "", "cwd": directory or "", "terminal": term,
            "status": "busy" if busy else "idle", "updated": upd_sec, "created": cr_sec, "db": dbp,
        })
    return out


def build_opencode_map(db_path, oc_sid, alive):
    turns, model, first_ts, last_ts = [], "", None, None
    cur = None
    words, words_ts = "", None
    asked = None
    helpers_count = 0
    busy = False
    try:
        con = _open_ro_sqlite(db_path)
        c = con.cursor()
        srow = c.execute(
            "SELECT title, directory, model, time_created, time_updated, time_busy, time_idle, idle_outcome "
            "FROM session_v2 WHERE id = ?", (oc_sid,)
        ).fetchone()
        if srow:
            _title, _dir, mraw, t_cr, t_up, t_busy, t_idle, _out = srow
            first_ts = _ms_iso(t_cr)
            last_ts = _ms_iso(t_up)
            busy = (t_busy or 0) > (t_idle or 0)
            if mraw:
                try:
                    mj = json.loads(mraw) if isinstance(mraw, str) else mraw
                    if isinstance(mj, dict):
                        model = mj.get("id") or ""
                except Exception:
                    model = str(mraw)
        hrow = c.execute("SELECT COUNT(*) FROM session_v2 WHERE parent_id = ?", (oc_sid,)).fetchone()
        helpers_count = int(hrow[0]) if hrow else 0
        mrows = c.execute(
            "SELECT id, type, time_created, data FROM session_message WHERE session_id = ? ORDER BY seq ASC, time_created ASC",
            (oc_sid,)
        ).fetchall()
        # OpenCode 2.4 부터 답 글 · 도구 기록은 session_part 에 따로 들어가고 message 의 content 는 빈 배열이다
        parts = {}
        try:
            for mid, praw in c.execute(
                "SELECT message_id, data FROM session_part WHERE session_id = ? ORDER BY time_created ASC, ordinal ASC",
                (oc_sid,)
            ):
                try:
                    parts.setdefault(mid, []).append(json.loads(praw))
                except Exception:
                    pass
        except Exception:
            parts = {}
        con.close()
    except Exception:
        mrows, parts = [], {}

    for mid, mtype, t_cr, raw in mrows:
        ts = _ms_iso(t_cr)
        if ts:
            first_ts = first_ts or ts
            last_ts = ts
        try:
            d = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except Exception:
            continue
        if mtype == "user":
            txt = str(d.get("text") or "").strip()
            if not txt:
                continue
            if cur is not None and cur["state"] == "working":
                cur["end"] = cur["end"] or ts
                cur["state"] = "done"
            prev_ans = turns[-1]["answer"] if turns else ""
            cur = {"start": ts, "end": None, "prompt": txt, "acts": [], "answer": "", "state": "working",
                   "fail": None, "pass": None, "first": "", "asked": ask_context(prev_ans),
                   "files": [], "helpers": [], "commits": 0}
            turns.append(cur)
        elif mtype == "assistant":
            mj = d.get("model")
            if isinstance(mj, dict) and mj.get("id"):
                model = mj["id"]
            for blk in d.get("content") or parts.get(mid) or []:
                if not isinstance(blk, dict):
                    continue
                bt = blk.get("type")
                if bt == "text":
                    txt = str(blk.get("text") or "").strip()
                    if txt:
                        if hangul(txt) or not words:
                            words, words_ts = txt[:1200], ts
                        if cur is not None:
                            if not cur["first"]:
                                cur["first"] = first_sentence(clean_md(txt, 400), 160)
                            cur["answer"] = txt[:1500]
                            cur["end"] = ts
                elif bt == "tool" and cur is not None:
                    tname = str(blk.get("name") or "").lower()
                    st = blk.get("state") or {}
                    if isinstance(st, str):
                        try:
                            st = json.loads(st)
                        except Exception:
                            st = {}
                    inp = st.get("input") or {}
                    if not isinstance(inp, dict):
                        inp = {}
                    status = str(st.get("status") or "")
                    out = text_of(st.get("content")) or str(st.get("output") or "")
                    bts = _ms_iso((blk.get("time") or {}).get("created")) or ts
                    act = ""
                    if tname in ("shell", "bash", "run_command"):
                        cmd = str(inp.get("command") or inp.get("cmd") or "")
                        if "git commit" in cmd:
                            act = "커밋"
                            if status == "completed" and not re.search(r"(nothing to commit|error:|fatal:)", out, re.I):
                                cur["commits"] += 1
                        elif TEST_CMD.search(cmd):
                            act = "테스트 실행"
                            if status == "completed":
                                if FAIL_OUT.search(out):
                                    if not cur["pass"]:
                                        cur["fail"] = cur["fail"] or bts
                                elif PASS_OUT.search(out):
                                    cur["pass"] = bts
                        elif re.search(r"\b(sed -i|apply_patch|cat\s*>)", cmd):
                            act = "파일 고침"
                        else:
                            act = "명령 실행"
                    elif tname in ("edit", "write", "patch", "apply_patch", "multiedit"):
                        p = str(inp.get("filePath") or inp.get("file_path") or inp.get("path") or "")
                        base = os.path.basename(p)
                        if base and base not in cur["files"] and len(cur["files"]) < 40:
                            cur["files"].append(base)
                        act = f"테스트 파일 {base} 씀" if TEST_FILE.search(p) else (f"{base} 고침" if base else "파일 고침")
                    elif tname in ("read", "grep", "glob", "list", "find"):
                        act = "코드 읽음"
                    elif tname in ("task", "subagent"):
                        desc = short(inp.get("description") or "서브에이전트", 30)
                        cur["helpers"].append(desc)
                        act = f"서브에이전트({desc})"
                    elif tname in ("question", "ask"):
                        if status in ("pending", "running"):
                            asked = short(inp.get("question") or "질문 답 기다리는 중", 160)
                        act = "질문함"
                    elif tname:
                        act = tname
                    if act and (not cur["acts"] or cur["acts"][-1][1] != act):
                        cur["acts"].append([bts, act])
                    cur["end"] = bts
        elif mtype == "idle" and cur is not None:
            cur["end"] = ts
            cur["state"] = "aborted" if d.get("outcome") == "interrupted" else "done"

    if turns:
        if busy:
            turns[-1]["state"] = "working"
        elif turns[-1]["state"] == "working":
            turns[-1]["state"] = "done"

    return _turns_to_map(
        "opencode", "OpenCode", "opencode:" + oc_sid, db_path, model or "OpenCode",
        turns, alive or busy, first_ts, last_ts, words, words_ts, asked=asked, source="db", helpers_count=helpers_count,
    )


# ── GitHub Copilot CLI ────────────────────────────────────
# 기록: ~/.copilot/session-state/<sid>/events.jsonl + workspace.yaml + ~/.copilot/open-sessions-state.json

COPILOT_DIR = os.path.join(HOME, ".copilot")
COPILOT_SESSIONS = os.path.join(COPILOT_DIR, "session-state")


def _parse_simple_yaml(path):
    out = {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if ":" in line and not line.startswith(" "):
                    k, v = line.split(":", 1)
                    out[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return out


def copilot_events_of(sid):
    p = os.path.join(COPILOT_SESSIONS, sid, "events.jsonl")
    return p if os.path.exists(p) else None


def copilot_sessions(table=None):
    """떠 있는 copilot CLI 프로세스와 ~/.copilot/open-sessions-state.json 에서 세션을 찾는다."""
    sess_dir = os.path.join(COPILOT_DIR, "session-state")
    if not os.path.isdir(sess_dir):
        return []
    open_state = {}
    ost_path = os.path.join(COPILOT_DIR, "open-sessions-state.json")
    if os.path.exists(ost_path):
        try:
            open_state = json.load(open(ost_path, encoding="utf-8"))
        except Exception:
            open_state = {}

    term_by_sid, term_by_cwd = {}, {}
    table = proc_table() if table is None else table
    try:
        for p in (table or {}).values():
            pid, comm = str(p["pid"]), os.path.basename(p.get("comm") or "")
            args = p.get("args") or ""
            if comm != "copilot" and "gh-copilot" not in args and "@github/copilot" not in args:
                continue
            term = terminal_of(pid)
            cwd, files = _lsof_info(pid)
            matched = False
            for fp in files:
                m = re.search(r"/\.copilot/session-state/(?:\.session-operation-locks/)?([0-9a-f-]+)(?:\.lock|/|$)", fp)
                if m:
                    term_by_sid[m.group(1)] = (pid, term, cwd)
                    matched = True
                    break
            if not matched and cwd and term:
                term_by_cwd.setdefault(cwd, []).append((pid, term))
    except Exception:
        pass

    out = []
    now_t = time.time()
    used_terms = set(v[1] for v in term_by_sid.values() if v[1])
    for entry in os.listdir(sess_dir):
        if entry.startswith("."):
            continue
        sdir = os.path.join(sess_dir, entry)
        ev_path = os.path.join(sdir, "events.jsonl")
        if not os.path.isdir(sdir) or not os.path.exists(ev_path):
            continue
        ws = _parse_simple_yaml(os.path.join(sdir, "workspace.yaml"))
        cwd = ws.get("cwd") or ""
        ost = open_state.get(entry) if isinstance(open_state, dict) else None
        working = bool(isinstance(ost, dict) and ost.get("working"))
        term = None
        if entry in term_by_sid:
            term = term_by_sid[entry][1]
            cwd = cwd or term_by_sid[entry][2]
        elif cwd and cwd in term_by_cwd:
            for _pid, cand in term_by_cwd[cwd]:
                if cand not in used_terms:
                    term = cand
                    used_terms.add(cand)
                    break
        upd = os.path.getmtime(ev_path)
        if not term and not working and (now_t - upd > 24 * 3600):
            continue
        out.append({
            "id": entry, "name": ws.get("summary") or ws.get("name") or "",
            "cwd": cwd, "terminal": term, "working": working,
            "status": "busy" if working else "idle", "updated": upd, "events": ev_path,
        })
    return out


def _copilot_parse_args(raw):
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            d = json.loads(raw)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _copilot_tool_act(tname, args, cur):
    tl = str(tname or "").lower()
    if tl in ("bash", "shell", "run_in_terminal", "powershell", "exec"):
        cmd = str(args.get("command") or args.get("cmd") or "")
        if "git commit" in cmd:
            return "커밋", "commit"
        if TEST_CMD.search(cmd):
            return "테스트 실행", "test"
        if re.search(r"\b(sed -i|apply_patch|cat\s*>)", cmd):
            return "파일 고침", ""
        return "명령 실행", ""
    if tl in ("edit", "write", "create", "str_replace_editor", "replace_string_in_file", "create_file", "apply_patch"):
        p = str(args.get("path") or args.get("file_path") or args.get("filePath") or "")
        base = os.path.basename(p)
        if base and base not in cur["files"] and len(cur["files"]) < 40:
            cur["files"].append(base)
        return (f"테스트 파일 {base} 씀" if TEST_FILE.search(p) else (f"{base} 고침" if base else "파일 고침")), ""
    if tl in ("view", "read", "read_file", "grep", "glob", "list_dir", "find"):
        return "코드 읽음", ""
    if tl in ("task", "subagent", "agent"):
        desc = short(args.get("description") or "서브에이전트", 30)
        cur["helpers"].append(desc)
        return f"서브에이전트({desc})", ""
    if tl in ("ask_user", "ask_questions"):
        return "질문함", "ask"
    return (tname or "도구"), ""


def build_copilot_map(path, alive, sid="", working_hint=False):
    turns, model, first_ts, last_ts = [], "", None, None
    cur, pending = None, {}
    words, words_ts = "", None
    asked = None
    helpers_count = 0
    for d in iter_jsonl(path):
        ts = d.get("timestamp") or (d.get("data") or {}).get("startTime")
        if ts:
            first_ts = first_ts or ts
            last_ts = ts
        t = str(d.get("type") or "")
        data = d.get("data") or {}
        if t == "session.start":
            sid = data.get("sessionId") or sid
        elif t == "session.model_change":
            model = data.get("newModel") or model
        elif t == "user.message":
            txt = str(data.get("content") or data.get("text") or "").strip()
            if not txt:
                continue
            if cur is not None and cur["state"] == "working":
                cur["end"] = cur["end"] or ts
                cur["state"] = "done"
            prev_ans = turns[-1]["answer"] if turns else ""
            cur = {"start": ts, "end": None, "prompt": txt, "acts": [], "answer": "", "state": "working",
                   "fail": None, "pass": None, "first": "", "asked": ask_context(prev_ans),
                   "files": [], "helpers": [], "commits": 0}
            turns.append(cur)
            asked = None
        elif t == "assistant.message":
            txt = str(data.get("content") or data.get("text") or "").strip()
            if txt:
                if hangul(txt) or not words:
                    words, words_ts = txt[:1200], ts
                if cur is not None:
                    if not cur["first"]:
                        cur["first"] = first_sentence(clean_md(txt, 400), 160)
                    cur["answer"] = txt[:1500]
                    cur["end"] = ts
            for trq in data.get("toolRequests") or []:
                if cur is None or not isinstance(trq, dict):
                    continue
                tid = trq.get("toolCallId") or trq.get("id") or ""
                tname = trq.get("name") or ""
                args = _copilot_parse_args(trq.get("arguments"))
                act, pkind = _copilot_tool_act(tname, args, cur)
                if tid:
                    pending[tid] = pkind
                if pkind == "ask":
                    asked = short(args.get("question") or "질문 답 기다리는 중", 160)
                if act and (not cur["acts"] or cur["acts"][-1][1] != act):
                    cur["acts"].append([ts, act])
        elif t == "tool.execution_start" and cur is not None:
            tid = data.get("toolCallId") or ""
            tname = data.get("toolName") or data.get("name") or ""
            args = _copilot_parse_args(data.get("arguments") or data.get("input"))
            act, pkind = _copilot_tool_act(tname, args, cur)
            if tid:
                pending[tid] = pkind
            if pkind == "ask":
                asked = short(args.get("question") or "질문 답 기다리는 중", 160)
            if act and (not cur["acts"] or cur["acts"][-1][1] != act):
                cur["acts"].append([ts, act])
            cur["end"] = ts
        elif t == "tool.execution_complete" and cur is not None:
            tid = data.get("toolCallId") or ""
            pkind = pending.pop(tid, "")
            out_txt = text_of(data.get("result") or data.get("output") or "")
            if pkind == "commit" and data.get("success", True):
                cur["commits"] += 1
            elif pkind == "test":
                if FAIL_OUT.search(out_txt) or data.get("success") is False:
                    if not cur["pass"]:
                        cur["fail"] = cur["fail"] or ts
                elif PASS_OUT.search(out_txt) or data.get("success") is True:
                    cur["pass"] = ts
            elif pkind == "ask":
                asked = None
            cur["end"] = ts
        elif t == "subagent.started":
            helpers_count += 1
        elif t in ("assistant.turn_end", "session.idle", "session.shutdown", "abort") and cur is not None:
            cur["end"] = ts
            cur["state"] = "aborted" if t == "abort" else "done"
            asked = None

    if turns and working_hint:
        turns[-1]["state"] = "working"

    csid = sid or os.path.basename(os.path.dirname(path))
    return _turns_to_map(
        "copilot", "Copilot", "copilot:" + csid, path, model or "Copilot",
        turns, alive or working_hint, first_ts, last_ts, words, words_ts, asked=asked, source="log", helpers_count=helpers_count,
    )


def _with_update_warn(m):
    """자동 업데이트 실패 경고 파일이 있으면 지도에 첫 줄을 붙인다(다음 성공 때 사라진다)."""
    if not isinstance(m, dict) or "error" in m:
        return m
    try:
        if os.path.exists(os.path.join(CACHE, "update.warn")):
            with open(os.path.join(CACHE, "update.warn"), encoding="utf-8") as f:
                first = (f.readline() or "").strip()
            if first:
                m["update_warn"] = first
    except OSError:
        pass
    return m


def session_map(s, argv=None):
    """세션 하나의 지도 자료를 만든다(main 의 map 과 board 가 함께 쓴다)."""
    return _with_update_warn(_session_map(s, argv))


def _session_map(s, argv=None):
    """세션 하나의 지도 자료(JSON dict) — session_map 이 감싼다."""
    argv = argv or []
    if not s:
        return {"error": "no-session"}
    global SESSION_ALIVE
    SESSION_ALIVE = "status" in s
    agent = s.get("agent") or ""
    if agent == "codex" or str(s.get("session", "")).startswith("codex:") or "--codex-file" in argv:
        path = argv[argv.index("--codex-file") + 1] if "--codex-file" in argv else s["transcript"]
        m = _finalize_external_map(build_codex_map(path, SESSION_ALIVE and "--codex-file" not in argv), s)
        if isinstance(m, dict) and "error" not in m:
            try:
                m.update(flow.codex_ctx(path))
            except Exception:
                pass
        return m
    if agent == "antigravity" or str(s.get("session", "")).startswith("agy:") or "--antigravity-file" in argv:
        path = argv[argv.index("--antigravity-file") + 1] if "--antigravity-file" in argv else s["transcript"]
        cid = str(s.get("session", ""))[4:] if str(s.get("session", "")).startswith("agy:") else ""
        return _finalize_external_map(build_antigravity_map(path, SESSION_ALIVE and "--antigravity-file" not in argv, sid=cid), s)
    if agent == "opencode" or str(s.get("session", "")).startswith("opencode:") or "--opencode-session" in argv:
        oc_id = str(s.get("session", ""))[9:] if str(s.get("session", "")).startswith("opencode:") else argv[argv.index("--opencode-session") + 1]
        return _finalize_external_map(build_opencode_map(s["transcript"], oc_id, SESSION_ALIVE), s)
    if agent == "copilot" or str(s.get("session", "")).startswith("copilot:") or "--copilot-file" in argv:
        path = argv[argv.index("--copilot-file") + 1] if "--copilot-file" in argv else s["transcript"]
        cid = str(s.get("session", ""))[8:] if str(s.get("session", "")).startswith("copilot:") else ""
        return _finalize_external_map(
            build_copilot_map(path, SESSION_ALIVE and "--copilot-file" not in argv, sid=cid, working_hint=bool(s.get("working_hint"))), s)
    hook_state = read_hook_state(s["session"])
    m = cached_map(s["session"], s.get("transcript"), hook_state=hook_state)
    overlay_live(m, s.get("status") or "", hook_state=hook_state)
    helper_running = any(h for h in (m.get("now") or []) if h.get("name") != "세션이 직접")
    bind_turns(m, m.get("status") == "working" and not helper_running)
    m.pop("turns", None)

    # 세션이 뒤에서 돌리는 CLI — 카드와 왼쪽 목록 둘째 줄. helper_running 에는 세지 않는다(「세션이 직접」 카드를 막지 않게).
    clis = (hook_state or {}).get("clis") or []
    table = None
    try:
        claude_pid = int(s.get("pid"))
    except (TypeError, ValueError):
        claude_pid = None
    # 훅 기록이 없어도 스크립트 속 자손 CLI(pid:<pid>)를 찾아야 한다 — PID 를 알 때는 ps 표를 본다
    if claude_pid or clis:
        table = proc_table() if claude_pid else {}
        live = match_clis(s.get("session") or "", clis, table, claude_pid, time.time())
        if live:
            cards = cli_cards(live, table)
            phases = m.setdefault("phases", [])
            if not phases:
                phases.append({"name": "지금", "start_ts": _epoch_iso(live[0].get("start")), "date": "",
                               "goal": "", "src": "", "total": 0, "done": 0, "state": "working", "cards": []})
            ph = phases[-1]
            bg_items = []
            for card, c in zip(cards, live):
                ph["cards"].append(card)
                ph["total"] = ph.get("total", 0) + 1
                if card.get("state") == "done":
                    ph["done"] = ph.get("done", 0) + 1
                if c.get("state") == "working":
                    nt = card.get("now_text") or ""
                    mins = int(max(0, time.time() - float(c.get("start") or 0)) // 60)
                    m.setdefault("now", []).append({
                        "name": CLI_LABELS.get(c.get("kind"), c.get("kind") or ""),
                        "now": nt or "일하는 중", "mins": mins,
                    })
                    bg_items.append({"label": cli_label(c, nt),
                                     "since": int(float(c.get("start") or 0) * 1000)})
            ph["cards"].sort(key=lambda x: x.get("start_ts") or "")
            if any(c.get("state") == "working" for c in ph["cards"]):
                ph["state"] = "working"
            if bg_items:
                bg_items.sort(key=lambda x: x.get("since") or 0)
                m["bg_cli"] = bg_items
                if m.get("status") != "asking":
                    m["status"] = "working"

    m.update(name=s.get("name") or "", named=s.get("named"), terminal=s.get("terminal"), cwd=s.get("cwd"))
    ci = ctx_info(s)
    for k in ("ctx", "ctx_tokens", "ctx_window", "branch"):
        if k in ci:
            m[k] = ci[k]
    if ci.get("cwd") and ci["cwd"] != m.get("cwd"):
        m["work_cwd"] = ci["cwd"]  # 세션이 지금 일하는 폴더(워크트리 등) — cwd 는 세션을 연 폴더
    return m


def ctx_info(s):
    """board · map 의 컨텍스트 % · 작업 폴더 · 브랜치. Claude 는 대화 기록 끝, Codex 는 token_count. 모르는 값은 뺀다."""
    agent = s.get("agent") or "claude"
    sid = str(s.get("session") or "")
    tr = s.get("transcript")
    got = {}
    try:
        if agent == "claude" and ":" not in sid:
            got = flow.claude_ctx(tr, s.get("cwd"), HOME)
        elif agent == "codex" or sid.startswith("codex:"):
            got = flow.codex_ctx(tr)
    except Exception:
        got = {}
    if not got.get("cwd") and s.get("cwd"):
        got["cwd"] = s["cwd"]
    return got


def session_flow(s, argv=None):
    """flow 명령: 지시(프롬프트)마다 한 덩어리, 최근 것 먼저. Claude Code 세션만."""
    argv = argv or []
    sid = str(s.get("session") or "")
    agent = s.get("agent") or "claude"
    if agent != "claude" or ":" in sid:
        return {"error": "unsupported-agent", "session": sid, "agent": agent}
    limit = 30
    if "--limit" in argv:
        try:
            limit = max(1, int(argv[argv.index("--limit") + 1]))
        except (IndexError, ValueError):
            pass
    tr = s.get("transcript")
    if not tr or not os.path.exists(tr):
        return {"error": "no-transcript", "session": sid}
    os.makedirs(CACHE, exist_ok=True)
    res = flow.build_flow(tr, cache_dir=CACHE, sid=sid, live=s.get("status") or "", alive="status" in s,
                          limit=limit, home=HOME, cwd=s.get("cwd"))
    if s.get("name"):
        res["name"] = s["name"]
    res["terminal"] = s.get("terminal")
    if "--events" in argv and isinstance(res.get("events"), list):  # 사건 줄 개수(0 이면 뺀다)
        try:
            n = max(0, int(argv[argv.index("--events") + 1]))
            res["events"] = res["events"][-n:] if n else []
        except (IndexError, ValueError):
            pass
    return res


def status_since(hst):
    """지금 상태가 시작된 시각(ms, 모르면 0). status_ts 는 작업 중 도구를 쓸 때마다 새로 찍히므로
    작업 중(busy)이면 그 턴을 시작한 지시 시각(last_prompt_ts)을 쓴다."""
    ts = hst.get("last_prompt_ts") if hst.get("status") == "busy" else None
    return _iso_ms(ts or hst.get("status_ts"))


def board_rows(sessions):
    """보드 한 줄씩: herdr 칸(터미널)마다 이름 · 에이전트 · 다음 · 지금 · 하던 일 · 마지막 말 · 상태 시각."""
    out = {}
    for s in sessions:
        t = s.get("terminal")
        if not t or t in out:  # 목록이 최근 순이라 최근 세션이 이긴다
            continue
        row = {"name": s.get("name") or "", "agent": s.get("agent") or "claude"}
        try:
            m = session_map(s)
            items = ((m.get("ahead") or {}).get("items") or [])
            nxt = next((i for i in items if i.get("state") != "done"), None)
            row["next"] = nxt.get("title") if nxt else ""
            row["left"] = sum(1 for i in items if i.get("state") != "done")
            now = [h for h in (m.get("now") or []) if h.get("now")]
            row["now"] = now[0]["now"] if now else ""
            cards = [c for ph in (m.get("phases") or []) for c in (ph.get("cards") or [])]
            last = max(cards, key=lambda c: c.get("start_ts") or 0) if cards else None
            row["doing"] = first_sentence(last.get("title") or "", 60) if last else ""
            row["said"] = first_sentence(m.get("last_words") or "", 60)
            row["since"] = status_since(read_hook_state(s.get("session")) or {})
            bgc = m.get("bg_cli") or []
            if bgc:
                row["bg"] = {
                    "label": (bgc[0].get("label") or "") + (f" 외 {len(bgc) - 1}" if len(bgc) > 1 else ""),
                    "since": bgc[0].get("since") or 0,
                }
        except Exception as e:  # 한 세션이 깨져도 보드는 나머지 칸을 그린다
            row["err"] = str(e)[:80]
        # 컨텍스트 % · 작업 폴더 · 브랜치(폴더 툴팁) — 지도가 깨져도 따로 채운다
        row.update(ctx_info(s))
        out[t] = row
    return out


def board():
    """전체 보기: 세션 목록을 한 번만 읽고 칸마다 한 줄."""
    print(json.dumps(board_rows(list_sessions()), ensure_ascii=False))
    return 0


def main(argv):
    if len(argv) >= 2 and argv[1] in ("journal", "find", "nags"):
        return {"journal": history.cli_journal, "find": history.cli_find, "nags": history.cli_nags}[argv[1]](argv[2:])
    if len(argv) >= 2 and argv[1] == "board":
        return board()
    if len(argv) < 2 or argv[1] not in ("list", "map", "flow"):
        print(__doc__)
        return 2
    # 14일 넘게 안 쓴 읽기 · 훅 기록은 지운다(쌓이지 않게)
    for pat in (os.path.join(CACHE, "*.json"), os.path.join(HOOK_SESSIONS, "*.json"), os.path.join(HOOK_EVENTS, "*.jsonl")):
        for f in glob.glob(pat):
            try:
                if time.time() - os.path.getmtime(f) > 14 * 86400:
                    os.remove(f)
            except OSError:
                pass
    sessions = list_sessions()
    if argv[1] == "list":
        print(json.dumps([{k: s.get(k) for k in ("session", "name", "named", "status", "terminal", "updated", "cwd", "agent", "hooked")}
                          for s in sessions], ensure_ascii=False))
        return 0
    sid = term = None
    if "--session" in argv:
        sid = argv[argv.index("--session") + 1]
    if "--terminal" in argv:
        term = argv[argv.index("--terminal") + 1]
    s = next((x for x in sessions if (sid and x["session"] == sid) or (term and x["terminal"] == term)), None)
    if "--codex-file" in argv and not s:
        s = {"session": "codex:file", "name": "", "terminal": None, "transcript": argv[argv.index("--codex-file") + 1], "cwd": "", "agent": "codex"}
    if "--antigravity-file" in argv and not s:
        s = {"session": "agy:file", "name": "", "terminal": None, "transcript": argv[argv.index("--antigravity-file") + 1], "cwd": "", "agent": "antigravity"}
    if "--opencode-session" in argv and not s:
        oc_id = argv[argv.index("--opencode-session") + 1]
        oc_db = argv[argv.index("--opencode-db") + 1] if "--opencode-db" in argv else OPENCODE_DB
        s = {"session": "opencode:" + oc_id, "name": "", "terminal": None, "transcript": oc_db, "cwd": "", "agent": "opencode"}
    if "--copilot-file" in argv and not s:
        s = {"session": "copilot:file", "name": "", "terminal": None, "transcript": argv[argv.index("--copilot-file") + 1], "cwd": "", "agent": "copilot"}
    if not s and sid:
        if sid.startswith("agy:"):
            tr = agy_transcript_of(sid[4:])
            s = {"session": sid, "name": "", "terminal": None, "transcript": tr, "cwd": "", "named": False, "agent": "antigravity"}
        elif sid.startswith("opencode:"):
            s = {"session": sid, "name": "", "terminal": None, "transcript": OPENCODE_DB if os.path.exists(OPENCODE_DB) else None,
                 "cwd": "", "named": False, "agent": "opencode"}
        elif sid.startswith("copilot:"):
            s = {"session": sid, "name": "", "terminal": None, "transcript": copilot_events_of(sid[8:]),
                 "cwd": "", "named": False, "agent": "copilot"}
        else:
            hst = read_hook_state(sid)
            s = {"session": sid, "name": "", "terminal": hst.get("terminal") if hst else None,
                 "transcript": (hst.get("transcript") if hst else None) or transcript_of(sid),
                 "cwd": hst.get("cwd", "") if hst else "", "named": False, "hooked": bool(hst)}
    if not s or (not s.get("transcript") and not s.get("hooked")):
        print(json.dumps({"error": "no-session", "terminal": term, "session": sid}, ensure_ascii=False))
        return 0
    if argv[1] == "flow":
        print(json.dumps(session_flow(s, argv), ensure_ascii=False))
        return 0
    print(json.dumps(session_map(s, argv), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
