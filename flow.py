"""Here — 프롬프트별 흐름(flow) · 컨텍스트 % 읽기. pmap.py 가 부른다(표준 라이브러리만).

- claude_ctx(tr): 대화 기록 끝(tail)만 읽어 마지막 응답의 컨텍스트 사용량 · 창 크기 · cwd · 브랜치
- codex_ctx(path): Codex rollout 끝의 token_count 로 같은 값
- build_flow(tr, ...): 지시(사용자 프롬프트)마다 시간 · 출력 토큰 · 파일 · 명령 · 도구(에러 수) · 서브에이전트 · 끼어든 말,
  그리고 다시 보기용 사건 줄(events). 결과는 기록 파일 크기 · 시각이 같으면 캐시를 그대로 쓴다.

컨텍스트 창 판단(200k / 1M)과 출력 토큰을 message.id 로 한 번만 세는 방법, queued_command 읽기는
herdr-over9k(MIT)의 claude-info.py · prompts.py 를 참고했다 — THIRD_PARTY.md.
"""

import glob
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
FLOW_V = 1  # 캐시 꼴 판 — 바뀌면 다시 읽는다
WIN_200K = 200_000
WIN_1M = 1_000_000
TAIL = 2 << 20  # 끝에서 2MB(못 찾으면 16MB 까지)
RUNNING_SEC = 120
EVENTS_CAP = 400
PROMPTS_CAP = 300

# update_main 과 같은 기준 — 사람이 친 지시가 아닌 것
SKIP_PROMPT = ("<", "[SYSTEM", "Another Claude", "Caveat:", "[Request interrupted",
               "This session is being continued", "The user doesn")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
AGENT_TOOLS = {"Agent", "Task"}
CMD_TOOLS = {"Bash", "PowerShell"}
# 턴을 열지 않는 내장 명령(/model 등) — 나머지 슬래시 명령(스킬 등)은 지시로 센다
LOCAL_CMDS = {"clear", "model", "config", "cost", "status", "help", "exit", "quit", "resume", "effort", "login",
              "logout", "rename", "permissions", "memory", "doctor", "context", "usage", "theme", "vim", "ide",
              "mcp", "hooks", "agents", "add-dir", "compact", "terminal-setup", "fast", "privacy-settings",
              "statusline", "export", "bashes", "tasks", "artifacts", "output-style", "upgrade", "release-notes",
              "voice", "plugin", "feedback", "bug"}
CMD_RE = re.compile(r"<command-name>/?([^<]*)</command-name>")
ARGS_RE = re.compile(r"<command-args>([\s\S]*?)</command-args>")
NOTIFY_RE = re.compile(r"<tool-use-id>([^<]+)</tool-use-id>[\s\S]{0,800}?<status>(\w+)</status>")
FAMILY_RE = re.compile(r"(opus|sonnet|haiku|fable|mythos)", re.I)


# ── 작은 도구 ─────────────────────────────────────────────

def _iter_jsonl(path):
    try:
        with open(path, "rb") as f:
            for raw in f:
                try:
                    yield json.loads(raw)
                except Exception:
                    continue
    except OSError:
        return


