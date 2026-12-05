#!/usr/bin/env python3
"""where was i — Rex 맛보기 글자 화면. pmap.py 출력만 읽고 5초마다 다시 그린다."""
import json
import os
import subprocess
import sys
import time
import unicodedata

PMAP = os.path.expanduser("~/.where-was-i/pmap.py")
B, D, BL, G, Y, R, X = "\033[1m", "\033[2m", "\033[34m", "\033[32m", "\033[33m", "\033[31m", "\033[0m"
MARK = {"working": G + "●" + X, "busy": G + "●" + X, "blocked": Y + "◆" + X, "idle": D + "○" + X, "done": D + "✓" + X}


USAGE = {"rows": [], "at": 0}
NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "agy", "opencodego": "OpenCode"}
WIN = {300: "5시간", 10080: "주", 43200: "월"}


def usage_loop():
    while True:
        try:
            out = subprocess.run([sys.executable, os.path.expanduser("~/.where-was-i/usage.py")],
                                 capture_output=True, text=True, timeout=60).stdout
            USAGE["rows"], USAGE["at"] = json.loads(out), time.time()
        except Exception:
            pass
        time.sleep(60)


def bar(pct, n=10):
    pct = max(0, min(100, pct or 0))
    full = round(pct / 100 * n)
    col = R if pct >= 90 else Y if pct >= 70 else G
    return col + "█" * full + X + D + "░" * (n - full) + X + f" {pct:>3.0f}%"


def usage_lines():
    if not USAGE["rows"]:
        return [D + "  사용량 읽는 중…" + X]
    out = []
    for r in USAGE["rows"]:
        u = r.get("usage") or {}
        name = NAMES.get(r.get("provider"), r.get("provider"))
        for k in ("primary", "secondary"):
            wdw = u.get(k)
            if wdw:
                label = WIN.get(wdw.get("windowMinutes"), "")
                out.append(f"  {name:<9}{D}{label}{X}" + " " * (6 - w(label)) + bar(wdw.get("usedPercent")))
                name = ""
    return out


def ago(ts):
    m = int((time.time() - (ts or 0)) / 60)
    return f"{m}분 전" if m < 60 else f"{m // 60}시간 전" if m < 1440 else f"{m // 1440}일 전"


def run(*a):
    try:
        return json.loads(subprocess.run([sys.executable, PMAP, *a], capture_output=True, text=True, timeout=20).stdout)
    except Exception:
        return None


