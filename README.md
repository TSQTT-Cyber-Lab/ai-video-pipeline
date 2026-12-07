# 🎬 Local AI Video Pipeline (End-to-End Video Factory)

Hệ thống sản xuất video AI khép kín chạy trực tiếp trên máy tính cá nhân (**100% Local**), tối ưu chi phí vận hành và hỗ trợ đầy đủ **Tiếng Việt**. Quy trình kết hợp sức mạnh điều phối của AI Agent cùng các mô hình chuyên biệt mã nguồn mở để biến một ý tưởng ngắn gọn hoặc kịch bản Markdown (`.md`) thành video hoàn chỉnh.

---

## ✨ Tính năng nổi bật

- **Đầu vào linh hoạt (Dual-Input):** Nhập ý tưởng ngắn gọn để AI tự viết kịch bản hoặc tải lên file kịch bản `.md` có sẵn.
- **Giọng đọc & Nhân bản giọng nói Tiếng Việt:** Tích hợp **VieNeu-TTS** hỗ trợ đọc tự nhiên và nhân bản giọng (Voice Cloning) từ mẫu âm thanh ~15 giây.
- **Tự động đồng bộ phụ đề:** Sử dụng **Faster-Whisper** bóc tách mốc thời gian chính xác từng câu, xuất file `.srt` và tự động căn chỉnh thời lượng từng phân cảnh.
- **Sinh & Hậu kỳ hình ảnh hàng loạt:** Kết nối API cục bộ với **ComfyUI (Flux.1-Schnell FP8)**, tự động tách nền (`rembg`) và tích hợp cọ xóa vật thể lỗi (Inpainting) ngay trên giao diện web.
- **Dựng phim bằng mã nguồn (Code-to-Video):** Sử dụng **Remotion** tự động áp dụng chuyển cảnh mượt mà, hiệu ứng chuyển động (Ken Burns, Spring) và xuất bản file `.mp4`.
- **Giao diện quản trị trực quan & Khởi chạy một chạm:** Điều khiển toàn bộ quy trình trên nền web (`localhost:5173`) thông qua lệnh duy nhất `python run.py`.

---

## 🏗️ Kiến trúc hệ thống

```text
ai-video-pipeline/
├── run.py                        # Trình khởi chạy tổng hợp toàn bộ dịch vụ & mở Web UI
├── run.bat                       # Shortcut chạy nhanh trên Windows
├── .claude/skills/video-factory/ # Đóng gói Skill cho Claude Code
├── workspace/                    # Thư mục lưu trữ từng dự án video (storyboard, assets, output)
├── 01-backend-ai/                # FastAPI kết nối VieNeu-TTS, Faster-Whisper, rembg & ComfyUI API
├── 02-studio-ui/                 # Giao diện Web (React + TypeScript + Ant Design)
├── 03-video-engine/              # Trình dựng phim & render MP4 (Remotion + Three.js)
└── ComfyUI/                      # Engine tạo hình ảnh cục bộ
