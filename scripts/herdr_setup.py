#!/usr/bin/env python3
"""Here — herdr 패널 · 합친 Agents 목록 · 사용량 줄 · 설정 판 · Claude Code 훅 설치 · 지우기.

예전 이름은 where was i(12-13 Here 로 바꿈) — install · update 가 예전 mod 폴더 · 레이아웃 · 단축키를 새 이름으로 옮긴다.

  python3 scripts/herdr_setup.py install    패널 · 목록 · 사용량 · 설정 판 복사 · 레이아웃(main-progress) · 단축키 · Claude 훅(토큰 0)
  python3 scripts/herdr_setup.py update     새로 받고(git pull) 바뀐 mod 파일만 다시 복사 — 고치던 작업본은 건너뜀
  python3 scripts/herdr_setup.py auto-update on|off|status   세션을 열 때 한 시간에 한 번 update 할지
  python3 scripts/herdr_setup.py uninstall  위를 모두 걷는다(패널 · 목록 · 사용량 · 레이아웃은 휴지통으로, 단축키 · 훅은 우리 것만)

정해 둔 설치 자리: ~/.where-was-i (git clone https://github.com/gulzzaang/where-was-i.git ~/.where-was-i)

진행 지도 화면 사이드바의 Agents 목록 맨 위에 기다리는 중 · 작업 중(보드 표기) — 아래는 herdr 기본 목록 그대로.
herdr 기본 Agents 가 바뀌면 install · update 가 알려 준다.
상태줄(workspace-status)은 상태 칸 · 사용량(here-usage) 칸을 담은 row 로 바꾼다.

단축키
  ⌘⇧I  오른쪽 패널 숨김 · 보임 (숨기면 기록을 읽지 않는다)
  ⌘⌥I  아예 켜기 · 끄기 (기본 화면 main ↔ 진행 지도 화면 main-progress)
  ⌘⌥W  가장 오래 기다린 칸으로 (진행 지도 화면)
  ⌘⇧,  Here 설정 (기능 켜기 · 끄기, 업데이트)
"""
import hashlib, json, os, shutil, subprocess, sys, time

HOME = os.path.expanduser("~")
APP = os.path.join(HOME, ".config", "herdr-app")
CLAUDE_DIR = os.path.join(HOME, ".claude")
CLAUDE_SETTINGS = os.path.join(CLAUDE_DIR, "settings.json")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK_SCRIPT = os.path.join(REPO, "wwi_hook.py")
HOOK_MARKER = "wwi_hook.py"
MOD_SRC = os.path.join(REPO, "herdr-mod", "here")
MOD_DST = os.path.join(APP, "mods", "here")
AGENTS_SRC = os.path.join(REPO, "herdr-mod", "here-agents")
AGENTS_DST = os.path.join(APP, "mods", "here-agents")
AGENTS_BASE = os.path.join(AGENTS_SRC, "BASE.sha256")
USAGE_SRC = os.path.join(REPO, "herdr-mod", "here-usage")
USAGE_DST = os.path.join(APP, "mods", "here-usage")
SETTINGS_SRC = os.path.join(REPO, "herdr-mod", "here-settings")
SETTINGS_DST = os.path.join(APP, "mods", "here-settings")
SHARED_DIR = os.path.join(REPO, "herdr-mod", "_shared")  # 모든 mod 폴더에 같이 복사하는 파일(기능 등록부 features.js)
HERDR_AGENTS_JS = os.path.join(APP, "mods", "agents", "main.js")
BOARD_DST = os.path.join(APP, "mods", "where-was-i-board")  # 예전 판 설치를 걷기 위해서만 남긴다
# where was i 시절 이름 — install · update 가 휴지통으로 보내고 레이아웃 · 단축키를 새 이름으로 옮긴다
OLD_DSTS = [os.path.join(APP, "mods", n) for n in ("where-was-i", "where-was-i-agents", "cli-usage")]
RENAMED_MODS = {"where-was-i": "here", "where-was-i-agents": "here-agents", "cli-usage": "here-usage"}


# 아래 자리들은 MOD_SRC · MOD_DST · CLAUDE_SETTINGS 를 따라 그때그때 계산한다 — 시험이 앞의 것만 바꿔도
# 실제 ~/.config/herdr-app · ~/.zshrc 를 건드리지 않게(12-13 시험이 진짜 here-settings 를 휴지통으로 보낸 일 뒤).
def _settings_src():
    return os.path.join(os.path.dirname(MOD_SRC), "here-settings")


def _settings_dst():
    return os.path.join(os.path.dirname(MOD_DST), "here-settings")


def _shared_dir():
    return os.path.join(os.path.dirname(MOD_SRC), "_shared")


