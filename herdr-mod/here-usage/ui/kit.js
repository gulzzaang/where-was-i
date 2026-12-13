// 공통 조각 — 색은 theme() 이름만 쓴다(hex 없음).
// 주인공은 하나: 80% 이상 쓴 창만 강한 색(blocked), 50~80% 는 약한 경고(working), 나머지는 평범 · 흐리게.
import { div, image, svg } from "gpui-kit";
import { PROVIDERS } from "../providers/index.js";
import { MOD } from "../lib/mod.js";

export const NO_READING = "--";
export const SESSION_TITLE = "이 세션";
export const DIMMED = 0.55;
export const LEFT_COLUMN_W = 64;
export const PERCENT_COLUMN_W = 36;
export const ICON_SIZE = 13;

export const modIcon = (name) => `mods/${MOD}/icons/${name}.svg`;

const ONE_COLOR_GLYPHS = new Set(PROVIDERS.filter((p) => p.oneColorGlyph).map((p) => p.id));

export function providerIcon(id, path, color) {
  return ONE_COLOR_GLYPHS.has(id) ? svg(path).size(ICON_SIZE).text_color(color) : image(path).size(ICON_SIZE);
}

// 막대 채움 색
export function levelColor(level, t) {
  if (level === "hot") return t.blocked;
  if (level === "warn") return t.working;
  if (level === "zero" || level === "unknown") return t.dim;
  return t.muted;
}

// 숫자 색 — 평범한 값은 글자색, 0% 와 「--」 는 흐리게
export function limitNumberColor(level, text, t) {
  if (text === NO_READING || level === "zero" || level === "unknown") return t.dim;
  if (level === "hot") return t.blocked;
  if (level === "warn") return t.working;
  return t.foreground;
}

export function sessionNumberColor(level, text, t) {
  if (level === "hot" || level === "warn") return levelColor(level, t);
  return text === NO_READING ? t.dim : t.foreground;
}

export function usageBar(width, fill, tick, color, t) {
  return div().relative().w(width).h(4).rounded(2).bg(t.border).flex_none()
    .when(fill > 0, (b) => b.child(div().absolute().left(0).top(0).h(4).rounded(2).w(Math.max(2, Math.round(width * fill))).bg(color)))
    .when(tick != null, (b) => b.child(div().absolute().top(-2).left(Math.round(width * tick)).w(1).h(8).bg(t.foreground).opacity(0.6)));
}

const ACTIVE_ACCOUNT_DOT_SIZE = 6;
export const activeAccountDot = (t) => div().size(ACTIVE_ACCOUNT_DOT_SIZE).rounded(ACTIVE_ACCOUNT_DOT_SIZE / 2).bg(t.accent).flex_none();

// 두 번째 계정 표시(줄) · 계정 이름(팝업)
export const accountPill = (text, t) => div().flex_none().whitespace_nowrap().px(4).rounded(3).bg(t.raised).text_size(10).text_color(t.muted).child(text);

export const divider = (t) => div().w(1).h(14).bg(t.border).flex_none();

export const rule = (t) => div().h(1).bg(t.border).flex_none();

export function iconButton({ id, icon, label, enabled, onClick }, t) {
  return div().id(id).size(24).rounded(5).flex().items_center().justify_center().tooltip(label)
    .when(enabled, (e) => e.cursor_pointer().hover((s) => s.bg(t.hover)).on_click((_e, cx) => onClick(cx)))
    .child(svg(modIcon(icon)).size(14).text_color(enabled ? t.muted : t.dim));
}

export function numberCell(width, text) {
  return div().w(width).flex_none().flex().justify_end().whitespace_nowrap().child(text);
}
