# Lưu thành start_all.ps1 trong thư mục ai-video-pipeline
$ROOT = (Get-Location).Path

# 1. Chay ComfyUI Server (Port 8188) - Bat che do --listen de Backend goi API
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$ROOT\ComfyUI'; uv run python main.py --listen 127.0.0.1 --port 8188"

# 2. Chay Backend AI FastAPI (Port 8000)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$ROOT\01-backend-ai'; uv run uvicorn main:app --reload --port 8000"

# 3. Chay Giao dien Studio UI (Port 5173)
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$ROOT\02-studio-ui'; npm run dev"

Write-Host "He thong dang khoi dong:" -ForegroundColor Green
Write-Host " - ComfyUI API : http://127.0.0.1:8188"
Write-Host " - Backend AI  : http://127.0.0.1:8000/docs"
Write-Host " - Studio UI   : http://localhost:5173"
