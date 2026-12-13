"""usage.multi_account — 두 번째 계정 폴더를 찾는다. 비밀값은 읽어도 밖으로 내보내지 않는다.

~/.claude-* (CLAUDE_CONFIG_DIR) 와 ~/.codex-* (CODEX_HOME) 폴더를 찾아 JSON 한 줄로 낸다:
  {"claude": [{"dir": "...", "name": "claude-2", "trusted": false, "reason": "same-account"}], "codex": [...]}

믿을 수 있는 계정(trusted)만 줄에 나온다:
  - Claude: 그 폴더의 .claude.json 에 oauthAccount.accountUuid 가 있고, 기본 계정(~/.claude.json)과 다를 때.
    로그인하지 않은 폴더는 get_usage 가 기본 계정 숫자를 그대로 돌려주므로 같은 계정이면 뺀다.
  - Codex: 그 폴더의 auth.json 에 tokens.account_id(또는 API 키)가 있고, 기본 계정(~/.codex/auth.json)과 다를 때.
"""
import glob
import json
import os
import re
import sys

NAME = re.compile(r"^\.(claude|codex)-[A-Za-z0-9._-]+$")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, UnicodeError):
        return None


def claude_id(path):
    data = read_json(path)
    account = data.get("oauthAccount") if data else None
    if isinstance(account, dict) and isinstance(account.get("accountUuid"), str) and account["accountUuid"]:
        return account["accountUuid"]
    return None


def codex_id(path):
    data = read_json(path)
    if not data:
        return None
    tokens = data.get("tokens")
    if isinstance(tokens, dict) and isinstance(tokens.get("account_id"), str) and tokens["account_id"]:
        return "account:" + tokens["account_id"]
    key = data.get("OPENAI_API_KEY")
    if isinstance(key, str) and key:
        return "key:" + key[-8:]
    return None


def folders(home, tool):
    out = []
    for path in sorted(glob.glob(os.path.join(home, f".{tool}-*"))):
        name = os.path.basename(path)
        if os.path.isdir(path) and NAME.match(name):
            out.append(path)
    return out


def judge(found, main_id, ident):
    rows = []
    seen = {main_id} if main_id else set()
    for path in found:
        name = os.path.basename(path).lstrip(".")
        own = ident(path)
        if own is None:
            rows.append({"dir": path, "name": name, "trusted": False, "reason": "not-signed-in"})
        elif own in seen:
            rows.append({"dir": path, "name": name, "trusted": False, "reason": "same-account"})
        else:
            seen.add(own)
            rows.append({"dir": path, "name": name, "trusted": True})
    return rows


def main():
    home = os.environ.get("HOME") or os.path.expanduser("~")
    claude_main = claude_id(os.path.join(home, ".claude.json")) or claude_id(os.path.join(home, ".claude", ".claude.json"))
    codex_main = codex_id(os.path.join(home, ".codex", "auth.json"))
    result = {
        "claude": judge(folders(home, "claude"), claude_main, lambda p: claude_id(os.path.join(p, ".claude.json"))),
        "codex": judge(folders(home, "codex"), codex_main, lambda p: codex_id(os.path.join(p, "auth.json"))),
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
