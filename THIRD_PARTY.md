# 가져다 쓴 코드 (Third-party notices)

Here 저장소에 들어 있는, 다른 저장소에서 가져오거나 옮겨 쓴 코드 · 방법과 그 라이선스.

## pmap.py · flow.py — 패널 자료(컨텍스트 % · relay 단계 · 흐름)

아래는 방법을 참고했다(그대로 옮긴 코드는 없음). 모두 MIT.

### herdr-over9k (MIT, Copyright (c) 2026 the Over9k authors)

- `over9k-prompts/claude-info.py` — 컨텍스트 창 크기 판단(`window()`: 모델 id 의 `[1m]`, 이미 200k 를 넘게 썼으면 1M)과
  마지막 응답 usage(input + cache_creation + cache_read)로 컨텍스트 % 를 내는 방법, 대화 기록 끝(tail)만 읽는 방법.
  → `flow.py` 의 `ctx_window` · `claude_tail` · `claude_ctx`
- `over9k-prompts/prompts.py` — 출력 토큰을 `message.id` 마다 가장 큰 값 하나만 세는 방법, `queued_command`
  첨부(origin.kind == human)를 일하는 중 끼어든 말로 읽는 방법, 사람이 친 지시를 고르는 기준.
  → `flow.py` 의 `parse_main` · `parse_subagent`

### herdr-agent-flow (MIT, Copyright (c) 2026 MarcozVD)

- `mods/agent-flow/scan.cjs` — `<세션>/subagents/*.meta.json` 의 `toolUseId` · `finished` 로 서브에이전트를 잇고,
  기록 파일 시각으로 조용한 시간을 재는 방법.
  → `flow.py` 의 `_subagent_files` · 서브에이전트 `quiet_mins`, `pmap.py` 의 `relay_steps` 의 `quiet_mins`

### agenttrail (MIT, Copyright (c) 2026 Kelly Sun)

- `bin/lib/claude.mjs` — `tool_result.is_error` 로 도구 성공 · 실패를 세는 방법.
  → `flow.py` 의 도구별 `err` 수
