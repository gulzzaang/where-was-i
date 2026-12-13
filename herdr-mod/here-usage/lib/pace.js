// Copyright 2026 Stefano Ginella
// Licensed under the Apache License, Version 2.0 (LICENSES/herdr-powertools-Apache-2.0.txt).
//
// Ported from stefanoginella/herdr-powertools, packages/agent-usage/mods/agent-usage/pace.js
// (commit 2aeb1fb). Modified for Here: kept localMidnight, nextLocalMidnight, usableStart,
// usableMsBetween, addUsableMs and pace(); dropped verdict/format/burn/evenAt/bends (not used
// here); added the comment lines marked "Here:".
//
// The weekly pace, as Claude Code's statusline works it out. Time is counted in usable hours,
// DAY_START_HOUR to midnight, local time: nights add elapsed time but no usage, and the
// projection would otherwise swing through the day.
//
// Here: used for windows of a day or longer (weekly, 30-day). A 5-hour window is shorter than
// USABLE_DAY_MS, so pace() would always project the current reading; lib/eta.js uses a plain
// linear rate for those. Times here are epoch milliseconds.

export const DAY_START_HOUR = 8;
export const WEEK_MS = 7 * 86_400_000;
export const HOUR_MS = 3_600_000;
// One usable day: the elapsed time is never taken as less, so the week's first hours don't
// project to several hundred percent.
export const USABLE_DAY_MS = (24 - DAY_START_HOUR) * HOUR_MS;
export const PACE_MAX_DAYS = 10;
// A monthly window: the loops below take up to this many days for it (maxDays).
export const MONTH_MAX_DAYS = 33;

export function localMidnight(ms) {
  const m = new Date(ms);
  m.setHours(0, 0, 0, 0);
  return m.getTime();
}

// With setHours, not by adding 24 hours: a day with a clock change is 23 or 25 hours long.
export function nextLocalMidnight(ms) {
  const m = new Date(ms);
  m.setHours(24, 0, 0, 0);
  return m.getTime();
}

export function usableStart(dayMs) {
  const s = new Date(dayMs);
  s.setHours(DAY_START_HOUR, 0, 0, 0);
  return s.getTime();
}

// Usable milliseconds inside [from, to).
export function usableMsBetween(from, to, maxDays = PACE_MAX_DAYS) {
  let total = 0;
  let day = localMidnight(from);
  for (let i = 0; i < maxDays && day < to; i++) {
    const end = nextLocalMidnight(day);
    total += Math.max(0, Math.min(end, to) - Math.max(usableStart(day), from));
    day = end;
  }
  return total;
}

// The moment at which `ms` of usable time has passed after `from`, or null.
export function addUsableMs(from, ms, maxDays = PACE_MAX_DAYS) {
  let left = ms;
  let day = localMidnight(from);
  for (let i = 0; i < maxDays; i++) {
    const end = nextLocalMidnight(day);
    const start = Math.max(usableStart(day), from);
    const span = Math.max(0, end - start);
    if (left <= span) return Math.trunc(start + left);
    left -= span;
    day = end;
  }
  return null;
}

// → null (no reading), { state: "out" }, or { state: "ok", projected, runsOutAt, budgetPerDay,
// rate }: `rate` is the window's average, in percent per usable millisecond.
export function pace(pct, resets, now, windowMs = WEEK_MS, maxDays = PACE_MAX_DAYS) {
  if (pct == null || !resets || resets <= now) return null;
  if (pct >= 100) return { state: "out" };
  const windowStart = resets - windowMs;
  const total = usableMsBetween(windowStart, resets, maxDays);
  if (total <= 0) return null;
  const elapsed = Math.min(total, Math.max(usableMsBetween(windowStart, now, maxDays), USABLE_DAY_MS));
  const projected = pct * total / elapsed;
  let runsOutAt = null;
  if (projected > 100) {
    const at = addUsableMs(now, (100 - pct) * elapsed / pct, maxDays);
    if (at !== null && at < resets) runsOutAt = at;
  }
  const left = usableMsBetween(now, resets, maxDays);
  const budgetPerDay = left >= USABLE_DAY_MS ? (100 - pct) * USABLE_DAY_MS / left : null;
  return { state: "ok", projected, runsOutAt, budgetPerDay, rate: pct / elapsed };
}
