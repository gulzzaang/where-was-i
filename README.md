# Here

(예전 이름 where was i — 2026-12-13 Here 로 바꿈. 저장소 주소 · 설치 자리 `~/.where-was-i` · 기록 폴더 `~/.cache/where-was-i` 는 그대로 둔다.)

Claude Code · Codex · Antigravity(`agy`) · OpenCode · Copilot CLI 세션이 **무엇을 지시받아 어떻게, 어디까지 일했는지**를 herdr 오른쪽 패널에 보여 주는 개인 도구다. 왼쪽 Agents 목록 · 탭 이름 · 아래 사용량 줄 · 설정 판까지 한 묶음이다. 각 도구의 로컬 기록(과 Claude Code 훅)만 읽고 적으며 AI를 부르지 않는다(토큰 0).

프로토타입이다.

## 팀원이 처음 깔 때

준비물: herdr 앱(**설치할 때 창이 열려 있어야 함**, `herdr-app` 명령이 PATH 에 있음), python3 3.9 이상(맥 기본 것으로 됨), 지원하는 AI CLI 중 하나 이상(Claude Code · Codex · Antigravity · OpenCode · Copilot CLI). 설치가 이것들을 먼저 점검하고, 끝나면 패널 검사 · 훅 검사 · 세션 찾기까지 스스로 확인한다.

설치 자리는 **`~/.where-was-i`** 로 정해 둔다(어느 AI 든 이 자리만 보면 되게).

```bash
git clone https://github.com/gulzzaang/where-was-i.git ~/.where-was-i
python3 ~/.where-was-i/scripts/herdr_setup.py install
```

그다음 herdr 에서 **⌘⌥I** 를 누르면 오른쪽에 패널이 나온다. AI 에게 「Here(where was i) 도구를 설치해줘」라고 해도 된다.

| 할 일 | 명령 |
|---|---|
| 설치 | `git clone https://github.com/gulzzaang/where-was-i.git ~/.where-was-i && python3 ~/.where-was-i/scripts/herdr_setup.py install` |
| 업데이트 | `python3 ~/.where-was-i/scripts/herdr_setup.py update` (새로 받고 바뀐 것만 다시 깐다) |
| 자동 업데이트 | `python3 ~/.where-was-i/scripts/herdr_setup.py auto-update on` · `off` · `status` (맥마다 켠다, 기본 꺼짐) |
| 지우기 | `python3 ~/.where-was-i/scripts/herdr_setup.py uninstall` (저장소 폴더 `~/.where-was-i` 도 지우려면 그다음 휴지통으로) |

설치하면 생기는 것: 저장소 `~/.where-was-i`, herdr mod 네 개 — 패널 `mods/here` · Agents 목록 `mods/here-agents` · 사용량 줄 `mods/here-usage` · 설정 판 `mods/here-settings`(모두 `~/.config/herdr-app/` 아래, 기능 등록부 `features.js` 가 폴더마다 같이 들어감), `~/.zshrc` 의 쉘 탭 이름 블록(지우기가 걷음), 레이아웃 `~/.config/herdr-app/layouts/main-progress.json`(사이드바의 Agents 목록을 합친 목록으로), 단축키 5개(Cmd+Shift+I · Cmd+Opt+I · Cmd+Opt+W · Cmd+Shift+, — `~/.config/herdr-app/keys.json`, 바꾸기 전 `.bak-where-was-i` 백업), Claude Code 훅(`~/.claude/settings.json`, 바꾸기 전 `.bak-where-was-i` 백업, 버디 등 기존 훅은 건드리지 않음), 읽기 · 훅 기록 `~/.cache/where-was-i`.