def _ts(ts):
    """ISO 시각 → epoch 초(못 읽으면 None)."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _hm(ts):
    t = _ts(ts)
    return datetime.fromtimestamp(t, KST).strftime("%H:%M") if t is not None else ""


def _one_line(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _first_line(s, n):
    for line in str(s or "").splitlines():
        if line.strip():
            return _one_line(line, n)
    return ""


def _sig(path):
    try:
        st = os.stat(path)
        return [st.st_size, int(st.st_mtime_ns)]
    except OSError:
        return None


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def _safe(sid):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(sid or ""))


# ── 컨텍스트 % ────────────────────────────────────────────

_SETTINGS = {}


def settings_model(cwd=None, home=None):
    """Claude Code 설정의 model 값 — 프로젝트 local > 프로젝트 > 사용자 순. 없으면 ''."""
    home = home or os.path.expanduser("~")
    paths = []
    if cwd:
        paths += [os.path.join(cwd, ".claude", "settings.local.json"), os.path.join(cwd, ".claude", "settings.json")]
    paths += [os.path.join(home, ".claude", "settings.local.json"), os.path.join(home, ".claude", "settings.json")]
    for p in paths:
        sig = _sig(p)
        if not sig:
            continue
        got = _SETTINGS.get(p)
        if not got or got[0] != sig:
            d = _load(p)
            got = (sig, str(d.get("model") or "") if isinstance(d, dict) else "")
            _SETTINGS[p] = got
        if got[1]:
            return got[1]
    return ""


def ctx_window(model, used=0, hint=""):
    """컨텍스트 창 크기. 모델 id 에 [1m] 이 있거나, 설정 model(hint)이 [1m] 이고 같은 계열이거나,
    이미 200k 를 넘게 썼으면 1M. 아니면 200k."""
    m = str(model or "")
    if "[1m]" in m.lower():
        return WIN_1M
    h = str(hint or "")
    if "[1m]" in h.lower():
        fam = FAMILY_RE.search(h)
        if not fam or not m or fam.group(1).lower() in m.lower():
            return WIN_1M
    return WIN_1M if (used or 0) > WIN_200K else WIN_200K


def _usage_total(u):
    return int((u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
               + (u.get("cache_read_input_tokens") or 0))


def _tail_lines(path, cap):
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        start = max(0, size - cap)
        f.seek(start)
        data = f.read()
    lines = data.split(b"\n")
    if start > 0:
        lines = lines[1:]
    return lines, start == 0


_CWD_RE = re.compile(rb'"cwd":\s*"((?:[^"\\]|\\.)*)"')
_BRANCH_RE = re.compile(rb'"gitBranch":\s*"((?:[^"\\]|\\.)*)"')
_SIDE_RE = re.compile(rb'"isSidechain":\s*true')
_ASST_RE = re.compile(rb'"type":\s*"assistant"')


def _jstr(b):
    try:
        return json.loads(b'"' + b + b'"')
    except Exception:
        return b.decode("utf-8", "replace")


def claude_tail(path):
    """대화 기록 끝에서 마지막 메인 응답의 usage 합 · 모델 · 시각, 마지막 cwd · gitBranch."""
    out = {}
    for cap in (TAIL, 8 * TAIL):
        try:
            lines, whole = _tail_lines(path, cap)
        except OSError:
            return out
        for raw in reversed(lines):
            need_use, need_loc = "used" not in out, "cwd" not in out
            if not (need_use or need_loc):
                break
            if not raw.strip() or _SIDE_RE.search(raw):
                continue
            if need_loc:
                m = _CWD_RE.search(raw)
                if m and m.group(1):
                    out["cwd"] = _jstr(m.group(1))
                    b = _BRANCH_RE.search(raw)
                    out["branch"] = _jstr(b.group(1)) if b else ""
            if need_use and b'"usage"' in raw and _ASST_RE.search(raw):
                try:
                    d = json.loads(raw)
                except Exception:
                    continue
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message") or {}
                used = _usage_total(msg.get("usage") or {})
                if used > 0 and msg.get("model") != "<synthetic>":
                    out.update(used=used, model=msg.get("model") or "", ts=d.get("timestamp"))
        if "used" in out or whole:
            break
    return out


def ctx_fields(used, model, cwd=None, home=None):
    if not used:
        return {}
    win = ctx_window(model, used, settings_model(cwd, home))
    return {"ctx": int(round(used * 100.0 / win)), "ctx_tokens": int(used), "ctx_window": win}


def claude_ctx(tr, cwd=None, home=None):
    """board · map 이 쓰는 컨텍스트 % · cwd · 브랜치(모르는 값은 뺀다)."""
    if not tr or not os.path.exists(tr):
        return {}
    t = claude_tail(tr)
    out = {}
    if t.get("cwd"):
        out["cwd"] = t["cwd"]
    if t.get("branch") and t["branch"] != "HEAD":
        out["branch"] = t["branch"]
    out.update(ctx_fields(t.get("used"), t.get("model"), t.get("cwd") or cwd, home))
    return out


def codex_ctx(path):
    """Codex rollout 의 마지막 token_count — last_token_usage.input_tokens(캐시분 포함) / model_context_window."""
    if not path or not os.path.exists(path):
        return {}
    for cap in (TAIL, 8 * TAIL):
        try:
            lines, whole = _tail_lines(path, cap)
        except OSError:
            return {}
        for raw in reversed(lines):
            if b'"token_count"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except Exception:
                continue
            info = (d.get("payload") or {}).get("info") or {}
            last = info.get("last_token_usage") or {}
            used = int(last.get("input_tokens") or 0)
            win = int(info.get("model_context_window") or 0)
            if used and win:
                return {"ctx": int(round(used * 100.0 / win)), "ctx_tokens": used, "ctx_window": win}
        if whole:
            break
    return {}


# ── flow: 지시마다 한 덩어리 ─────────────────────────────

def _prompt_text(content):
    """사용자 줄에서 사람이 친 글. 도구 결과 줄이면 None."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return None


