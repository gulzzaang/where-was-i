#!/usr/bin/env python3
"""Claude Code 기록 훅(wwi_hook.py) 설치 · 지우기.

  python3 scripts/hooks_setup.py install
  python3 scripts/hooks_setup.py uninstall
"""
import json, os, shutil, sys, time

HOME = os.path.expanduser("~")
CLAUDE_DIR = os.path.join(HOME, ".claude")
CLAUDE_SETTINGS = os.path.join(CLAUDE_DIR, "settings.json")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK_SCRIPT = os.path.join(REPO, "wwi_hook.py")
HOOK_MARKER = "wwi_hook.py"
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


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "install":
        return 0 if install_hooks() else 1
    if cmd == "uninstall":
        print(f"훅 {uninstall_hooks()}개를 걷었음")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
