function num(s, k,   p) {
  p = "\"" k "\":[0-9]+"
  if (!match(s, p)) return 0
  return substr(s, RSTART + length(k) + 3, RLENGTH - length(k) - 3) + 0
}
function last(s, k,   i, j) {
  j = 0
  while ((i = index(s, k)) > 0) { j += i; s = substr(s, i + 1) }
  return j
}
function unclosed(t) {
  gsub(/\\./, "", t); gsub(/"[^"]*"/, "", t); gsub(/[^][{}]/, "", t)
  while (gsub(/[{][}]|[[][]]/, "", t)) ;
  return t
}
function own(s, k,   i) {
  i = last(s, k)
  if (!i) return 0
  return unclosed(substr(s, i + length(k) - 1)) == "}}" ? i : 0
}
function top(s, k,   i, j) {
  j = 0
  while ((i = index(s, k)) > 0) {
    j += i
    if (unclosed(substr(s, i + length(k))) == "}") return j
    s = substr(s, i + 1)
  }
  return 0
}
function topnum(s, k,   i) {
  i = top(s, "\"" k "\":")
  if (!i || !match(substr(s, i + length(k) + 3), /^[0-9]+/)) return 0
  return substr(s, i + length(k) + 3, RLENGTH) + 0
}
function topstr(s, k,   i) {
  i = top(s, "\"" k "\":")
  if (!i || substr(s, i + length(k) + 3, 1) != "\"") return ""
  s = substr(s, i + length(k) + 4)
  return substr(s, 1, index(s, "\"") - 1)
}
