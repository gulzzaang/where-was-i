# 가져다 쓴 코드

## better-config (herdr-mods)

- 어디: `herdr-mod/here-settings/main.js` 의 켜기/끄기 스위치(`toggle`)와 세그먼트 컨트롤(`segments`) — 모양과 구조를 better-config 의 같은 이름 함수에서 가져와 고쳤다(초점 · 꺼짐 테두리 · 클릭 전파 막기).
- 원본: https://github.com/munza/herdr-mods/tree/main/better-config (`mods/better-config/main.js`)
- 저작권: Copyright 2026 Tawsif Aqib
- 라이선스: Apache License 2.0 — 전문은 `herdr-mod/here-settings/LICENSES/Apache-2.0.txt`

# Third-party notices

Here 는 아래 프로젝트의 코드 · 방법을 참고하거나 옮겨 썼다. 모두 MIT 라이선스다.

## herdr-over9k (MIT, Copyright (c) 2026 the Over9k authors)

- `over9k-prompts/claude-info.py` — 컨텍스트 창 크기 판단(`window()`: 모델 id 의 `[1m]`, 이미 200k 를 넘게 썼으면 1M)과
  마지막 응답 usage(input + cache_creation + cache_read)로 컨텍스트 % 를 내는 방법, 대화 기록 끝(tail)만 읽는 방법.
  → `flow.py` 의 `ctx_window` · `claude_tail` · `claude_ctx`
- `over9k-prompts/prompts.py` — 출력 토큰을 `message.id` 마다 가장 큰 값 하나만 세는 방법, `queued_command`
  첨부(origin.kind == human)를 일하는 중 끼어든 말로 읽는 방법, 사람이 친 지시를 고르는 기준.
  → `flow.py` 의 `parse_main` · `parse_subagent`

## herdr-agent-flow (MIT, Copyright (c) 2026 MarcozVD)

- `mods/agent-flow/scan.cjs` — `<세션>/subagents/*.meta.json` 의 `toolUseId` · `finished` 로 서브에이전트를 잇고,
  기록 파일 시각으로 조용한 시간을 재는 방법.
  → `flow.py` 의 `_subagent_files` · 서브에이전트 `quiet_mins`, `pmap.py` 의 `relay_steps` 의 `quiet_mins`

## agenttrail (MIT, Copyright (c) 2026 Kelly Sun)

- `bin/lib/claude.mjs` — `tool_result.is_error` 로 도구 성공 · 실패를 세는 방법.
  → `flow.py` 의 도구별 `err` 수