def w(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def cut(s, n):
    s = (s or "").replace("\n", " ")
    out = ""
    for c in s:
        if w(out + c) > n - 1:
            return out + "…"
        out += c
    return out


MAPS = {"sessions": [], "maps": {}, "where": {}}
UI = {"sel": None, "idx": 0, "open": False}


def rexj(*a):
    try:
        return json.loads(subprocess.run(["rex", *a, "--json"] if a[0] != "block" or a[1] != "call" else ["rex", *a],
                                         capture_output=True, text=True, timeout=5).stdout)
    except Exception:
        return None


def rex_blocks():
    """Rex 칸마다 그 안에서 도는 프로세스 PID → (Rex 세션, 칸)."""
    out = {}
    for rs in (rexj("ls") or {}).get("sessions", []):
        for b in (rexj("block", "ls", "-s", rs["session_id"]) or {}).get("blocks", []):
            if not b.get("flavor", "").endswith("terminal.shell") or b.get("placement") != "placed":
                continue
            pr = rexj("block", "call", "-b", b["block_id"], "process") or {}
            for p in [pr.get("foreground") or {}] + (pr.get("ancestors") or []):
                if p.get("pid"):
                    out[p["pid"]] = (rs["session_id"], b["block_id"])
    return out


def session_pid(sid):
    try:
        with open(os.path.expanduser(f"~/.cache/where-was-i/hooks/sessions/{sid}.json")) as f:
            return json.load(f).get("pid")
    except Exception:
        return None


def jump(sid):
    loc = MAPS["where"].get(sid)
    if not loc:
        UI["msg"] = "이 세션은 Rex 칸에서 찾지 못했습니다(herdr 등 다른 곳에서 열린 세션)"
        return
    rs, blk = loc
    r = subprocess.run(["rex", "focus", "-s", rs, blk], capture_output=True, text=True, timeout=5)
    subprocess.run(["rex", "do", "session.select", f"session_id={rs}"], capture_output=True, text=True, timeout=5)
    UI["msg"] = "이동했습니다" if r.returncode == 0 else "이동 실패 · " + (r.stderr.strip()[:80])


def maps_loop():
    while True:
        sessions = run("list") or []
        sessions.sort(key=lambda s: -(s.get("updated") or 0))
        maps = {}
        for s in sessions[:8]:
            if s["session"] == UI["sel"] or s.get("status") != "idle" or time.time() - (s.get("updated") or 0) < 3600:
                m = run("map", "--session", s["session"])
                if m and not m.get("error"):
                    maps[s["session"]] = m
        pids = rex_blocks()
        where = {}
        for s in sessions[:10]:
            pid = session_pid(s["session"])
            if pid in pids:
                where[s["session"]] = pids[pid]
        MAPS["sessions"], MAPS["maps"], MAPS["where"] = sessions, maps, where
        time.sleep(5)


def pad(s, n):
    vis = len(__import__("re").sub(r"\033\[[0-9;]*m", "", s))
    plain = __import__("re").sub(r"\033\[[0-9;]*m", "", s)
    return s + " " * max(0, n - w(plain))


def card(head, right, rows, cols, color):
    inner = cols - 4
    top_l = f"{color}┌ {X}{head} "
    top_r = f" {D}{right}{X} {color}┐{X}" if right else f"{color}┐{X}"
    import re
    strip = lambda t: re.sub(r"\033\[[0-9;]*m", "", t)
    fill = cols - w(strip(top_l)) - w(strip(top_r))
    out = [top_l + color + "─" * max(1, fill) + X + top_r]
    for k, v in rows:
        body = f"{D}{k}{X}  " + cut(v, inner - w(k) - 2)
        out.append(f"{color}│{X} " + pad(body, inner) + f" {color}│{X}")
    out.append(color + "└" + "─" * (cols - 2) + "┘" + X)
    return out


def mins_since(ts):
    try:
        from datetime import datetime, timezone
        t = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        m = int((time.time() - t) / 60)
        return f"{m}분째" if m < 60 else f"{m // 60}시간 {m % 60}분째"
    except Exception:
        return ""


def clean(t):
    import re
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t or "")
    return t.replace("\n", " ").strip()


