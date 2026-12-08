#!/usr/bin/env python3
"""where was i — Rex 오른쪽 터미널 패널.

그리기(render)와 입력 처리(handle_key · handle_mouse)는 순수 함수다.
프로세스(pmap · usage · rex)를 부르는 일은 아래쪽 바깥 함수(main · maps_loop · jump)에만 둔다.
"""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import unicodedata

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PMAP = os.path.join(REPO, "pmap.py")
USAGE_PY = os.path.join(REPO, "usage.py")

B, D, BL, G, Y, R, X = "\033[1m", "\033[2m", "\033[34m", "\033[32m", "\033[33m", "\033[31m", "\033[0m"
MARK = {"working": G + "●" + X, "busy": G + "●" + X, "blocked": Y + "◆" + X, "idle": D + "○" + X, "done": D + "✓" + X}

NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "agy", "opencodego": "OpenCode"}
EXTERNAL_KINDS = {"Codex", "Antigravity", "OpenCode", "Copilot", "Relay"}
WIN = {300: "5시간", 10080: "주", 43200: "월"}

HELP = "클릭 고르기 · 더블클릭 그 칸으로 · 휠 스크롤 · f 따라가기 · q 닫기"
NO_REX_MSG = "이 세션은 Rex 칸에서 찾지 못했습니다(herdr 등 다른 곳에서 열린 세션)"
ANSI_RE = re.compile(r"\033\[[0-9;]*[A-Za-z]")


# ── 폭 · 자르기 ────────────────────────────────────────────────────────────
def strip_ansi(s):
    return ANSI_RE.sub("", s or "")