**알아 둘 것**
- 이 맥 안의 기록 파일만 읽고 적는다. AI 를 부르지 않고(토큰 0), 바깥으로 보내는 것도 없다.
- 훅은 세션 시작(herdr 패널 ↔ 세션 짝짓기) · 서브에이전트 시작/끝 · 도구/질문/권한 대기 상태를 로컬 캐시에만 적고, AI 중간 글과 설치 전 세션은 기존처럼 대화 기록(JSONL)에서 채운다.
- 설치하기 전에 이미 떠 있던 세션은 기존 기록 파일 방식으로 동작하고, 새로 여는 세션부터 훅이 붙는다.
- herdr 가 없는 사람(Orca 등)용 브라우저 페이지는 아직 없다.
- 남은 일(「다음」 줄 · 「앞으로」 칩)은 세션의 할 일 목록 · 계획서 파일(경로에 `plans/` · `plan-` · `계획` 이 든 md) · Claude Code 계획 모드 계획에서 읽는다. Codex 는 `update_plan` 도구가 있는 판에서만 그 계획을 읽는다(2026-11 의 gpt-5.6 Codex 처럼 `exec` 도구만 있는 판에는 없다). 셋 다 없으면 안 보이고, where was i 가 에이전트에게 계획을 시키지는 않는다.
- Claude Code 할 일 도구를 켜면 남은 일이 더 잘 보인다(구독 사용량 약 2% 증가, 새로 여는 세션부터): `~/.claude/settings.json` 의 `"env"` 에 `"CLAUDE_CODE_ENABLE_TODO_TOOLS": "1"`. 설치가 대신 켜지는 않는다.
- herdr 기본 Agents 가 바뀌면 install · update 가 알려 준다.
- Herdr 0.1.21 이후 기본 레이아웃에서는 사용량 줄이 오른쪽 작업 칸 맨 아래에 붙는다.
- 예전 이름(where-was-i · where-was-i-agents · cli-usage)으로 깔린 맥은 install · update 가 mod 폴더 · 레이아웃 · 단축키를 새 이름으로 옮기고 예전 폴더는 휴지통으로 보낸다.

## 설정 판(Cmd+Shift+,)과 기능 켜고 끄기

기능마다 스위치가 있다. 기능 목록은 `herdr-mod/_shared/features.js` 한 곳(기능 id · 묶음 · 기본값)이고, 값은 Herdr 공유 값 `here.features` 에 남는다(바꾸면 그 자리에서 반영, mod 를 다시 불러오지 않음). 새 기능을 만들면 여기에 한 줄 넣고 mod 에서 `feature(shared, "id")` 로 읽는다.

| 묶음 | 기능 |
|---|---|
| 사용량 | 쓴/남은 % · 갱신 30초/1분/5분 · 리셋 시각 · 다 쓰는 시점 예상 · 50/20/10/5% 알림 · 오래된 값 흐리게 · 계정 여러 개(`~/.claude-*` · `~/.codex-*`) · 마우스 올리면 자세히 · 세션 컨텍스트 · 캐시 · 비용 · 30일 창 · 열린 칸 도구만 |
| 왼쪽 목록 | 빈 묶음 숨김 · 정렬(상태 묶음 · 최근순 · 저장소 · 워크트리) · Claude 서브에이전트 나무 · 기다림 깜빡임 · 쉰 시간 흐림 · 작업 중 도구 색 · 컨텍스트 % · 분할 칸 묶기 · 스페이스 순서 바쁜 순 · 폴더 · 탭 이름 출처 툴팁 |
| 탭 이름 | 상태 머리 · 바로 갱신 · 브랜치 티켓 키 · 글자 폭으로 줄이기 · 칸 이름표 · 쉘 탭은 지금 명령(zshrc 블록) · 명령 별칭 · 길이 |
| 오른쪽 패널 | 지금 폴더 · relay 단계(돌려보낸 이유 · 테스트 실행 여부 · 조용함) · 흐름 보기(요청별 시간 · 토큰 · 도구 · 서브에이전트, 되감기) · 카드 간단히 |

설정 판의 「업데이트 · 파일」에서 Here 업데이트, Mods 관리(mod-hub, 따로 깔면) 열기, settings.json · keys.json · 레이아웃 파일 열기, 모든 기능 기본값으로를 한다. 가져다 쓴 코드의 출처 · 라이선스는 `THIRD_PARTY.md`.

## 쓰는 법

