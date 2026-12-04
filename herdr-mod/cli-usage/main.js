// CLI 사용량 — CodexBar CLI(codexbar usage --json)가 모은 값을 상태줄 한 줄로 보여 준다.
// CodexBar 앱 설정에서 켠 제공자만 나온다. 5분마다, 클릭하면 바로 다시 읽는다.
import { View, div } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, theme } from "herdr";

const CLI = "/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI";
const NAMES = { claude: "Claude", codex: "Codex", antigravity: "agy", opencodego: "OpenCode", opencode: "OpenCode", gemini: "Gemini", copilot: "Copilot" };
const HIDE = new Set(["copilot"]);
// agy 는 창 두 개가 모델 묶음이다(primary = Gemini, secondary = Claude·GPT).
const AGY = { primary: "Gemini", secondary: "Claude" };

function win(m) {
  if (!m) return "";
  if (m <= 300) return "5h";
  if (m <= 1440) return "일";
  if (m <= 10080) return "주";
  return "월";
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso), ms = d - Date.now();
  if (ms <= 0) return "곧";
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
  if (h >= 24) return `${Math.floor(h / 24)}일 ${h % 24}시간 뒤`;
  return h > 0 ? `${h}시간 ${m}분 뒤` : `${m}분 뒤`;
}

export default class CliUsage extends View {
  init(_props, cx) {
    this.rows = null; this.err = ""; this.busy = false; this.at = null;
    this.load(cx);
    cx.timer.every(300000, (cx) => this.load(cx));
  }

  load(cx) {
    if (this.busy) return;
    this.busy = true; cx.notify();
    cx.spawn(async (cx) => {
      try {
        const r = await exec(CLI, ["usage", "--json", "--no-color"], { timeout: 90000 });
        const list = JSON.parse(r.stdout || "[]");
        this.rows = (Array.isArray(list) ? list : []).filter((p) => !HIDE.has(p.provider)).map((p) => {
          const u = p.usage || {};
          // agy 는 extraRateWindows 에 Gemini · Claude 묶음의 5시간 · 주간이 따로 있다
          const extra = p.provider === "antigravity" ? (u.extraRateWindows || []) : [];
          const parts = extra.length ? extra.map((x) => ({
            group: /gemini/i.test(x.id || x.title) ? "Gemini" : "Claude",
            label: win(x.window?.windowMinutes),
            used: x.usageKnown === false ? null : Math.round(x.window?.usedPercent ?? 0),
            reset: x.window?.resetsAt,
          })) : ["primary", "secondary", "tertiary"].map((k) => u[k] && {
            label: p.provider === "antigravity" ? AGY[k] : win(u[k].windowMinutes),
            used: Math.round(u[k].usedPercent ?? 0),
            reset: u[k].resetsAt,
          }).filter(Boolean);
          return { name: NAMES[p.provider] || p.provider, parts, error: p.error ? String(p.error.message || p.error) : "" };
        });
        this.err = this.rows.length ? "" : (r.stderr || "값 없음").trim().slice(0, 200);
        if (!this.rows.length && /not found|No such file|ENOENT/i.test(this.err)) this.err = "CodexBar 앱이 없어 사용량을 못 읽음";
        this.at = new Date();
      } catch (e) {
        this.err = /not found|No such file|ENOENT/i.test(String(e)) ? "CodexBar 앱이 없어 사용량을 못 읽음" : String(e).slice(0, 200);
      }
      this.busy = false;
      cx.notify();
    });
  }

  render() {
    const t = theme();
    const color = (used) => used >= 80 ? t.blocked : used >= 50 ? t.working : (t.ansi2 || t.done);
    // 작은 막대: 회색 바탕에 쓴 만큼 색을 채운다
    const bar = (used) => div().w(12).h(3).rounded(2).bg(t.border).child(div().h_full().rounded(2).w(Math.max(1, Math.round(12 * Math.min(used, 100) / 100))).bg(color(used)));
    const row = h_flex().id("cli-usage").size_full().px(10).gap(10).items_center().justify_end().overflow_hidden()
      .bg(t.chrome).border_t(1).border_color(t.border).text_size(11.8).text_color(t.muted)
      .on_click((_e, cx) => this.load(cx));
    if (!this.rows) return row.child(div().text_color(t.dim).child(this.busy ? "사용량 읽는 중…" : (this.err || "사용량 없음")));
    for (const r of this.rows) {
      const tip = r.error ? `${r.name}: ${r.error}` :
        r.parts.map((p) => `${r.name} ${p.group ? p.group + " " : ""}${p.label} ` + (p.used === null ? "지금은 적용 안 됨" : `${p.used}% 사용 · 초기화 ${when(p.reset)}`)).join("\n");
      let item = h_flex().flex_none().id(`u-${r.name}`).gap(3).items_center().tooltip(tip).child(div().text_color(t.foreground).child(r.name));
      if (r.error || !r.parts.length) item = item.child(div().text_color(t.dim).child("?"));
      r.parts.forEach((p, i) => {
        if (p.group && p.group !== r.parts[i - 1]?.group) item = item.child(div().ml(i ? 6 : 0).text_color(t.muted).child(p.group));
        item = item.child(div().ml(i ? 4 : 0).text_color(t.dim).child(p.label));
        item = p.used === null ? item.child(div().text_color(t.dim).child("–"))
          : item.child(bar(p.used)).child(div().text_color(color(p.used)).child(`${p.used}%`));
      });
      row.child(item);
    }
    const age = this.at ? Math.round((Date.now() - this.at) / 60000) : null;
    row.tooltip(`${age ? age + "분 전" : "방금"} 읽음 · 클릭하면 다시 읽습니다 · 값은 CodexBar 가 가져옵니다`);
    return this.busy ? row.child(div().text_color(t.dim).child("↻")) : row;
  }
}
