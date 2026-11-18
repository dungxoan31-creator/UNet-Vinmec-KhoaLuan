"""
One-click launcher for Ovarian Ultrasound AI System.
Checks if the local server is running; starts it if needed, then opens the browser.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser


def is_port_in_use(port: int = 8000, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def wait_for_server(url: str = "http://127.0.0.1:8000/api/system/capabilities", max_wait: float | None = None) -> bool:
    if max_wait is None:
        try:
            max_wait = float(os.environ.get("APP_SERVER_STARTUP_TIMEOUT", "90.0"))
        except (ValueError, TypeError):
            max_wait = 90.0
    start_time = time.time()
    while time.time() - start_time < max_wait:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    project_root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    python_exe = os.path.join(project_root, ".venv", "Scripts", "python.exe")
    serve_py = os.path.join(project_root, "scripts", "serve.py")

    target_url = "http://127.0.0.1:8000"

    if not is_port_in_use(8000):
        print("[Launcher] Khoi dong may chu AI Workstation chay ngam...")
        creation_flags = 0
        if sys.platform == "win32":
            # CREATE_NO_WINDOW (0x08000000) + DETACHED_PROCESS (0x00000008)
            creation_flags = 0x08000000 | 0x00000008

        subprocess.Popen(
            [python_exe, serve_py],
            cwd=project_root,
            creationflags=creation_flags,
            close_fds=True,
        )

        ready = wait_for_server(f"{target_url}/api/system/capabilities")
        if not ready:
            print("[Launcher] May chu can them thoi gian khoi dong...")

    print(f"[Launcher] Dang mo trinh duyet tai {target_url} ...")
    webbrowser.open(target_url)


if __name__ == "__main__":
    main()
