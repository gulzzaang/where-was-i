process.env.TZ = "UTC";
import { test } from "node:test";
import assert from "node:assert/strict";
import { timeLeft, level, pace, ago, tokens, clock, usd } from "../lib/format.js";

const NOW = Date.UTC(2026, 10, 4, 8, 0, 0) / 1000;

test("timeLeft in Korean, short", () => {
  assert.equal(timeLeft(38 * 60), "38분");
  assert.equal(timeLeft(4 * 3600 + 600), "4시간 10분");
  assert.equal(timeLeft(4 * 3600), "4시간");
  assert.equal(timeLeft(2 * 86400 + 6 * 3600), "2일 6시간");
  assert.equal(timeLeft(3 * 86400), "3일");
  assert.equal(timeLeft(20), "1분 미만");
  assert.equal(timeLeft(-5), "1분 미만");
});

test("level: only 80%+ is hot, 50–80 warns, the rest is plain; unknown stays unknown", () => {
  assert.equal(level(49), "ok");
  assert.equal(level(50), "warn");
  assert.equal(level(79), "warn");
  assert.equal(level(80), "hot");
  assert.equal(level(100), "hot");
  assert.equal(level(null), "unknown");
});

test("clock: today as HH:MM, tomorrow, this week by weekday, later by date", () => {
  assert.equal(clock(NOW + 6 * 3600 + 50 * 60, NOW), "14:50");
  assert.equal(clock(NOW + 25 * 3600, NOW), "내일 09:00");
  assert.equal(clock(NOW + 3 * 86400, NOW), "토 08:00");
  assert.equal(clock(NOW + 10 * 86400, NOW), "11/14 08:00");
});

test("pace: weekly 50% with 2d 10h left → elapsed ≈ 0.6548, under", () => {
  const p = pace({ percent: 50, resetsAt: NOW + 58 * 3600, durationSec: 604800 }, NOW);
  assert.ok(Math.abs(p.elapsed - 0.6548) < 0.001, String(p.elapsed));
  assert.equal(p.verdict, "under");
});

test("pace: weekly 80% with 5d left → ahead; 35% at 2/7 → on pace", () => {
  assert.equal(pace({ percent: 80, resetsAt: NOW + 5 * 86400, durationSec: 604800 }, NOW).verdict, "ahead");
  assert.equal(pace({ percent: 35, resetsAt: NOW + 5 * 86400, durationSec: 604800 }, NOW).verdict, "on pace");
});

test("pace: unknown duration, reset or percent → null", () => {
  assert.equal(pace({ percent: 5, resetsAt: null, durationSec: 604800 }, NOW), null);
  assert.equal(pace({ percent: 5, resetsAt: NOW + 10, durationSec: null }, NOW), null);
  assert.equal(pace({ percent: null, resetsAt: NOW + 10, durationSec: 100 }, NOW), null);
});

test("ago", () => {
  assert.equal(ago(NOW - 30, NOW), "방금");
  assert.equal(ago(NOW - 5 * 60, NOW), "5분 전");
  assert.equal(ago(NOW - 3 * 3600, NOW), "3시간 전");
  assert.equal(ago(NOW - 2 * 86400, NOW), "2일 전");
});

test("tokens: rounded for reading", () => {
  assert.equal(tokens(0), "0");
  assert.equal(tokens(999), "999");
  assert.equal(tokens(1500), "2k");
  assert.equal(tokens(190432), "190k");
  assert.equal(tokens(1000000), "1M");
  assert.equal(tokens(1250000), "1.3M");
});

test("usd", () => {
  assert.equal(usd(8.1772), "$8.18");
  assert.equal(usd(0.004), "$0.01 미만");
  assert.equal(usd(123.4), "$123");
  assert.equal(usd(null), null);
});
