// Here 기능 등록부 — 설정 판(here-settings)이 스위치를 그리고, 각 mod 가 켜짐 · 꺼짐을 읽는다.
// 설치 스크립트가 이 파일을 mod 폴더마다 features.js 로 복사한다(mod 끼리는 import 할 수 없어서).
// 값은 shared("here.features") 에 { id: 값 } 으로 둔다 — 바꾸면 모든 mod 가 다시 그려지고 shared.json 에 남는다.
// 새 기능을 만들면 여기에 한 줄 넣는다. 끄면 그 기능은 그리지도 읽지도 않는다.

export const KEY = "here.features";

export const GROUPS = [
  { id: "usage", label: "사용량" },
  { id: "list", label: "왼쪽 목록" },
  { id: "tab", label: "탭 이름" },
  { id: "panel", label: "오른쪽 패널" },
];

// type 이 없으면 켜기/끄기. enum 은 choices([값, 보이는 말]) 중 하나.
export const FEATURES = [
  { id: "usage.pct", group: "usage", label: "퍼센트", type: "enum", choices: [["used", "쓴 %"], ["left", "남은 %"]], def: "used" },
  { id: "usage.refresh", group: "usage", label: "갱신 주기", type: "enum", choices: [["30", "30초"], ["60", "1분"], ["300", "5분"]], def: "60" },
  { id: "usage.reset_time", group: "usage", label: "리셋까지 남은 시간", hint: "70% 넘으면 막대 옆에, 바닥나면 다시 쓸 수 있는 시각", def: true },
  { id: "usage.burn_eta", group: "usage", label: "다 쓰는 시점 예상", hint: "지금 쓰는 속도로 바닥나는 때", def: true },
  { id: "usage.alerts", group: "usage", label: "50 · 20 · 10 · 5% 알림", hint: "남은 양이 그 아래로 내려갈 때 한 번씩", def: true },
  { id: "usage.freshness", group: "usage", label: "오래된 값 흐리게", hint: "15분 넘은 값은 흐리게, 읽기 실패 때 마지막 값 유지", def: true },
  { id: "usage.multi_account", group: "usage", label: "계정 여러 개", hint: "~/.claude-2 · ~/.codex-2 같은 두 번째 계정도 읽기", def: true },
  { id: "usage.panel", group: "usage", label: "마우스 올리면 자세히", hint: "사용량 줄에 마우스를 올리면 팝업", def: true },
  { id: "usage.session_ctx", group: "usage", label: "이 세션 컨텍스트", hint: "팝업에 지금 세션의 컨텍스트 %", def: true },
  { id: "usage.cache_cost", group: "usage", label: "캐시 적중률 · 비용", hint: "팝업에 토큰 · 추정 비용", def: true },
  { id: "usage.window_30d", group: "usage", label: "30일 창", hint: "OpenCode Go 월 한도", def: true },
  { id: "usage.filter_open", group: "usage", label: "열린 칸의 도구만", hint: "지금 열린 칸에서 쓰는 도구만 줄에", def: false },

  { id: "list.hide_empty", group: "list", label: "빈 묶음 숨기기", hint: "0개인 묶음 머리를 그리지 않기", def: true },
  { id: "list.sort", group: "list", label: "정렬", type: "enum", choices: [["groups", "상태 묶음"], ["recent", "최근순"], ["project", "저장소 · 워크트리"]], def: "groups" },
  { id: "list.claude_subagents", group: "list", label: "Claude 서브에이전트 나무", hint: "Agent 도구로 맡긴 보조를 세션 아래에", def: true },
  { id: "list.wait_blink", group: "list", label: "기다리는 중 깜빡이기", def: true },
  { id: "list.idle_dim", group: "list", label: "오래 쉰 세션 흐리게", hint: "15분 · 2시간 두 단계", def: true },
  { id: "list.vendor_color", group: "list", label: "작업 중 벤더 색", hint: "작업 중일 때 아이콘 테두리를 도구 색으로", def: true },
  { id: "list.ctx", group: "list", label: "컨텍스트 %", hint: "50% 넘으면 줄 오른쪽에", def: true },
  { id: "list.group_split", group: "list", label: "분할 칸 묶기", hint: "한 탭을 나눈 칸들을 한 덩어리로", def: true },
  { id: "list.space_order", group: "list", label: "스페이스 순서도 바쁜 순", hint: "Spaces 의 실제 순서를 기다리는 · 작업 중 순으로(⌘숫자도 따라 바뀜)", def: false },
  { id: "list.folder_tip", group: "list", label: "폴더 · 탭 이름 출처 툴팁", hint: "줄에 마우스를 올리면 폴더 · 브랜치 · 이름 출처", def: true },

  { id: "tab.status", group: "tab", label: "탭 이름에 상태", hint: "「? 허락 기다림 · 」「▶ 작업 중 · 」", def: true },
  { id: "tab.instant", group: "tab", label: "상태가 바뀌면 바로", hint: "목록이 안 보여도 탭 이름을 바로 바꾸기", def: true },
  { id: "tab.ticket", group: "tab", label: "브랜치 → 티켓 키", hint: "제목에 티켓이 없으면 브랜치에서 B-596 같은 키를 앞에", def: true },
  { id: "tab.shorten", group: "tab", label: "긴 이름 줄이기", hint: "글자 폭으로 재서 낱말 경계에서 자르기", def: true },
  { id: "tab.pane_label", group: "tab", label: "칸 이름표", hint: "탭을 나눴을 때 칸 머리에 에이전트 이름", def: true },
  { id: "tab.shell_cmd", group: "tab", label: "쉘 탭은 지금 명령으로", hint: "npm test 처럼 도는 명령을 탭 이름에(쉘 설정 필요)", def: true },
  { id: "tab.shell_icons", group: "tab", label: "쉘 명령 별칭", hint: "npm run dev → dev 서버 처럼 짧게", def: true },
  { id: "tab.max", group: "tab", label: "탭 이름 길이", type: "enum", choices: [["18", "짧게"], ["24", "보통"], ["32", "길게"]], def: "24" },

  { id: "panel.folder", group: "panel", label: "지금 폴더", hint: "세션 제목 아래에 폴더 · 브랜치", def: true },
  { id: "panel.relay", group: "panel", label: "relay 진행 자세히", hint: "돌려보낸 이유 · 테스트 실행 여부 · N분째 조용함", def: true },
  { id: "panel.flow", group: "panel", label: "흐름 보기", hint: "요청마다 걸린 시간 · 토큰 · 도구 · 서브에이전트, 되감기", def: true },
  { id: "panel.compact", group: "panel", label: "카드 간단히", hint: "단계 이름은 마우스를 올릴 때만, 카드를 누르면 탭으로", def: true },
];

export const DEFAULTS = Object.fromEntries(FEATURES.map((f) => [f.id, f.def]));

// 지금 값. shared 를 못 읽거나(시험 · 처음) 값이 없으면 기본값.
export function feature(shared, id) {
  let v;
  try { v = (shared(KEY) || {})[id]; } catch { v = undefined; }
  if (v === undefined || v === null) return DEFAULTS[id];
  const f = FEATURES.find((x) => x.id === id);
  if (f?.type === "enum" && !f.choices.some(([c]) => c === v)) return f.def;
  return v;
}

// 하나를 바꾼 새 값 묶음(setShared 에 그대로 넘긴다). 기본값과 같으면 지워 파일을 작게 둔다.
export function withFeature(current, id, value) {
  const next = { ...(current || {}) };
  if (value === DEFAULTS[id]) delete next[id];
  else next[id] = value;
  return next;
}
