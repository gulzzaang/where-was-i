#!/usr/bin/env python3
"""where was i — Claude 서브에이전트 진행 보기. 세션이 띄운 서브에이전트의 기록을 사람이 읽을 수 있게 보여 준다.

패널의 서브에이전트 카드 「탭으로 보기」가 herdr 탭에서 띄운다. 세션의 `subagents/agent-*.jsonl` · `.meta.json` 만
읽는다(토큰 0, 인터넷 0, 고치는 일 없음). --agent 를 주면 그 서브에이전트 하나만, 없으면 세션의 서브에이전트 전부.

  python3 watch.py --session-dir ~/.claude/projects/<프로젝트>/<세션 id> [--agent <서브에이전트 id>] [--title <이름>]
"""
import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime

import pmap

BOLD, DIM, BLUE, GREEN, RED, RESET = "\033[1m", "\033[2m", "\033[34m", "\033[32m", "\033[31m", "\033[0m"
STALL_SECONDS = 30 * 60
CLI_LABELS = {"agy": "agy", "opencode": "OpenCode", "codex": "Codex"}
LABELS = {
    "Read": "읽기", "Edit": "고침", "Write": "새로 씀", "Bash": "명령", "Grep": "찾기", "Glob": "찾기",
    "Agent": "서브에이전트", "Skill": "스킬", "WebFetch": "웹", "WebSearch": "웹 찾기", "ToolSearch": "도구 찾기",
    "TaskCreate": "할 일", "TaskUpdate": "할 일", "advisor": "조언", "Monitor": "지켜보기",
}


def parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def describe(name, inp):
    inp = inp or {}
    if name == "Bash":
        desc = inp.get("description") or ""
        cmd = str(inp.get("command", "")).replace("\n", " ")
        return f"{desc} — {cmd}" if desc else cmd
    for key in ("file_path", "path", "pattern", "url", "query", "skill", "description"):
        if inp.get(key):
            val = str(inp[key])
            if key in ("file_path", "path"):
                parts = val.split("/")
                val = "/".join(parts[-3:]) if len(parts) > 3 else val
            return val
    return ""


class Agent:
    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.partial = ""
        self.first_ts = None
        self.last_ts = None
        self.pending = {}  # tool_use id -> (label, detail, ts)
        self.actions = []
        self.tools = 0
        self.last_text = ""
        self.tokens = 0
        self.meta = {}

    def refresh(self):
        try:
            with open(self.path[:-6] + ".meta.json", encoding="utf-8") as f:
                self.meta = json.load(f)
        except (OSError, ValueError):
            pass
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return
        if size == self.offset:
            return
        with open(self.path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self.offset)
            chunk = f.read()
            self.offset = f.tell()
        lines = (self.partial + chunk).split("\n")
        self.partial = lines.pop()
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            kind = d.get("type")
            if kind not in ("assistant", "user"):
                continue
            ts = parse_ts(d.get("timestamp", "")) or self.last_ts
            if ts:
                self.first_ts = self.first_ts or ts
                self.last_ts = ts
            msg = d.get("message") or {}
            if kind == "assistant":
                usage = msg.get("usage") or {}
                self.tokens += int(usage.get("output_tokens") or 0)
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for part in content:
                ptype = part.get("type")
                if kind == "assistant" and ptype == "tool_use":
                    name = part.get("name", "?")
                    label = LABELS.get(name, name.replace("mcp__", ""))
                    self.pending[part.get("id")] = (label, describe(name, part.get("input")), ts or time.time())
                elif kind == "assistant" and ptype == "text" and part.get("text", "").strip():
                    self.last_text = part["text"].strip().replace("\n", " ")
                elif kind == "user" and ptype == "tool_result":
                    got = self.pending.pop(part.get("tool_use_id"), None)
                    if got:
                        self.tools += 1
                        self.actions.append(got[:2])
                        self.actions = self.actions[-30:]

    @property
    def finished(self):
        return bool(self.meta.get("finished"))

    @property
    def stalled(self):
        # 끝 표시 없이 30분 넘게 기록이 없으면 끊긴 것으로 본다(세션이 꺼졌거나 멈춘 서브에이전트)
        try:
            return not self.finished and time.time() - os.path.getmtime(self.path) > STALL_SECONDS
        except OSError:
            return True