def w(s):
    """보이는 폭(한글 2칸, ANSI 색 코드 0칸)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in strip_ansi(s))


def cut(s, n):
    """보통 글자를 n 칸 안으로 자르고 … 를 붙인다."""
    s = (s or "").replace("\n", " ").replace("\r", " ")
    if n <= 0:
        return ""
    if w(s) <= n:
        return s
    out = ""
    for c in s:
        cw = 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if w(out) + cw > n - 1:
            break
        out += c
    return out + "…"


def fit(line, cols):
    """ANSI 색 코드를 지키면서 한 줄을 cols 칸 안으로 맞춘다."""
    line = (line or "").replace("\n", " ").replace("\r", " ")
    if cols <= 0:
        return ""
    if w(line) <= cols:
        return line
    out, width, i = "", 0, 0
    while i < len(line):
        m = ANSI_RE.match(line, i)
        if m:
            out += m.group(0)
            i = m.end()
            continue
        c = line[i]
        cw = 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if width + cw > cols - 1:
            return out + "…" + X
        out += c
        width += cw
        i += 1
    return out


def pad(s, n):
    return s + " " * max(0, n - w(s))


# ── 사용량 (모양 그대로 유지) ──────────────────────────────────────────────
def bar(pct, n=10):
    pct = max(0, min(100, pct or 0))
    full = round(pct / 100 * n)
    col = R if pct >= 90 else Y if pct >= 70 else G
    return col + "█" * full + X + D + "░" * (n - full) + X + f" {pct:>3.0f}%"


def win_label(minutes):
    """창 길이(분)를 이름으로 — 요금제마다 창이 달라서 표에 없으면 길이로 짓는다."""
    if minutes in WIN:
        return WIN[minutes]
    if not isinstance(minutes, (int, float)) or minutes <= 0:
        return ""
    if minutes % 1440 == 0:
        return f"{int(minutes // 1440)}일"
    if minutes % 60 == 0:
        return f"{int(minutes // 60)}시간"
    return f"{int(minutes)}분"


def usage_groups(r):
    """한 provider 를 (이름, [(분, 사용률 또는 None, 리셋 ISO 또는 None)]) 묶음으로 — 요금제에 있는 창만, 짧은 창부터."""
    u = r.get("usage") or {}
    name = NAMES.get(r.get("provider"), r.get("provider"))
    extra = u.get("extraRateWindows")
    if r.get("provider") == "antigravity" and extra:
        groups = {}
        for item in extra:
            wdw = item.get("window") or {}
            sub = "Gemini" if "gemini" in (item.get("id") or "") else "Claude"
            pct = wdw.get("usedPercent") if item.get("usageKnown", True) else None
            groups.setdefault(sub, []).append((wdw.get("windowMinutes"), pct, wdw.get("resetsAt")))
        return [(f"{name} {sub}", sorted(ws, key=lambda x: x[0] or 0)) for sub, ws in groups.items()]
    ws = [(wdw.get("windowMinutes"), wdw.get("usedPercent"), wdw.get("resetsAt"))
          for wdw in (u.get(k) for k in ("primary", "secondary", "tertiary")) if wdw]
    return [(name, sorted(ws, key=lambda x: x[0] or 0))] if ws else []


def reset_label(iso, now=None):
    """리셋 시각을 짧게 — 하루 안이면 「1시간 43분 뒤」, 넘으면 「12/10 11:00」(이 맥 시간대)."""
    if not iso:
        return ""
    try:
        from datetime import datetime
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except Exception:
        return ""
    m = int((t - (time.time() if now is None else now)) // 60)
    if m < 0:
        return ""
    if m < 60:
        return f"{m}분 뒤"
    if m < 1440:
        return f"{m // 60}시간 {m % 60}분 뒤" if m % 60 else f"{m // 60}시간 뒤"
    return time.strftime("%m/%d %H:%M", time.localtime(t))


def usage_lines(rows):
    if not rows:
        return [D + "  사용량 읽는 중…" + X]
    out = []
    for r in rows:
        for name, ws in usage_groups(r):
            for minutes, pct, resets in ws:
                label = win_label(minutes)
                cell = bar(pct) if pct is not None else D + "꺼짐" + X
                when = reset_label(resets) if pct is not None else ""
                tail = "  " + D + when + X if when else ""
                out.append("  " + pad(name, 11) + D + label + X + " " * (6 - w(label)) + cell + tail)
                name = ""
    return out or [D + "  사용량 읽는 중…" + X]


# ── 시각 · 글 다듬기 ──────────────────────────────────────────────────────
def ago(ts):
    m = int((time.time() - (ts or 0)) / 60)
    return f"{m}분 전" if m < 60 else f"{m // 60}시간 전" if m < 1440 else f"{m // 1440}일 전"


def mins_since(ts):
    try:
        from datetime import datetime
        t = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        m = int((time.time() - t) / 60)
        return f"{m}분째" if m < 60 else f"{m // 60}시간 {m % 60}분째"
    except Exception:
        return ""


def clean(t):
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t or "")
    t = re.sub(r"\[([^\]]*)\]\([^)]*$", r"\1…", t)  # 중간에 잘린 링크도 이름만
    return t.replace("\n", " ").strip()


def _cells(c):
    """ cells 는 [이름, 상태, 시각, 짐작] 목록이거나 dict 목록이다."""
    out = []
    for cell in c or []:
        if isinstance(cell, dict):
            out.append((cell.get("name") or cell.get("title") or "", cell.get("state") or "",
                        cell.get("time") or "", cell.get("guess") or ""))
        elif isinstance(cell, (list, tuple)):
            vals = list(cell) + [""] * (4 - len(cell))
            out.append(tuple(vals[:4]))
        else:
            out.append((str(cell), "", "", ""))
    return out


# ── 묶음 · 따라가기 ───────────────────────────────────────────────────────
def _groups(state):
    sessions = list(state.get("sessions") or [])
    sessions.sort(key=lambda s: -(s.get("updated") or 0))
    maps = state.get("maps") or {}
    groups = {"blocked": [], "busy": [], "idle": []}
    for s in sessions[:10]:
        sid = s.get("session")
        m = maps.get(sid) or {}
        if m.get("status") == "blocked" or s.get("status") == "blocked" or m.get("asked"):
            key = "blocked"
        elif s.get("status") == "busy" or m.get("status") in ("working", "busy"):
            key = "busy"
        else:
            key = "idle"
        groups[key].append((s, m))
    order = [x[0].get("session") for k in ("blocked", "busy", "idle") for x in groups[k]]
    return groups, order


def _focus_sid(state):
    ui = state.get("ui") or {}
    sid = state.get("focus_sid") or ui.get("focus_sid")
    if sid:
        return sid
    block = state.get("focus_block") or ui.get("focus_block")
    if not block:
        return None
    for s, (rs, blk) in (state.get("where") or {}).items():
        if blk == block:
            return s
    return None


def _picked(state, order):
    ui = state["ui"]
    if ui.get("follow"):
        focus = _focus_sid(state)
        if focus and focus in order:
            if ui.get("sel") != focus:
                ui["scroll_to_sel"] = True
            ui["sel"] = focus
    if not ui.get("sel") and order:
        ui["sel"] = order[0]
    if ui.get("sel") in order:
        ui["idx"] = order.index(ui["sel"])
    elif order:
        ui["idx"] = min(ui.get("idx") or 0, len(order) - 1)
        ui["sel"] = order[ui["idx"]]


# ── 카드 ─────────────────────────────────────────────────────────────────
def _card_head(cur, color, mark, name, here, agent, right, cols):
    """둥근 카드 첫 줄. 폭은 정확히 cols."""
    suffix_w = (w(right) + 3) if right else 2
    tail_plain = (" " + here if here else "") + (" " + agent if agent else "")
    budget = cols - 6 - w(cur) - suffix_w - w(tail_plain)
    tail_ok = True
    if budget < 2:
        tail_plain = ""
        tail_ok = False
        budget = cols - 6 - w(cur) - suffix_w
    name = cut(name, max(1, budget))
    head = f"{color}╭ {X}{cur}{color}{mark}{X} {B}{name}{X}"
    if here and tail_ok:
        head += f" {BL}{here}{X}"
    if agent and tail_ok:
        head += f" {D}{agent}{X}"
    used = 2 + w(cur) + 1 + 1 + w(name) + w(tail_plain)
    dashes = max(1, cols - used - suffix_w - 1)
    tail = f" {D}{right}{X} {color}╮{X}" if right else f" {color}╮{X}"
    return head + f" {color}" + "─" * dashes + X + tail


def _card_body(label, value, cols, color):
    inner = max(1, cols - 2)
    avail = max(1, inner - 3 - w(label))
    value = cut(value, avail)
    used = 1 + w(label) + 2 + w(value)
    return (f"{color}│{X} {D}{label}{X}  {value}" + " " * max(0, inner - used) + f"{color}│{X}")


def _card_bottom(cols, color):
    return color + "╰" + "─" * max(1, cols - 2) + "╯" + X


def _card(state, sess, m, key, cols, color, here, selected):
    sid = sess.get("session")
    name = sess.get("name") or "-"
    agent = sess.get("agent") or "claude"
    ui = state.get("ui") or {}
    phases = m.get("phases") or []
    if ui.get("sel") == sid and phases:
        pi = (max(0, min(int(ui.get("phase") or 0), len(phases) - 1))
              if ui.get("_phase_sid") == sid else len(phases) - 1)
        cards = phases[pi].get("cards") or []
    else:
        cards = [c for ph in phases for c in (ph.get("cards") or [])]
    last = cards[-1] if cards else {}
    rows = []
    if m.get("asked"):
        rows.append(("질문", str(m["asked"])))
    if last.get("title"):
        rows.append(("지시", clean(last.get("title"))))
    for n in m.get("now") or []:
        if n.get("name") == "세션이 직접":
            rows.append(("지금", n.get("now") or ""))
        else:
            rows.append(("맡김", f"{n.get('name')} · {n.get('now')}"))
    if m.get("ahead"):
        rows.append(("다음", str(m["ahead"])))
    if not rows:
        rows.append(("지금", "-"))
    mark = "◆" if key == "blocked" else "●"
    cur = f"{BL}{B}▶{X} " if selected else ""
    right = mins_since(last.get("start_ts", ""))
    out = [(_card_head(cur, color, mark, name, here, agent, right, cols), ("session", sid))]
    for label, value in rows:
        out.append((_card_body(label, value, cols, color), ("session", sid)))
    out.append((_card_bottom(cols, color), ("session", sid)))
    return out


def _idle(state, sess, m, cols, here, selected):
    sid = sess.get("session")
    name = sess.get("name") or "-"
    agent = sess.get("agent") or "claude"
    cur = f"{BL}{B}▶{X} " if selected else " "
    line = f"{cur}{D}○{X} {B if selected else ''}{name}{X if selected else ''}{(' ' + BL + here + X) if here else ''} {D}· {agent} · {ago(sess.get('updated'))}{X}"
    out = [(line, ("session", sid))]
    said = m.get("last_words") or ""
    if said:
        out.append((f"   {D}{cut('마지막 말 · ' + said, cols - 3)}{X}", ("session", sid)))
    return out


# ── 상세 ─────────────────────────────────────────────────────────────────
def _take(s, n):
    """보이는 폭 n 칸까지 자른 (앞부분, 나머지)."""
    out, used = "", 0
    for ch in s or "":
        cw = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if used + cw > n:
            break
        out += ch
        used += cw
    return out, (s or "")[len(out):]


def _wrap_hard(text, first, rest, max_lines=2):
    """한 줄 폭에 맞춰 최대 max_lines 줄로 나눈다. 넘치면 마지막 줄 끝에 …."""
    text = (text or "").replace("\n", " ").replace("\r", " ").strip()
    out = []
    avail = max(1, first)
    while text:
        if w(text) <= avail:
            out.append(text)
            text = ""
            break
        if len(out) == max_lines - 1:
            chunk, _ = _take(text, max(0, avail - 1))
            out.append(chunk + "…")
            text = ""
            break
        chunk, text = _take(text, avail)
        out.append(chunk)
        avail = max(1, rest)
    return out


def _card_key(pi, ci, card):
    return card.get("key") or f"{pi}-{ci}"


def _can_watch(card, m):
    """herdr canWatch 와 같은 규칙: cli.watch 가 있거나, 대화 기록 + agent_id 맡김이 있거나."""
    cli = card.get("cli")
    if cli:
        return bool(cli.get("watch"))
    if not (m or {}).get("transcript"):
        return False
    helpers = card.get("helpers") or []
    if not helpers:
        return False
    h0 = helpers[0]
    # herdr canWatch 와 같다 — 외부 CLI(Codex 등) 맡김은 Claude 대화 기록으로 볼 수 없다
    return h0.get("kind") != "세션" and h0.get("kind") not in EXTERNAL_KINDS \
        and any(h.get("agent_id") for h in helpers)


def _box_top(mark, mark_plain, title, right, right_plain, cols):
    inner = max(4, cols - 4)
    if right_plain and inner - 2 - (w(right_plain) + 1) < 1:
        right, right_plain = "", ""
    budget = inner - 2 - (w(right_plain) + 1 if right_plain else 0)
    title = cut(clean(title), max(1, budget))
    used = 2 + w(title) + (1 + w(right_plain) if right_plain else 0)
    fill = " " * max(0, inner - used)
    return (f"{D}╭{X} " + mark + " " + f"{B}{title}{X}" + fill
            + ((" " + right) if right_plain else "") + f" {D}╮{X}")


def _box_body(raw, plain, cols):
    inner = max(1, cols - 4)
    fill = " " * max(0, inner - w(plain))
    return f"{D}│{X} {raw}{fill} {D}│{X}"


def _box_bottom(cols):
    return D + "╰" + "─" * max(1, cols - 2) + "╯" + X


def _cells_line(cells, cols):
    """cells 이름을 ▰이름 으로 잇는다. 넘치면 앞을 잘라 … 로 시작한다."""
    segs = []
    for name, state, _time, _guess in _cells(cells):
        if not name:
            continue
        color = G if state == "done" else BL if state == "working" else D
        segs.append((f"▰{name} ", color))  # 단계 사이를 한 칸 띄운다
    if not segs:
        return None
    inner = max(1, cols - 4)
    kept, used = [], 0
    for label, color in reversed(segs):
        if used + w(label) <= inner:
            kept.insert(0, (label, color))
            used += w(label)
        else:
            break
    prefix = ""
    if len(kept) < len(segs):
        prefix = "…"
        while kept and used + 1 > inner:
            used -= w(kept.pop(0)[0])
        if not kept:
            label, color = segs[-1]
            label = cut(label, max(1, inner - 1))
            kept = [(label, color)]
            used = w(label)
    raw = (D + prefix + X if prefix else "") + "".join(color + label + X for label, color in kept)
    plain = prefix + "".join(label for label, color in kept)
    return raw, plain


def _helper_line(card, m, cols):
    helpers = card.get("helpers") or []
    left = ""
    if helpers and helpers[0].get("kind") != "세션":
        kind = helpers[0].get("kind") or ""
        model = helpers[0].get("model") or ""
        left = f"{kind} · {model}" if model else kind
        if len(helpers) > 1:
            left += f" 외 {len(helpers) - 1}"
    watch = _can_watch(card, m)
    right = "[탭으로 보기]" if watch else ""
    if not left and not right:
        return None
    inner = max(1, cols - 4)
    if right:
        budget = max(1, inner - w(right) - 1)
        shown = cut(left, budget) if left else ""
        fill = " " * max(0, inner - w(shown) - 1 - w(right))
        raw = (D + shown + X if shown else "") + fill + " " + BL + right + X
        plain = shown + fill + " " + right
    else:
        shown = cut(left, inner)
        fill = " " * max(0, inner - w(shown))
        raw = D + shown + fill + X
        plain = shown + fill
    return raw, plain, watch


def _detail_card(state, card, key, m, cols):
    ui = state["ui"]
    out = []
    working = card.get("state") == "working"
    mark = (BL + "●" + X) if working else (G + "✓" + X)
    mark_plain = "●" if working else "✓"
    cli = card.get("cli") or {}
    right_plain = (("뒤에서 " if cli.get("bg") else "") + (card.get("time") or "")).strip()
    right = (D + right_plain + X) if right_plain else ""
    out.append((_box_top(mark, mark_plain, card.get("title"), right, right_plain, cols), ("card", key)))

    if working:
        helpers = card.get("helpers") or []
        now = card.get("now_text") or ""
        if not now:
            h = next((x for x in helpers if x.get("state") == "working"), helpers[0] if helpers else {})
            now = h.get("now") or ""
        if now:
            # "지금 · " 접두어(7칸)를 뺀 만큼만 잘라야 상자 오른쪽 테두리가 남는다
            shown = cut(now, max(1, cols - 11))
            out.append((_box_body(G + "지금" + X + " · " + shown, "지금 · " + shown, cols), ("card", key)))
    else:
        for line in _wrap_hard(clean(card.get("done_text")), cols - 4, cols - 4, 2):
            if line:
                out.append((_box_body(line, line, cols), ("card", key)))

    cells = _cells_line(card.get("cells"), cols)
    if cells:
        out.append((_box_body(cells[0], cells[1], cols), ("card", key)))

    helper = _helper_line(card, m, cols)
    if helper:
        raw, plain, watch = helper
        out.append((_box_body(raw, plain, cols), ("watch", key) if watch else ("card", key)))
    out.append((_box_bottom(cols), ("card", key)))

    if key in (ui.get("open_cards") or set()):
        for name, cstate, ctime, _guess in _cells(card.get("cells")):
            out.append((f"     {MARK.get(cstate, '·')} {cut(name, cols - 14)}  {D}{ctime}{X}", None))
        for h in card.get("helpers") or []:
            bits = [h.get("name") or h.get("kind") or "", h.get("model") or "", h.get("now") or ""]
            out.append((f"     {D}맡김 {cut(' · '.join(x for x in bits if x), cols - 10)}{X}", None))

    turns = card.get("turns") or []
    if turns:
        opened = ui.get("open_conv") or set()
        co = key in opened
        last = turns[-1]
        said = clean(last.get("said"))
        tail = f"  {'⌄' if co else '›'} 대화 {len(turns)}개"
        if not co:
            tail += f"  마지막 「{said[:24]}{'…' if len(said) > 24 else ''}」"
        out.append((D + tail + X, ("conv", key)))
        if co:
            for tn in reversed(turns):
                said = clean(tn.get("said"))
                lastv = clean(tn.get("last"))
                p1 = f"    {tn.get('time', '')} 나: "
                p2 = "         답: "
                out.append((p1 + cut(said, max(1, cols - w(p1))), None))
                out.append((p2 + cut(lastv, max(1, cols - w(p2))), None))
    return out


def _detail(state, sid, m, cols):
    ui = state["ui"]
    where = state.get("where") or {}
    sess = next((x for x in (state.get("sessions") or []) if x.get("session") == sid), {})
    phases = (m or {}).get("phases") or []

    name = sess.get("name") or sid or ""
    head = f"━━ {name} "
    if w(head) > cols:
        head = f"━━ {cut(name, max(1, cols - 4))} "
    out = [(B + head + "━" * max(0, cols - w(head)) + X, None)]

    if not m:
        out.append(("  " + D + "읽는 중…" + X, None))
        return out

    # 맵이 늦게 도착하면 그때 마지막 단계를 기본으로 고른다(빈 맵에서 0번으로 굳지 않게)
    if ui.get("_phase_sid") != sid:
        ui["_phase_sid"] = sid
        ui["phase"] = len(phases) - 1 if phases else 0
    elif phases:
        ui["phase"] = max(0, min(int(ui.get("phase") or 0), len(phases) - 1))
    pi = int(ui.get("phase") or 0)
    phase = phases[pi] if 0 <= pi < len(phases) else {}

    status = "쉬는 중" if m.get("status") == "idle" else "기다리는 중" if (m.get("status") == "blocked" or m.get("asked")) else "작업 중"
    out.append((f"  {D}{status} · {m.get('days')}일째 · 서브에이전트 {m.get('helpers')}{X}", None))

    if sid in where:
        out.append((f"  {BL}[ ↗ 이 세션 칸으로 가기 ]{X}  {D}클릭 · g 키 · 줄 더블클릭{X}", ("jump", sid)))
    else:
        out.append((f"  {D}Rex 밖(herdr 등)에서 열린 세션이라 이동할 칸이 없습니다{X}", None))

    done, total = int(phase.get("done") or 0), int(phase.get("total") or 0)
    n = min(total, max(1, cols - 12))
    done_n = round(done / total * n) if total else 0
    out.append((f"  {G}{'█' * done_n}{X}{D}{'░' * (n - done_n)}{X} {done}/{total}"
                + (" 끝" if total and done == total else ""), None))

    if m.get("last_words"):
        at = m.get('last_words_at', '')
        prefix = f"  마지막 말 {at}  "
        lines = _wrap_hard(m["last_words"], max(1, cols - w(prefix)), max(1, cols - 2), 2)
        for i, line in enumerate(lines):
            if i == 0:
                out.append((D + prefix + line + X, None))
            else:
                out.append((D + "  " + line + X, None))

    for now in m.get("now") or []:
        out.append((f"  {G}지금{X}  " + cut(f"{now.get('name')} — {now.get('now')}", cols - 8), None))
    if m.get("ahead"):
        out.append((f"  {BL}다음{X}  " + cut(str(m["ahead"]), cols - 8), None))

    out.append(("", None))
    out.append((f"{B}지나온 길{X}  {D}최근 것부터{X}", None))

    # 단계 칩 한 줄: 최근 것부터 들어가는 만큼만. done ✓ · working ● · 그 밖 ·
    chips, chip_w = [], 0
    for i in range(len(phases) - 1, -1, -1):
        ph = phases[i]
        sym = "✓" if ph.get("state") == "done" else "●" if ph.get("state") == "working" else "·"
        label = f"[{sym} {ph.get('date', '')} {ph.get('name', '')}]"
        add_w = w(label) + (1 if chips else 0)
        if chip_w + add_w > cols:
            break
        chips.insert(0, (i, label))
        chip_w += add_w
    if chips:
        raw, spans, x = [], [], 0
        for n, (i, label) in enumerate(chips):
            if n:
                raw.append(" ")
                x += 1
            start = x
            raw.append((BL + label + X) if i == pi else label)
            x += w(label)
            spans.append((start, x, i))
        # hit 값은 열 좌표가 없을 때(테스트 등) 쓰는 기본값 — 실제 클릭은 spans 로 칩을 가른다
        out.append(("".join(raw), ("phase", chips[0][0]), spans))

    cards = (phase.get("cards") or [])
    for ci in range(len(cards) - 1, -1, -1):
        if len(cards) - 1 - ci >= 8:
            break
        card = cards[ci]
        out.extend(_detail_card(state, card, _card_key(pi, ci, card), m, cols))

    source = m.get("source")
    label = "훅 + 대화 기록" if source == "hook+log" else "OpenCode 기록에서 읽음" if source == "db" else "대화 기록에서 읽음"
    out.append((f"  {D}{label} · {m.get('built', '')}{X}", None))
    out.append(("", None))
    return out


# ── 순수 그리기 ────────────────────────────────────────────────────────────
def render(state, cols, rows):
    """화면을 만든다. (lines, hits) — hits 는 {화면 줄(0부터): ("session"|"card"|"jump", 값)}."""
    cols = max(10, int(cols))
    rows = max(3, int(rows))
    ui = state.setdefault("ui", {})
    ui.setdefault("open", True)
    ui.setdefault("open_cards", set())
    ui.setdefault("open_conv", set())
    ui.setdefault("scroll", 0)
    ui.setdefault("follow", True)
    ui.setdefault("msg", "")
    where = state.get("where") or {}
    here_sid = ui.get("here_sid") or state.get("here_sid") or ""

    groups, order = _groups(state)
    ui["order"] = order
    _picked(state, order)
    sel = ui.get("sel")

    body = []
    spans_at = {}  # 화면 줄(스크롤 전) -> [(시작 열, 끝 열, 단계 번호)]

    def add(line, hit=None, spans=None):
        body.append((fit(line, cols), hit))
        if spans:
            spans_at[len(body) - 1] = spans

    follow = ui.get("follow", True)
    add(f"{B}where was i{X} {D}· {X}" + (f"{BL}따라가는 중{X}" if follow else f"{D}고정{X}"))
    if ui.get("msg"):
        add(f"{Y}{ui['msg']}{X}")
    add(D + "─" * cols + X)
    add(f"{B}사용량{X}")
    for line in usage_lines(state.get("usage") or []):
        add(line)
    add(D + "─" * cols + X)

    if not state.get("sessions"):
        add(D + "  세션 읽는 중…" + X)

    titles = {"blocked": (Y, "기다리는 중"), "busy": (G, "작업 중"), "idle": (D, "쉬는 중")}
    for key in ("blocked", "busy", "idle"):
        items = groups[key]
        if not items:
            continue
        col, title = titles[key]
        add(f"{col}{B}{title}{X} {D}{len(items)}{X}")
        for sess, m in items:
            sid = sess.get("session")
            here = "◀ 여기" if sid == here_sid else ("↗" if sid in where else "")
            picked = sid == sel
            if key == "idle":
                for line, hit in _idle(state, sess, m, cols, here, picked):
                    add(line, hit)
            else:
                for line, hit in _card(state, sess, m, key, cols, col, here, picked):
                    add(line, hit)
            # 펼친 상세는 고른 세션 바로 아래에 (칸이 낮아도 스크롤 없이 보이게)
            if picked and ui.get("open"):
                for item in _detail(state, sel, m or (state.get("maps") or {}).get(sel), cols):
                    if len(item) == 3:
                        add(item[0], item[1], item[2])
                    else:
                        add(item[0], item[1])
        add("")

    max_scroll = max(0, len(body) - (rows - 1))
    ui["scroll_max"] = max_scroll
    scroll = max(0, min(int(ui.get("scroll") or 0), max_scroll))
    opened = (sel, bool(ui.get("open")))
    if ui.get("open") and sel and ui.get("_opened") != opened:
        # 새로 펼치면 그 세션 첫 줄을 화면 위쪽으로 올린다
        rows_for = [i for i, (_line, hit) in enumerate(body) if hit == ("session", sel)]
        if rows_for:
            scroll = max(0, min(rows_for[0] - 1, max_scroll))
    ui["_opened"] = opened
    if ui.get("scroll_to_sel") and sel:
        rows_for = [i for i, (_line, hit) in enumerate(body) if hit == ("session", sel)]
        if rows_for:
            first, last = rows_for[0], rows_for[-1]
            if first < scroll:
                scroll = first
            elif last > scroll + rows - 2:
                scroll = last - (rows - 2)
            scroll = max(0, min(scroll, max_scroll))
        ui["scroll_to_sel"] = False
    ui["scroll"] = scroll
    ui["chip_spans"] = {i - scroll: spans for i, spans in spans_at.items()
                        if 0 <= i - scroll < rows - 1}
    visible = body[scroll:scroll + rows - 1]
    lines = [line for line, _hit in visible]
    hits = {i: hit for i, (_line, hit) in enumerate(visible) if hit}
    lines.append(fit(HELP, cols))
    ui["hits"] = hits
    return lines, hits


# ── 순수 입력 ─────────────────────────────────────────────────────────────
def _select(state, delta):
    ui = state["ui"]
    order = ui.get("order") or [x[0].get("session") for k, v in _groups(state)[0].items() for x in v]
    if not order:
        return
    old = ui.get("sel")
    idx = order.index(old) if old in order else (ui.get("idx") or 0)
    idx = max(0, min(len(order) - 1, idx + delta))
    ui["idx"] = idx
    ui["sel"] = order[idx]
    if ui["sel"] != old:
        ui["follow"] = False
        ui["scroll_to_sel"] = True


def handle_key(state, key):
    """키 하나를 받아 state 를 바꾼다. rex 를 부르지 않는다(g 는 ui['jump'] 로 표시만)."""
    ui = state["ui"]
    if isinstance(key, bytes):
        key = key.decode(errors="ignore")
    key = key or ""
    if key in ("q", "\x03"):
        ui["quit"] = True
        return
    if key in ("\x1b[A", "k"):
        _select(state, -1)
        return
    if key in ("\x1b[B", "j"):
        _select(state, 1)
        return
    if key in ("\r", "\n", " "):
        ui["open"] = not ui.get("open")
        return
    if key == "f":
        ui["follow"] = True
        return
    if key == "g":
        sid = ui.get("sel")
        if sid and sid in (state.get("where") or {}):
            ui["jump"] = sid
        elif sid:
            ui["msg"] = NO_REX_MSG
        return


def _toggle_card(ui, key):
    cards = ui.get("open_cards")
    if not isinstance(cards, set):
        cards = set(cards or [])
        ui["open_cards"] = cards
    if key in cards:
        cards.remove(key)
    else:
        cards.add(key)


def handle_mouse(state, button, row, x=None):
    """마우스 한 번. row 는 터미널 줄(1부터), x 는 열(0부터, 없으면 줄 단위 기본값). rex 는 ui['jump'] 로만 표시한다."""
    ui = state["ui"]
    try:
        button, row = int(button), int(row)
        x = None if x is None else int(x)
    except (TypeError, ValueError):
        return
    scroll = int(ui.get("scroll") or 0)
    if button == 64:
        ui["scroll"] = max(0, scroll - 1)
        return
    if button == 65:
        top = ui.get("scroll_max")
        nxt = scroll + 1
        ui["scroll"] = min(top, nxt) if top is not None else nxt
        return
    if button != 0:
        return

    hit = (ui.get("hits") or {}).get(row - 1)
    if not hit:
        return
    ui["msg"] = ""
    kind, val = hit
    if kind == "card":
        _toggle_card(ui, val)
        return
    if kind == "conv":
        conv = ui.get("open_conv")
        if not isinstance(conv, set):
            conv = set(conv or set())
            ui["open_conv"] = conv
        if val in conv:
            conv.remove(val)
        else:
            conv.add(val)
        return
    if kind == "phase":
        if x is None:
            # 열 좌표가 없으면(테스트 등) 그 줄의 기본 칩으로
            ui["phase"] = val
            return
        # 칩 사이 여백 · 오른쪽 빈 곳은 무시한다
        for start, end, i in (ui.get("chip_spans") or {}).get(row - 1) or []:
            if start <= x < end:
                ui["phase"] = i
                return
        return
    if kind == "watch":
        ui["watch"] = val
        return
    if kind == "jump":
        ui["jump"] = val
        return
    if kind != "session":
        return

    sid = val
    prev = ui.get("sel")
    now = time.time()
    double = hit == ui.get("last_hit") and now - (ui.get("last_t") or 0) < 0.4
    ui["last_hit"], ui["last_t"] = hit, now
    ui["sel"] = sid
    ui["follow"] = False
    ui["scroll_to_sel"] = True
    if double:
        ui["open"] = True
        if sid in (state.get("where") or {}):
            ui["jump"] = sid
        else:
            ui["msg"] = NO_REX_MSG
    else:
        ui["open"] = (not ui.get("open")) if sid == prev else True
    order = ui.get("order") or []
    if sid in order:
        ui["idx"] = order.index(sid)


# ── 다시 읽을지 고르기(순수) ───────────────────────────────────────────────
def plan_maps(sessions, cache, sel, now):
    """이번 바퀴에 map 을 다시 읽을 세션 id 목록을 고른다.

    cache 는 {sid: {"updated", "at", "busy_helpers"}} — list 의 updated 와 읽은 시각이다.
    고른 세션은 5초(일하는 중) · 20초(쉬는 중)마다, 나머지는 updated 가 바뀔 때만 읽는다.
    """
    cache = cache or {}
    sessions = list(sessions or [])
    by_id = {s.get("session"): s for s in sessions if s.get("session")}
    todo = []

    chosen = by_id.get(sel)
    if chosen:
        c = cache.get(sel)
        if not c:
            todo.append(sel)
        elif c.get("updated") != chosen.get("updated"):
            todo.append(sel)
        else:
            age = now - (c.get("at") or 0)
            if age >= 20 or ((chosen.get("status") != "idle" or c.get("busy_helpers")) and age >= 5):
                todo.append(sel)

    ordered = sorted((s for s in sessions if s.get("session") and s.get("session") != sel),
                     key=lambda s: -(s.get("updated") or 0))
    for s in ordered[:8]:
        sid = s.get("session")
        c = cache.get(sid)
        if not c:
            # 쉬는 지 1시간이 넘은 세션은 캐시가 없어도 다시 읽지 않는다
            if s.get("status") == "idle" and now - (s.get("updated") or 0) > 3600:
                continue
            todo.append(sid)
        elif c.get("updated") != s.get("updated"):
            todo.append(sid)
    return todo


def need_locate(state, sessions, now):
    """Rex 칸을 다시 찾아야 하는지. 30초마다 · 새 세션 · 모르는 포커스 칸이면 참."""
    at = state.get("locate_at")
    if at is None or now - at >= 30:
        return True
    seen = {s.get("session") for s in (state.get("sessions") or [])}
    if any(s.get("session") not in seen for s in (sessions or [])):
        return True
    fb = state.get("focus_block")
    if fb and fb not in (state.get("blocks") or {}):
        return True
    return False


LABEL_BLOCKED = "? 허락 기다림 · "
LABEL_BUSY = "▶ 작업 중 · "


def _label_name(name):
    """탭 이름에 붙일 세션 name. 24자가 넘으면 … 로 자른다."""
    name = name or "-"
    return name if len(name) <= 24 else name[:23] + "…"


def plan_labels(sessions, where, windows, ours):
    """창마다 붙일 탭 이름을 고른다. [(window id, 새 label)] — 지금과 같으면 넣지 않는다.

    where 는 {sid: (Rex 세션 id, block id)}, windows 는 {block id: (window id, 지금 label)},
    ours 는 {window id: 우리가 붙인 label} 이다. 사람이 붙인 이름은 건드리지 않는다.
    """
    by_id = {s.get("session"): s for s in (sessions or [])}
    ours = ours or {}

    # 한 창에 여러 세션이 있으면 가장 급한 것(blocked > busy > idle)을 고른다
    urgent = {}
    for sid, loc in (where or {}).items():
        sess = by_id.get(sid)
        win = (windows or {}).get((loc or (None, None))[1])
        if not sess or not win or (sess.get("agent") or "claude") != "claude":
            continue
        st = sess.get("status")
        rank = 2 if st == "blocked" else 1 if st in ("busy", "working") else 0
        if win[0] not in urgent or rank > urgent[win[0]][0]:
            urgent[win[0]] = (rank, sess.get("name") or "-")

    current = {}
    for win in (windows or {}).values():
        if win:
            current[win[0]] = win[1]

    out = []
    for wid, (rank, name) in urgent.items():
        label = current.get(wid, "")
        # 기본 이름이거나 우리가 붙인 이름일 때만 바꾼다
        if not (label.startswith("Window ") or (wid in ours and ours.get(wid) == label)):
            continue
        if rank >= 2:
            want = LABEL_BLOCKED + _label_name(name)
        elif rank == 1:
            want = LABEL_BUSY + _label_name(name)
        else:
            # idle 로 비우는 것은 우리가 붙인 창만
            if wid not in ours:
                continue
            want = ""
        if want != label:
            out.append((wid, want))

    # 세션이 끝나 사라진 창도 우리가 붙인 이름이면 되돌린다
    for wid, label in current.items():
        if wid in urgent or wid not in ours:
            continue
        if label == ours.get(wid):
            out.append((wid, ""))
    return out


# ── 바깥(프로세스) ────────────────────────────────────────────────────────
def _json_run(cmd, timeout):
    try:
        return json.loads(subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout)
    except Exception:
        return None


def run(*a):
    return _json_run([sys.executable, PMAP, *a], 20)


def usage_run():
    try:
        out = subprocess.run([sys.executable, USAGE_PY], capture_output=True, text=True, timeout=90).stdout
        return json.loads(out)
    except Exception:
        return []


def rexj(*a):
    args = ["rex", *a]
    if args[1:3] != ["block", "call"]:
        args.append("--json")
    return _json_run(args, 5)


def rex_locations(sessions=None):
    """Rex 칸 → (pids, blocks, where, wins). PID 와 block id 두 갈래로 찾는다.

    훅 메타의 rex_block 으로 이미 짝이 맞는 block 은 process 를 부르지 않는다.
    wins 는 {block id: window id} 로, 탭 이름에 쓸 창 정보를 rex_locations 가 이미 부른
    `rex block ls` 에서 함께 모은다.
    """
    # where 에 쓰는 세션만 훅 메타를 읽는다(11번째부터는 어차피 쓰지 않는다)
    sessions = list(sessions or [])[:10]
    metas = {s.get("session"): session_meta(s.get("session")) for s in sessions}

    pids, blocks, wins = {}, {}, {}
    found = []
    for rs in (rexj("ls") or {}).get("sessions", []):
        rid = rs.get("session_id")
        for b in (rexj("block", "ls", "-s", rid) or {}).get("blocks", []):
            if not b.get("flavor", "").endswith("terminal.shell") or b.get("placement") != "placed":
                continue
            bid = b.get("block_id")
            loc = (rid, bid)
            blocks[bid] = loc
            found.append((bid, loc))
            if b.get("window_id"):
                wins[bid] = b.get("window_id")

    # rex_block 이 실제 칸과 짝이 맞는 세션은 process 로 PID 를 찾을 필요가 없다
    need_pid = any(m.get("pid") and m.get("rex_block") not in blocks for m in metas.values())
    if need_pid:
        matched = {m.get("rex_block") for m in metas.values() if m.get("rex_block") in blocks}
        for bid, loc in found:
            if bid in matched:
                continue
            pr = rexj("block", "call", "-b", bid, "process") or {}
            for p in [pr.get("foreground") or {}] + (pr.get("ancestors") or []):
                if p.get("pid"):
                    pids[p["pid"]] = loc

    where = {}
    for s in sessions:
        sid = s.get("session")
        meta = metas.get(sid) or {}
        rb = meta.get("rex_block")
        if rb and rb in blocks:
            where[sid] = blocks[rb]
        elif meta.get("pid") in pids:
            where[sid] = pids[meta["pid"]]
    return pids, blocks, where, wins


def session_meta(sid):
    try:
        with open(os.path.expanduser(f"~/.cache/where-was-i/hooks/sessions/{sid}.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def focused_block():
    """`rex session inspect --json` 의 active_window_id 창에서 포커스된 block id."""
    info = rexj("session", "inspect")
    if not isinstance(info, dict):
        return None
    aid = info.get("active_window_id")
    windows = info.get("windows") or info.get("window_list") or []
    for wdw in windows:
        if not isinstance(wdw, dict):
            continue
        if aid is not None and wdw.get("window_id") not in (aid, None):
            continue
        fb = wdw.get("focused_block_id")
        if isinstance(fb, dict):
            fb = fb.get("block_id")
        if fb:
            return fb
    aw = info.get("active_window")
    if isinstance(aw, dict) and aw.get("focused_block_id"):
        return aw["focused_block_id"]
    return info.get("focused_block_id")


def jump(state, sid):
    ui = state["ui"]
    loc = (state.get("where") or {}).get(sid)
    if not loc:
        ui["msg"] = NO_REX_MSG
        return
    rs, blk = loc
    try:
        r = subprocess.run(["rex", "focus", "-s", rs, blk], capture_output=True, text=True, timeout=5)
        subprocess.run(["rex", "do", "session.select", f"session_id={rs}"], capture_output=True, text=True, timeout=5)
        ui["msg"] = "이동했습니다" if r.returncode == 0 else "이동 실패 · " + (r.stderr.strip()[:80])
    except Exception as e:
        ui["msg"] = "이동 실패 · " + str(e)[:80]


def _find_card(m, key):
    for pi, ph in enumerate((m or {}).get("phases") or []):
        for ci, card in enumerate(ph.get("cards") or []):
            if _card_key(pi, ci, card) == key:
                return card
    return None


def open_watch(state, sid, key):
    """카드를 볼 탭을 연다. 같은 이름의 창이 있으면 그 창으로 간다(herdr openWatch 와 같다)."""
    ui = state["ui"]
    m = (state.get("maps") or {}).get(sid) or {}
    card = _find_card(m, key)
    ui["msg"] = ""
    if not card:
        ui["msg"] = "탭을 열지 못했습니다"
        return

    cli = card.get("cli") or {}
    watch = cli.get("watch") if cli else None
    if watch:
        argv = list(watch.get("argv") or [])
        name = watch.get("name") or card.get("title") or key
    else:
        helpers = card.get("helpers") or []
        one = helpers[0] if len(helpers) == 1 else None
        title = (one.get("name") if one else card.get("title")) or key
        name = f"서브에이전트 · {title}"[:40]
        directory = re.sub(r"\.jsonl$", "", str(m.get("transcript") or ""))
        argv = ["python3", os.path.join(REPO, "watch.py"), "--session-dir", directory, "--title", title]
        if one and one.get("agent_id"):
            argv += ["--agent", one["agent_id"]]

    name = str(name).strip()  # Rex 는 창 이름 끝 공백을 지운다 — 그대로 두면 같은 창을 못 찾아 또 연다
    try:
        ls = subprocess.run(["rex", "window", "ls", "--json"], capture_output=True, text=True, timeout=5)
        windows = (json.loads(ls.stdout or "{}").get("windows") or []) if ls.returncode == 0 else []
        found = next((x for x in windows if isinstance(x, dict) and str(x.get("label") or "").strip() == name), None)
        cmd = ["rex", "focus", found.get("window_id")] if found else ["rex", "window", "new", name, "--", *argv]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            ui["msg"] = "탭을 열지 못했습니다"
    except Exception:
        ui["msg"] = "탭을 열지 못했습니다"


def usage_loop(state):
    while True:
        state["usage"] = usage_run() or []
        time.sleep(60)


def focus_loop(state):
    """포커스된 block 만 2초마다 가볍게 확인한다(`rex` 1번)."""
    while True:
        try:
            fb = focused_block()
            own = os.environ.get("REX_BLOCK")
            state["focus_block"] = fb if fb != own else None
        except Exception:
            pass
        time.sleep(2)


def window_labels():
    """{window id: 지금 label} — `rex window ls --json`."""
    rows = (rexj("window", "ls") or {}).get("windows") or []
    return {x.get("window_id"): x.get("label") or "" for x in rows if isinstance(x, dict)}


def _rename_window(wid, label):
    try:
        r = subprocess.run(["rex", "window", "rename", wid, label], capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def apply_labels(changes, ours, windows=None):
    """바꿀 탭 이름을 Rex 에 적용하고, 우리가 붙인 이름(ours)을 갱신한다.

    windows(지금 label 캐시)를 주면 바꾼 창의 label 도 함께 고친다.
    """
    for wid, label in changes or []:
        if not _rename_window(wid, label):
            continue
        if label:
            ours[wid] = label
        else:
            ours.pop(wid, None)
        if windows is not None:
            windows[wid] = label


_LABELS_LOCK = threading.Lock()


def restore_labels(state):
    """패널이 닫힐 때 우리가 붙인 탭 이름을 모두 되돌린다. 실패해도 조용히 넘어간다."""
    state["closing"] = True
    with _LABELS_LOCK:
        ours = state.get("tab_labels") or {}
        for wid in list(ours):
            _rename_window(wid, "")
        ours.clear()


def _tab_windows(state):
    """plan_labels 에 넘길 windows — 마지막으로 본 window id 와 label 로 만든다."""
    wins = state.get("block_windows") or {}
    labels = state.get("window_labels") or {}
    return {bid: (wid, labels.get(wid, "")) for bid, wid in wins.items()}


_TITLES = {}


def ai_title(path):
    """대화 기록 끝쪽에서 Claude 가 지은 제목(aiTitle)을 찾는다. 파일이 바뀔 때만 다시 읽는다."""
    try:
        mt = os.path.getmtime(path)
    except (OSError, TypeError):
        return ""
    hit = _TITLES.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    title = hit[1] if hit else ""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 1_000_000))
            found = re.findall(rb'"aiTitle":"((?:[^"\\]|\\.)*)"', f.read())
        if found:
            title = json.loads(b'"' + found[-1] + b'"')
    except Exception:
        pass
    _TITLES[path] = (mt, title)
    return title


def _titled(sessions, maps):
    """탭 이름용 — 이름을 직접 짓지 않은 세션은 Claude 가 지은 제목을 쓴다."""
    out = []
    for s in sessions:
        t = "" if s.get("named") else ai_title((maps.get(s.get("session")) or {}).get("transcript"))
        out.append(dict(s, name=t) if t else s)
    return out


def maps_loop(state):
    cache = state.setdefault("map_cache", {})
    ours = state.setdefault("tab_labels", {})
    while not state.get("closing"):
        sessions = run("list") or []
        sessions.sort(key=lambda s: -(s.get("updated") or 0))
        now = time.time()
        sel = (state.get("ui") or {}).get("sel")

        for sid in plan_maps(sessions, cache, sel, now):
            m = run("map", "--session", sid)
            if m and not m.get("error"):
                s = next((x for x in sessions if x.get("session") == sid), {})
                busy = any(n.get("name") != "세션이 직접" for n in (m.get("now") or []))
                cache[sid] = {"updated": s.get("updated"), "at": now, "busy_helpers": busy, "map": m}
        live = {s.get("session") for s in sessions}
        for sid in list(cache):
            if sid not in live:
                del cache[sid]

        relocate = need_locate(state, sessions, now)
        if relocate:
            pids, blocks, where, wins = rex_locations(sessions)
            state["pids"], state["blocks"], state["where"] = pids, blocks, where
            state["block_windows"] = wins
            state["locate_at"] = now

        maps = {sid: c["map"] for sid, c in cache.items() if c.get("map")}
        state["sessions"], state["maps"] = sessions, maps

        # 바랄 이름이 바뀌었거나 칸을 다시 찾은 바퀴에만 `rex window ls` 를 부른다
        with _LABELS_LOCK:
            if state.get("closing"):
                return
            titled = _titled(sessions, maps)
            changes = plan_labels(titled, state.get("where") or {}, _tab_windows(state), ours)
            if relocate or changes:
                state["window_labels"] = window_labels()
                changes = plan_labels(titled, state.get("where") or {}, _tab_windows(state), ours)
                apply_labels(changes, ours, state["window_labels"])
                if any(not lb for _, lb in changes):
                    # 비워 Rex 기본 이름으로 돌아간 창만 실제 이름을 다시 읽는다(apply_labels 가
                    # 나머지는 이미 기록했다). 읽기가 실패해 빈 값이 오면 캐시를 지우지 않는다.
                    latest = window_labels()
                    if latest:
                        state["window_labels"] = latest

        time.sleep(5)


def _draw(lines):
    buf = "\033[H"
    for i, line in enumerate(lines):
        buf += line + "\033[K"
        if i < len(lines) - 1:
            buf += "\n"
    buf += "\033[J"
    sys.stdout.write(buf)
    sys.stdout.flush()


def main():
    sid = sys.argv[1] if len(sys.argv) > 1 else ""
    state = {
        "sessions": [],
        "maps": {},
        "usage": [],
        "where": {},
        "focus_block": None,
        "ui": {"sel": sid or None, "open": True, "open_cards": set(), "open_conv": set(),
               "scroll": 0, "follow": True, "msg": "", "here_sid": sid},
    }
    import select
    import termios
    import tty

    threading.Thread(target=usage_loop, args=(state,), daemon=True).start()
    threading.Thread(target=maps_loop, args=(state,), daemon=True).start()
    threading.Thread(target=focus_loop, args=(state,), daemon=True).start()

    stopping = {"on": False}

    def _stop(_signum, _frame):
        # 이름을 되돌리는 중에 시그널이 또 오면 무시한다(복구가 중간에 끊기지 않게)
        if stopping["on"] or state.get("closing"):
            return
        stopping["on"] = True
        raise SystemExit(0)

    # ⌘⇧I 로 칸이 닫히면 SIGHUP, 종료 요청이면 SIGTERM — finally 에서 이름을 되돌린다
    for sig in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGHUP", None)):
        if sig is not None:
            signal.signal(sig, _stop)

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    sys.stdout.write("\033[?25l\033[?1000h\033[?1006h")
    drawn, draw_now, size_now = None, True, None
    try:
        while not state["ui"].get("quit"):
            try:
                size = os.get_terminal_size()
                cols, rows = max(20, size.columns - 1), max(3, size.lines - 1)
            except OSError:
                cols, rows = 80, 24
            if (cols, rows) != size_now:
                size_now, draw_now = (cols, rows), True
            lines, _hits = render(state, cols, rows)
            # 같은 화면이면 터미널에 다시 쓰지 않는다(키 · 마우스 · 크기 변경 뒤에는 늘 그린다)
            if draw_now or lines != drawn:
                _draw(lines)
                drawn, draw_now = lines, False
            r, _, _ = select.select([sys.stdin], [], [], 2)
            if not r:
                continue
            data = os.read(fd, 256).decode(errors="ignore")
            events = re.findall(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])", data)
            if events:
                for b, x, y, kind in events:
                    if int(b) == 0 and kind != "M":
                        continue
                    handle_mouse(state, int(b), int(y), int(x) - 1)
            elif data.startswith("\x1b["):
                handle_key(state, data)
            else:
                for ch in data:
                    handle_key(state, ch)
            draw_now = True
            if state["ui"].get("jump"):
                target = state["ui"].pop("jump")
                jump(state, target)
            if state["ui"].get("watch"):
                watch_key = state["ui"].pop("watch")
                open_watch(state, state["ui"].get("sel"), watch_key)
    except KeyboardInterrupt:
        pass
    finally:
        # 복구 중에는 뒤따라온 시그널을 무시해 이름 · 터미널 복구가 끝까지 실행되게 한다
        stopping["on"] = True
        restore_labels(state)
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\033[?1000l\033[?1006l\033[?25h")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
