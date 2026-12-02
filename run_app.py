"""
Rovana — Master Launcher Script
Runs both FastAPI backend (port 8000) and Next.js frontend (port 3000) concurrently.
Usage:
    python run_app.py
"""

import subprocess
import sys
import os
import time
import signal

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")

def print_banner():
    banner = r"""
  ========================================================================
   ____   _____     __     _  _     _ 
  |  _ \ / _ \ \   / / /\ | \| |   / \ 
  | |_) | | | \ \ / / /  \| .` |  / _ \ 
  |  _ <| |_| |\ V / / /\ \ |\ | / ___ \ 
  |_| \_\\___/  \_/ /_/  \_\_| \_/_/   \_\

      R O V A N A  —  Converge Mobility Prototype
      Tagline: Same Direction. Smarter Journeys.
  ========================================================================
   AI-Assisted Shared Cab Pooling Demonstration Platform
   National Student Competition Demonstration Edition
  ------------------------------------------------------------------------
   - Web Application:       http://localhost:3000
   - FastAPI Backend:       http://127.0.0.1:8000
   - Interactive API Docs:  http://127.0.0.1:8000/docs
  ========================================================================
    """
    print(banner)

def main():
    print_banner()

    is_windows = sys.platform.startswith("win")
    npm_cmd = "npm.cmd" if is_windows else "npm"

    print("[*] Starting FastAPI Backend on http://127.0.0.1:8000 ...")
    backend_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT_DIR
    )

    time.sleep(2)

    print("[*] Starting Next.js Frontend on http://localhost:3000 ...")
    frontend_proc = subprocess.Popen(
        [npm_cmd, "run", "dev"],
        cwd=FRONTEND_DIR
    )

    print("\n[+] Rovana prototype is live! Press Ctrl+C anytime to stop.\n")

    def handle_exit(signum, frame):
        print("\n[*] Shutting down Rovana processes...")
        try:
            frontend_proc.terminate()
            backend_proc.terminate()
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_exit)
    signal.signal(signal.SIGTERM, handle_exit)

    try:
        while True:
            time.sleep(1)
            if backend_proc.poll() is not None:
                print("[-] Backend process terminated unexpectedly.")
                break
            if frontend_proc.poll() is not None:
                print("[-] Frontend process terminated unexpectedly.")
                break
    except KeyboardInterrupt:
        handle_exit(None, None)

if __name__ == "__main__":
    main()
