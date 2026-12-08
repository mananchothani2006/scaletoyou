"""Single-command desktop/web launcher for ScaleToYou."""

from __future__ import annotations

import argparse
import shutil
import socket
import subprocess
import sys
import time
import webbrowser

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def _open_app_window(url: str) -> None:
    """Open ScaleToYou in a dedicated desktop app window (Omarchy / Chromium / browser)."""
    if shutil.which("omarchy-launch-webapp"):
        subprocess.Popen(
            ["omarchy-launch-webapp", url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return
    if shutil.which("chromium"):
        subprocess.Popen(
            ["chromium", f"--app={url}", "--new-window"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return
    webbrowser.open(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch ScaleToYou local vocal & guitar trainer.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="Start server only.")
    args = parser.parse_args(argv)

    url = f"http://{args.host}:{args.port}"

    # If already running, just open a window to the existing local server
    if _is_port_open(args.host, args.port):
        if not args.no_browser:
            _open_app_window(url)
        return 0

    if not args.no_browser:
        # Start uvicorn detached so desktop launcher returns immediately
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "scaletoyou.api:app",
                "--host",
                args.host,
                "--port",
                str(args.port),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(40):
            if _is_port_open(args.host, args.port):
                break
            time.sleep(0.15)
        _open_app_window(url)
        return 0

    import uvicorn

    uvicorn.run("scaletoyou.api:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