def detail(sid, m, cols):
    sess = next((x for x in MAPS["sessions"] if x["session"] == sid), {})
    out = [D + "═" * cols + X, f"{BL}{B}▼ {sess.get('name') or sid}{X} {D}{m.get('cwd', '') if m else ''}{X}"]
    if sid in MAPS["where"]:
        out.append(f"  {BL}[ ↗ 이 세션 칸으로 가기 ]{X}  {D}클릭 · g 키 · 줄 더블클릭{X}")
        UI["jump_row"] = "pending"
    else:
        out.append(f"  {D}Rex 밖(herdr 등)에서 열린 세션이라 이동할 칸이 없습니다{X}")
    if not m:
        return out + [D + "  읽는 중…" + X, ""]
    meta = f"시작 {m.get('started')} · {m.get('days')}일째 · 서브에이전트 {m.get('helpers')}"
    out.append("  " + D + meta + X)
    for n in m.get("now") or []:
        out.append(f"  {G}지금{X}  " + cut(f"{n.get('name')} — {n.get('now')}", cols - 8))
    if m.get("ahead"):
        out.append(f"  {BL}다음{X}  " + cut(str(m["ahead"]), cols - 8))
    if m.get("last_words"):
        out.append(f"  {D}마지막 말 {m.get('last_words_at', '')}{X}  " + cut(m["last_words"], cols - 20))
    out.append("")
    out.append(f"{B}지나온 길{X}  {D}최근 것부터{X}")
    shown = 0
    for ph in reversed(m.get("phases") or []):
        out.append(f" {MARK.get(ph.get('state'), '·')} {B}{ph.get('name')}{X} {D}{ph.get('done')}/{ph.get('total')} · {ph.get('date', '')}{X}"
                   + (f"  {D}{cut(ph.get('goal'), cols - 30)}{X}" if ph.get("goal") else ""))
        for c in reversed(ph.get("cards") or []):
            if shown >= 8:
                break
            shown += 1
            who = ", ".join(h.get("name") or h.get("kind") or "" for h in c.get("helpers") or [] if not c.get("direct"))
            out.append(f"   {MARK.get(c.get('state'), '·')} " + cut(clean(c.get("title")), cols - 22)
                       + f"  {D}{c.get('time', '')}{X}")
            sub = []
            if who:
                sub.append(f"맡김 {who}")
            if c.get("state") != "done" and c.get("now_text"):
                sub.append("지금 " + c["now_text"])
            elif c.get("done_text"):
                sub.append("한 일 " + clean(c["done_text"]))
            steps = len(c.get("cells") or [])
            if steps:
                sub.append(f"단계 {steps}")
            if sub:
                out.append("     " + D + cut(" · ".join(sub), cols - 6) + X)
        if shown >= 8:
            break
    out.append("")
    return out


