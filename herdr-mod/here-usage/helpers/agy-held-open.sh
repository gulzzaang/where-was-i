#!/bin/sh
brain=$1
pid=$2
NO_LSOF=1
CONVERSATION_ID='^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'

open_paths() {
  if [ -n "${HERDR_USAGE_PROC_OPEN_DIRS+set}" ]; then
    printf '%s\n' "$HERDR_USAGE_PROC_OPEN_DIRS"
  elif ! command -v lsof >/dev/null 2>&1; then
    exit "$NO_LSOF"
  elif [ -n "$pid" ]; then
    LC_ALL=C lsof -w -a -p "$pid" +d "$brain" -Fn 2>/dev/null | sed -n 's/^n//p'
  else
    LC_ALL=C lsof -w +d "$brain" -Fn 2>/dev/null | sed -n 's/^n//p'
  fi
}

paths=$(open_paths) || exit "$NO_LSOF"
printf '%s\n' "$paths" | sed 's#.*/##' | grep -E "$CONVERSATION_ID" | sort -u
exit 0
