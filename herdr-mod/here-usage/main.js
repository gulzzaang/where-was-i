// Here 사용량 줄 — Claude Code · Codex · Antigravity · OpenCode Go 의 한도를 아래 줄에, 마우스를 올리면 자세히.
// nozikov/herdr-usage-limits(MIT)를 고쳐 쓴 것. 출처 · 바꾼 것은 저장소 THIRD_PARTY.md, 원문 라이선스는 LICENSES/.
// 기능마다 Here 기능 등록부(features.js, usage.*)의 켜짐 · 꺼짐을 그릴 때 · 읽을 때마다 새로 읽는다.
import { View } from "gpui-kit";
import { agents, checking, focused, notify, panes, props, setShared, shared, theme, window as hostWindow } from "herdr";
// (window 를 hostWindow 로: 이 런타임에는 브라우저의 window 가 없지만 이름이 겹치지 않게)
import { feature } from "./features.js";
import { activeAccountId, marksActiveAccount, providersFor } from "./providers/index.js";
import { KEY_PREFS, KEY_REFRESH, KEY_STATE, nowS, refreshCooling, states, viewActions } from "./actions.js";
import { discoverAccounts, readTerminalSession, runProviderHelper } from "./io/helpers.js";
import { PANEL, barModel, cardModel, chooseDensity, isDuplicateAccount, sessionNumbersWidth, wanted, windowsFor } from "./lib/view.js";
import { effectivePrefs, inPanel } from "./lib/prefs.js";
import { sessionOnBar, sessionView } from "./lib/session.js";
import { NEVER_FETCHED, crashedState, fetchedState } from "./lib/fetch-state.js";
import { readOptions } from "./lib/options.js";
import { TICK_MS, isDue, paused } from "./lib/schedule.js";
import { checkAlerts, makeStore } from "./lib/alerts.js";
import { openTools } from "./lib/open-tools.js";
import { claudeSessionDirs } from "./lib/accounts.js";
import { statusBar } from "./ui/bar.js";
import { limitsPanel } from "./ui/panel.js";
import { settingsPanel } from "./ui/settings.js";

const BAR_PADDING_W = 24;
const PREFIX_W = 40;
const REDISCOVER_EVERY_S = 30 * 60;
const EVERY_LABEL = { 30: "30초", 60: "1분", 300: "5분" };

export default class HereUsage extends View {
  init(_props, cx) {
    Object.assign(this, {
      width: 0, panel: PANEL.LIMITS, leftAtMs: null, hovered: null,
      accounts: null, discoveredAtS: null, providers: [], activeAccount: null,
      terminal: null, session: null, sessionReadAtMs: 0, sessionBusy: false, sessionChoices: null,
      sessionChoosing: false, sessionManual: false, sessionRevision: 0,
      lastFetchAtS: {}, fetching: {}, forcedNext: {}, unwanted: {}, wasPaused: false,
    });
    this.providers = providersFor(this.accounts, this.opts());
    this.alertStore = makeStore();
    this.act = viewActions(this);
    this.sessionWas = this.sessionWanted(this.prefs(), this.opts());
    this.seenRefresh = shared(KEY_REFRESH) ?? 0;
    this.tick(cx, false);
    cx.timer.every(TICK_MS, (next) => this.tick(next, false));
  }

  opts() {
    return readOptions((id) => feature(shared, id));
  }

  prefs() {
    return effectivePrefs(shared(KEY_PREFS), props());
  }

  openNow(opts) {
    return opts.filterOpen ? openTools(panes(), agents()) : null;
  }

  sessionWanted(prefs, opts) {
    if (!opts.sessionCtx) return false;
    return (opts.panel && inPanel(prefs, "session")) || prefs.sessionOnBar.length > 0;
  }