def draw(sid):
    cols = os.get_terminal_size().columns - 1
    lines = [f"{B}where was i{X}", D + "─" * cols + X, f"{B}사용량{X}"]
    lines += usage_lines()
    lines.append(D + "─" * cols + X)
    sessions, maps = MAPS["sessions"], MAPS["maps"]
    if not sessions:
        lines.append(D + "  세션 읽는 중…" + X)
    groups = {"blocked": [], "busy": [], "idle": []}
    for s in sessions[:10]:
        m = maps.get(s["session"]) or {}
        st = "blocked" if (m.get("status") == "blocked" or s.get("status") == "blocked" or m.get("asked")) \
            else "busy" if (s.get("status") == "busy" or m.get("status") == "working") else "idle"
        groups[st].append((s, m))
    order = [x for k in ("blocked", "busy", "idle") for x in groups[k]]
    UI["order"] = [x[0]["session"] for x in order]
    if UI["sel"] in UI["order"]:
        UI["idx"] = UI["order"].index(UI["sel"])
    elif UI["order"]:
        UI["idx"] = min(UI["idx"], len(UI["order"]) - 1)
        UI["sel"] = UI["order"][UI["idx"]]
    UI["hit"] = {}
    titles = {"blocked": (Y, "기다리는 중"), "busy": (G, "작업 중"), "idle": (D, "쉬는 중")}
    for key in ("blocked", "busy", "idle"):
        items = groups[key]
        if not items:
            continue
        col, title = titles[key]
        lines.append(f"{col}{B}{title}{X} {D}{len(items)}{X}")
        for s, m in items:
            start = len(lines)
            name = cut(s.get("name") or "-", max(8, cols - 30))
            agent = s.get("agent") or "claude"
            here = f" {BL}◀ 여기{X}" if s["session"] == sid else ""
            if s["session"] in MAPS["where"] and s["session"] != sid:
                here += f" {BL}↗{X}"
            picked = s["session"] == UI["sel"]
            cur = f"{BL}{B}▶{X}" if picked else " "
            if key == "idle":
                said = m.get("last_words") or ""
                lines.append(f"{cur}{D}○{X} {B if picked else ''}{name}{X if picked else ''}{here} {D}· {agent} · {ago(s.get('updated'))}{X}")
                if said:
                    lines.append("   " + D + cut("마지막 말 · " + said, cols - 3) + X)
                UI["hit"].update({i: s["session"] for i in range(start, len(lines))})
                continue
            cards = [c for ph in (m.get("phases") or []) for c in (ph.get("cards") or [])]
            last = cards[-1] if cards else {}
            rows = []
            if m.get("asked"):
                rows.append(("질문", str(m["asked"])))
            if last.get("title"):
                rows.append(("지시", last["title"]))
            for n in m.get("now") or []:
                if n.get("name") == "세션이 직접":
                    rows.append(("지금", n.get("now") or ""))
                else:
                    rows.append(("맡김", f"{n.get('name')} · {n.get('now')}"))
            if m.get("ahead"):
                rows.append(("다음", str(m["ahead"])))
            if not rows:
                rows.append(("지금", "-"))
            head = f"{cur}{col}{'◆' if key == 'blocked' else '●'}{X} {B}{name}{X}{here} {D}{agent}{X}"
            lines += card(head, mins_since(last.get("start_ts", "")), rows, cols, col)
            UI["hit"].update({i: s["session"] for i in range(start, len(lines))})
        lines.append("")
    UI["jump_row"] = None
    if UI["open"] and UI["sel"]:
        base = len(lines)
        lines += detail(UI["sel"], maps.get(UI["sel"]), cols)
        if UI["jump_row"] == "pending":
            UI["jump_row"] = base + 2
    if UI.get("msg"):
        lines.append(f"{Y}{UI['msg']}{X}")
    lines.append(D + "클릭 · ↑↓ 고르기 · 다시 클릭 · Enter 펼치기/접기 · ↗ 더블클릭 · g 그 칸으로 가기 · " + "맛보기 · 5초마다 새로 그림 · 사용량 1분마다 · Ctrl-C 로 닫기" + X)
    sys.stdout.write("\033[H\033[2J" + "\n".join(lines) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    sid = sys.argv[1] if len(sys.argv) > 1 else ""
    UI["sel"] = sid or None
    import threading
    threading.Thread(target=usage_loop, daemon=True).start()
    threading.Thread(target=maps_loop, daemon=True).start()
    import select, termios, tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    sys.stdout.write("\033[?25l\033[?1000h\033[?1006h")
    try:
        while True:
            draw(sid)
            r, _, _ = select.select([sys.stdin], [], [], 2)
            if not r:
                continue
            k = os.read(fd, 256).decode(errors="ignore")
            order = UI.get("order") or []
            import re
            ev = re.findall(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])", k)
            if ev:
                for b, _x, y, kind in ev:
                    b, y = int(b), int(y)
                    if b == 64 and order:
                        UI["idx"] = max(0, UI["idx"] - 1)
                    elif b == 65 and order:
                        UI["idx"] = min(len(order) - 1, UI["idx"] + 1)
                    elif b == 0 and kind == "M":
                        UI["msg"] = ""
                        hit = UI["hit"].get(y - 1)
                        now_t = time.time()
                        if UI.get("jump_row") is not None and y - 1 == UI["jump_row"]:
                            jump(UI["sel"])
                        elif hit and hit == UI.get("last_hit") and now_t - UI.get("last_t", 0) < 0.4:
                            UI["open"] = True
                            jump(hit)
                        if hit:
                            UI["last_hit"], UI["last_t"] = hit, now_t
                        if hit and not (hit == UI.get("last_hit") and UI.get("msg")):
                            UI["open"] = (not UI["open"]) if hit == UI["sel"] else True
                            UI["idx"] = order.index(hit)
                if order:
                    UI["sel"] = order[UI["idx"]]
                continue
            if k in ("\x1b[A", "k") and order:
                UI["idx"] = max(0, UI["idx"] - 1)
            elif k in ("\x1b[B", "j") and order:
                UI["idx"] = min(len(order) - 1, UI["idx"] + 1)
            elif k in ("\r", "\n", " "):
                UI["open"] = not UI["open"]
            elif k == "g" and UI["sel"]:
                jump(UI["sel"])
            elif k == "q":
                break
            if order:
                UI["sel"] = order[UI["idx"]]
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\033[?1000l\033[?1006l\033[?25h")
