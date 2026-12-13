# 가져다 쓴 코드 (Third-party notices)

Here 저장소에 들어 있는, 다른 저장소에서 가져오거나 옮겨 쓴 코드 · 방법과 그 라이선스. 원문 라이선스는 해당 mod 폴더의 `LICENSES/` 에 그대로 둔다. 갈래는 쓰는 자리별.

## herdr-mod/here-settings — 설정 판

### better-config (herdr-mods)

- 어디: `herdr-mod/here-settings/main.js` 의 켜기/끄기 스위치(`toggle`)와 세그먼트 컨트롤(`segments`) — 모양과 구조를 better-config 의 같은 이름 함수에서 가져와 고쳤다(초점 · 꺼짐 테두리 · 클릭 전파 막기).
- 원본: https://github.com/munza/herdr-mods/tree/main/better-config (`mods/better-config/main.js`)
- 저작권: Copyright 2026 Tawsif Aqib
- 라이선스: Apache License 2.0 — 전문은 `herdr-mod/here-settings/LICENSES/Apache-2.0.txt`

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

## herdr-mod/here-usage — 사용량 줄 v2

### nozikov/herdr-usage-limits (MIT)

- 저장소: https://github.com/nozikov/herdr-usage-limits · 가져온 커밋 `862bff4` (2026-12-08)
- 라이선스: MIT, Copyright (c) 2026 Anton Nozikov — `herdr-mod/here-usage/LICENSES/herdr-usage-limits-MIT.txt`
- 가져온 것: `mods/usage-limits/` 의 mod 전체를 바탕으로 고쳐 썼다.
  - 그대로 · 거의 그대로: `actions.js`, `io/sh.js`, `lib/state.js`, `lib/session-binding.js`, `ui/settings.js` 의 틀, `helpers/claude-usage.sh`, `helpers/opencode-go.sh`, `helpers/agy-held-open.sh`, `helpers/codex-session.py`, `helpers/awk/*.awk`, `helpers/opencode/*.sql`, `icons/*.svg`, `test/stubs/*`, `test/fake-cli/{claude,codex}`, `test/fixtures/*`(쓰는 것만)
  - 고친 것: `main.js`, `io/helpers.js`, `lib/{fetch-state,format,report,prefs,settings,view,session,session-agents,accounts}.js`, `providers/{claude,codex,agy,opencode-go,index}.js`, `ui/{bar,card,panel,kit}.js`, `helpers/{codex-limits,session,opencode-db}.sh`, `helpers/awk/claude-session.awk`, 남긴 node 시험
  - 뺀 것: OpenCode · Pi 토큰 집계(spend) 제공자와 그 도우미 · 시험, `agy-limits.sh`(요금제 조회 · ACP) — 대신 `helpers/agy-usage.sh`(`agy usage`)를 새로 썼다
- 바꾼 것(요약): 한국어 화면, 색 기준 50 · 80%(80% 이상만 강한 색), agy 두 모델 묶음을 G · C/G 로, Here 기능 등록부(`usage.*`)로 켜고 끄기, 갱신 주기 · 창이 안 보일 때 멈춤, 남은 % 보기, 리셋 · 다시 쓸 수 있는 시각, 바닥나는 때, 알림, 두 번째 계정 찾기(`helpers/accounts.py`), 열린 칸 도구만, 세션 캐시 적중률 · 추정 비용.

### stefanoginella/herdr-powertools (Apache-2.0)

- 저장소: https://github.com/stefanoginella/herdr-powertools · 가져온 커밋 `2aeb1fb` (2026-12-13)
- 라이선스: Apache License 2.0, Copyright 2026 Stefano Ginella — `herdr-mod/here-usage/LICENSES/herdr-powertools-Apache-2.0.txt`
- 가져온 것: `packages/agent-usage/mods/agent-usage/pace.js` → `herdr-mod/here-usage/lib/pace.js`
- 바꾼 것: `localMidnight` · `nextLocalMidnight` · `usableStart` · `usableMsBetween` · `addUsableMs` · `pace()` 만 남기고 나머지(게이지 · 서식 · burn · 그래프 함수)는 뺐다. 파일 머리에 출처와 바꾼 점을 적었다. 주간 · 30일 창의 「바닥나는 때」(`lib/eta.js`)에 쓴다.

### herunan/herdr-over9k (MIT)

- 저장소: https://github.com/herunan/herdr-over9k · 가져온 커밋 `2fde4a4`
- 라이선스: MIT, Copyright (c) 2026 the Over9k authors — `herdr-mod/here-usage/LICENSES/herdr-over9k-MIT.txt`
- 가져온 것: `over9k-usage/mods/over9k-usage/api-cost.py` 의 Claude 가격표(PRICES · FAMILY)와 계산식(캐시 쓰기 5분 1.25배 · 1시간 2배)을 JavaScript 로 옮겨 `herdr-mod/here-usage/lib/cost.js` 에 썼다(세션 추정 비용).

## herdr-mod/here-agents — 왼쪽 목록

방법만 참고(옮긴 코드 없음): agents-plus(jbped, MIT — Herdr `records` 로 Claude 서브에이전트 읽기), paddock(choam2426, Apache-2.0 — 네이티브 opacity 반복으로 깜빡임), spaces-tree(kimmojae, Apache-2.0 — 스페이스 순서 맞추기 · 저장소 묶음), herdr-auto-title(kryptamine, MIT — 브랜치 티켓 키 · 글자 폭으로 줄이기).
