#!/usr/bin/env python3
import os, sys, subprocess

# Path to your venv
VENV = os.path.expanduser("~/.venv/lab")
UVICORN = os.path.join(VENV, "bin", "uvicorn")

# Your FastAPI app module (main.py must have `app = FastAPI(...)`)
APP_MODULE = "main:app"

# Defaults (override by setting env vars)
HOST = os.getenv("HOST", "0.0.0.0")
PORT = os.getenv("PORT", "8090")

def run_fg():
    """Run in foreground (CTRL+C to stop)."""
    os.execvpe(UVICORN,
        [UVICORN, APP_MODULE, "--host", HOST, "--port", PORT],
        os.environ)

def run_bg():
    """Run in background."""
    subprocess.Popen(
        [UVICORN, APP_MODULE, "--host", HOST, "--port", PORT],
        cwd=os.getcwd(),
        env=os.environ
    )
    print(f"Started in background on {HOST}:{PORT} (app={APP_MODULE})")

def usage():
    print(f"Usage: {sys.argv[0]} run|start\n"
          f"  run    -> foreground (CTRL+C to stop)\n"
          f"  start  -> background")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        usage(); sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "run":
        run_fg()
    elif cmd == "start":
        run_bg()
    else:
        usage()
