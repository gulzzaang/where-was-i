import { inPanel, isShown } from "./prefs.js";
import { PROVIDERS } from "../providers/index.js";
import { fullLabel } from "./report.js";

export const NOT_INSTALLED = "설치 안 됨";

const shownReading = (s) => (s.report?.status === "ok" ? s.report : s.lastGood);
const failureMessage = (s) => (s.report && s.report.status !== "ok" ? s.report.message : null);

function limitsRow(p, s, prefs) {
  const missing = s.installed === false;
  const on = isShown(prefs, p.id);
  const windows = (shownReading(s)?.windows ?? []).map((w) => {
    const offBarByDefault = w.offBarByDefault === true;
    return { id: w.id, long: fullLabel(w), offBarByDefault, on: on && isShown(prefs, p.id, w.id, offBarByDefault) };
  });
  return { provider: p, on, dim: missing, reason: missing ? NOT_INSTALLED : failureMessage(s), inPanel: inPanel(prefs, p.id), windows };
}

export function settingsRows(prefs, states, providers = PROVIDERS) {
  return providers.map((p) => limitsRow(p, states[p.id] ?? {}, prefs));
}
