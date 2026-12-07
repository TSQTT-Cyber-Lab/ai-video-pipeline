import os
import sys
import time
import socket
import webbrowser
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMFY_DIR = ROOT / "ComfyUI"
BACKEND_DIR = ROOT / "01-backend-ai"
FRONTEND_DIR = ROOT / "02-studio-ui"

SERVICES = [
    {
        "name": "ComfyUI Engine",
        "port": 8188,
        "cmd": "uv run python main.py --listen 127.0.0.1 --port 8188",
        "cwd": COMFY_DIR,
    },
    {
        "name": "Backend AI (FastAPI)",
        "port": 8000,
        "cmd": "uv run uvicorn main:app --host 127.0.0.1 --port 8000",
        "cwd": BACKEND_DIR,
    },
    {
        "name": "Studio Web UI",
        "port": 5173,
        "cmd": "npm run dev -- --port 5173",
        "cwd": FRONTEND_DIR,
    },
]

processes = []


def is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_services():
    print("=" * 60)
    print("   KHOI DONG HE THONG AI VIDEO STUDIO (LOCAL PIPELINE)")
    print("=" * 60)

    for svc in SERVICES:
        if is_port_open(svc["port"]):
            print(f"[OK] {svc['name']} dang chay san tai cong {svc['port']}.")
            continue

        print(f"[...] Dang khoi dong {svc['name']} (Port {svc['port']})...")
        proc = subprocess.Popen(
            svc["cmd"],
            cwd=str(svc["cwd"]),
            shell=True,
        )
        processes.append(proc)

    print("\n[...] Dang cho giao dien Web san sang...")
    for _ in range(45):
        if is_port_open(5173) and is_port_open(8000):
            break
        time.sleep(1)

    studio_url = "http://localhost:5173"
    print(f"\n>>> HE THONG SAN SANG! Dang mo trinh duyet tai: {studio_url}")
    print(">>> Nhan Ctrl + C tai cua so nay de tat toan bo he thong.\n")
    webbrowser.open(studio_url)


if __name__ == "__main__":
    try:
        start_services()
        while True:
            time.sleep(2)
    except KeyboardInterrupt:
        print("\n[...] Dang tat toan bo dich vu...")
        for p in processes:
            p.terminate()
        print(">>> Da tat he thong an toan.")
        sys.exit(0)
