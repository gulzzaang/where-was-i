#!/bin/sh
NOT_INSTALLED=127
NO_REPLY=1
DEADLINE_S=20
URL=${HERDR_USAGE_OPENCODE_GO_URL:-https://opencode.ai/zen/go/v1/usage}

key_of() {
  contents=$(tr -d '\r\n' <"$1" 2>/dev/null) || return 0
  for name in opencode-go opencode; do
    entry=$(printf '%s' "$contents" | sed -n 's/.*"'"$name"'"[[:space:]]*:[[:space:]]*{\([^{}]*\)}.*/\1/p')
    [ -n "$entry" ] || continue
    value=$(printf '%s' "$entry" | sed -n 's/.*"key"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
    if [ -n "$value" ]; then
      printf '%s\n' "$value"
      return 0
    fi
  done
  return 0
}

key_in_files() {
  for file; do
    [ -r "$file" ] || continue
    found=$(key_of "$file")
    if [ -n "$found" ]; then
      printf '%s\n' "$found"
      return 0
    fi
  done
  return 0
}

stored() {
  db=${HERDR_USAGE_OPENCODE_DB:-${XDG_DATA_HOME:-$HOME/.local/share}/opencode/opencode.db}
  sh "$(dirname "$0")/opencode-db.sh" "$1" "$db" 2>/dev/null
  return 0
}

key=${HERDR_USAGE_OPENCODE_GO_KEY:-}
[ -n "$key" ] || key=$(key_in_files "${HERDR_USAGE_OPENCODE_GO_AUTH:-}")
[ -n "$key" ] || key=$(stored go-key)
[ -n "$key" ] || key=$(key_in_files \
  "${XDG_DATA_HOME:-$HOME/.local/share}/opencode/auth.json" \
  "$HOME/.config/opencode/auth.json" \
  "$HOME/.pi/agent/auth.json")
org=${HERDR_USAGE_OPENCODE_GO_ORG:-}
if [ -z "$key" ]; then
  signed_in=$(stored sign-in)
  key=${signed_in%%|*}
  [ -n "$org" ] || [ -z "$key" ] || org=${signed_in#*|}
fi
[ -n "$key" ] || exit "$NOT_INSTALLED"
case "$key" in
  *[!A-Za-z0-9._-]*) exit "$NOT_INSTALLED" ;;
esac

org_header=
if [ -n "$org" ]; then
  case "$org" in
    *[!A-Za-z0-9._-]*)
      printf '%s\n' '{"error":{"message":"The OpenCode Go workspace id has invalid characters"}}'
      exit 0
      ;;
  esac
  org_header=$(printf 'header = "x-opencode-org-id: %s"\n' "$org")
fi

response=$(
  {
    printf 'header = "Authorization: Bearer %s"\n' "$key"
    printf 'header = "Accept: application/json"\n'
    printf '%s' "$org_header"
  } | curl -sS --max-time "$DEADLINE_S" --config - -w '\n%{http_code}' "$URL" 2>/dev/null
) || exit "$NO_REPLY"

code=$(printf '%s\n' "$response" | tail -n 1)
body=$(printf '%s\n' "$response" | sed '$d')

case "$code" in
  200) printf '%s\n' "$body" ;;
  401) printf '%s\n' '{"error":{"message":"OpenCode Go rejected the key"}}' ;;
  403) exit "$NOT_INSTALLED" ;;
  *) printf '{"error":{"message":"OpenCode Go answered HTTP %s"}}\n' "$code" ;;
esac