  // 30초마다: 계정 다시 찾기(30분마다), 기한이 된 제공자 읽기, 세션 읽기.
  tick(cx, force) {
    if (checking()) return;
    const opts = this.opts();
    this.providers = providersFor(this.accounts, opts);
    if (paused(hostWindow())) {
      this.wasPaused = true;
      return;
    }
    this.wasPaused = false;
    this.discover(cx, opts);
    this.fetchDue(cx, force, opts);
    this.readSession(cx);
    cx.notify();
  }

  discover(cx, opts) {
    if (!opts.multiAccount || this.discovering) return;
    if (this.discoveredAtS != null && nowS() - this.discoveredAtS < REDISCOVER_EVERY_S) return;
    this.discovering = true;
    this.discoveredAtS = nowS();
    cx.spawn(async (later) => {
      this.accounts = await discoverAccounts();
      this.discovering = false;
      this.providers = providersFor(this.accounts, this.opts());
      this.fetchDue(later, false, this.opts());
      later.notify();
    });
  }

  fetchDue(cx, force, opts) {
    const st = states();
    const prefs = this.prefs();
    const open = this.openNow(opts);
    for (const p of this.providers) {
      if (!wanted(prefs, p, opts, open)) continue;
      // 다른 줄 사본이 방금 읽었으면(fetchedAt) 다시 읽지 않는다 — 파일을 저장해 mod 가 다시 뜰 때도.
      const last = Math.max(this.lastFetchAtS[p.id] ?? 0, st[p.id]?.fetchedAt ?? 0) || null;
      if (force || isDue(p, last, nowS(), opts, st[p.id]?.installed === false)) this.fetch(p, cx, force);
    }
  }

  fetch(p, cx, forced = false) {
    if (checking()) return;
    if (this.fetching[p.id]) {
      this.forcedNext[p.id] ||= forced;
      return;
    }
    this.fetching[p.id] = true;
    this.lastFetchAtS[p.id] = nowS();
    cx.spawn(async (later) => {
      const prev = states()[p.id] ?? NEVER_FETCHED;
      const next = await runProviderHelper(p).then((r) => fetchedState(prev, p, r, nowS())).catch((e) => crashedState(prev, p, e, nowS()));
      this.fetching[p.id] = false;
      setShared(KEY_STATE, { ...states(), [p.id]: { ...next, fetchedAt: nowS() } });
      this.alert(p, next.report);
      if (this.forcedNext[p.id]) {
        this.forcedNext[p.id] = false;
        this.fetch(p, later, true);
      }
      later.notify();
    });
  }

  // usage.alerts — 지금 막 읽은 정상 값만 본다. 같은 계정을 두 번 읽은 것으로 보이면(숨긴 계정) 알리지 않는다.
  alert(p, report) {
    const opts = this.opts();
    if (!opts.alerts || report?.status !== "ok") return;
    if (!this.providers.some((x) => x.id === p.id) || isDuplicateAccount(p, states(), this.providers, opts)) return;
    const target = { provider: p, report: { ...report, windows: windowsFor(p, report.windows, opts) } };
    const { notes, store } = checkAlerts([target], this.alertStore.read(), nowS());
    this.alertStore.write(store);
    for (const n of notes) notify({ title: n.title, body: n.body, level: n.level, icon: p.icon });
  }

  forgetSession() {
    this.session = null;
    this.sessionChoices = null;
    this.activeAccount = null;
  }

  readSession(cx) {
    if (checking()) return undefined;
    const opts = this.opts();
    const numbers = this.sessionWanted(this.prefs(), opts);
    if (!numbers && !marksActiveAccount(this.providers)) return this.forgetSession();
    if (this.sessionBusy) return undefined;
    const { terminal, sessionRevision } = this;
    this.sessionReadAtMs = Date.now();
    if (!terminal) return this.forgetSession();
    this.sessionBusy = true;
    const dirs = claudeSessionDirs(this.accounts);
    cx.spawn(async (later) => {
      const read = await readTerminalSession(terminal, { claudeDirs: dirs, numbers });
      this.sessionBusy = false;
      if (terminal !== this.terminal || sessionRevision !== this.sessionRevision) return this.readSession(later);
      const keep = this.sessionWanted(this.prefs(), this.opts());
      this.session = keep ? read.session : null;
      this.sessionChoices = keep ? read.choices : null;
      this.sessionManual = read.manual;
      this.activeAccount = activeAccountId(this.providers, read.account, dirs);
      return later.notify();
    });
    return undefined;
  }