def _old_dsts():
    return [os.path.join(os.path.dirname(MOD_DST), n) for n in ("where-was-i", "where-was-i-agents", "cli-usage")]


def _zshrc():
    return os.path.join(os.path.dirname(os.path.dirname(CLAUDE_SETTINGS)), ".zshrc")
LAYOUT = os.path.join(APP, "layouts", "main-progress.json")
KEYS = os.path.join(APP, "keys.json")
CACHE = os.path.join(HOME, ".cache", "where-was-i")
AUTO_FLAG = os.path.join(CACHE, "auto-update.on")
UPDATE_STAMP = os.path.join(CACHE, "update.stamp")
UPDATE_LOG = os.path.join(CACHE, "update.log")
UPDATE_WARN = os.path.join(CACHE, "update.warn")
OURS = [("global", "cmd-shift-i", "layout.toggle:here"),
        ("global", "cmd-shift-,", "mod.open:here-settings"),
        ("layout:main", "cmd-alt-i", "layout.switch:main-progress"),
        ("layout:main-progress", "cmd-alt-i", "layout.switch:main"),
        ("layout:main-progress", "cmd-alt-w", "here-agents.next")]
# 예전 판이 넣었다가 뺀 단축키 — 값이 그대로면 install · update · uninstall 이 걷는다
OLD_KEYS = [("layout:main-progress", "cmd-alt-w", "where-was-i-board.next"),  # 보드의 ⌘⌥W(12-01 저녁 뺌)
            ("layout:main-progress", "cmd-alt-b", "layout.toggle:board"),  # 보드 숨김 · 보임(12-01 저녁 뺌)
            ("layout:main-progress", "cmd-alt-a", "where-was-i-board.wide"),  # 넓은 보드(12-01 뺌)
            ("global", "cmd-shift-i", "layout.toggle:where-was-i"),  # where was i 이름(12-13 Here 로 바꿈)
            ("layout:main-progress", "cmd-alt-w", "where-was-i-agents.next")]
BASE_CHANGED_MSG = "herdr 기본 Agents 목록이 바뀌었음 — here-agents 를 다시 맞춰야 함"


ZSHRC = os.path.join(HOME, ".zshrc")
ZSH_BEGIN = "# >>> here: 쉘 탭 이름 >>>"
ZSH_END = "# <<< here: 쉘 탭 이름 <<<"
# 명령이 도는 동안 터미널 제목을 그 명령으로, 끝나면 폴더로 — Here 목록이 이 제목으로 쉘 탭 이름을 붙인다(tab.shell_cmd)
ZSH_BLOCK = ZSH_BEGIN + """
# Herdr 안에서만. 설정 판에서 「쉘 탭은 지금 명령으로」를 끄면 제목만 바뀌고 탭 이름은 그대로.
if [ -n "$HC_TERMINAL_ID" ]; then
  autoload -Uz add-zsh-hook
  _here_title_cmd() { [ -t 1 ] && print -rn -- $'\\e]2;'"${1[1,60]}"$'\\a'; }
  _here_title_dir() { [ -t 1 ] && print -rn -- $'\\e]2;'"${PWD/#$HOME/~}"$'\\a'; }
  add-zsh-hook preexec _here_title_cmd
  add-zsh-hook precmd _here_title_dir
fi
""" + ZSH_END + "\n"


def ensure_zsh_block(path=None):
    """~/.zshrc 에 쉘 탭 이름 블록을 한 번만 넣는다. 넣었으면 True, 이미 있거나 파일이 없으면 False."""
    path = path or _zshrc()
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if ZSH_BEGIN in text:
        return False
    with open(path, "a", encoding="utf-8") as f:
        f.write(("\n" if text and not text.endswith("\n") else "") + "\n" + ZSH_BLOCK)
    return True


def remove_zsh_block(path=None):
    """우리 블록만 걷는다."""
    path = path or _zshrc()
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    a, b = text.find(ZSH_BEGIN), text.find(ZSH_END)
    if a < 0 or b < 0:
        return False
    b += len(ZSH_END)
    if text[b:b + 1] == "\n":
        b += 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(text[:a].rstrip("\n") + "\n" + text[b:])
    return True


def _drop_old_keys(k):
    """OLD_KEYS 중 값이 우리 것 그대로인 키를 지운다. 지웠으면 True."""
    dropped = False
    for sec, key, act in OLD_KEYS:
        if k.get(sec, {}).get(key) == act:
            del k[sec][key]
            dropped = True
    return dropped


