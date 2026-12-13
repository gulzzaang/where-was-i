      /"type":"user"/ && /"isSidechain":false/ && !/"isMeta":true/ && !/"isCompactSummary":true/ && !/"type":"tool_result"/ { calls++ }
      /"subtype":"compact_boundary"/ {
        compactions++
        pre = num($0, "preTokens"); post = num($0, "postTokens"); tokens = post
        trigger = match($0, /"trigger":"[a-z]+"/) ? substr($0, RSTART + 11, RLENGTH - 12) : ""
      }
      /"type":"assistant"/ && /"isSidechain":false/ {
        u = index($0, "\"usage\":{")
        if (u) {
          s = substr($0, u)
          whole = s
          i = index(s, "\"iterations\":[")
          if (i) {
            t = substr(s, i)
            while ((i = index(t, "{\"input_tokens\":")) > 0) { s = substr(t, i); t = substr(t, i + 1) }
          }
          n = num(s, "input_tokens") + num(s, "cache_creation_input_tokens") + num(s, "cache_read_input_tokens")
          if (n > 0) tokens = n
          # Here: 캐시 적중률 · 추정 비용 — API 호출 하나가 여러 줄에 걸쳐 같은 usage 를 되풀이하므로 message id 로 한 번만 센다.
          id = match($0, /"id":"msg_[A-Za-z0-9_]+"/) ? substr($0, RSTART + 6, RLENGTH - 7) : ""
          model = match($0, /"model":"[A-Za-z0-9._-]+"/) ? substr($0, RSTART + 9, RLENGTH - 10) : ""
          if (model != "" && (id == "" || !(id in seen))) {
            if (id != "") seen[id] = 1
            if (!(model in cin)) order[++models] = model
            hour = num(whole, "ephemeral_1h_input_tokens")
            write = num(whole, "cache_creation_input_tokens")
            cin[model] += num(whole, "input_tokens")
            cout[model] += num(whole, "output_tokens")
            cread[model] += num(whole, "cache_read_input_tokens")
            cw1h[model] += hour
            cw5m[model] += write > hour ? write - hour : 0
          }
        }
      }
      END {
        if (!tokens) exit 1
        if (window + 0 > 0 && tokens > window + 0) window = 1000000
        printf "tokens=%d calls=%d compactions=%d", tokens, calls, compactions
        if (window + 0 > 0) printf " window=%d", window
        if (compactions) printf " lastTrigger=%s lastPre=%d lastPost=%d", trigger, pre, post
        sep = " use="
        for (k = 1; k <= models; k++) {
          m = order[k]
          if (m == "<synthetic>") continue
          printf "%s%s:%d:%d:%d:%d:%d", sep, m, cin[m], cout[m], cread[m], cw5m[m], cw1h[m]
          sep = ","
        }
        printf "\n"
      }
