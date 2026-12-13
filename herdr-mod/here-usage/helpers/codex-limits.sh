#!/bin/sh
NOT_INSTALLED=127
NO_READING=1
DEADLINE_S=15
EXIT_GRACE_ROUNDS=10
SNAPSHOT_DAYS=14
NEWEST_LOGS=30

# 첫 인자: 계정 폴더(CODEX_HOME). 없으면 기본 ~/.codex. exec() 에 환경 변수를 넘길 수 없어서 인자로 받는다.
expanded_home() {
  case $1 in
    \~) printf '%s' "$HOME" ;;
    \~/*) printf '%s/%s' "$HOME" "${1#\~/}" ;;
    *) printf '%s' "$1" ;;
  esac
}
if [ -n "${1:-}" ]; then
  case $1 in -*) exit "$NO_READING" ;; esac
  CODEX_HOME=$(expanded_home "$1")
  export CODEX_HOME
fi

CODEX=$(command -v "${HERDR_USAGE_CODEX_BIN:-codex}" 2>/dev/null) || exit "$NOT_INSTALLED"

answered() { grep -q '"id":2' "$1" 2>/dev/null; }

requests_held_open_until_answered() {
  printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"name":"here-usage","version":"1.0"}}}'
  printf '%s\n' '{"jsonrpc":"2.0","method":"initialized"}'
  printf '%s\n' '{"jsonrpc":"2.0","id":2,"method":"account/rateLimits/read","params":{}}'
  while [ "$(date +%s)" -lt "$end" ] && [ -f "$out" ] && ! answered "$out"; do
    sleep 0.2
  done
}

{
  dir=$(mktemp -d "${TMPDIR:-/tmp}/herdr-codex-limits.XXXXXX") || exit "$NO_READING"
  out="$dir/out"
  : >"$out"
  end=$(($(date +%s) + DEADLINE_S))

  requests_held_open_until_answered 2>/dev/null | "$CODEX" app-server >"$out" 2>/dev/null &
  pid=$!

  while [ "$(date +%s)" -lt "$end" ]; do
    if answered "$out"; then break; fi
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.2
  done
  if answered "$out"; then
    i=0
    while [ "$i" -lt "$EXIT_GRACE_ROUNDS" ] && kill -0 "$pid" 2>/dev/null; do
      sleep 0.2
      i=$((i + 1))
    done
  fi
  kill "$pid" 2>/dev/null
  wait "$pid" 2>/dev/null

  if grep -m1 '"id":2' "$out"; then
    rm -rf "$dir"
    exit 0
  fi
  rm -rf "$dir"
}

newest_logged_snapshot() {
  find "$1" -name '*.jsonl' -mtime -"$SNAPSHOT_DAYS" -exec ls -t {} + 2>/dev/null | head -"$NEWEST_LOGS" | while IFS= read -r f; do
    line=$(grep -h '"rate_limits":{' "$f" 2>/dev/null | tail -1)
    if [ -n "$line" ]; then
      printf '{"snapshot":%s}\n' "$line"
      break
    fi
  done
}

sessions="${CODEX_HOME:-$HOME/.codex}/sessions"
if [ -d "$sessions" ]; then
  snapshot=$(newest_logged_snapshot "$sessions")
  if [ -n "$snapshot" ]; then
    printf '%s\n' "$snapshot"
    exit 0
  fi
fi

exit "$NO_READING"