# (이벤트 이름, matcher 또는 None, async 여부, timeout 초)
HOOK_SPECS = [
    ("SessionStart", None, False, 3),
    ("SessionEnd", None, False, 2),
    ("UserPromptSubmit", None, True, 3),
    ("PreToolUse", "*", True, 3),
    ("PostToolUse", "*", True, 3),
    ("SubagentStart", None, True, 3),
    ("SubagentStop", None, True, 3),
    ("Notification", None, True, 3),
    ("Stop", None, True, 3),
]
BLOCK = {"id": "here", "type": "block", "size": {"px": 400}, "min": 300, "max": 800, "resizable": True,
         "background": "chrome", "radius": 10, "border": {"width": 1, "color": "border"}, "content": {"mod": "here"}}


def app(*args):
    return subprocess.run(["herdr-app", *args], capture_output=True, text=True, timeout=30)


def find(n, i):
    if isinstance(n, dict):
        if n.get("id") == i:
            return n
        for c in n.get("children", []):
            r = find(c, i)
            if r:
                return r
    return None


def parent_of(n, i):
    if isinstance(n, dict):
        for c in n.get("children", []):
            if isinstance(c, dict) and c.get("id") == i:
                return n
            r = parent_of(c, i)
            if r:
                return r
    return None


def _find_block(n, mod):
    """content.mod 가 mod 인 블록을 찾는다."""
    if isinstance(n, dict):
        if (n.get("content") or {}).get("mod") == mod:
            return n
        for c in n.get("children") or []:
            r = _find_block(c, mod)
            if r:
                return r
    return None


def _find_sheet_side_part(n, part):
    """content.mod 가 sheet-side 이고 content.props.part 가 part 인 블록을 찾는다(herdr 0.1.21 기본 레이아웃)."""
    if isinstance(n, dict):
        content = n.get("content") or {}
        if content.get("mod") == "sheet-side" and (content.get("props") or {}).get("part") == part:
            return n
        for c in n.get("children") or []:
            r = _find_sheet_side_part(c, part)
            if r:
                return r
    return None


# mod 폴더에서 설치 자리로 옮기는 파일 — 코드 · 그림 · mod 가 부르는 도우미 스크립트. 시험 · 편집기 설정은 뺀다.
COPY_EXT = (".js", ".mjs", ".cjs", ".json", ".svg", ".png", ".sh", ".py", ".sql", ".awk")
SKIP_NAMES = {"jsconfig.json", "package.json", "package-lock.json", "BASE.sha256"}
SKIP_DIRS = {"test", "tests", "node_modules", "__pycache__"}


def _mod_files(src):
    """src 아래 옮길 파일의 상대 경로. mod.json · main.js 먼저, 나머지는 이름 순."""
    names = []
    for name in ("mod.json", "main.js"):
        if not os.path.isfile(os.path.join(src, name)):
            raise FileNotFoundError(os.path.join(src, name))  # 빠지면 설치가 성공처럼 끝나지 않게 멈춘다
        names.append(name)
    found = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), src)
            if rel in ("mod.json", "main.js") or name in SKIP_NAMES or name.endswith(".d.ts"):
                continue
            if name.endswith(COPY_EXT):
                found.append(rel)
    # 예전 동작 그대로: 바로 아래 *.js 를 먼저, 그다음 하위 폴더
    top = sorted(r for r in found if os.sep not in r)
    deep = sorted(r for r in found if os.sep in r)
    return names + top + deep


