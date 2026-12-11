// CLI 사용량 — 저장소의 usage.py 가 모은 값(CodexBar 와 같은 JSON 모양)을 상태줄 한 줄로 보여 준다.
// 이 맥에 있고 쓴 기록이 있는 CLI 만 나온다. 5분마다, 클릭하면 바로 다시 읽는다.
import { View, div, svg, image } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, theme } from "herdr";

// 설치 때 __WWI_PMAP__ 가 저장소의 pmap.py 경로로 바뀐다 — usage.py 는 같은 폴더에 있다
const USAGE = "__WWI_PMAP__".replace(/pmap\.py$/, "usage.py");
const NAMES = { claude: "Claude", codex: "Codex", antigravity: "agy", opencodego: "OpenCode", opencode: "OpenCode", gemini: "Gemini", copilot: "Copilot" };
const HIDE = new Set(["copilot"]);
// 이름 대신 herdr 에 든 아이콘을 쓴다 — tint 는 한 색 글리프(svg), 아니면 그림(image)
const ICONS = {
  claude: { path: "icons/claude.svg", tint: false }, codex: { path: "icons/codex.svg", tint: false },
  antigravity: { path: "icons/antigravity.svg", tint: false }, opencodego: { path: "icons/opencode.svg", tint: true },
  opencode: { path: "icons/opencode.svg", tint: true }, gemini: { path: "icons/gemini.svg", tint: true },
  copilot: { path: "icons/copilot.svg", tint: true },
};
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
        const r = await exec("python3", [USAGE], { timeout: 60000 });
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
          return { name: NAMES[p.provider] || p.provider, icon: ICONS[p.provider], parts, error: p.error ? String(p.error.message || p.error) : "" };
        });
        this.err = this.rows.length ? "" : (r.stderr || "값 없음").trim().slice(0, 200);
                this.at = new Date();
      } catch (e) {
        this.err = String(e).slice(0, 200);
      }
      this.busy = false;
      cx.notify();
    });
  }

  render() {
    const t = theme();
    const color = (used) => used >= 80 ? t.blocked : used >= 50 ? t.working : t.foreground;
    // 숫자는 또렷하게, % 는 작게, 앞에 채워지는 동그라미
    // 동그라미: 쓴 만큼 채운 고리 그림(rings/0~100, 5% 단위)을 색으로 칠한다. 0 이 아니면 최소 5
    const ring = (used) => svg(`mods/cli-usage/rings/${used > 0 ? Math.min(100, Math.max(5, Math.round(used / 5) * 5)) : 0}.svg`).size(12).flex_none().text_color(color(used));
    const pct = (used) => h_flex().gap(3).items_center().child(ring(used))
      .child(h_flex().items_baseline().child(div().text_color(color(used)).child(String(used))).child(div().text_size(9.5).text_color(t.dim).child("%")));
    const row = h_flex().id("cli-usage").size_full().px(12).gap(14).items_center().justify_end().overflow_hidden()
      .bg(t.chrome).border_t(1).border_color(t.border).text_size(11.8).text_color(t.muted)
      .child(div().flex_none().text_color(t.dim).child("사용"));
    if (!this.rows) return row.child(div().text_color(t.dim).child(this.busy ? "사용량 읽는 중…" : (this.err || "사용량 없음")));
    for (const r of this.rows) {
      const tip = r.error ? `${r.name}: ${r.error}` :
        r.parts.map((p) => `${r.name} ${p.group ? p.group + " " : ""}${p.label} ` + (p.used === null ? "지금은 적용 안 됨" : `${p.used}% 사용 · 초기화 ${when(p.reset)}`)).join("\n");
      const pic = r.icon ? (r.icon.tint ? svg(r.icon.path).size(13).flex_none().text_color(t.foreground) : image(r.icon.path).w(13).h(13).flex_none()) : div().text_color(t.foreground).child(r.name);
      let item = h_flex().flex_none().id(`u-${r.name}`).gap(4).items_center().tooltip(tip).child(div().mr(1).child(pic));
      if (r.error || !r.parts.length) item = item.child(div().text_color(t.dim).child("--"));
      r.parts.forEach((p, i) => {
        if (i) item = item.child(div().mx(1).text_color(t.border).child("·"));
        if (p.group && p.group !== r.parts[i - 1]?.group) item = item.child(div().text_color(t.muted).child(p.group));
        item = item.child(div().text_color(t.dim).child(p.label));
        item = item.child(p.used === null ? div().text_color(t.dim).child("--") : pct(p.used));
      });
      row.child(item);
    }
    const age = this.at ? Math.round((Date.now() - this.at) / 60000) : null;
    // 오른쪽 끝 다시 읽기 — 줄 어디를 눌러도 되지만 자리를 보여 준다
    row.child(div().id("u-reload").flex_none().px(3).rounded(4).cursor_pointer().text_color(t.dim)
      .hover((el) => el.bg(t.hover).text_color(t.foreground))
      .tooltip(`${age ? age + "분 전" : "방금"} 읽음 · 누르면 다시 읽습니다 · 값은 where-was-i usage.py 가 각 CLI 에서 직접 가져옵니다`)
      .on_click((_e, cx) => this.load(cx))
      .child(this.busy ? "…" : "↻"));
    return row;
  }
}
