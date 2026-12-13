{
  type = topstr($0, "type")
  if (type == "USER_INPUT" && topstr($0, "source") == "USER_EXPLICIT") calls++
  if (type != "PLANNER_RESPONSE") next
  n = topnum($0, "input_tokens") + topnum($0, "cache_read_tokens")
  if (n <= 0) next
  tokens = n
  model = topstr($0, "model")
  if (model !~ /^[A-Za-z0-9._:\/-]+$/) model = ""
}
END {
  if (!tokens) exit 1
  printf "tokens=%d calls=%d", tokens, calls
  if (model != "") printf " model=%s", model
  printf "\n"
}
