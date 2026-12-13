// 아래 줄 — 도구마다 아이콘 하나, 창마다 막대 · 숫자. 좁아지면 막대 → 창 이름 → 리셋 시간 차례로 뺀다.
import { div, svg } from "gpui-kit";
import { HoverCard, h_flex } from "gpui-base";
import { DIMMED, ICON_SIZE, accountPill, activeAccountDot, divider, levelColor, limitNumberColor, modIcon, providerIcon, sessionNumberColor, usageBar } from "./kit.js";
import { DENSITY } from "../lib/view.js";
import { PANEL_CLOSE_DELAY_MS } from "../lib/mod.js";

const BAR_W = 30;
const PANEL_OPEN_DELAY_MS = 350;
const ACCOUNT_TAG_GAP = 4;

const label = (text, t) => div().flex_none().whitespace_nowrap().text_size(10.5).text_color(t.dim).child(text);
// agy 의 모델 묶음(G · C/G) 머리
const pool = (text, t) => div().flex_none().whitespace_nowrap().text_size(10.5).font_semibold().text_color(t.muted).child(text);

function groupIcon(g, t) {
  const icon = providerIcon(g.providerId, g.icon, t.foreground);
  if (g.tag == null) return icon;
  return h_flex().gap(ACCOUNT_TAG_GAP).items_center().flex_none().child(icon).child(accountPill(g.tag, t));
}

function segment(s, density, t) {
  return h_flex().gap(5).items_center().flex_none()
    .when(density < DENSITY.NO_LABELS, (e) => e.child(label(s.short, t)))
    .when(density === DENSITY.FULL, (e) => e.child(usageBar(BAR_W, s.fill, s.tick, levelColor(s.level, t), t)))
    .child(div().whitespace_nowrap().text_color(limitNumberColor(s.level, s.text, t)).child(density === DENSITY.BRIEF ? s.brief : s.text));
}

function providerGroup(g, density, t) {
  const row = h_flex().id(`hu-${g.providerId}`).gap(density === DENSITY.FULL ? 10 : 8).items_center().flex_none()
    .opacity(g.dim ? DIMMED : 1)
    .when(g.active === true, (e) => e.child(activeAccountDot(t)))
    .child(groupIcon(g, t))
    .when(g.mark != null, (e) => e.child(div().text_color(t.dim).child(g.mark)));
  g.segments.forEach((s, i) => {
    if (s.group && s.group !== g.segments[i - 1]?.group) row.child(pool(s.group, t));
    row.child(segment(s, density, t));
  });
  return row;
}

function sessionSegment(n, density, t) {
  return h_flex().gap(5).items_center().flex_none()
    .when(n.label != null, (e) => e.child(label(n.label, t)))
    .when(n.icon != null, (e) => e.child(svg(modIcon(n.icon)).size(ICON_SIZE).text_color(t.dim)))
    .when(n.fill != null && density === DENSITY.FULL, (e) => e.child(usageBar(BAR_W, n.fill, null, levelColor(n.level, t), t)))
    .child(div().whitespace_nowrap().text_color(sessionNumberColor(n.level, n.text, t)).child(n.text));
}

function sessionNumbers(numbers, density, t) {
  return h_flex().gap(density === DENSITY.FULL ? 10 : 8).items_center().flex_none()
    .children(numbers.map((n) => sessionSegment(n, density, t)));
}

function limitsTrigger({ model, numbers, density, prefix, onHover, onClick }, t) {
  const content = h_flex().id("hu-content").gap(14).items_center().flex_none().on_hover(onHover)
    .when(onClick != null, (e) => e.cursor_pointer().tooltip("누르면 다시 읽습니다").on_click((_e, cx) => onClick(cx)));
  if (prefix) content.child(label(prefix, t));
  if (numbers.length) {
    content.child(sessionNumbers(numbers, density, t));
    if (!model.empty) content.child(divider(t));
  }
  if (model.empty) content.child(div().id("hu-empty").child(svg(modIcon("gauge")).size(14).text_color(t.dim)));
  model.groups.forEach((g, i) => {
    if (i > 0) content.child(divider(t));
    content.child(providerGroup(g, density, t));
  });
  return content;
}

// bar.panel 이 null 이면(usage.panel 꺼짐) 팝업 없이 줄만 그리고, 줄을 누르면 다시 읽는다.
export function statusBar(bar, t) {
  const root = h_flex().id("root").size_full().px(12).items_center().justify_end().overflow_hidden()
    .bg(t.chrome).when(bar.border !== false, (e) => e.border_t(1).border_color(t.border)).text_size(11.8).text_color(t.muted)
    .on_size_change(bar.onResize);
  if (bar.panel == null) return root.child(limitsTrigger(bar, t));
  return root.child(HoverCard.new("hu-panel").anchor("bottom_right").open_delay(PANEL_OPEN_DELAY_MS).close_delay(PANEL_CLOSE_DELAY_MS)
    .trigger(limitsTrigger({ ...bar, onClick: null }, t))
    .content(bar.panel));
}