def copy_mod(src, dst, pmap_path, shared=None):
    """mod 폴더를 설치 자리에 쓴다 — *.js 의 __WWI_PMAP__ 는 pmap.py 경로로 바꾼다. 내용이 같은 파일은 다시 쓰지 않는다.

    shared 를 주면 그 폴더의 *.js(기능 등록부 등)도 mod 폴더 바로 아래에 같이 쓴다.
    """
    os.makedirs(dst, exist_ok=True)
    items = [(os.path.join(src, rel), rel) for rel in _mod_files(src)]
    if shared and os.path.isdir(shared):
        items += [(os.path.join(shared, n), n) for n in sorted(os.listdir(shared)) if n.endswith(".js")]
    changed = []
    for path_src, name in items:
        with open(path_src, encoding="utf-8") as f:
            text = f.read()
        if name.endswith((".js", ".mjs", ".cjs")):
            text = text.replace("__WWI_PMAP__", pmap_path)
        path = os.path.join(dst, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read()
        if old == text:
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if name.endswith((".sh", ".py")):
            os.chmod(path, 0o755)
        changed.append(name)
    return changed


def migrate_layout(layout):
    """where was i 시절 이름을 Here 로 — 블록의 mod 이름과 패널 블록 id. 바꿨으면 True."""
    changed = False

    def walk(n):
        nonlocal changed
        if not isinstance(n, dict):
            return
        content = n.get("content")
        if isinstance(content, dict) and content.get("mod") in RENAMED_MODS:
            content["mod"] = RENAMED_MODS[content["mod"]]
            changed = True
        if n.get("id") == "where-was-i":
            n["id"] = "here"
            changed = True
        for c in n.get("children") or []:
            walk(c)

    walk(layout)
    return changed


def trash_old_mods(say=print):
    """where was i 시절 mod 폴더를 휴지통으로."""
    for p in _old_dsts():
        if to_trash(p):
            say("예전 이름 mod 폴더 휴지통으로: " + p)


def use_merged_agents(layout):
    """사이드바의 herdr 기본 Agents 블록을 합친 목록(here-agents)으로 바꾸고 예전 보드 블록은 부모에서 뺀다.

    "changed" | "exists" | "no-host" — agents 블록도 here-agents 블록도 없으면 레이아웃을 건드리지 않는다.
    """
    changed = False

    def strip_board_blocks(n):
        nonlocal changed
        if not isinstance(n, dict):
            return
        children = n.get("children")
        if isinstance(children, list):
            kept = []
            for c in children:
                if isinstance(c, dict) and (c.get("content") or {}).get("mod") == "where-was-i-board":
                    changed = True
                    continue
                kept.append(c)
            if len(kept) != len(children):
                n["children"] = kept
            for c in kept:
                strip_board_blocks(c)

    strip_board_blocks(layout)
    host = _find_block(layout, "agents") or _find_sheet_side_part(layout, "agents")
    if host:
        host["content"] = {"mod": "here-agents"}
        host["size"] = {"weight": 1.6}
        changed = True
    if changed:
        return "changed"
    if _find_block(layout, "here-agents"):
        return "exists"
    return "no-host"


def use_usage_status(layout):
    """상태줄(workspace-status) 블록을 「상태 · 사용량」 row 로 바꾼다.

    "changed" | "exists" | "no-host" — here-usage 가 이미 있으면 그대로 두고, 상태줄 블록도 here-usage 블록도 없으면 레이아웃을 건드리지 않는다.
    """
    if _find_block(layout, "here-usage"):
        return "exists"
    host = _find_block(layout, "workspace-status")
    if host:
        row = {
            "id": host.get("id"),
            "type": "row",
            "size": host.get("size"),
            "children": [
                {"id": "status-main", "type": "block", "content": {"mod": "workspace-status"}, "size": {"px": 470}},
                {"id": "status-usage", "type": "block", "content": {"mod": "here-usage"}, "size": {"weight": 1}},
            ],
        }
        host.clear()
        host.update(row)
        return "changed"
    # herdr 0.1.21 이후 기본 레이아웃: 상태줄 대신 오른쪽 작업 칸(work column) 맨 끝에 붙인다
    work = find(layout, "work")
    if work and work.get("type") == "column":
        work.setdefault("children", []).append(
            {"id": "status-usage", "type": "block", "size": {"px": 26}, "content": {"mod": "here-usage"}}
        )
        return "changed"
    return "no-host"


def agents_base_changed(base_path=AGENTS_BASE, herdr_js=HERDR_AGENTS_JS):
    """설치된 herdr 기본 Agents(main.js)가 복사해 둔 원본 해시(BASE.sha256)와 다르면 True. 둘 중 하나라도 없으면 False."""
    try:
        with open(base_path, encoding="utf-8") as f:
            base = (f.readline() or "").strip()
        with open(herdr_js, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return False
    if not base:
        return False
    return digest != base


def to_trash(path):
    if os.path.exists(path):
        dst = os.path.join(HOME, ".Trash", os.path.basename(path) + f"-{int(time.time())}")
        shutil.move(path, dst)
        return dst
    return None


def atomic_json_dump(path, data, indent=2):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
    os.replace(tmp, path)


def _is_our_hook_group(group):
    if not isinstance(group, dict):
        return False
    hooks = group.get("hooks")
    if not isinstance(hooks, list):
        return False
    return any(isinstance(h, dict) and HOOK_MARKER in str(h.get("command") or "") for h in hooks)


def _strip_our_hooks(settings):
    """settings['hooks'] 에서 where-was-i 훅만 걷어내고 나머지(버디 등)는 그대로 둔다."""
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    removed = 0
    for ev_name in list(hooks.keys()):
        groups = hooks.get(ev_name)
        if not isinstance(groups, list):
            continue
        new_groups = []
        ev_removed = 0
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
                new_groups.append(g)
                continue
            kept = [h for h in g["hooks"] if not (isinstance(h, dict) and HOOK_MARKER in str(h.get("command") or ""))]
            diff = len(g["hooks"]) - len(kept)
            removed += diff
            ev_removed += diff
            if kept:
                if diff:
                    g = dict(g)
                    g["hooks"] = kept
                new_groups.append(g)
        if new_groups:
            hooks[ev_name] = new_groups
        elif ev_name in hooks and ev_removed:
            del hooks[ev_name]
    return removed


def install_hooks(settings_path=CLAUDE_SETTINGS, hook_script=HOOK_SCRIPT):
    """~/.claude/settings.json 에 토큰 0 기록 훅을 넣는다(기존 훅은 그대로 유지, 중복 방지)."""
    if not os.path.exists(hook_script):
        print("✗ 훅 스크립트를 못 찾음:", hook_script)
        return False
    if os.path.exists(settings_path):
        shutil.copy(settings_path, settings_path + ".bak-where-was-i")
        with open(settings_path, encoding="utf-8") as f:
            settings = json.load(f)
    else:
        settings = {}
    _strip_our_hooks(settings)
    hooks = settings.setdefault("hooks", {})
    cmd = f'python3 "{hook_script}"'
    for ev_name, matcher, is_async, timeout in HOOK_SPECS:
        entry = {"type": "command", "command": cmd, "timeout": timeout}
        if is_async:
            entry["async"] = True
        group = {"hooks": [entry]}
        if matcher is not None:
            group["matcher"] = matcher
        hooks.setdefault(ev_name, []).append(group)
    atomic_json_dump(settings_path, settings, indent=2)
    return True


def uninstall_hooks(settings_path=CLAUDE_SETTINGS):
    """~/.claude/settings.json 에서 where-was-i 훅만 걷는다."""
    if not os.path.exists(settings_path):
        return 0
    shutil.copy(settings_path, settings_path + ".bak-where-was-i-uninstall")
    with open(settings_path, encoding="utf-8") as f:
        settings = json.load(f)
    removed = _strip_our_hooks(settings)
    if removed:
        atomic_json_dump(settings_path, settings, indent=2)
    return removed


def check():
    """설치 전 점검: herdr 앱 · 파이썬 · Claude Code."""
    ok = True
    if not os.path.isdir(APP) or shutil.which("herdr-app") is None:
        print("✗ herdr 앱이 없거나 herdr-app 명령이 PATH 에 없음 — herdr 앱을 먼저 깔고 한 번 열어 주세요")
        ok = False
    if sys.version_info < (3, 9):
        print("✗ python3 3.9 이상이 필요함")
        ok = False
    agents_found = []
    for label, cmd in (("Claude Code", ["claude", "--version"]), ("Codex", ["codex", "--version"]),
                       ("Antigravity", ["agy", "--version"]), ("OpenCode", ["opencode", "--version"]),
                       ("Copilot", ["copilot", "--version"])):
        if shutil.which(cmd[0]):
            ver = (subprocess.run(cmd, capture_output=True, text=True).stdout or "").strip().splitlines()
            agents_found.append(f"{label}({ver[0][:40]})" if ver else label)
    print("· AI 도구:", ", ".join(agents_found) if agents_found else "못 찾음")
    sdir = os.path.join(HOME, ".claude", "sessions")
    if shutil.which("claude") and not (os.path.isdir(sdir) and any(f.endswith(".json") for f in os.listdir(sdir))):
        print("  · ~/.claude/sessions 가 비어 있음 — 새로 여는 Claude Code 세션은 이번에 넣는 훅이 바로 잡는다")
    if ok:
        st = app("status")
        if st.returncode != 0 or '"layout"' not in st.stdout:
            print("✗ herdr 앱 창이 열려 있지 않음 — herdr 앱을 열어 둔 뒤 다시 설치해 주세요")
            ok = False
        else:
            print("· herdr 앱:", (subprocess.run(["herdr-app", "--version"], capture_output=True, text=True).stdout or "").strip())
    if not ok:
        sys.exit(1)


def install():
    check()
    pmap_path = os.path.join(REPO, "pmap.py")
    copy_mod(MOD_SRC, MOD_DST, pmap_path, _shared_dir())
    print("패널 복사:", MOD_DST, "(기록 읽기:", pmap_path + ")")
    copy_mod(AGENTS_SRC, AGENTS_DST, pmap_path, _shared_dir())
    print("목록 복사:", AGENTS_DST)
    copy_mod(USAGE_SRC, USAGE_DST, pmap_path, _shared_dir())
    print("사용량 복사:", USAGE_DST)
    if os.path.isdir(_settings_src()):
        copy_mod(_settings_src(), _settings_dst(), pmap_path, _shared_dir())
        print("설정 판 복사:", _settings_dst())
    trash_old_mods()
    if to_trash(BOARD_DST):
        print("예전 보드 폴더 휴지통으로:", BOARD_DST)
    if not os.path.exists(LAYOUT):
        app("do", "layout.clone", "--name", "main", "--as", "main-progress")
        for _ in range(30):
            if os.path.exists(LAYOUT):
                break
            time.sleep(0.3)
    if not os.path.exists(LAYOUT):
        print("✗ 레이아웃 main-progress 를 만들지 못함 — herdr 앱에서 레이아웃 main 이 있는지 보고 다시 설치해 주세요")
        sys.exit(1)
    with open(LAYOUT, encoding="utf-8") as f:
        d = json.load(f)
    layout_changed = migrate_layout(d)
    if not find(d, "here"):
        # 보통은 가운데 줄(work-body) 오른쪽. herdr 판이 달라 그 이름이 없으면 터미널 블록(main)이 든 줄 오른쪽.
        host = find(d, "work-body") or parent_of(d, "main")
        if not host:
            print("✗ 이 herdr 버전의 화면 배치에서 패널을 붙일 자리를 못 찾음 — 레이아웃 파일을 사람이 봐야 함:", LAYOUT)
            sys.exit(1)
        host.setdefault("children", []).append(BLOCK)
        layout_changed = True
    board_res = use_merged_agents(d)
    if board_res == "changed":
        layout_changed = True
    elif board_res == "no-host":
        print("Agents 목록 자리를 못 찾아 건너뜀")
    usage_res = use_usage_status(d)
    if usage_res == "changed":
        layout_changed = True
    elif usage_res == "no-host":
        print("상태줄 자리를 못 찾아 사용량 칸은 건너뜀")
    if layout_changed:
        atomic_json_dump(LAYOUT, d, indent=1)
    print("레이아웃:", LAYOUT)
    k = {}
    if os.path.exists(KEYS):
        with open(KEYS, encoding="utf-8") as f:
            k = json.load(f)
    shutil.copy(KEYS, KEYS + ".bak-where-was-i") if os.path.exists(KEYS) else None
    _drop_old_keys(k)
    for sec, key, act in OURS:
        cur = k.setdefault(sec, {}).get(key)
        if cur and cur != act:
            print(f"단축키 {key}({sec}) 는 이미 「{cur}」라 건너뜀")
            continue
        k[sec][key] = act
    atomic_json_dump(KEYS, k, indent=2)
    print("단축키: ⌘⇧I 패널 숨김 · 보임, ⌘⌥I 아예 켜기 · 끄기, ⌘⌥W 가장 오래 기다린 칸으로, ⌘⇧, Here 설정")
    if ensure_zsh_block():
        print("~/.zshrc 에 쉘 탭 이름 블록 넣음(새로 여는 쉘부터)")
    if os.path.isdir(CLAUDE_DIR) or shutil.which("claude"):
        if install_hooks():
            print("Claude 훅(토큰 0):", CLAUDE_SETTINGS, "(백업: .bak-where-was-i, 새로 여는 세션부터 적용)")
    # 설치 뒤 스스로 확인
    chk = app("check", MOD_DST)
    print("· 패널 검사:", "통과" if chk.returncode == 0 else "실패 — " + (chk.stdout + chk.stderr).strip()[-300:])
    achk = app("check", AGENTS_DST)
    print("· 목록 검사:", "통과" if achk.returncode == 0 else "실패 — " + (achk.stdout + achk.stderr).strip()[-300:])
    for label, dst in (("사용량 검사", USAGE_DST), ("설정 판 검사", _settings_dst())):
        if os.path.isdir(dst):
            r = app("check", dst)
            print(f"· {label}:", "통과" if r.returncode == 0 else "실패 — " + (r.stdout + r.stderr).strip()[-300:])
    if agents_base_changed(AGENTS_BASE, HERDR_AGENTS_JS):
        print(BASE_CHANGED_MSG)
    hchk = subprocess.run([sys.executable, HOOK_SCRIPT, "--self-check"], capture_output=True, text=True, timeout=10)
    print("· 훅 검사:", "통과" if hchk.returncode == 0 and hchk.stdout.strip() == "ok" else "실패 — " + (hchk.stdout + hchk.stderr).strip()[-200:])
    try:
        n = len(json.loads(subprocess.run([sys.executable, os.path.join(REPO, "pmap.py"), "list"], capture_output=True, text=True, timeout=60).stdout or "[]"))
        print(f"· 지금 떠 있는 세션 {n}개 찾음" + ("" if n else " — Claude Code 를 herdr 안에서 하나 열면 패널에 나온다"))
    except Exception as e:
        print("· 세션 찾기 실패:", e)
    print("끝. herdr 에서 ⌘⌥I 를 누르면 패널이 나온다.")


def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def can_pull(repo):
    """받아도 되는지: (True, "") 또는 (False, 이유). 고치던 작업본 · 올리지 않은 커밋은 받지 않는다."""
    _git(repo, "fetch", "--quiet")
    st = _git(repo, "status", "--porcelain")
    if st.returncode == 0 and st.stdout.strip():
        return False, "고친 파일이 있음"
    up = _git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if up.returncode != 0 or not up.stdout.strip():
        return False, "따라가는 원격 브랜치 없음"
    ahead = _git(repo, "rev-list", "--count", "@{u}..HEAD")
    try:
        n = int((ahead.stdout or "0").strip() or 0)
    except ValueError:
        n = 0
    if n > 0:
        return False, "올리지 않은 커밋이 있음"
    return True, ""


def _has_our_hooks():
    try:
        with open(CLAUDE_SETTINGS, encoding="utf-8") as f:
            settings = json.load(f)
    except Exception:
        return False
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return False
    return any(_is_our_hook_group(g) for groups in hooks.values() if isinstance(groups, list) for g in groups)


def _add_missing_keys():
    """단축키는 빈 키에만 넣는다(이미 다른 뜻이 걸린 키는 건너뛴다). 바뀐 게 있으면 True."""
    if not os.path.exists(KEYS):
        return False
    with open(KEYS, encoding="utf-8") as f:
        k = json.load(f)
    changed = False
    changed = _drop_old_keys(k) or changed
    for sec, key, act in OURS:
        if k.get(sec, {}).get(key):
            continue
        k.setdefault(sec, {})[key] = act
        changed = True
    if changed:
        atomic_json_dump(KEYS, k, indent=2)
    return changed


def _run_update(repo, say):
    """update 본체 — 결과는 say 로 넘긴다(화면 또는 update.log)."""
    ok, reason = can_pull(repo)
    if not ok:
        say(f"건너뜀 — {reason}")
        return 0
    r = _git(repo, "pull", "--ff-only")
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0:
        os.makedirs(CACHE, exist_ok=True)
        first = next((ln for ln in out.splitlines() if ln.strip()), "새로 받기 실패")
        with open(UPDATE_WARN, "w", encoding="utf-8") as f:
            f.write(first + "\n")
        say(out or "✗ 새로 받기 실패")
        return 1
    say(out or "git pull 끝")

    pmap_path = os.path.join(repo, "pmap.py")
    shared = os.path.join(repo, "herdr-mod", "_shared")
    changed = copy_mod(os.path.join(repo, "herdr-mod", "here"), MOD_DST, pmap_path, shared)
    changed += copy_mod(os.path.join(repo, "herdr-mod", "here-agents"), AGENTS_DST, pmap_path, shared)
    changed += copy_mod(os.path.join(repo, "herdr-mod", "here-usage"), USAGE_DST, pmap_path, shared)
    if os.path.isdir(os.path.join(repo, "herdr-mod", "here-settings")):
        changed += copy_mod(os.path.join(repo, "herdr-mod", "here-settings"), _settings_dst(), pmap_path, shared)
    say("바뀐 mod 파일: " + (", ".join(changed) if changed else "없음"))
    trash_old_mods(say)
    if to_trash(BOARD_DST):
        say("예전 보드 폴더 휴지통으로: " + BOARD_DST)

    if not os.path.exists(LAYOUT):
        install()
    else:
        with open(LAYOUT, encoding="utf-8") as f:
            d = json.load(f)
        moved = migrate_layout(d)
        if not find(d, "here"):
            host = find(d, "work-body") or parent_of(d, "main")
            if host:
                host.setdefault("children", []).append(dict(BLOCK))
                moved = True
        res = use_merged_agents(d)
        usage_res = use_usage_status(d)
        if moved or res == "changed" or usage_res == "changed":
            atomic_json_dump(LAYOUT, d, indent=1)
        if res == "no-host":
            say("Agents 목록 자리를 못 찾아 건너뜀")
        if usage_res == "no-host":
            say("상태줄 자리를 못 찾아 사용량 칸은 건너뜀")
    _add_missing_keys()
    if ensure_zsh_block():
        say("~/.zshrc 에 쉘 탭 이름 블록 넣음")
    base_path = os.path.join(repo, "herdr-mod", "here-agents", "BASE.sha256")
    if agents_base_changed(base_path, HERDR_AGENTS_JS):
        say(BASE_CHANGED_MSG)
    if not _has_our_hooks() and (os.path.isdir(CLAUDE_DIR) or shutil.which("claude")):
        install_hooks()
        say("Claude 훅 넣음(토큰 0)")

    if os.path.exists(UPDATE_WARN):
        os.remove(UPDATE_WARN)
    return 0


def update(repo=REPO, quiet=False):
    """새로 받고 바뀐 mod 파일만 다시 복사한다. 레이아웃 · 단축키 · 훅은 없을 때만 넣는다.

    quiet 면 화면에 찍지 않고 결과를 UPDATE_LOG 에 남긴다(세션 시작 때 백그라운드로 돌 때).
    """
    if not quiet:
        return _run_update(repo, print)
    try:
        os.makedirs(CACHE, exist_ok=True)
        log = open(UPDATE_LOG, "a", encoding="utf-8")
    except OSError:
        return _run_update(repo, lambda _msg: None)

    def say(msg):
        log.write(f"{time.strftime('%Y-%m-%d %H:%M')} {msg}\n")
        log.flush()

    try:
        return _run_update(repo, say)
    finally:
        log.close()


def auto_update(arg):
    if arg == "on":
        os.makedirs(CACHE, exist_ok=True)
        with open(AUTO_FLAG, "w", encoding="utf-8") as f:
            f.write("1\n")
        print("자동 업데이트 켜짐 — 세션을 열 때 한 시간에 한 번 새 버전을 받는다")
        return 0
    if arg == "off":
        if os.path.exists(AUTO_FLAG):
            os.remove(AUTO_FLAG)
        print("자동 업데이트 꺼짐")
        return 0
    if arg == "status":
        print("자동 업데이트", "켜짐" if os.path.exists(AUTO_FLAG) else "꺼짐")
        if os.path.exists(UPDATE_STAMP):
            print("마지막 update:", time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(UPDATE_STAMP))))
        if os.path.exists(UPDATE_WARN):
            try:
                with open(UPDATE_WARN, encoding="utf-8") as f:
                    first = (f.readline() or "").strip()
            except OSError:
                first = ""
            if first:
                print("경고:", first)
        return 0
    print(__doc__)
    return 2