def _command_prompt(x):
    """`<command-name>/스킬</command-name>` 꼴 → "/스킬 인자". 내장 명령이면 ''."""
    m = CMD_RE.search(x)
    if not m:
        return ""
    name = m.group(1).strip()
    if not name or name.lower() in LOCAL_CMDS:
        return ""
    a = ARGS_RE.search(x)
    args = a.group(1).strip() if a else ""
    return ("/" + name + (" " + args if args else "")).strip()


def _tool_hint(name, inp):
    inp = inp if isinstance(inp, dict) else {}
    for k in ("file_path", "notebook_path", "path"):
        if inp.get(k):
            return os.path.basename(str(inp[k]).rstrip("/")) or str(inp[k])
    if name in CMD_TOOLS:
        return _one_line(inp.get("description") or inp.get("command") or "", 50)
    if name in AGENT_TOOLS:
        return _one_line(inp.get("description") or inp.get("subagent_type") or "", 50)
    for k in ("pattern", "query", "url", "skill", "prompt"):
        if inp.get(k):
            return _one_line(inp[k], 50)
    return ""


def _new_prompt(idx, ts, said, perm):
    p = {"idx": idx, "ts": ts, "said": said, "last_ts": ts, "ended": None, "turn_ms": None,
         "out_tokens": 0, "_tok": {}, "files": [], "commands": 0, "tools": {}, "agents": [], "queued": [],
         "reply": ""}
    if perm:
        p["permission_mode"] = perm
    return p


def _close_tokens(p):
    if p is not None and p.get("_tok") is not None:
        p["out_tokens"] = int(sum(p["_tok"].values()))
        p["_tok"] = None


