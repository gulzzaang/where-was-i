// Here 설정(⌘⇧,) — 기능 등록부(features.js)의 기능을 묶음별로 켜고 끈다. 바꾸면 바로 shared("here.features") 에
// 쓰고, 모든 mod 가 다시 그려진다(다시 불러오기 없음). 마지막 쪽 「업데이트 · 파일」은 Here 업데이트 · Mods 관리 ·
// 설정 파일 열기 · 모두 기본값으로.
// 계산(줄 목록 · 키보드 이동 · 업데이트 결과)은 model.js 에 있고 node --test 로 시험한다.

import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex, ScrollHandle, TextView } from "gpui-base";
import { appHome, home, exec, theme, props, closeOverlay, run, shared, setShared, settings, keys, checking, window as herdrWindow } from "herdr";
import { KEY, GROUPS, FEATURES, withFeature } from "./features.js";
import {
  FILES,
  asStore,
  pagesOf,
  rowsFor,
  changedIds,
  resetGroup,
  defLabel,
  keyName,
  initialState,
  clampState,
  navigate,
  tailLines,
  updateView,
  ago,
  tildify,
  repoFrom,
  prettyKey,
  keyFor,
} from "./model.js";

// 설치 스크립트가 아래 자리표시를 저장소의 pmap.py 절대 경로로 바꿔 넣는다 — 저장소 폴더는 그 위
const PMAP = "__WWI_PMAP__";
// 업데이트 결과: { state: "running" | "done", code, lines, at } — 업데이트가 이 mod 를 다시 불러와도 남게 shared 에 둔다
const UPDATE_KEY = "here.settings.update";
const CLEAR = "#00000000";
const NAV_W = 170;
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const HINTS = "↑↓ 이동 · ←→ 값 · Space 켜기/끄기 · ⌫ 기본값 · Tab 목록 · Esc 닫기";

// 보는 사람마다의 편의(마지막으로 본 쪽)만 localStorage 에. 없거나 막혀도 동작한다.
const store = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* 안 남겨도 된다 */ } },
};