def clip(text, width):
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def minutes(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600}시간 {sec % 3600 // 60}분" if sec >= 3600 else f"{sec // 60}분 {sec % 60}초"


def render(title, agents, show_done, one=False):
    size = os.get_terminal_size() if sys.stdout.isatty() else os.terminal_size((100, 40))
    w = max(40, size.columns) - 2
    now = time.time()
    running = [a for a in agents if not a.finished and not a.stalled]
    done = sorted([a for a in agents if a.finished or a.stalled], key=lambda a: a.last_ts or 0, reverse=True)
    # 하나만 볼 때는 끝났어도 한 일 목록 · 마지막 말까지 보여 준다
    shown = agents if one else running
    out = [f"{BOLD}서브에이전트 진행 — {title}{RESET}   {BLUE}일하는 중 {len(running)}{RESET} · {GREEN}끝남 {len(done)}{RESET}", ""]
    if not shown:
        out.append(f"{DIM}지금 일하는 서브에이전트가 없습니다. 새로 띄우면 여기에 저절로 보입니다.{RESET}" if not one
                   else f"{DIM}이 서브에이전트의 기록을 기다리는 중입니다.{RESET}")
        out.append("")
    room = max(4, (size.lines - 8 - (0 if one else min(show_done, len(done)))) // max(1, len(shown)) - 5)
    for a in sorted(shown, key=lambda a: a.first_ts or 0):
        m = a.meta
        ended = a.finished or a.stalled
        mark = (f"{GREEN}[끝]{RESET}" if a.finished else f"{RED}[끊김]{RESET}") if ended else f"{BLUE}[일하는 중]{RESET}"
        head = f"{mark} {BOLD}{m.get('description', os.path.basename(a.path))}{RESET}"
        took = f"{minutes((a.last_ts or now) - (a.first_ts or now))} 걸림" if ended else f"{minutes(now - (a.first_ts or now))}째"
        sub = " · ".join(x for x in (m.get("agentType"), m.get("model") or m.get("pickedEffortModel"), took, f"도구 {a.tools}번") if x)
        out.append(clip(head, w + 20))
        out.append(f"  {DIM}{clip(sub, w - 2)}{RESET}")
        if ended:
            pass
        elif a.pending:
            for label, detail, ts in a.pending.values():
                out.append(clip(f"  {BLUE}지금{RESET} {label} {detail}  {DIM}({int(now - ts)}초째){RESET}", w + 18))
        else:
            out.append(f"  {DIM}지금 생각하거나 글을 쓰는 중{RESET}")
        if a.last_text:
            out.append(clip(f"  마지막 말: {a.last_text}", w))
        for label, detail in a.actions[-room:][::-1]:
            out.append(clip(f"    {label:<4} {detail}", w))
        out.append("")
    if done and not one:
        out.append(f"{BOLD}끝난 서브에이전트{RESET}")
        for a in done[:show_done]:
            when = datetime.fromtimestamp(a.last_ts).strftime("%m-%d %H:%M") if a.last_ts else ""
            took = minutes((a.last_ts or 0) - (a.first_ts or 0))
            mark = f"{GREEN}[끝]{RESET}" if a.finished else f"{RED}[끊김]{RESET}"
            out.append(clip(f"  {mark} {when} · {a.meta.get('description', '')} · {took} · 도구 {a.tools}번", w + 9))
    return "\n".join(out)


def render_cli(title, kind, mp):
    """직접 부른 CLI(agy · OpenCode · Codex)의 진행을 서브에이전트 보기와 같은 틀로 보여 준다."""
    size = os.get_terminal_size() if sys.stdout.isatty() else os.terminal_size((100, 40))
    w = max(40, size.columns) - 2
    label = CLI_LABELS.get(kind, kind)
    phases = mp.get("phases") or []
    phase = phases[-1] if phases else {}
    cards = phase.get("cards") or []
    model = phase.get("name") or label
    state = mp.get("status") or ""
    mark = f"{BLUE}[일하는 중]{RESET}" if state == "working" else f"{GREEN}[끝]{RESET}"
    out = [clip(f"{BOLD}{label} 진행 — {title or label}{RESET}   {mark}", w + 30), ""]
    first = parse_ts(mp.get("first_ts") or "")
    last = parse_ts(mp.get("last_ts") or "")
    if first:
        took = f"{minutes((last or time.time()) - first)} 걸림" if state != "working" \
            else f"{minutes(time.time() - first)}째"
    else:
        took = ""
    out.append(clip(f"  {DIM}{model}{' · ' + took if took else ''}{RESET}", w + 20))
    now = (mp.get("now") or [{}])[0].get("now") if mp.get("now") else ""
    if now:
        out.append(clip(f"  {BLUE}지금{RESET} {now}", w + 18))
    out.append(f"{BOLD}한 일{RESET}")
    lines = []
    for c in cards:
        for cell in c.get("cells") or []:
            when = cell[2] if len(cell) > 2 else ""
            lines.append((when, cell[0]))
    lines = lines[-30:]
    if not lines:
        out.append(f"  {DIM}아직 한 일이 없습니다.{RESET}")
    for when, what in lines:
        out.append(clip(f"    {when or '':>5}  {what}", w))
    last = mp.get("last_words") or (cards[-1].get("done_text") if cards else "")
    if last:
        out.append("")
        out.append(clip(f"{BOLD}마지막 말{RESET} {last}", w))
    return "\n".join(out)


def run_cli(args):
    """--cli agy|opencode|codex 한 번의 화면. 읽을 기록이 없으면 한 줄만 남기고 0 으로 끝난다."""
    title = args.title or ""
    try:
        while True:
            mp = None
            if args.cli == "agy":
                tr = pmap.agy_transcript_of(args.conv or "")
                if tr:
                    mp = pmap.build_antigravity_map(tr, True, sid=args.conv or "")
            elif args.cli == "opencode":
                dbp = args.db or pmap.OPENCODE_DB
                if args.session and os.path.exists(dbp):
                    mp = pmap.build_opencode_map(dbp, args.session, True)
            elif args.cli == "codex":
                if args.rollout and os.path.exists(args.rollout):
                    mp = pmap.build_codex_map(args.rollout, True)
            if not mp or not (mp.get("phases") or mp.get("turns")):
                sys.stdout.write("\033[H\033[2J" + f"{CLI_LABELS.get(args.cli, args.cli)} · {title} — 기록을 찾지 못했습니다\n")
                sys.stdout.flush()
                return
            sys.stdout.write("\033[H\033[2J" + render_cli(title, args.cli, mp) + "\n")
            sys.stdout.flush()
            if args.once:
                return
            time.sleep(args.every)
    except KeyboardInterrupt:
        pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--session-dir", help="서브에이전트 보기: 세션 폴더")
    p.add_argument("--title")
    p.add_argument("--every", type=float, default=None, help="다시 그리는 간격(초). 서브에이전트 3, --cli 2")
    p.add_argument("--show-done", type=int, default=6)
    p.add_argument("--agent", help="이 서브에이전트 하나만 본다(agent-<id>.jsonl 의 id)")
    p.add_argument("--once", action="store_true", help="한 번만 그리고 끝낸다(테스트용)")
    p.add_argument("--cli", choices=["agy", "opencode", "codex"], help="직접 부른 CLI 진행 보기")
    p.add_argument("--conv", help="agy 대화 id(--cli agy)")
    p.add_argument("--session", help="OpenCode 세션 id(--cli opencode)")
    p.add_argument("--db", help="OpenCode DB 경로(--cli opencode)")
    p.add_argument("--rollout", help="Codex rollout 파일(--cli codex)")
    args = p.parse_args()
    if args.cli:
        args.every = 2.0 if args.every is None else args.every
        return run_cli(args)
    if not args.session_dir:
        p.error("--session-dir 또는 --cli 가 필요합니다")
    if args.every is None:
        args.every = 3.0
    sub = os.path.join(os.path.expanduser(args.session_dir), "subagents")
    title = args.title or os.path.basename(args.session_dir.rstrip("/"))[:8]
    agents = {}
    try:
        while True:
            pattern = f"agent-{args.agent}.jsonl" if args.agent else "agent-*.jsonl"
            for path in glob.glob(os.path.join(sub, pattern)):
                if path not in agents:
                    agents[path] = Agent(path)
            for a in agents.values():
                # 끝난 서브에이전트는 처음 한 번만 다 읽는다
                if not ((a.finished or a.stalled) and a.offset):
                    a.refresh()
            sys.stdout.write("\033[H\033[2J" + render(title, list(agents.values()), args.show_done, one=bool(args.agent)) + "\n")
            sys.stdout.flush()
            if args.once:
                break
            time.sleep(args.every)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