def parse_main(path):
    """메인 대화 기록 한 번 훑기 → 지시 목록 · 사건 줄 · 서브에이전트 시작 정보 · 마지막 usage."""
    prompts, events, agents = [], [], {}
    tool_ref = {}  # tool_use_id → (prompt 위치, 도구 이름, 사건 위치)
    cur = None
    perm, title, ai_title = "", "", ""
    last_use, loc = {}, {}

    def ev(ts, kind, label, **kw):
        e = {"ts": ts, "kind": kind, "label": label}
        if cur is not None:
            e["idx"] = cur["idx"]
        e.update(kw)
        events.append(e)
        return len(events) - 1

    def agent_end(tid, ts, status):
        a = agents.get(tid)
        if not a or a.get("ended_ts"):
            return
        a["ended_ts"], a["status"] = ts, status
        events.append({"ts": ts, "kind": "subagent_end", "label": _one_line(a.get("name") or a.get("type"), 60),
                       "idx": a["idx"], **({"err": True} if status not in ("completed", "done") else {})})

    for d in _iter_jsonl(path):
        t = d.get("type")
        ts = d.get("timestamp")
        if t == "permission-mode":
            perm = d.get("permissionMode") or perm
            continue
        if t == "custom-title":
            title = d.get("customTitle") or title
            continue
        if t == "agent-name":
            title = title or d.get("agentName") or ""
            continue
        if t == "ai-title":
            ai_title = d.get("aiTitle") or ai_title
            continue
        if d.get("isSidechain"):
            continue
        if d.get("cwd"):
            loc = {"cwd": d["cwd"], "branch": d.get("gitBranch") or ""}
        msg = d.get("message") or {}
        content = msg.get("content")

        if t == "attachment":
            a = d.get("attachment") or {}
            txt = a.get("prompt") if isinstance(a.get("prompt"), str) else ""
            if "<task-notification>" in txt:
                for m in NOTIFY_RE.finditer(txt):
                    agent_end(m.group(1), ts, m.group(2))
            elif a.get("type") == "queued_command" and txt.strip() and cur is not None:
                origin = (a.get("origin") or {}).get("kind", "human")
                if origin == "human" and not txt.lstrip().startswith("<"):
                    cur["queued"].append({"at": _hm(a.get("timestamp") or ts), "text": _one_line(txt, 200)})
            continue

        if t == "user" and not d.get("isMeta"):
            said = _prompt_text(content)
            if said is not None:
                if "<task-notification>" in said:
                    for m in NOTIFY_RE.finditer(said):
                        agent_end(m.group(1), ts, m.group(2))
                x = said.strip()
                if x.startswith("<") and "<command-name>" in x:
                    x = _command_prompt(x)
                if x and not x.startswith(SKIP_PROMPT) and not d.get("isCompactSummary"):
                    _close_tokens(cur)
                    if d.get("permissionMode"):
                        perm = d["permissionMode"]
                    cur = _new_prompt(len(prompts) + 1, ts, x, d.get("permissionMode") or "")
                    prompts.append(cur)
                    ev(ts, "prompt", _first_line(x, 60))
                    continue

        if t == "system" and cur is not None:
            st = d.get("subtype")
            if st == "turn_duration":
                cur["turn_ms"] = d.get("durationMs")
                cur["ended"] = ts
            elif st == "stop_hook_summary":
                cur["ended"] = cur["ended"] or ts
            continue

        if t == "assistant":
            u = msg.get("usage") or {}
            if u and msg.get("model") != "<synthetic>" and _usage_total(u) > 0:
                last_use = {"used": _usage_total(u), "model": msg.get("model") or "", "ts": ts}
            if cur is None:
                continue
            if ts:
                cur["last_ts"] = ts
            mid = msg.get("id")
            if mid and msg.get("model") != "<synthetic>" and cur["_tok"] is not None:
                cur["_tok"][mid] = max(cur["_tok"].get(mid, 0), int(u.get("output_tokens") or 0))
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict):
                    continue
                bt = b.get("type")
                if bt == "text" and b.get("text", "").strip():
                    cur["reply"] = b["text"]
                    ev(ts, "reply", _first_line(b["text"], 60))
                elif bt == "tool_use":
                    name = b.get("name") or "?"
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    tl = cur["tools"].setdefault(name, {"n": 0, "err": 0})
                    tl["n"] += 1
                    if name in EDIT_TOOLS:
                        fp = inp.get("file_path") or inp.get("notebook_path")
                        if fp and fp not in cur["files"]:
                            cur["files"].append(fp)
                    elif name in CMD_TOOLS:
                        cur["commands"] += 1
                    hint = _tool_hint(name, inp)
                    if name in AGENT_TOOLS:
                        agents[b.get("id")] = {
                            "id": b.get("id"), "idx": cur["idx"], "name": inp.get("description") or "",
                            "type": inp.get("subagent_type") or "", "model": inp.get("model") or "",
                            "started_ts": ts, "bg": bool(inp.get("run_in_background")),
                            "ended_ts": None, "status": "",
                        }
                        cur["agents"].append(b.get("id"))
                        ei = ev(ts, "subagent_start", _one_line(inp.get("description") or inp.get("subagent_type") or name, 60))
                    else:
                        ei = ev(ts, "tool", name + (" · " + hint if hint else ""))
                    tool_ref[b.get("id")] = (len(prompts) - 1, name, ei)
            continue

        if t == "user" and isinstance(content, list) and cur is not None:
            if ts:
                cur["last_ts"] = ts
            for b in content:
                if not isinstance(b, dict) or b.get("type") != "tool_result":
                    continue
                tid = b.get("tool_use_id")
                ref = tool_ref.get(tid)
                if ref and b.get("is_error"):
                    p = prompts[ref[0]]
                    p["tools"].setdefault(ref[1], {"n": 0, "err": 0})["err"] += 1
                    if 0 <= ref[2] < len(events):
                        events[ref[2]]["err"] = True
                if tid in agents:
                    r = b.get("content")
                    r = r if isinstance(r, str) else " ".join(
                        x.get("text", "") for x in (r or []) if isinstance(x, dict))
                    if "Async agent launched" in r or "launched successfully" in r:
                        continue
                    agent_end(tid, ts, "error" if b.get("is_error") else "completed")
    _close_tokens(cur)
    return {"prompts": prompts, "events": events, "agents": agents, "perm": perm,
            "title": title or ai_title, "last_use": last_use, "loc": loc}