  followFocus(cx, prefs, opts) {
    const focus = focused();
    const terminal = focus?.terminal ?? focus?.agent ?? null;
    const wantedNow = this.sessionWanted(prefs, opts);
    if (terminal !== this.terminal) {
      Object.assign(this, { terminal, session: null, sessionChoices: null, sessionChoosing: false, sessionManual: false, activeAccount: null });
      this.readSession(cx);
    } else if (wantedNow && !this.sessionWas) {
      this.readSession(cx);
    }
    this.sessionWas = wantedNow;
  }

  // 다시 필요해진 제공자(설정 · 기능을 켬)는 바로, 「다시 읽기」를 누르면 모두 바로.
  fetchNewlyWanted(cx, prefs, opts) {
    const open = this.openNow(opts);
    const want = this.providers.filter((p) => wanted(prefs, p, opts, open));
    for (const p of want) if (this.unwanted[p.id]) this.fetch(p, cx);
    this.unwanted = Object.fromEntries(this.providers.filter((p) => !want.includes(p)).map((p) => [p.id, true]));
    const asked = shared(KEY_REFRESH) ?? 0;
    if (asked === this.seenRefresh) return;
    this.seenRefresh = asked;
    for (const p of want) this.fetch(p, cx, true);
  }

  footNote(opts) {
    return `${EVERY_LABEL[opts.refreshS] ?? `${opts.refreshS}초`}마다 · ${opts.pct === "left" ? "남은 %" : "쓴 %"}`;
  }

  drawPanel(t, prefs, opts) {
    const st = states();
    const panel = cardModel(st, nowS(), this.providers, prefs, this.activeAccount, opts);
    const sessionOn = opts.sessionCtx && inPanel(prefs, "session");
    const session = sessionOn ? sessionView(this.session?.data, this.session?.title, opts) : null;
    const empty = panel.empty && !session && !(sessionOn && (this.sessionChoices || this.sessionManual));
    if (empty) this.panel = PANEL.SETTINGS;
    const draw = {
      t, act: this.act, prefs, providers: this.providers, hovered: this.hovered, cooling: refreshCooling(),
      choosing: this.sessionChoosing, choices: this.sessionChoices, manual: this.sessionManual, sessionOn, note: this.footNote(opts),
    };
    return this.panel === PANEL.SETTINGS ? settingsPanel(!empty, st, draw) : limitsPanel(panel, session, draw);
  }

  render(cx) {
    const opts = this.opts();
    this.providers = providersFor(this.accounts, opts);
    const prefs = this.prefs();
    // 창이 다시 보이면 밀린 것을 읽는다(틱을 기다리지 않고).
    if (this.wasPaused && !paused(hostWindow()) && !checking()) {
      this.wasPaused = false;
      this.fetchDue(cx, false, opts);
    }
    this.followFocus(cx, prefs, opts);
    this.fetchNewlyWanted(cx, prefs, opts);
    const t = theme();
    const model = barModel(states(), prefs, nowS(), this.providers, this.activeAccount, opts, this.openNow(opts));
    const numbers = opts.sessionCtx ? sessionOnBar(this.session?.data, prefs) : [];
    const room = this.width ? this.width - BAR_PADDING_W - PREFIX_W - sessionNumbersWidth(numbers) : Infinity;
    return statusBar({
      model, numbers, prefix: opts.pct === "left" ? "남음" : "사용",
      density: chooseDensity(model, room, prefs.showBars), border: props()?.border,
      panel: opts.panel ? this.drawPanel(t, prefs, opts) : null,
      onResize: this.act.resize, onHover: this.act.hover, onClick: (next) => this.act.refresh(next),
    }, t);
  }
}
