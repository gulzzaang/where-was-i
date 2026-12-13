// 팝업의 설정(톱니)에서 고르는 것: 도구 · 창마다 줄에 보일지, 팝업에 보일지, 접힘, 막대, 줄의 세션 숫자.
// 기능 켜기 · 끄기(usage.*)는 Here 기능 등록부가 맡고, 여기는 그 안의 세부 선택만.
const listOf = (p, key) => [...(p?.[key] ?? [])];

const normalize = (p) => ({
  hidden: listOf(p, "hidden"),
  hiddenWindows: listOf(p, "hiddenWindows"),
  shownWindows: listOf(p, "shownWindows"),
  showBars: p?.showBars !== false,
  sessionOnBar: listOf(p, "sessionOnBar"),
  panelHidden: listOf(p, "panelHidden"),
  folded: listOf(p, "folded"),
});

export function effectivePrefs(saved, layoutPresets) {
  return normalize(saved ?? layoutPresets);
}

const windowKey = (providerId, windowId) => `${providerId}:${windowId}`;

export function isShown(prefs, providerId, windowId, offBarByDefault = false) {
  if (prefs.hidden.includes(providerId)) return false;
  if (windowId == null) return true;
  const key = windowKey(providerId, windowId);
  return offBarByDefault ? (prefs.shownWindows ?? []).includes(key) : !prefs.hiddenWindows.includes(key);
}

const flip = (list, item) => (list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);

export function toggleProvider(prefs, providerId) {
  return { ...normalize(prefs), hidden: flip(prefs.hidden, providerId) };
}

export function toggleWindow(prefs, providerId, windowId, offBarByDefault = false) {
  const n = normalize(prefs);
  const key = windowKey(providerId, windowId);
  return offBarByDefault ? { ...n, shownWindows: flip(n.shownWindows, key) } : { ...n, hiddenWindows: flip(n.hiddenWindows, key) };
}

export function toggleShowBars(prefs) {
  return { ...normalize(prefs), showBars: !prefs.showBars };
}

export const isOnBar = (prefs, row) => prefs.sessionOnBar.includes(row);

export function toggleOnBar(prefs, row) {
  return { ...normalize(prefs), sessionOnBar: flip(prefs.sessionOnBar, row) };
}

export const inPanel = (prefs, id) => !(prefs.panelHidden ?? []).includes(id);

export function togglePanel(prefs, id) {
  const n = normalize(prefs);
  return { ...n, panelHidden: flip(n.panelHidden, id) };
}

export const isFolded = (prefs, providerId) => (prefs.folded ?? []).includes(providerId);

export function toggleFolded(prefs, providerId) {
  const n = normalize(prefs);
  return { ...n, folded: flip(n.folded, providerId) };
}
