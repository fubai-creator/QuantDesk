"""Run QuantDesk desktop (source or packaged exe) with optional LAN mode for the mobile app."""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _local_ip() -> str | None:
    candidates: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            candidates.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.4)
        s.connect(("8.8.8.8", 80))
        candidates.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    valid = sorted(ip for ip in candidates if ip and not ip.startswith(("127.", "169.254.", "0.", "198.18.", "198.19.")))
    # Prefer real private LAN ranges over VPN/proxy virtual adapters.
    def _rank(ip: str) -> tuple[int, str]:
        if ip.startswith(("192.168.", "10.")):
            return (0, ip)
        if ip.startswith("172.") and 16 <= int(ip.split(".")[1] or 0) <= 31:
            return (1, ip)
        return (2, ip)
    return sorted(valid, key=_rank)[0] if valid else None


def _ensure_seed_data() -> None:
    """First run of packaged exe: copy bundled research cache/settings into writable data dir."""

    if not _is_frozen():
        return
    from quantdesk import config

    data_dir: Path = config.DATA_DIR
    seed_dir: Path = config.SEED_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    marker = data_dir / ".seeded_v31"
    if marker.exists() or not seed_dir.exists():
        return
    for name in ["settings.json", "market_cache.json", "ai_latest.json", "fund_list_cache.json", "fund_universe_cache.json"]:
        src, dst = seed_dir / name, data_dir / name
        if src.exists() and not dst.exists():
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass
    for name in ["quantdesk.db"]:
        src, dst = seed_dir / name, data_dir / name
        if src.exists() and not dst.exists():
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass
    hist_src, hist_dst = seed_dir / "history", data_dir / "history"
    if hist_src.is_dir() and not hist_dst.exists():
        try:
            shutil.copytree(hist_src, hist_dst)
        except OSError:
            pass
    try:
        marker.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    except OSError:
        pass


def _auto_refresh_loop() -> None:
    """V3.9 background scheduler: keep the market snapshot fresh during trading hours and
    refresh once after the close, so opening the app shows current data without a manual wait.
    Disable with QUANTDESK_AUTO_REFRESH=0 (tests use TestClient, so this loop is not started).
    """

    time.sleep(12)
    while True:
        try:
            from quantdesk.service import get_service

            get_service().maybe_auto_refresh()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(20)


def _already_running(port: int) -> dict | None:
    try:
        import json

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
            data = json.loads(r.read().decode("utf-8"))
            return data if data.get("ok") else None
    except Exception:  # noqa: BLE001
        return None


def _open_browser_when_ready(url: str, port: int) -> None:
    for _ in range(45):
        if _already_running(port):
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass
            return
        time.sleep(0.6)


def main() -> None:
    parser = argparse.ArgumentParser(description="量策 QuantDesk V3.1 · A股/场内基金投研 + 券商条件单 + 真实QMT终端")
    parser.add_argument("--host", default=None, help="bind address (default 127.0.0.1; --lan sets 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan", action="store_true", help="listen on 0.0.0.0 so the packaged mobile app on the same Wi-Fi can connect")
    parser.add_argument("--no-browser", action="store_true", help="do not auto-open the desktop browser")
    parser.add_argument("--data-dir", default=None, help="override writable data directory")
    args = parser.parse_args()
    if args.data_dir:
        os.environ["QUANTDESK_DATA_DIR"] = str(Path(args.data_dir).expanduser().resolve())
    _ensure_seed_data()
    from quantdesk import config

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (config.DATA_DIR / "logs").mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("QUANTDESK_LOG_FILE", str(config.DATA_DIR / "logs" / "quantdesk.log"))
    os.environ["QUANTDESK_PORT"] = str(args.port)
    host = args.host or ("0.0.0.0" if args.lan else "127.0.0.1")
    os.environ["QUANTDESK_BIND_HOST"] = host
    local_url = f"http://127.0.0.1:{args.port}"
    banner = "=" * 68
    print(banner)
    print("  QuantDesk V3.1 · 量策智能投研终端")
    print(f"  电脑端: {local_url}")
    if host in {"0.0.0.0", "::", ""}:
        ip = _local_ip()
        print(f"  手机接入(同一Wi-Fi): http://{ip or '<电脑局域网IP>'}:{args.port}")
        print("  手机App首次打开 → 填入上方地址 → 测试并连接。仅限可信局域网，勿公网暴露！")
    else:
        print("  手机接入: 关闭后用 QuantDesk.exe --lan 或 start-quantdesk-lan.cmd 重新启动")
    print(f"  数据目录: {config.DATA_DIR}")
    print("  保持本窗口打开；按 Ctrl+C 停止服务。")
    print(banner, flush=True)
    existing = _already_running(args.port)
    if existing:
        print("  检测到 QuantDesk 已在运行，直接打开浏览器。", flush=True)
        if not args.no_browser:
            try:
                webbrowser.open(local_url)
            except Exception:  # noqa: BLE001
                pass
        return
    if not args.no_browser:
        threading.Thread(target=_open_browser_when_ready, args=(local_url, args.port), daemon=True).start()
    if os.environ.get("QUANTDESK_AUTO_REFRESH", "1") != "0":
        threading.Thread(target=_auto_refresh_loop, name="qd-scheduler", daemon=True).start()
    uvicorn.run("quantdesk.main:app", host=host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
