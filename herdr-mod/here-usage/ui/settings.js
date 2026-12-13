// 팝업 뒷면 — 도구 · 창마다 줄(왼쪽 칸) · 팝업(오른쪽 칸)에 보일지, 막대, 줄에 올릴 세션 숫자.
// 기능 켜기 · 끄기(퍼센트 방식, 갱신 주기, 알림 …)는 Here 설정의 「사용량」 묶음에서 한다.
import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { SESSION_TITLE, iconButton, providerIcon, rule } from "./kit.js";
import { panelShell } from "./panel.js";
import { inPanel, isOnBar } from "../lib/prefs.js";
import { settingsRows } from "../lib/settings.js";

const PANEL_BOX_W = 40;
const WINDOW_INDENT = 21;
const SESSION_NUMBERS = [["context", "컨텍스트"], ["calls", "호출 수"], ["compactions", "압축 수"]];
const DATA_NOTE = "값: claude · codex · agy CLI 와 OpenCode Go 사용량 API 에서 직접 읽습니다(모델 호출 없음). 퍼센트 방식 · 갱신 주기 · 알림은 Here 설정의 「사용량」에서.";

function checkBox(on, t) {
  return div().size(13).rounded(3).border(1).border_color(on ? t.accent : t.input).bg(on ? t.accent : t.popover)
    .flex().items_center().justify_center().text_size(9).text_color(t.accent_foreground).child(on ? "✓" : "");
}

function toggling(onToggle) {
  return (_e, cx) => {
    onToggle();
    cx.notify();
  };
}

function withBox(row, { on, label, extra, onToggle }, t) {
  return row.gap(8).items_center().py(3).cursor_pointer()
    .on_click(toggling(onToggle))
    .child(checkBox(on, t))
    .children(label)
    .when(extra != null, (e) => e.child(div().text_color(t.dim).truncate().child(extra)));
}

function panelBox({ id, on, onToggle, inRow = false }, t) {
  return div().id(id).w(PANEL_BOX_W).flex_none().flex().justify_end().when(inRow, (e) => e.items_center().py(3)).cursor_pointer()
    .on_click(toggling(onToggle))
    .child(checkBox(on, t));
}

function check(box, t) {
  const { id, indent = 0, panel = null } = box;
  if (panel == null) return withBox(h_flex().id(id).pl(indent).rounded(4).hover((s) => s.bg(t.hover)), box, t);
  return h_flex().id(id).items_stretch().pl(indent).rounded(4)
    .hover((s) => s.bg(t.hover))
    .child(withBox(h_flex().id(`${id}-bar`).flex_1().min_w(0), box, t))
    .child(panelBox({ id: `${id}-panel`, on: panel.on, onToggle: panel.onToggle, inRow: true }, t));
}

const text = (content, color) => div().text_color(color).child(content);

function providerChecks(row, act, t) {
  const p = row.provider;
  const color = row.dim ? t.dim : t.foreground;
  const panel = { on: row.inPanel, onToggle: () => act.togglePanel(p.id) };
  const name = p.account ? `${p.name} · ${p.account}` : p.name;
  const head = check({ id: `p-${p.id}`, on: row.on, label: [providerIcon(p.id, p.icon, color), text(name, color)], onToggle: () => act.toggleProvider(p.id), extra: row.reason, panel }, t);
  const windows = row.windows.map((w) => check({
    id: `w-${p.id}-${w.id}`, on: w.on, label: [text(w.long, row.on ? t.muted : t.dim)], onToggle: () => act.toggleWindow(p.id, w.id, w.offBarByDefault), indent: WINDOW_INDENT,
  }, t));
  return [head, ...windows];
}

function header(canGoBack, act, t) {
  return h_flex().gap(6).items_center().h(24)
    .when(canGoBack, (e) => e.child(iconButton({ id: "hu-back", icon: "back", label: "한도로 돌아가기", enabled: true, onClick: (cx) => act.show("limits", cx) }, t)))
    .child(div().font_semibold().child("보일 것 고르기"));
}

function sessionChecks(prefs, act, t) {
  return v_flex().gap(1)
    .child(h_flex().items_center().pb(3)
      .child(div().flex_1().font_semibold().child(SESSION_TITLE))
      .child(panelBox({ id: "panel-session", on: inPanel(prefs, "session"), onToggle: () => act.togglePanel("session") }, t)))
    .children(SESSION_NUMBERS.map(([id, name]) => check({ id: `s-${id}`, on: isOnBar(prefs, id), label: [text(name, t.foreground)], onToggle: () => act.toggleOnBar(id) }, t)));
}

export function settingsPanel(canGoBack, states, panel) {
  const { t, act, prefs } = panel;
  return panelShell(panel)
    .child(header(canGoBack, act, t))
    .child(h_flex().items_center().text_size(11).text_color(t.dim)
      .child(div().child("줄")).child(div().flex_1()).child(div().child("팝업")))
    .child(v_flex().gap(1).children(settingsRows(prefs, states, panel.providers).flatMap((row) => providerChecks(row, act, t))))
    .child(rule(t))
    .child(check({ id: "opt-bars", on: prefs.showBars, label: [text("막대 보이기", t.foreground)], onToggle: act.toggleBars }, t))
    .child(rule(t))
    .child(sessionChecks(prefs, act, t))
    .child(div().text_size(10.5).text_color(t.dim).child(DATA_NOTE));
}