- **⌘⇧I**: 오른쪽 패널 숨김 · 보임. 숨겨 두면 기록을 읽지 않는다.
- **⌘⌥I**: 아예 켜기 · 끄기. 기본 화면(`main`)과 진행 지도 화면(`main-progress`)을 오간다.
- **합친 Agents 목록**(진행 지도 화면 사이드바): 위 Spaces 에서 고른 스페이스의 세션을 「기다리는 중 · 작업 중 · 완료 · 대기」 네 묶음으로 보여 준다(herdr 기본 목록은 따로 그리지 않는다). 다른 스페이스에서 기다리거나 끝난 세션은 맨 위에 스페이스마다 한 줄로 알리고, 누르면 그 칸으로 간다. 기다리는 중 · 작업 중은 오래된 것이, 완료 · 대기는 최근 것이 위. 두 번째 줄은 다음 할 일 → 지금 하는 것 → 하던 일 → 마지막 말. 누르면 그 칸으로 간다(보기 · 이동만). 보일 때만 10초마다 `pmap.py board` 를 읽는다.
  - **⌘⌥W**: 가장 오래 기다린 칸으로 이동.
  - 탭 이름: 이름 없는 탭은 Claude 세션이 작업 중이면 `▶ 작업 중 · 세션 제목`, 허락을 기다리면 `? 허락 기다림 · 세션 제목` 으로 바뀌고, 쉬면 원래대로 돌아간다. 직접 붙인 탭 이름은 건드리지 않는다.
- 패널 오른쪽 위 「tNN 따라가는 중 ▾」: 다른 세션 고르기, 「지금 보는 패널 따라가기」로 돌아오기.
- 「지나온 길」 칩으로 단계를 고르면 그 단계의 작업 카드가 최근 것부터 나온다. 카드를 누르면 단계별 시각 · 서브에이전트가 펼쳐진다.
- 카드 아래 「대화 N개」를 누르면 그 작업에 묶인 대화(내 말 · 바로 앞 AI 물음 · 알아들은 것 · 한 일 · 끝에 한 말)가 최근 것부터 펼쳐진다. 지시 카드를 누르면 전체 글.
- 머리의 「다음 · …」 줄: 세션이 세워 둔 남은 일 중 다음 차례. 「지나온 길」 끝의 「앞으로 N」 칩을 누르면(또는 `herdr-app do where-was-i.ahead`) 남은 일 목록이 나온다. 꼬리표 「할 일 목록에서」는 AI 가 적은 상태 그대로, 「계획서에서 · 끝남은 짐작」 · 「계획 모드에서 · 끝남은 짐작」은 서브에이전트 · 커밋 · 체크박스로 끝났는지 짐작한 것이다.

## Rex 에서 쓰기

> 2026-12-11 부터 Rex 판은 더 고치지 않는다. 새 기능 · 수정은 herdr 판(`herdr-mod`) 기준으로 한다. 아래는 이미 깐 사람을 위한 안내로만 남긴다.

herdr 없이 Rex(터미널 멀티플렉서)만 쓰는 사람을 위한 오른쪽 터미널 패널이다. 설치하면 Rex 에서 오른쪽 칸에 where was i 가 뜬다.

```bash
python3 ~/.where-was-i/scripts/rex_setup.py install
```

- **⌘⇧I**: 오른쪽 패널 열기 · 닫기. 명령 팔레트에서 「where was i」로도 된다. 처음 설치한 뒤에는 Rex 앱을 ⌘Q 로 끄고 다시 켜야 키와 팔레트에 나온다(앱이 켜질 때 액션 목록을 받는다).
- 세션 줄을 클릭하면 펼치고, 같은 줄을 다시 클릭하면 접는다. 세션 줄을 더블클릭하면 그 세션이 떠 있는 Rex 칸으로 간다.
- 휠로 스크롤하고, ↑↓ · j k 로 세션을 고르고, Enter 로 펼치고 접고, g 로 그 칸으로 가고, f 로 따라가기를 다시 켜고, q 로 닫는다.
- 맨 윗줄이 「따라가는 중」이면 Rex 에서 포커스된 칸의 세션을 따라간다. 마우스나 키로 다른 세션을 고르면 「고정」이 되고, f 로 돌아온다.
- 사용량은 1분마다, 세션은 5초마다 새로 읽는다.
- Rex 칸이 없는 세션(herdr 등 다른 곳에서 연 세션)은 고를 수는 있지만 그 칸으로 이동하지는 못한다.
- 지우기: `python3 ~/.where-was-i/scripts/rex_setup.py uninstall` (init.lua 의 블록만 빼고 Lua 파일은 휴지통으로. Claude 훅은 herdr 패널과 같이 쓰므로 `herdr_setup.py uninstall` 이 걷는다.)

## 뒤에서 도는 CLI

