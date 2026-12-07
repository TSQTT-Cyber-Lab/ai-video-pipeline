# 1. Cài FFmpeg toàn hệ thống (Windows)
winget install Gyan.FFmpeg

# 2. Cài thêm gói chuyển cảnh, hình khối và font chữ cho Remotion
cd D:\VideoMaker\ai-video-pipeline\03-video-engine
npm install @remotion/transitions @remotion/shapes @remotion/paths @remotion/google-fonts

# 3. (Tùy chọn) Cài IOPaint vào Backend Python nếu muốn tính năng xóa vật thể thừa trên ảnh
cd D:\VideoMaker\ai-video-pipeline\01-backend-ai
uv add iopaint
