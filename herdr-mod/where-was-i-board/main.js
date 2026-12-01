// where was i — 세션 보드.
// 모든 에이전트 칸을 「기다리는 중 · 작업 중」으로 묶고, 오래 기다린 칸을 위에 둔다.
// 상태는 herdr 의 agents()(실시간), 「다음 · 하는 일」 한 줄은 pmap.py board(보일 때만 10초마다).
// 좁게(props 없음): 사이드바 블록. 넓게(props.wide): 가운데 창, 두 칸을 나란히.
// 보기 · 이동만 한다. 메시지 보내기 · 승인 같은 조작은 넣지 않는다.
import { View, div, image, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { agents, spaces, run, theme, props, exec, home, checking, nextCommand, openOverlay, closeOverlay } from "herdr";

const SCRIPT_PATH = "__WWI_PMAP__";
const SCRIPT = () => (SCRIPT_PATH.startsWith("__") ? `${home()}/Documents/where-was-i/pmap.py` : SCRIPT_PATH);
const ICON = (n) => `mods/workspace-chrome/${n}.svg`;

// 기다리는 중 = 막힘(승인 · 질문) + 끝남(안 본 것). done 은 보고 나면 idle 이 된다.
const GROUP = { blocked: "wait", done: "wait", working: "work" };
const GROUPS = [
  { id: "wait", label: "기다리는 중" },
  { id: "work", label: "작업 중" },
];  // 쉬는 중은 보드에 두지 않는다 — 기존 herdr Agents 목록에 다 나온다
const STATUS_WORD = { blocked: "승인 · 답 대기", done: "끝남", working: "작업 중", idle: "쉬는 중" };

function ago(ms) {
  const m = Math.floor(ms / 60000);
  if (m < 1) return "방금";
  if (m < 60) return `${m}분`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}시간` : `${Math.floor(h / 24)}일`;
}

// 제목 앞의 상태 표시(스피너 · 기호)를 뗀다 — herdr 기본 Agents 목록과 같은 규칙
const clean = (s) => (s ?? "").replace(/^(?:\[ [!.] \] |[✋⏳]\uFE0F?(?=\s)|(?!(?:\p{Emoji}\uFE0F|[#*]\u20E3))[^\p{L}\p{N}\p{Ps}\p{Pi}\p{Emoji_Presentation}])+/u, "").trim();

function icon(p, size, color) {
  if (!p?.icon) return null;
  return p.tint ? svg(p.icon).size(size).flex_none().text_color(color) : image(p.icon).w(size).h(size).flex_none();
}

export default class Board extends View {
  init(_props, cx) {
    this.wide = !!props()?.wide;
    this.folded = new Set();
    this.info = {};
    this.loaded = false;  // 첫 load 가 끝났는지 — 그 전에는 since 를 채우지 않는다
    this.busy = false;
    this.lastRender = Date.now();  // 보드가 그려진 마지막 시각 — 숨어 있으면 pmap 을 부르지 않는다
    // 칸마다 마지막 상태와 바뀐 시각 — herdr 기본 Agents 목록과 같은 방식(재시작해도 남게)
    try { this.changed = JSON.parse(localStorage.getItem("changed") ?? "{}"); } catch { this.changed = {}; }
    if (!this.changed || typeof this.changed !== "object") this.changed = {};
    if (this.wide && props()?.changed) this.changed = { ...this.changed, ...props().changed };
    if (checking()) return;
    if (!this.wide) {
      // herdr 명령: where-was-i-board.wide — 넓게 띄우기, where-was-i-board.next — 가장 오래 기다린 칸으로
      cx.spawn(async (cx) => {
        for (;;) {
          const c = await nextCommand();
          if (c === "wide") this.openWide();
          if (c === "next") this.jumpWaiting();
          cx.notify();
        }
      });
    }
    this.load(cx);
    cx.timer.every(10000, (cx) => this.load(cx));
    cx.timer.every(30000, (cx) => cx.notify());
  }

  openWide() {
    if (this.wideId) { closeOverlay(this.wideId); this.wideId = null; return; }
    this.wideId = openOverlay({ mod: "where-was-i-board", kind: "dialog", width: 760, height: 560, props: { wide: true, changed: this.changed } });  // 넓은 보드도 같은 시각을 쓰게 넘긴다
  }

  jumpWaiting() {
    const w = this.sorted().filter((a) => GROUP[a.status] === "wait");
    if (w.length) run("pane.focus", { pane: w[0].pane });
  }

  load(cx) {
    if (this.busy) return;
    // 숨은 블록은 herdr 가 render 하지 않는다 — 마지막 render 가 45초 넘었으면 부르지 않는다(보이면 30초마다 다시 그린다)
    if (Date.now() - this.lastRender > 45000) return;
    this.busy = true;
    cx.spawn(async (cx) => {
      try {
        const r = await exec("python3", [SCRIPT(), "board"], { timeout: 30000 });
        this.info = JSON.parse(r.stdout || "{}");
      } catch (e) { /* 다음 줄이 없어도 보드는 그린다 */ }
      this.busy = false;
      this.loaded = true;
      cx.notify();
    });
  }

  track(list, now) {
    let dirty = false;
    for (const a of list) {
      const s = a.status === "done" ? "idle" : a.status;
      const prev = this.changed[a.address];
      if (prev?.s === s) continue;
      // 첫 load 전에는 pmap 정보가 없다 — now 로 저장하면 since 를 영영 못 쓴다
      if (!prev && !this.loaded) continue;
      // 처음 보는 칸만 pmap 이 준 상태 시각으로 채운다 — 「방금」이 덜 나오게.
      // 이미 추적하던 칸이 바뀌면 바뀐 시각이 지금이다.
      this.changed[a.address] = { s, at: prev ? now : this.info[a.address]?.since || now };
      dirty = true;
    }
    if (!dirty) return;
    // 30일 넘게 안 보인 칸 기록은 지운다(herdr 기본 Agents 목록과 같은 규칙)
    const listed = new Set(list.map((a) => a.address));
    for (const [k, c] of Object.entries(this.changed)) if (!listed.has(k) && now - c.at > 30 * 86400000) delete this.changed[k];
    localStorage.setItem("changed", JSON.stringify(this.changed));
  }

  since(a) { return this.changed[a.address]?.at || this.info[a.address]?.since || Date.now(); }

  // 기다리는 중 · 작업 중은 오래된 것이 위
  sorted() {
    const list = agents();
    this.track(list, Date.now());
    const order = { wait: 0, work: 1 };
    return [...list].sort((x, y) => {
      const gx = order[GROUP[x.status]] ?? 2, gy = order[GROUP[y.status]] ?? 2;
      if (gx !== gy) return gx - gy;
      if (GROUP[x.status] === "wait" && x.status !== y.status) return x.status === "blocked" ? -1 : 1;
      return this.since(x) - this.since(y);
    });
  }

  // 이름: where was i 패널과 같은 규칙 — 직접 지은 탭 이름 → 에이전트가 단 제목 → 세션 이름
  tabName(a) {
    const generic = ["Claude Code", "agy", "opencode", "copilot", "codex"];
    if (a.tab_name && !generic.includes(a.tab_name) && !/^\d+$/.test(a.tab_name)) return a.tab_name;
    const live = clean(a.title);
    if (live && !generic.includes(live) && !/^[~/]/.test(live)) return live;
    return this.info[a.address]?.name || a.tab_name || a.address;
  }

  // 두 번째 줄: 다음 할 일 → 지금 하는 것 → 마지막 지시 → 마지막 말
  sub(a) {
    const i = this.info[a.address];
    if (!i) return null;
    if (i.next) return { k: "다음", v: i.next + (i.left > 1 ? `  (남은 ${i.left})` : "") };
    if (a.status === "working" && i.now) return { k: "지금", v: i.now };
    if (i.doing) return { k: "하던 일", v: i.doing };
    if (i.said) return { k: "마지막 말", v: i.said };
    return null;
  }

  badge(t, a) {
    const c = t[a.status] ?? t.dim;
    if (a.status === "working") return svg(ICON("spinner")).size(12).flex_none().text_color(t.working).spin(900);
    if (a.status === "blocked" && !this.wide) return div().size(14).flex_none().rounded(4).bg(c + "26").text_size(10.5).font_bold().text_color(c).flex().items_center().justify_center().child("!");
    if (a.status === "blocked") return div().flex_none().px(6).h(18).rounded(5).bg(c + "26").text_size(10.5).font_semibold().text_color(c).flex().items_center().child("나를 기다림");
    if (a.status === "done") return div().size(8).flex_none().rounded(4).bg(c);
    return div().size(8).flex_none().rounded(4).border(1.5).border_color(t.idle ?? t.dim);
  }

  row(t, a, now) {
    const s = this.sub(a);
    const wait = GROUP[a.status] === "wait";
    const mins = now - this.since(a);
    const timeWord = a.status === "working" ? (mins < 60000 ? "방금 시작" : `${ago(mins)}째`) : a.status === "idle" ? `${ago(mins)} 전` : this.wide ? `${ago(mins)} 기다림` : ago(mins);
    const urgent = wait && mins > 10 * 60000;
    return v_flex()
      .id(`b-${a.address}`)
      .px(8)
      .py(6)
      .gap(2)
      .flex_none()
      .rounded(8)
      .when(a.focused, (el) => el.bg(t.selected))
      .when(this.wide, (el) => el.border(1).border_color(t.border).bg(t.raised ?? t.chrome))
      .cursor_pointer()
      .hover((el) => el.bg(t.hover))
      .on_click(() => {
        run("pane.focus", { pane: a.pane });
        if (this.wide && props()?.overlay) closeOverlay(props().overlay);
      })
      .child(h_flex().gap(8).items_center()
        .when(Boolean(icon(a.program, 15, t.foreground)), (el) => el.child(icon(a.program, 15, t.foreground)))
        .child(div().flex_1().min_w(0).truncate().text_size(12.5)
          .text_color(a.status === "idle" ? t.muted : t.foreground)
          .child(this.tabName(a)))
        .when(this.wide, (el) => el.child(div().flex_none().text_size(10.5).text_color(t.dim).child(a.space_name)))
        .child(div().flex_none().text_size(11).text_color(urgent ? t.blocked : t.dim).child(timeWord))
        .child(this.badge(t, a)))
      .when(Boolean(s), (el) => el.child(h_flex().pl(23).gap(5).text_size(11.5).min_w(0)
        .child(div().flex_none().text_color(t.dim).child(s.k))
        .child(div().flex_1().min_w(0).truncate().text_color(t.muted).child(s.v))));
  }

  header(t, g, n) {
    const open = !this.folded.has(g.id);
    const color = g.id === "wait" && n ? t.blocked : t.dim;
    return h_flex()
      .id(`g-${g.id}`)
      .px(8).pt(10).h(30).flex_none().gap(6).items_center()
      .text_size(11.5).font_medium().cursor_pointer()
      .on_click((_e, cx) => { if (open) this.folded.add(g.id); else this.folded.delete(g.id); cx.notify(); })
      .child(div().text_color(color).child(g.label))
      .child(div().text_color(t.dim).child(String(n)))
      .child(div().flex_1())
      .when(!this.wide, (el) => el.child(svg(ICON(`chevron-${open ? "down" : "right"}`)).size(11).text_color(t.dim)));
  }

  render(cx) {
    const t = theme();
    const now = Date.now();
    this.lastRender = now;
    const list = this.sorted().filter((a) => GROUP[a.status]);
    const by = (id) => list.filter((a) => GROUP[a.status] === id);

    const title = h_flex().px(16).h(41).pt(14).pb(5).flex_none().items_center().justify_between()
      .child(div().text_size(11.5).font_medium().text_color(t.dim).child(this.wide ? "세션 보드 — 누르면 그 칸으로" : "세션 보드"))
      .child(div().id("b-wide").text_size(11).text_color(t.dim).cursor_pointer()
        .hover((el) => el.text_color(t.foreground))
        .tooltip(this.wide ? "닫기 (Esc)" : "넓게 보기 (⌘⌥A)")
        .on_click(() => (this.wide ? closeOverlay(props().overlay) : this.openWide()))
        .child(this.wide ? "닫기" : "넓게"));

    if (this.wide) {
      const col = (g) => v_flex().flex_1().h_full().min_w(0).min_h(0).gap(6)
        .child(this.header(t, g, by(g.id).length))
        .child(v_flex().id(`col-${g.id}`).flex_1().min_h(0).gap(6).overflow_y_scrollbar()
          .children(by(g.id).map((a) => this.row(t, a, now))));
      return v_flex().size_full().bg(t.chrome).text_size(13)
        .child(title)
        .child(h_flex().flex_1().min_h(0).items_start().px(12).pb(12).gap(12).children(GROUPS.map(col)));
    }

    const rows = GROUPS.flatMap((g) => {
      const m = by(g.id);  // 세션이 없어도 묶음 머리는 남긴다(박정욱 12-01)
      return [this.header(t, g, m.length), ...(this.folded.has(g.id) ? [] : m.map((a) => this.row(t, a, now)))];
    });
    return v_flex().size_full().min_h(0).bg(t.chrome).border_t(1).border_color(t.border).text_size(13)
      .child(title)
      .child(v_flex().id("b-list").flex_1().min_h(0).px(8).gap(2).overflow_y_scrollbar().children(rows));
  }
}