Claude 세션이 백그라운드로 띄운 `relay.py` · `agy -p` · `opencode run` · `codex exec`/`codex` 도 서브에이전트처럼 카드로 따라간다. 훅이 Bash 명령 글자로 CLI 를 알아보고, pmap 이 프로세스 표로 살아 있는지 확인해 짝짓는다.

- **오른쪽 패널**: CLI 마다 카드 하나. relay 는 지시서 제목과 단계 칸(`테스트 0` · `테스트 먼저` · `구현` · `테스트` · `리뷰` · `반영`, 진행.md 에 화면 확인 줄이 있으면 `화면 확인` 까지)을, 직접 부른 CLI 는 그 CLI 기록의 지금 하는 일과 마지막 말을 보여 준다. relay 안에서 도는 agy · OpenCode 는 따로 카드를 만들지 않고 그 relay 카드의 지금 단계가 된다.
- **탭으로 보기**: CLI 카드에도 있다. relay 는 agy-watch, 직접 부른 CLI 는 `watch.py --cli …` 로 그 CLI 진행을 herdr 탭에서 보여 준다. 같은 이름의 탭이 있으면 그 탭으로 간다.
- **왼쪽 Agents 목록**: 줄은 언제나 CLI 를 띄운 메인 Claude 세션 하나다. 그 세션이 herdr 에서 done · idle 이어도 CLI 가 살아 있으면 「작업 중」 묶음에 들어가고, 둘째 줄은 `<상대> 에 맡김 · <지금>`(예: `relay 에 맡김 · 구현 중`, `relay 에 맡김 · 구현 중 외 1`), 시간은 CLI 시작부터 센다. blocked(승인 · 질문 대기)는 그대로 「기다리는 중」이 이긴다.
- **relay 연동(선택)**: 공개 저장소라 relay · agy-watch 가 없어도 조용히 빠진다. 기본 경로는 `~/.claude/tools/relay/relay.py` · `~/.claude/tools/agy-watch/agy_watch.py` 이고, 다른 곳에 있으면 환경 변수 `WWI_RELAY` · `WWI_AGY_WATCH` 로 바꾼다. agy-watch 파일이 없으면 relay 카드의 「탭으로 보기」만 숨긴다.

## 업데이트

- `update` 는 저장소를 `git pull --ff-only` 로 받고, 바뀐 mod 파일만 다시 복사한다. 레이아웃 · 단축키 · Claude 훅은 없을 때만 넣는다(직접 바꾼 것을 덮지 않음).
- 작업본에 커밋 안 한 변경이 있거나 지금 브랜치가 원격보다 앞서 있으면 받지 않고 건너뛴다(고치던 것을 덮지 않음). 따라가는 브랜치는 작업본의 지금 브랜치다.
- `auto-update on` 이면 Claude Code 세션을 열 때(훅) 한 시간에 한 번까지 뒤에서 `update` 를 돈다. 결과는 `~/.cache/where-was-i/update.log`. 받기가 실패하면 패널 아래 줄에 「자동 업데이트 실패 · …」가 다음 성공 때까지 보인다.
- 서브에이전트 카드의 「탭으로 보기」: herdr 탭에서 그 서브에이전트가 한 일 · 지금 하는 일 · 마지막 말을 3초마다 새로 보여 준다. 같은 이름의 탭이 있으면 그 탭으로 간다.

## 세션을 넘어 지난 기록 보기 (토큰 0)

Claude Code 대화 기록에서 지시마다 「내 말 · 바로 앞 AI 질문 · AI 가 알아들은 것 · 커밋」을 모아 `~/.cache/where-was-i/history` 에 이어 쌓는다(처음 한 번 몇 초, 그다음은 새 줄만).

- **되풀이 지적**: 패널 아래 줄 「되풀이 지적」(또는 `herdr-app do where-was-i.nags`) — 최근 7일 모든 세션에서 바로잡은 말(「아니 …」 · 「왜 ~했어」 · 「몇 번을 말해」 등)과 AI 가 사과로 답한 지시를 모아 비슷한 말끼리 「N번」으로 묶는다. 낱말로만 짐작하므로 말버릇 「아니」도 섞일 수 있다. 명령: `python3 pmap.py nags --days 7`(JSON).
- **일지**: `python3 pmap.py journal [--date 2026-11-23] [--out 폴더]` — 그날 세션마다 「직접 지시」와 「AI 제안에 답함」(AI 질문 · 선택 상자에 답한 짧은 말, 무엇에 대한 답이었는지 함께)을 갈라 md 로 낸다. `--out` 이면 `where was i 일지 <날짜>.md` 파일로 쓴다.
- **지난 세션 찾기**: `python3 pmap.py find 낱말 … [--days 30] [--json]` — 지시 글에 낱말이 모두 든 지시를 최근 것부터 세션 이름 · 시각과 함께 보여 준다. 「지난주에 X 시킨 세션 찾아줘」처럼 AI 에게 시켜도 된다.

