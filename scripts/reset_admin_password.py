"""Local recovery: reset an administrator password in the QuantDesk SQLite DB.

Run this on the PC that hosts QuantDesk (do NOT send passwords in chat):
    python scripts/reset_admin_password.py --username admin
It prompts for the new password (hidden) and revokes all sessions of that admin.
For a custom data directory set QUANTDESK_DATA_DIR or pass --data-dir.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Reset a QuantDesk administrator password locally")
    ap.add_argument("--username", default="admin", help="管理员用户名（默认 admin）")
    ap.add_argument("--data-dir", default="", help="数据目录（默认 data/quant 或 QUANTDESK_DATA_DIR）")
    ap.add_argument("--password", default="", help="非交互式新密码（也可用环境变量 QUANTDESK_NEW_PASSWORD；不推荐写进命令历史）")
    args = ap.parse_args()
    if args.data_dir:
        os.environ["QUANTDESK_DATA_DIR"] = os.path.abspath(args.data_dir)
    # Imports must come after QUANTDESK_DATA_DIR is set because config resolves paths at import time.
    # Running ``python scripts/reset_admin_password.py`` puts ``scripts/`` (not the repo root) on sys.path.
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from quantdesk import auth

    password = args.password or os.environ.get("QUANTDESK_NEW_PASSWORD", "")
    if not password:
        password = getpass.getpass("新管理员密码（至少8位，输入不回显）: ")
        again = getpass.getpass("再次输入新密码: ")
        if password != again:
            print("两次输入不一致，已取消。")
            return 1
    try:
        user = auth.reset_password_by_username(args.username, password, require_admin=True)
    except auth.AuthError as exc:
        print(f"重置失败：{exc}")
        return 1
    print(f"已重置管理员 {user['username']}（{user['display_name']}）的密码；该账号的所有旧登录会话已失效。")
    print("请用新密码登录；登录后建议在“账号与安全”里修改为仅自己知道的新密码。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
