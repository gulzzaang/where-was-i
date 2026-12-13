// usage.refresh — 언제 다시 읽을지. 틱은 30초(가장 짧은 선택지)마다 돌고, 제공자마다 기한이 됐는지만 본다.
// 느린 제공자(agy: 한 번에 몇 초)는 minEveryS 보다 자주 읽지 않는다. 설치 안 된 CLI 는 한 시간에 한 번만 다시 찾는다.
// 창이 안 보이면(최소화 · 다른 Space · 가려짐) 읽지 않고, 다시 보이면 render 가 밀린 것을 읽는다.
export const TICK_MS = 30 * 1000;
export const NOT_INSTALLED_EVERY_S = 60 * 60;

export function everyS(p, opts, notInstalled = false) {
  if (notInstalled) return NOT_INSTALLED_EVERY_S;
  return Math.max(opts?.refreshS ?? 60, p?.minEveryS ?? 0);
}

export function isDue(p, lastAtS, nowS, opts, notInstalled = false) {
  if (lastAtS == null) return true;
  return nowS - lastAtS >= everyS(p, opts, notInstalled);
}

// window() 가 없으면(herdr-app check) 보이는 것으로 친다.
export const paused = (win) => win != null && win.visible === false;