## AI 에게 시킬 때

- **설치(또는 고친 패널 다시 깔기)**: 위 표. 저장소가 이미 `~/.where-was-i` 에 있으면 `install` 만.
  - 패널을 `~/.config/herdr-app/mods/where-was-i` 로 복사하고, 없으면 레이아웃 `main-progress` 를 만들어 오른쪽에 패널을 붙이고, 위 단축키를 넣는다(`keys.json` 은 `.bak-where-was-i` 로 백업, 이미 다른 뜻으로 쓰는 키는 건너뜀).
  - 패널 코드를 고친 뒤 `herdr-app check herdr-mod/where-was-i` 를 먼저 통과시킨다.
- **지우기**: `python3 ~/.where-was-i/scripts/herdr_setup.py uninstall`
  - 진행 지도 화면이면 기본 화면으로 돌리고, 우리가 넣은 단축키(`keys.json` 백업)와 Claude Code 훅(`~/.claude/settings.json` 백업)만 걷고, 패널 폴더와 레이아웃 복사본은 휴지통으로, 읽기 · 훅 기록(`~/.cache/where-was-i`)은 지운다. 이 저장소는 그대로 둔다.
- 화면 확인: `herdr-app shot <파일.png>`(화면 기록 권한 없이 herdr 창만 찍는다).

## 파일

- `wwi_hook.py`: Claude Code 훅 기록기(토큰 0). 세션 ↔ herdr 패널 · 서브에이전트 시작/끝 · 도구/질문/권한 대기 상태를 `~/.cache/where-was-i/hooks/` 에만 적는다.
- `pmap.py`: 훅 기록과 각 AI 도구의 로컬 기록(Claude Code · Codex · Antigravity · OpenCode · Copilot CLI)을 읽어 지도 자료(JSON)를 만든다. `list`, `map --terminal tNN`, `map --session <id>`, `map --codex-file <rollout.jsonl>`, `map --antigravity-file <transcript.jsonl>`, `map --opencode-session <id>`, `map --copilot-file <events.jsonl>`.
- `ahead.py`: 남은 일(할 일 목록 · 계획서 · 계획 모드 · Codex update_plan)을 뽑고 고르는 순수 함수.
- `history.py`: 세션을 넘은 지난 기록 — 되풀이 지적(`nags`) · 일지(`journal`) · 지난 세션 찾기(`find`).
- `herdr-mod/where-was-i/`: herdr 패널(gpui-kit JS).
- `watch.py`: Claude 서브에이전트 · 직접 부른 CLI 진행 보기. 패널의 카드 「탭으로 보기」가 herdr 탭에서 띄운다(`--session-dir <세션 폴더> [--agent <id>]`, `--cli agy --conv <id>` · `--cli opencode --session <id> [--db <경로>]` · `--cli codex --rollout <파일>`).
- `herdr-mod/where-was-i-agents/`: herdr 기본 Agents 복사본 + 기다리는 중 · 작업 중(합친 목록, 사이드바). `pmap.py board` 로 칸마다 「다음」 한 줄을 읽는다.
- `scripts/herdr_setup.py`: 설치 · 업데이트 · 지우기.

## 자원(2026-11-20 측정)

- 토큰 0. 훅은 로컬 캐시에만 한 줄씩 적고(`async: true` 로 도구 대기 0ms, 실행 자체는 평균 약 37ms), 대화 기록은 새로 붙은 줄만 이어 읽는다(한 번 0.2초 · 21MB, 처음 한 번 1.5초 · 67MB).
- herdr 앱 CPU: 패널을 띄워도 숨긴 것과 차이가 거의 없다(움직이는 표시 없음, 자료가 바뀔 때만 다시 그림).
- 읽기 · 훅 기록은 `~/.cache/where-was-i`, 14일 지나면 지운다.