const message = (e) => String(e?.message ?? e).trim();
const firstLine = (s) => String(s ?? "").split("\n").map((l) => l.trim()).find(Boolean) ?? "";
/** 줄들을 Markdown 코드 블록 하나로(줄을 넘어 골라 복사할 수 있게). 펜스는 안의 ` 보다 길게. */
const codeBlock = (lines) => {
  const text = lines.join("\n");
  const longest = Math.max(0, ...(text.match(/`+/g) ?? []).map((s) => s.length));
  const fence = "`".repeat(Math.max(3, longest + 1));
  return `${fence}\n${text}\n${fence}`;
};

/** 초점 표시: 왼쪽 가장자리의 accent 막대(초점 줄 · 초점 목록 칸에만). */
const focusBar = (t) => div().absolute().left(0).top(9).bottom(9).w(3).rounded(2).bg(t.accent);

export default class HereSettings extends View {
  init(_props, cx) {
    this.pages = pagesOf(GROUPS);
    const asked = props()?.page ?? store.get("here-settings.page", null);
    this.nav = initialState(Math.max(0, this.pages.findIndex((p) => p.id === asked)));
    this.hover = null; // 마우스가 올라간 줄의 id(기본값으로 버튼을 보인다)
    this.errors = {}; // 파일 열기 실패: 줄 id → 이유
    this.copied = null; // 출력 복사한 시각
    this.childOf = {}; // 쪽 id → [초점 자리 번호 → 스크롤 영역의 몇 번째 자식](마지막 render 기준)
    this.scrolls = Object.fromEntries(this.pages.map((p) => [p.id, ScrollHandle.new()]));
    this.handle = cx.focus_handle();
    this.handle.focus();
    if (checking()) return;
    // 업데이트가 도는 동안만: 너무 오래 끝나지 않으면 「결과를 못 받음」으로 바뀌게 가끔 다시 그린다
    cx.timer.every(5000, (cx) => {
      if (shared(UPDATE_KEY)?.state === "running") cx.notify();
    });
  }

  async close() {
    for (const h of Object.values(this.scrolls ?? {})) {
      try { h.release(); } catch { /* 이미 놓음 */ }
    }
  }

  // 자료 ---------------------------------------------------------------------------------------

  repo() {
    return repoFrom(PMAP, `${home()}/.where-was-i`);
  }

  files() {
    const app = appHome();
    return [
      { id: "settings", label: "settings.json", hint: "Herdr 설정 — 확대 · 글꼴 · 소리 · 레이아웃 옵션", path: `${app}/settings.json`, text: true },
      { id: "keys", label: "keys.json", hint: "단축키", path: `${app}/keys.json`, text: true },
      { id: "layout", label: "main-progress.json", hint: "Here 레이아웃(진행 지도 화면)", path: `${app}/layouts/main-progress.json`, text: true },
      { id: "repo", label: "Here 저장소 폴더", hint: "Finder 로 엽니다", path: this.repo(), text: false },
    ];
  }

  /** 지금 쪽의 초점 자리(model.navigate 가 읽는 모양). */
  stopsFor(page, values) {
    if (page.kind === "group") {
      const rows = rowsFor(page.id, FEATURES, values);
      return [...rows, { id: "reset-group", kind: "button", disabled: !rows.some((r) => r.changed) }];
    }
    const running = updateView(shared(UPDATE_KEY), Date.now()).state === "running";
    return [
      { id: "update", kind: "button", disabled: running },
      { id: "mod-hub", kind: "button" },
      ...this.files().map((f) => ({ id: `open-${f.id}`, kind: "button" })),
      { id: "reset-all", kind: "button", confirm: true, disabled: !changedIds(FEATURES, values).length },
    ];
  }

  page() {
    return this.pages[this.nav.page] ?? this.pages[0];
  }

  // 동작 ---------------------------------------------------------------------------------------

  closeDialog() {
    const id = props()?.overlay;
    if (id) closeOverlay(id);
  }

  set(id, value) {
    setShared(KEY, withFeature(asStore(shared(KEY)), id, value));
  }

  apply(act, cx) {
    if (!act) return;
    if (act.type === "close") this.closeDialog();
    else if (act.type === "set") this.set(act.id, act.value);
    else if (act.type === "press") this.press(act.id, cx);
  }

  press(id, cx) {
    if (id === "reset-group") setShared(KEY, resetGroup(asStore(shared(KEY)), this.page().id, FEATURES));
    else if (id === "update") this.update(cx);
    else if (id === "mod-hub") {
      // 이 창을 먼저 닫고 연다(mod-hub 의 openMod 순서)
      this.closeDialog();
      run("mod.open", { name: "mod-hub" });
    } else if (id === "reset-all") setShared(KEY, {});
    else if (id.startsWith("open-")) this.open(id.slice(5), cx);
  }

  update(cx) {
    if (updateView(shared(UPDATE_KEY), Date.now()).state === "running") return;
    const script = `${this.repo()}/scripts/herdr_setup.py`;
    setShared(UPDATE_KEY, { state: "running", at: Date.now() });
    cx.spawn(async (cx) => {
      let code = -1;
      let text = "";
      try {
        const r = await exec("python3", [script, "update"], { timeout: 120000 });
        code = r.code;
        text = [r.stdout, r.stderr].filter(Boolean).join("\n");
      } catch (e) {
        text = `업데이트를 돌리지 못함: ${message(e)}`;
      }
      // cx 보다 먼저 shared 에 — 업데이트가 이 mod 를 다시 불러와도 새 화면이 결과를 읽는다
      setShared(UPDATE_KEY, { state: "done", code, lines: tailLines(text, 8), at: Date.now() });
      cx.notify();
    });
  }

  open(id, cx) {
    const f = this.files().find((x) => x.id === id);
    if (!f) return;
    const platform = herdrWindow()?.platform ?? "macos";
    const [cmd, args] = platform === "macos" ? ["open", f.text ? ["-t", f.path] : [f.path]] : ["xdg-open", [f.path]];
    delete this.errors[id];
    cx.spawn(async (cx) => {
      try {
        const r = await exec(cmd, args);
        if (r.code !== 0) this.errors[id] = firstLine(r.stderr || r.stdout) || `열지 못함(코드 ${r.code})`;
      } catch (e) {
        this.errors[id] = message(e);
      }
      cx.notify();
    });
  }

  copyOutput(lines, cx) {
    cx.write_to_clipboard(lines.join("\n"));
    this.copied = Date.now();
    cx.timer.after(3100, (cx) => cx.notify()); // 「복사함」 → 「복사」
    cx.notify();
  }

  // 초점 ---------------------------------------------------------------------------------------

  goPage(i, cx) {
    this.nav = { ...this.nav, page: i, zone: "nav", at: 0, confirm: null };
    store.set("here-settings.page", this.page().id);
    this.handle.focus();
    cx.notify();
  }

  focusStop(i, cx) {
    if (this.nav.zone !== "rows" || this.nav.at !== i) this.nav = { ...this.nav, zone: "rows", at: i, confirm: null };
    this.handle.focus();
    cx.notify();
  }

  /** 마우스로 버튼을 누름: 초점을 옮기고, 한 번 더 묻는 버튼이면 묻기부터. */
  clickStop(i, stops, cx) {
    const stop = stops[i];
    this.focusStop(i, cx);
    if (!stop || stop.disabled) return;
    if (stop.confirm && this.nav.confirm !== stop.id) {
      this.nav = { ...this.nav, confirm: stop.id };
      cx.notify();
      return;
    }
    this.nav = { ...this.nav, confirm: null };
    this.press(stop.id, cx);
  }

  setHover(id, hovered, cx) {
    const next = hovered ? id : this.hover === id ? null : this.hover;
    if (next === this.hover) return;
    this.hover = next;
    cx.notify();
  }

  key(e, cx) {
    const page = this.page();
    const stops = this.stopsFor(page, asStore(shared(KEY)));
    const r = navigate(this.nav, keyName(e), { pages: this.pages.length, stops });
    if (!r.handled) return;
    cx.stop_propagation();
    const moved = r.state.page !== this.nav.page;
    this.nav = r.state;
    if (moved) store.set("here-settings.page", this.page().id);
    this.apply(r.act, cx);
    if (r.act?.type === "close") return;
    // 키보드로 옮긴 초점 줄이 보이게
    const child = this.nav.zone === "rows" ? this.childOf[this.page().id]?.[this.nav.at] : null;
    if (child != null) this.scrolls[this.page().id]?.scroll_to_item(child);
    cx.notify();
  }

  // 그리기 조각 -----------------------------------------------------------------------------------

  button(t, id, label, onClick, opts = {}) {
    const { disabled = false, focused = false, busy = false } = opts;
    const inert = disabled || busy;
    return h_flex()
      .id(id)
      .flex_none()
      .gap(6)
      .items_center()
      .justify_center()
      .px(12)
      .h(28)
      .rounded(7)
      .border_1()
      .border_color(focused ? t.accent : t.border)
      .bg(t.raised)
      .text_size(12.5)
      .text_color(t.foreground)
      .when(disabled, (e) => e.opacity(0.45))
      .when(!inert, (e) => e.cursor_pointer().hover((s) => s.bg(t.hover)))
      .on_click((ev, cx) => {
        cx.stop_propagation();
        if (!inert) onClick(ev, cx);
      })
      .when(busy, (e) => e.child(div().flex_none().text_color(t.muted).frames(SPIN, 90)))
      .child(label);
  }

  // toggle · segments: better-config(herdr-mods, Apache-2.0)의 같은 이름 함수를 고쳐 씀 — THIRD_PARTY.md
  toggle(t, id, on, onClick) {
    return div()
      .id(id)
      .flex_none()
      .w(36)
      .h(20)
      .rounded(10)
      .p(1)
      .border_1()
      .border_color(on ? t.accent : t.input)
      .bg(on ? t.accent : t.raised)
      .flex()
      .items_center()
      .when(on, (e) => e.justify_end())
      .cursor_pointer()
      .on_click((ev, cx) => {
        cx.stop_propagation();
        onClick(ev, cx);
      })
      .child(div().w(16).h(16).rounded(8).bg(on ? t.accent_foreground : t.muted));
  }

  segments(t, id, choices, now, onPick) {
    return h_flex()
      .flex_none()
      .p(2)
      .gap(2)
      .rounded(8)
      .border_1()
      .border_color(t.border)
      .bg(t.background)
      .children(
        choices.map(([value, label]) => {
          const on = value === now;
          return div()
            .id(`${id}-${value}`)
            .px(10)
            .h(24)
            .flex()
            .items_center()
            .rounded(6)
            .border_1()
            .border_color(on ? t.border : CLEAR)
            .bg(on ? t.raised : CLEAR)
            .text_size(12.5)
            .text_color(on ? t.foreground : t.muted)
            .cursor_pointer()
            .when(!on, (e) => e.hover((s) => s.text_color(t.foreground)))
            .on_click((ev, cx) => {
              cx.stop_propagation();
              if (!on) onPick(value, cx);
            })
            .child(label);
        }),
      );
  }

  /** 줄 하나의 틀: 초점이면 accent 막대 + 옅은 바탕, 마우스를 올리면 옅은 바탕, 아래에 가는 선. */
  rowFrame(t, key, i, focused, last, left, right) {
    const inner = h_flex()
      .id(`hs-row-${key}`)
      .relative()
      .w_full()
      .gap(14)
      .pl(14)
      .pr(10)
      .py(10)
      .items_center()
      .rounded(8)
      .bg(focused ? t.hover : CLEAR)
      .hover((s) => s.bg(t.hover))
      .on_hover((h, cx) => this.setHover(key, h, cx))
      .on_click((_e, cx) => this.focusStop(i, cx))
      .when(focused, (e) => e.child(focusBar(t)))
      .child(v_flex().flex_1().min_w(0).gap(2).child(left))
      .child(h_flex().flex_none().gap(8).items_center().children(right));
    return v_flex().w_full().child(inner).when(!last, (e) => e.child(div().mx(14).h(1).bg(t.border)));
  }

  idLine(t, mono, text) {
    return div().pt(1).text_size(10.5).font_family(mono).text_color(t.dim).truncate().child(text);
  }

  featureRow(t, mono, r, i, last) {
    const focused = this.nav.zone === "rows" && this.nav.at === i;
    const set = (v, cx) => {
      this.focusStop(i, cx);
      if (v !== r.value) this.set(r.id, v);
    };
    const control =
      r.kind === "enum"
        ? this.segments(t, `hs-seg-${r.id}`, r.choices, r.value, set)
        : this.toggle(t, `hs-sw-${r.id}`, r.value === true, (_e, cx) => set(!(r.value === true), cx));
    const left = v_flex()
      .gap(2)
      .child(
        h_flex()
          .gap(7)
          .items_center()
          .child(div().min_w(0).truncate().text_size(13.5).text_color(t.foreground).child(r.label))
          .when(r.changed, (e) =>
            e.child(div().id(`hs-dot-${r.id}`).flex_none().w(6).h(6).rounded(3).bg(t.muted).tooltip(`기본값과 다름 — 기본값: ${defLabel(r)}`)),
          ),
      )
      .when(Boolean(r.hint), (e) => e.child(div().text_size(12).line_height("17px").text_color(t.muted).child(r.hint)))
      .child(this.idLine(t, mono, r.id));
    const reset = div()
      .id(`hs-reset-${r.id}`)
      .flex_none()
      .px(8)
      .h(24)
      .flex()
      .items_center()
      .rounded(6)
      .text_size(12)
      .text_color(t.muted)
      .cursor_pointer()
      .hover((s) => s.bg(t.raised).text_color(t.foreground))
      .tooltip(`기본값(${defLabel(r)})으로 · ⌫`)
      .on_click((_e, cx) => {
        cx.stop_propagation();
        set(r.def, cx);
      })
      .child("기본값으로");
    const showReset = r.changed && (focused || this.hover === r.id);
    return this.rowFrame(t, r.id, i, focused, last, left, showReset ? [reset, control] : [control]);
  }

  /** 업데이트 · 파일 쪽의 줄: 글 + (설명) + (고정폭 한 줄) + 버튼들. */
  actionRow(t, mono, key, i, last, { label, after = null, hint, line = null, error = null, note = null }, buttons) {
    const focused = this.nav.zone === "rows" && this.nav.at === i;
    const left = v_flex()
      .gap(2)
      .child(
        h_flex()
          .gap(8)
          .items_center()
          .child(div().min_w(0).truncate().text_size(13.5).text_color(t.foreground).child(label))
          .when(Boolean(after), (e) => e.child(div().flex_none().text_size(11.5).font_family(mono).text_color(t.dim).child(after))),
      )
      .when(Boolean(hint), (e) => e.child(div().text_size(12).line_height("17px").text_color(t.muted).child(hint)))
      .when(Boolean(note), (e) => e.child(note))
      .when(Boolean(line), (e) => e.child(this.idLine(t, mono, line)))
      .when(Boolean(error), (e) => e.child(div().text_size(12).text_color(t.blocked).child(error)));
    return this.rowFrame(t, key, i, focused, last, left, buttons(focused));
  }

  heading(t, text) {
    return div().px(14).pt(16).pb(4).text_size(11.5).font_semibold().text_color(t.dim).child(text);
  }

  // 쪽 ---------------------------------------------------------------------------------------

  navView(t, values) {
    const navFocus = this.nav.zone === "nav";
    return v_flex()
      .flex_none()
      .w(NAV_W)
      .h_full()
      .p(10)
      .gap(2)
      .border_r(1)
      .border_color(t.border)
      .child(div().px(10).pt(6).pb(14).text_size(15).font_semibold().text_color(t.foreground).child("Here 설정"))
      .children(
        this.pages.map((p, i) => {
          const on = i === this.nav.page;
          const n = p.kind === "group" ? rowsFor(p.id, FEATURES, values).filter((r) => r.changed).length : 0;
          const item = h_flex()
            .id(`hs-nav-${p.id}`)
            .relative()
            .gap(8)
            .px(10)
            .py(7)
            .items_center()
            .rounded(7)
            .cursor_pointer()
            .bg(on ? t.raised : CLEAR)
            .hover((s) => s.bg(on ? t.raised : t.hover))
            .on_click((_e, cx) => this.goPage(i, cx))
            .when(on && navFocus, (e) => e.child(focusBar(t)))
            .child(div().flex_1().min_w(0).truncate().text_size(13.5).text_color(on ? t.foreground : t.muted).child(p.label))
            .when(n > 0, (e) => e.child(div().id(`hs-nav-n-${p.id}`).flex_none().text_size(12).text_color(t.dim).tooltip(`기본값과 다른 기능 ${n}개`).child(String(n))));
          return p.kind === "files" ? v_flex().child(div().mx(10).my(6).h(1).bg(t.border)).child(item) : item;
        }),
      );
  }

  header(t, page, values) {
    let sub = "Here 를 새로 받고, 설정 파일을 엽니다";
    if (page.kind === "group") {
      const rows = rowsFor(page.id, FEATURES, values);
      const n = rows.filter((r) => r.changed).length;
      sub = `기능 ${rows.length}개${n ? ` · 기본값과 다름 ${n}개` : ""}`;
    }
    return h_flex()
      .flex_none()
      .w_full()
      .pl(26)
      .pr(14)
      .pt(16)
      .pb(10)
      .gap(12)
      .items_start()
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .gap(3)
          .child(div().text_size(19).font_semibold().text_color(t.foreground).child(page.label))
          .child(div().text_size(12.5).text_color(t.dim).child(sub)),
      )
      .child(
        div()
          .id("hs-close")
          .flex_none()
          .w(28)
          .h(28)
          .flex()
          .items_center()
          .justify_center()
          .rounded(7)
          .text_color(t.muted)
          .cursor_pointer()
          .hover((s) => s.bg(t.hover).text_color(t.foreground))
          .tooltip("닫기 (Esc)")
          .on_click(() => this.closeDialog())
          .child(svg("mods/here-settings/icons/x.svg").size(14).flex_none()),
      );
  }

  groupBody(t, mono, page, values) {
    const rows = rowsFor(page.id, FEATURES, values);
    this.childOf[page.id] = rows.map((_r, i) => i);
    return rows.map((r, i) => this.featureRow(t, mono, r, i, i === rows.length - 1));
  }

  footer(t, stops) {
    const i = stops.length - 1;
    const focused = this.nav.zone === "rows" && this.nav.at === i;
    return h_flex()
      .flex_none()
      .w_full()
      .h(50)
      .pl(26)
      .pr(16)
      .gap(12)
      .items_center()
      .border_t(1)
      .border_color(t.border)
      .child(div().flex_1().min_w(0).truncate().text_size(11.5).text_color(t.dim).child(HINTS))
      .child(this.button(t, "hs-reset-group", "이 묶음 기본값으로", (_e, cx) => this.clickStop(i, stops, cx), { disabled: stops[i].disabled, focused }));
  }

  filesBody(t, mono, values, stops) {
    const children = [];
    const map = [];
    const at = (stopId) => stops.findIndex((s) => s.id === stopId);
    const push = (el, stopId = null) => {
      if (stopId) map[at(stopId)] = children.length;
      children.push(el);
    };
    const hp = (k) => tildify(k, home());
    const btn = (id, label, opts = {}) => (focused) =>
      [this.button(t, `hs-btn-${id}`, label, (_e, cx) => this.clickStop(at(id), stops, cx), { focused, disabled: stops[at(id)]?.disabled, ...opts })];

    // 업데이트
    const upd = updateView(shared(UPDATE_KEY), Date.now());
    const status = {
      idle: null,
      running: "받는 중…",
      ok: upd.at ? `끝 · ${ago(Date.now() - upd.at)}` : "끝",
      failed: `실패(코드 ${upd.code ?? "?"})${upd.at ? ` · ${ago(Date.now() - upd.at)}` : ""}`,
      lost: "결과를 받지 못함 — 업데이트 중에 이 창이 다시 불러와졌을 수 있습니다",
    }[upd.state];
    push(this.heading(t, "업데이트"));
    push(
      this.actionRow(t, mono, "update", at("update"), false, {
        label: "Here 업데이트",
        hint: "저장소를 새로 받고(git pull) 바뀐 mod 파일만 다시 복사합니다",
        line: hp(this.repo()),
        note: status ? div().text_size(12).text_color(upd.state === "failed" ? t.blocked : t.dim).child(status) : null,
      }, btn("update", upd.state === "running" ? "업데이트 중" : "업데이트", { busy: upd.state === "running" })),
      "update",
    );
    if (upd.lines.length && upd.state !== "running") push(this.output(t, upd));
    const hubKey = prettyKey(keyFor(keys(), "mod.open:mod-hub") ?? "cmd-shift-m");
    push(
      this.actionRow(t, mono, "mod-hub", at("mod-hub"), true, {
        label: "Mods 관리",
        after: hubKey,
        hint: "Herdr 의 mod 목록 — 켜기 · 끄기 · 업데이트 · 지우기",
      }, btn("mod-hub", "열기")),
      "mod-hub",
    );

    // 파일 열기
    push(this.heading(t, "파일 열기"));
    const files = this.files();
    files.forEach((f, n) => {
      push(
        this.actionRow(t, mono, `open-${f.id}`, at(`open-${f.id}`), n === files.length - 1, {
          label: f.label,
          hint: f.hint,
          line: hp(f.path),
          error: this.errors[f.id] ?? null,
        }, btn(`open-${f.id}`, "열기")),
        `open-${f.id}`,
      );
    });

    // 되돌리기
    push(this.heading(t, "되돌리기"));
    const changed = changedIds(FEATURES, values).length;
    const asking = this.nav.confirm === "reset-all";
    const i = at("reset-all");
    push(
      this.actionRow(t, mono, "reset-all", i, true, {
        label: "모든 기능 기본값으로",
        hint: asking
          ? `기본값과 다른 기능 ${changed}개를 모두 되돌릴까요? Enter 되돌리기 · Esc 취소`
          : changed
            ? `기본값과 다른 기능 ${changed}개를 모두 처음 값으로 되돌립니다`
            : "모든 기능이 기본값입니다",
      }, (focused) =>
        asking
          ? [
              this.button(t, "hs-btn-reset-cancel", "취소", (_e, cx) => {
                this.focusStop(i, cx);
                this.nav = { ...this.nav, confirm: null };
                cx.notify();
              }),
              this.button(t, "hs-btn-reset-all", "되돌리기", (_e, cx) => this.clickStop(i, stops, cx), { focused }),
            ]
          : [this.button(t, "hs-btn-reset-all", "되돌리기…", (_e, cx) => this.clickStop(i, stops, cx), { focused, disabled: !changed })],
      ),
      "reset-all",
    );
    this.childOf[FILES] = map;
    return children;
  }

  /** 업데이트의 마지막 출력(줄마다 골라 복사할 수 있고, 복사 버튼은 전부). */
  output(t, upd) {
    const copiedNow = this.copied && Date.now() - this.copied < 3000;
    // 바탕 · 테두리는 Markdown 코드 블록이 그린다(겹쳐 그리지 않음)
    return v_flex()
      .mx(14)
      .mt(2)
      .mb(10)
      .gap(4)
      .child(
        h_flex()
          .items_center()
          .child(div().flex_1().text_size(11.5).text_color(t.dim).child("마지막 출력"))
          .child(
            div()
              .id("hs-copy-out")
              .flex_none()
              .px(8)
              .h(22)
              .flex()
              .items_center()
              .rounded(6)
              .text_size(11.5)
              .text_color(t.muted)
              .cursor_pointer()
              .hover((s) => s.bg(t.hover).text_color(t.foreground))
              .on_click((_e, cx) => this.copyOutput(upd.lines, cx))
              .child(copiedNow ? "복사함" : "복사"),
          ),
      )
      .child(
        div()
          .w_full()
          .text_size(11.5)
          .line_height("17px")
          .text_color(t.muted)
          .child(TextView.markdown(`hs-out-${upd.at}`, codeBlock(upd.lines)).selectable(true)),
      );
  }

  render(cx) {
    const t = theme();
    const values = asStore(shared(KEY));
    const mono = settings()?.font ?? "JetBrains Mono";
    let page = this.page();
    let stops = this.stopsFor(page, values);
    this.nav = clampState(this.nav, { pages: this.pages.length, stops });
    page = this.page();
    stops = this.stopsFor(page, values);
    const body = page.kind === "group" ? this.groupBody(t, mono, page, values) : this.filesBody(t, mono, values, stops);
    return h_flex()
      .id("here-settings")
      .track_focus(this.handle)
      .on_key_down((e, cx) => this.key(e, cx))
      .size_full()
      .min_h(0)
      .items_start()
      .bg(t.popover)
      .text_color(t.foreground)
      .text_size(13)
      .child(this.navView(t, values))
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .h_full()
          .child(this.header(t, page, values))
          .child(
            v_flex()
              .id(`hs-body-${page.id}`)
              .flex_1()
              .min_h(0)
              .w_full()
              .overflow_y_scrollbar()
              .track_scroll(this.scrolls[page.id])
              .pl(12)
              .pr(14)
              .pb(14)
              .children(body),
          )
          .when(page.kind === "group", (e) => e.child(this.footer(t, stops))),
      );
  }
}
