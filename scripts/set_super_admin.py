"""Local recovery: transfer the protected super-administrator flag to another active admin.

Run this on the PC that hosts QuantDesk:
    python scripts/set_super_admin.py --username <管理员用户名>
The target must be an active administrator. The previous super administrator becomes a
regular administrator; the new one can never be deleted/disabled/demoted via the web UI
or admin API. For a custom data directory set QUANTDESK_DATA_DIR or pass --data-dir.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Transfer the QuantDesk super-administrator flag locally")
    ap.add_argument("--username", required=True, help="新的超级管理员用户名（必须已是启用中的管理员）")
    ap.add_argument("--data-dir", default="", help="数据目录（默认 data/quant 或 QUANTDESK_DATA_DIR）")
    args = ap.parse_args()
    if args.data_dir:
        os.environ["QUANTDESK_DATA_DIR"] = os.path.abspath(args.data_dir)
    # Imports must come after QUANTDESK_DATA_DIR is set because config resolves paths at import time.
    # Running ``python scripts/set_super_admin.py`` puts ``scripts/`` (not the repo root) on sys.path.
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from quantdesk import auth

    try:
        user = auth.transfer_super_admin(args.username)
    except auth.AuthError as exc:
        print(f"转移失败：{exc}")
        return 1
    print(f"已将超级管理员转移给 {user['username']}（{user['display_name']}）。")
    print("原超级管理员现在是普通管理员；新的超级管理员账号受保护，不能通过管理后台删除、停用或降级。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
