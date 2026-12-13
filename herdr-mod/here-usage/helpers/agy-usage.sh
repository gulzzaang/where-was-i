#!/bin/sh
# Antigravity 사용량 — `agy usage` 의 탭 구분 줄을 그대로 낸다(묶음, 창, 남은 %, 리셋 시각).
# 127: agy 가 없음, 1: 아무 줄도 못 받음. 로그인이 필요하면 problem=signed-out 한 줄을 더한다.
NOT_INSTALLED=127
NO_REPLY=1
DEADLINE_S=${HERDR_USAGE_AGY_DEADLINE_S:-25}

AGY=$(command -v "${HERDR_USAGE_AGY_BIN:-agy}" 2>/dev/null) || AGY="$HOME/.local/bin/agy"
[ -x "$AGY" ] || exit "$NOT_INSTALLED"

dir=$(mktemp -d "${TMPDIR:-/tmp}/here-agy-usage.XXXXXX") || exit "$NO_REPLY"
trap 'rm -rf "$dir"' EXIT

BROWSER=/usr/bin/false "$AGY" usage </dev/null >"$dir/out" 2>"$dir/err" &
pid=$!
end=$(($(date +%s) + DEADLINE_S))
while [ "$(date +%s)" -lt "$end" ] && kill -0 "$pid" 2>/dev/null; do
  sleep 0.2
done
kill "$pid" 2>/dev/null
wait "$pid" 2>/dev/null

cat "$dir/out"
if grep -qi 'sign in' "$dir/out" "$dir/err" 2>/dev/null; then
  echo "problem=signed-out"
  exit 0
fi
grep -q "$(printf '\t')" "$dir/out" || exit "$NO_REPLY"
exit 0
