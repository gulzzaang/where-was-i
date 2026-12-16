# Here

(예전 이름 where was i. 저장소 주소 · 설치 자리 `~/.where-was-i` · 기록 폴더 `~/.cache/where-was-i` 는 그대로 둔다.)

Claude Code · Codex · Antigravity(`agy`) · OpenCode · Copilot CLI 세션이 **무엇을 지시받아 어떻게, 어디까지 일했는지**를 로컬 기록에서 읽어 내는 개인 도구다. AI를 부르지 않는다(토큰 0).

> 2026-12-16 Herdr 를 더 쓰지 않아 Herdr 화면(오른쪽 패널 · 왼쪽 목록 · 사용량 줄 · 설정 판)과 그 설치 스크립트를 지웠다. 지금은 기록 훅과 명령만 남아 있다. 지운 코드는 git 기록(`703d0d3`)에 있다.

## 설치

준비물: python3 3.9 이상.

| 할 일 | 명령 |
|---|---|
| 기록 훅 설치 | `python3 scripts/hooks_setup.py install` |
| 기록 훅 지우기 | `python3 scripts/hooks_setup.py uninstall` |

훅은 `~/.claude/settings.json` 에 들어간다(바꾸기 전 백업, 기존 훅은 건드리지 않음).

## 세션을 넘어 지난 기록 보기 (토큰 0)

Claude Code 대화 기록에서 지시마다 「내 말 · 바로 앞 AI 질문 · AI 가 알아들은 것 · 커밋」을 모아 `~/.cache/where-was-i/history` 에 이어 쌓는다(처음 한 번 몇 초, 그다음은 새 줄만).

- **되풀이 지적**: 최근 7일 모든 세션에서 바로잡은 말(「아니 …」 · 「왜 ~했어」 · 「몇 번을 말해」 등)과 AI 가 사과로 답한 지시를 모아 비슷한 말끼리 「N번」으로 묶는다. 낱말로만 짐작하므로 말버릇 「아니」도 섞일 수 있다. 명령: `python3 pmap.py nags --days 7`(JSON).
- **일지**: `python3 pmap.py journal [--date 2026-11-23] [--out 폴더]` — 그날 세션마다 「직접 지시」와 「AI 제안에 답함」(AI 질문 · 선택 상자에 답한 짧은 말, 무엇에 대한 답이었는지 함께)을 갈라 md 로 낸다. `--out` 이면 `where was i 일지 <날짜>.md` 파일로 쓴다.
- **지난 세션 찾기**: `python3 pmap.py find 낱말 … [--days 30] [--json]` — 지시 글에 낱말이 모두 든 지시를 최근 것부터 세션 이름 · 시각과 함께 보여 준다. 「지난주에 X 시킨 세션 찾아줘」처럼 AI 에게 시켜도 된다.

## 뒤에서 도는 CLI

Claude 세션이 백그라운드로 띄운 `relay.py` · `agy -p` · `opencode run` · `codex exec`/`codex` 도 서브에이전트처럼 지도 자료에 담는다. relay · agy-watch 가 기본 자리(`~/.claude/tools/`)에 없으면 환경 변수 `WWI_RELAY` · `WWI_AGY_WATCH` 로 바꾼다.

## Rex 에서 쓰기

2026-12-11 부터 고치지 않는다. 설치 · 지우기: `python3 scripts/rex_setup.py install` · `uninstall`(훅은 `hooks_setup.py uninstall` 이 걷는다).

## 파일

- `wwi_hook.py`: Claude Code 훅 기록기(토큰 0). 세션 정보 · 서브에이전트 시작/끝 · 도구/질문/권한 대기 상태를 `~/.cache/where-was-i/hooks/` 에만 적는다.
- `pmap.py`: 훅 기록과 각 AI 도구의 로컬 기록(Claude Code · Codex · Antigravity · OpenCode · Copilot CLI)을 읽어 지도 자료(JSON)를 만든다. `list`, `map --terminal tNN`, `map --session <id>`, `map --codex-file <rollout.jsonl>`, `map --antigravity-file <transcript.jsonl>`, `map --opencode-session <id>`, `map --copilot-file <events.jsonl>`.
- `ahead.py`: 남은 일(할 일 목록 · 계획서 · 계획 모드 · Codex update_plan)을 뽑고 고르는 순수 함수.
- `history.py`: 세션을 넘은 지난 기록 — 되풀이 지적(`nags`) · 일지(`journal`) · 지난 세션 찾기(`find`).
- `watch.py`: Claude 서브에이전트 · 직접 부른 CLI 진행 보기. (`--session-dir <세션 폴더> [--agent <id>]`, `--cli agy --conv <id>` · `--cli opencode --session <id> [--db <경로>]` · `--cli codex --rollout <파일>`).
- `scripts/hooks_setup.py`: 기록 훅 설치 · 지우기.

기록은 `~/.cache/where-was-i` 에 쌓이고 14일 지나면 지운다.