def maybe_auto_update(now=None):
    """켜져 있고 마지막 update 가 한 시간 넘었으면 update 를 백그라운드로 띄우고 기다리지 않는다."""
    if not os.path.exists(AUTO_FLAG):
        return False
    now = time.time() if now is None else now
    try:
        if os.path.exists(UPDATE_STAMP) and now - os.path.getmtime(UPDATE_STAMP) < 3600:
            return False
    except OSError:
        pass
    os.makedirs(CACHE, exist_ok=True)
    with open(UPDATE_STAMP, "w", encoding="utf-8") as f:
        f.write(str(int(now)))
    script = os.environ.get("WWI_SETUP_SCRIPT") or __file__
    with open(UPDATE_LOG, "a", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, script, "update", "--quiet"],
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return True


def uninstall():
    st = app("status").stdout
    if '"layout": "main-progress"' in st:
        app("do", "layout.switch", "--name", "main")
        print("기본 화면(main)으로 돌아감")
    if os.path.exists(KEYS):
        shutil.copy(KEYS, KEYS + ".bak-where-was-i-uninstall")
        k = json.load(open(KEYS))
        for sec, key, act in OURS + OLD_KEYS:
            if k.get(sec, {}).get(key) == act:
                del k[sec][key]
                if not k[sec] and sec != "global":
                    del k[sec]
        json.dump(k, open(KEYS, "w"), ensure_ascii=False, indent=2)
        print("단축키 걷음(우리가 넣은 것만)")
    removed = uninstall_hooks()
    if remove_zsh_block():
        print("~/.zshrc 의 쉘 탭 이름 블록 걷음")
    if removed:
        print(f"Claude 훅 걷음({removed}개, 우리 것만, 백업: .bak-where-was-i-uninstall)")
    for p in (MOD_DST, AGENTS_DST, USAGE_DST, _settings_dst(), BOARD_DST, *_old_dsts(), LAYOUT):
        t = to_trash(p)
        if t:
            print("휴지통으로:", p)
    if os.path.isdir(CACHE):
        shutil.rmtree(CACHE)
        print("읽기 · 훅 기록 지움:", CACHE)
    print(f"저장소({REPO})는 그대로 둠 — 이것까지 지우려면 그 폴더를 휴지통으로")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "install":
        install()
    elif cmd == "update":
        sys.exit(update(quiet="--quiet" in sys.argv[2:]))
    elif cmd == "auto-update":
        sys.exit(auto_update(sys.argv[2] if len(sys.argv) > 2 else "status"))
    elif cmd == "uninstall":
        uninstall()
    else:
        print(__doc__)
        sys.exit(2)