def parse_subagent(path):
    """서브에이전트 기록 하나 — 처음 · 마지막 시각, 출력 토큰(message.id 마다 한 번), 도구별 수 · 에러, 모델."""
    first = last = None
    tok, tools, pend = {}, {}, {}
    model = ""
    for d in _iter_jsonl(path):
        ts = d.get("timestamp")
        if ts:
            first = first or ts
            last = ts
        msg = d.get("message") or {}
        content = msg.get("content")
        if d.get("type") == "assistant":
            u = msg.get("usage") or {}
            if msg.get("model") and msg.get("model") != "<synthetic>":
                model = msg["model"]
                if msg.get("id"):
                    tok[msg["id"]] = max(tok.get(msg["id"], 0), int(u.get("output_tokens") or 0))
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    name = b.get("name") or "?"
                    tools.setdefault(name, {"n": 0, "err": 0})["n"] += 1
                    pend[b.get("id")] = name
        elif d.get("type") == "user" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    name = pend.get(b.get("tool_use_id"))
                    if name:
                        tools[name]["err"] += 1
    return {"first": first, "last": last, "out_tokens": int(sum(tok.values())), "tools": tools, "model": model}


def _subagent_files(tr):
    """<세션>/subagents/*.meta.json → {toolUseId: (meta, jsonl 경로)}"""
    out = {}
    if not tr or not tr.endswith(".jsonl"):
        return out
    for mf in glob.glob(os.path.join(tr[:-6], "subagents", "*.meta.json")):
        meta = _load(mf)
        if isinstance(meta, dict) and meta.get("toolUseId"):
            out[meta["toolUseId"]] = (meta, mf[:-10] + ".jsonl")
    return out


def _parsed(tr, cache_dir, sid):
    """파싱 결과(캐시). 메인 · 서브에이전트 기록의 크기 · 시각이 같으면 다시 읽지 않는다."""
    subs = _subagent_files(tr)
    sig = {"main": _sig(tr), "subs": sorted([k, _sig(v[1]), bool(v[0].get("finished"))] for k, v in subs.items())}
    cpath = os.path.join(cache_dir, _safe(sid) + ".flow.json") if cache_dir else ""
    if cpath:
        c = _load(cpath)
        if isinstance(c, dict) and c.get("v") == FLOW_V and c.get("sig") == sig:
            return c["data"]
    data = parse_main(tr)
    sub_stats = {}
    for tid, (meta, jl) in subs.items():
        st = parse_subagent(jl) if os.path.exists(jl) else {}
        st["finished"] = bool(meta.get("finished"))
        st["meta_type"] = meta.get("agentType") or ""
        st["meta_desc"] = meta.get("description") or ""
        st["agent_id"] = os.path.basename(jl)[:-6].replace("agent-", "", 1)
        sm = _sig(jl)
        st["mtime"] = sm[1] / 1e9 if sm else None
        sub_stats[tid] = st
    data["prompts"] = data["prompts"][-PROMPTS_CAP:]
    keep = {a for p in data["prompts"] for a in p["agents"]}
    data["agents"] = {k: v for k, v in data["agents"].items() if k in keep}
    data["subs"] = {k: v for k, v in sub_stats.items() if k in keep}
    data["events"] = data["events"][-EVENTS_CAP:]
    if cpath:
        _save(cpath, {"v": FLOW_V, "sig": sig, "data": data})
    return data


def _dur(a, b):
    ta, tb = _ts(a), _ts(b)
    return max(0, int(round(tb - ta))) if ta is not None and tb is not None else 0


