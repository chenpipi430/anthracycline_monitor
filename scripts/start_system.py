"""One-command launcher for FastAPI SSO backend and Streamlit clinical UI."""

import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

API_HEALTH_URL = "http://127.0.0.1:8000/health"
STREAMLIT_HEALTH_URL = "http://127.0.0.1:8501/_stcore/health"
LOGIN_PORTAL_URL = "http://127.0.0.1:8000/web/login.html"


def wait_for_service(url: str, label: str, timeout: float = 25.0) -> bool:
    """Poll a service health endpoint until it responds with HTTP 200."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    print(f"[OK] {label} 已就緒")
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.4)
    print(f"[WARN] 等待 {label} 逾時，請查看終端機輸出。")
    return False


def main() -> None:
    """Start FastAPI and Streamlit together and open the SSO login page."""
    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "anthracycline_monitor.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
    ]
    ui_cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        "app.py",
        "--server.address",
        "127.0.0.1",
        "--server.port",
        "8501",
        "--server.headless",
        "true",
    ]

    print("正在啟動 Anthracycline 心臟毒性監測系統（前後端解耦模式）...")
    api_proc = subprocess.Popen(api_cmd)
    ui_proc = subprocess.Popen(ui_cmd)

    try:
        api_ready = wait_for_service(
            API_HEALTH_URL,
            "FastAPI 認證與臨床後端 (:8000)",
        )
        ui_ready = wait_for_service(
            STREAMLIT_HEALTH_URL,
            "Streamlit 臨床監測介面 (:8501)",
        )
        if api_ready and ui_ready:
            print(f"自動開啟院內登入頁：{LOGIN_PORTAL_URL}")
            webbrowser.open(LOGIN_PORTAL_URL)

        print("系統運行中，按 Ctrl + C 可同時安全關閉前後端服務。")
        while True:
            if api_proc.poll() is not None or ui_proc.poll() is not None:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n正在關閉前後端服務...")
    finally:
        for proc in (ui_proc, api_proc):
            if proc.poll() is None:
                proc.terminate()
        for proc in (ui_proc, api_proc):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        print("所有服務已安全關閉。")


if __name__ == "__main__":
    main()
