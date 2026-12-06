#!/usr/bin/env python3
"""where was i — Rex 오른쪽 터미널 패널 설치 · 지우기.

  python3 scripts/rex_setup.py install    패널 Lua · init.lua 블록 · Claude 훅(필요하면)
  python3 scripts/rex_setup.py uninstall  init.lua 블록만 빼고 Lua 파일은 휴지통으로
  python3 scripts/rex_setup.py status     Lua · init 블록 · 훅이 있는지

Rex 에서 ⌘⇧I(또는 명령 팔레트의 where was i)로 오른쪽에 패널을 열고 닫는다.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import herdr_setup  # noqa: E402

REPO = os.path.dirname(HERE)
REX_DIR = os.path.expanduser("~/.config/rex")
INIT = os.path.join(REX_DIR, "init.lua")
LUA = os.path.join(REX_DIR, "where-was-i.lua")
PANEL = os.path.join(REPO, "rex", "wwi_rex.py")

START_MARKER = "-- where-was-i:start (scripts/rex_setup.py 가 관리)"
END_MARKER = "-- where-was-i:end"
INSTALL_DONE_MSG = "⌘⇧I 로 오른쪽 패널 열기 · 닫기 (명령 팔레트: where was i) — 처음 설치했으면 Rex 앱을 ⌘Q 로 끄고 다시 켜야 키가 먹는다"
HOOK_MARKER = getattr(herdr_setup, "HOOK_MARKER", "wwi_hook.py")

LUA_TEMPLATE = """-- where was i — Rex 오른쪽 패널 (scripts/rex_setup.py 가 쓴 파일, 고치지 말 것)
local WWI_LABEL = "where was i"
local WWI_PANEL = {PANEL}

rex.action{
  name = "wwi_toggle",
  title = "where was i 패널 열기 · 닫기",
  keywords = "where was i wwi 패널",
  run = function(ctx, args)
    local anchor = ctx.block_id
    local r, err = rex.session.list_blocks{}
    if err ~= nil then error(err, 0) end
    local win
    for _, b in ipairs(r.blocks) do
      if b.block_id == anchor then win = b.window_id end
    end
    for _, b in ipairs(r.blocks) do
      if b.window_id == win and b.label == WWI_LABEL and b.placement == "placed" then
        local _, e = rex.call("block.close", { session_id = ctx.session_id, block_id = b.block_id })
        if e ~= nil then error(e, 0) end
        return { closed = b.block_id }
      end
    end
    local s, e = rex.session.new_split{
      anchor_id = anchor, direction = "horizontal", side = "after", ratio = 0.62, focus = false,
      layout = { block = { flavor = "com.superlogical.terminal.shell", label = WWI_LABEL,
                 options = { command = { "python3", WWI_PANEL } } } },
    }
    if e ~= nil then error(e, 0) end
    return { opened = s.block_ids }
  end,
}

rex.bind("shift+cmd+i", "wwi_toggle")
-- 한글 입력 중에도 눌리게 자판 위치로도 묶는다
rex.bind("shift+cmd+[KeyI]", "wwi_toggle")
"""


def _lua_string(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _init_block():
    lua = os.path.abspath(str(LUA))
    default_dir = os.path.abspath(os.path.join(os.path.expanduser("~"), ".config", "rex"))
    if os.path.dirname(lua) == default_dir:
        path = 'os.getenv("HOME") .. "/.config/rex/' + os.path.basename(lua) + '"'
    else:
        path = _lua_string(lua)
    return f"{START_MARKER}\ndofile({path})\n{END_MARKER}\n"


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def hooks_present():
    settings_path = herdr_setup.CLAUDE_SETTINGS
    try:
        import json
        with open(settings_path, encoding="utf-8") as f:
            settings = json.load(f)
    except Exception:
        return False
    for groups in (settings.get("hooks") or {}).values():
        for group in groups or []:
            if not isinstance(group, dict):
                continue
            for h in group.get("hooks") or []:
                if isinstance(h, dict) and HOOK_MARKER in str(h.get("command") or ""):
                    return True
    return False


def _reload():
    try:
        r = subprocess.run(["rex", "config", "reload"], capture_output=True, text=True, timeout=10)
    except Exception:
        print("· rex config reload 를 건너뜀 (rex 명령을 찾지 못함)")
        return
    if r.returncode != 0:
        print("· rex config reload 실패 · " + (r.stderr or r.stdout or "").strip()[:120])


def install():
    os.makedirs(str(REX_DIR), exist_ok=True)
    _write(str(LUA), LUA_TEMPLATE.replace("{PANEL}", _lua_string(os.path.abspath(PANEL))))

    init = str(INIT)
    text = _read(init)
    if START_MARKER not in text:
        if os.path.exists(init):
            backup = init + ".bak-where-was-i"
            if not os.path.exists(backup):
                import shutil
                shutil.copy2(init, backup)
            if not text.endswith("\n"):
                text += "\n"
        _write(init, text + _init_block())

    if not hooks_present():
        herdr_setup.install_hooks()

    _reload()
    print("✓ " + INSTALL_DONE_MSG)
    return 0


def _strip_block(text):
    pattern = re.compile(re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER) + r"\n?", re.S)
    return pattern.sub("", text)


def uninstall():
    init = str(INIT)
    text = _read(init)
    if START_MARKER in text or END_MARKER in text:
        _write(init, _strip_block(text))

    moved = herdr_setup.to_trash(str(LUA))
    if moved:
        print("· Lua 파일을 휴지통으로 옮김:", moved)
    else:
        print("· Lua 파일이 없어 건너뜀:", LUA)

    _reload()
    print("✓ Rex 패널을 걷었음 · 훅은 herdr_setup.py uninstall 이 걷는다")
    return 0


def status():
    lua_ok = os.path.exists(str(LUA))
    init_ok = START_MARKER in _read(str(INIT))
    hooks_ok = hooks_present()
    print(("· Lua 파일: 있음 " if lua_ok else "· Lua 파일: 없음 ") + str(LUA))
    print(("· init 블록: 있음 " if init_ok else "· init 블록: 없음 ") + str(INIT))
    print("· Claude 훅: " + ("있음" if hooks_ok else "없음"))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    if cmd == "install":
        return install()
    if cmd == "uninstall":
        return uninstall()
    if cmd == "status":
        return status()
    print("명령: install · uninstall · status")
    return 1


if __name__ == "__main__":
    sys.exit(main())