def build_flow(tr, cache_dir=None, sid="", live="", alive=False, limit=30, now=None, home=None, cwd=None):
    """flow 명령의 JSON(dict). live: 세션 상태(busy · waiting · idle · ''), alive: 세션이 떠 있나."""
    now = time.time() if now is None else now
    if not tr or not os.path.exists(tr):
        return {"error": "no-transcript", "session": sid}
    data = _parsed(tr, cache_dir, sid or os.path.basename(tr)[:-6])
    prompts = data["prompts"]
    mtime = os.path.getmtime(tr)
    out_prompts = []
    for i, p in enumerate(prompts):
        newest = i == len(prompts) - 1
        working = False
        if newest and alive and not p.get("ended"):
            if live in ("busy", "waiting", "working", "asking"):
                working = True
            elif live in ("", None) and now - mtime < RUNNING_SEC:
                working = True
        if working:
            duration = max(0, int(round(now - (_ts(p["ts"]) or now))))
        elif p.get("turn_ms"):
            duration = int(round(p["turn_ms"] / 1000.0))
        else:
            duration = _dur(p["ts"], p.get("ended") or p.get("last_ts"))
        subs = []
        for aid in p["agents"]:
            a = data["agents"].get(aid) or {}
            st = data["subs"].get(aid) or {}
            done = bool(a.get("ended_ts") or st.get("finished"))
            sworking = not done and alive
            start = st.get("first") or a.get("started_ts")
            # 서브에이전트 자기 기록의 마지막 시각이 실제로 일한 끝(백그라운드는 알림이 늦게 온다)
            end = st.get("last") or a.get("ended_ts")
            item = {
                "id": aid, "agent_id": st.get("agent_id") or "",
                "name": a.get("name") or st.get("meta_desc") or "",
                "type": a.get("type") or st.get("meta_type") or "",
                "model": st.get("model") or a.get("model") or "",
                "started_ts": start,
                "duration_s": (max(0, int(round(now - (_ts(start) or now)))) if sworking else _dur(start, end)),
                "out_tokens": int(st.get("out_tokens") or 0),
                "tools": st.get("tools") or {},
                "state": "working" if sworking else "done",
            }
            if a.get("bg"):
                item["bg"] = True
            if a.get("status") and a["status"] not in ("completed", "done"):
                item["status"] = a["status"]
            if sworking and st.get("mtime"):
                item["quiet_mins"] = int(max(0, now - st["mtime"]) // 60)
            subs.append(item)
        files = p.get("files") or []
        item = {
            "idx": p["idx"], "at": _hm(p["ts"]), "started_ts": p["ts"], "duration_s": duration,
            "state": "working" if working else "done",
            "said": _first_line(p["said"], 120),
            "out_tokens": int(p.get("out_tokens") or 0),
            "files": {"n": len(files), "names": [os.path.basename(f) for f in files[:8]]},
            "commands": int(p.get("commands") or 0),
            "tools": p.get("tools") or {},
            "subagents": subs,
            "queued": p.get("queued") or [],
            "reply": _first_line(p.get("reply") or "", 120),
        }
        if p.get("permission_mode"):
            item["permission_mode"] = p["permission_mode"]
        out_prompts.append(item)
    out_prompts.reverse()
    status = "working" if out_prompts and out_prompts[0]["state"] == "working" else ("idle" if alive else "ended")
    lu = data.get("last_use") or {}
    loc = data.get("loc") or {}
    used = lu.get("used")
    model = lu.get("model") or ""
    res = {
        "session": sid, "name": data.get("title") or "", "status": status,
        "permission_mode": data.get("perm") or "",
        "model": model,
        "cwd": loc.get("cwd") or cwd or "",
        "total_prompts": len(prompts),
        "prompts": out_prompts[: max(0, int(limit))] if limit is not None else out_prompts,
        "events": data.get("events") or [],
        "built": datetime.now(KST).strftime("%H:%M:%S"),
    }
    if loc.get("branch") and loc["branch"] != "HEAD":
        res["branch"] = loc["branch"]
    res.update(ctx_fields(used, model, loc.get("cwd") or cwd, home))
    return res
