import os
import re
import json
import time
import uuid
import shutil
import base64
import asyncio
import subprocess
from io import BytesIO
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
import requests
import soundfile as sf
import edge_tts
from PIL import Image
from rembg import remove as rembg_remove
from fastapi import FastAPI, HTTPException, Body, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="Local AI Video Pipeline Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cấu hình đường dẫn chuẩn của dự án
BASE_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = BASE_DIR / "workspace"
REMOTION_PUBLIC_DIR = BASE_DIR / "03-video-engine" / "public"
WORKFLOW_TEMPLATE_PATH = Path(__file__).resolve().parent / "workflow_api.json"
COMFYUI_URL = "http://127.0.0.1:8188"

WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/files", StaticFiles(directory=str(WORKSPACE_DIR)), name="files")

# Lazy-load các model nặng để tiết kiệm VRAM khi khởi động
_whisper_model = None
_tts_engine = None

# Khuôn mẫu ComfyUI API mặc định (tự khởi tạo nếu thiếu file workflow_api.json)
DEFAULT_COMFY_WORKFLOW = {
    "3": {
        "inputs": {
            "seed": 42,
            "steps": 4,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "denoise": 1.0,
            "model": ["4", 0],
            "positive": ["6", 0],
            "negative": ["7", 0],
            "latent_image": ["5", 0],
        },
        "class_type": "KSampler",
    },
    "4": {
        "inputs": {
            "ckpt_name": "flux1-schnell-fp8.safetensors"
        },
        "class_type": "CheckpointLoaderSimple",
    },
    "5": {
        "inputs": {
            "width": 1280,
            "height": 720,
            "batch_size": 1,
        },
        "class_type": "EmptyLatentImage",
    },
    "6": {
        "inputs": {
            "text": "PROMPT_PLACEHOLDER",
            "clip": ["4", 1],
        },
        "class_type": "CLIPTextEncode",
    },
    "7": {
        "inputs": {
            "text": "blurry, low quality, text, watermark, deformed hands, extra fingers",
            "clip": ["4", 1],
        },
        "class_type": "CLIPTextEncode",
    },
    "8": {
        "inputs": {
            "samples": ["3", 0],
            "vae": ["4", 2],
        },
        "class_type": "VAEDecode",
    },
    "9": {
        "inputs": {
            "filename_prefix": "ai_video_scene",
            "images": ["8", 0],
        },
        "class_type": "SaveImage",
    },
}


def get_whisper():
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        try:
            _whisper_model = WhisperModel("small", device="cuda", compute_type="float16")
        except Exception:
            _whisper_model = WhisperModel("small", device="cpu", compute_type="int8")
    return _whisper_model


def get_tts():
    global _tts_engine
    if _tts_engine is None:
        from vieneu_tts import VieNeuTTS
        _tts_engine = VieNeuTTS()
    return _tts_engine


def get_project_dir(project_name: str) -> Path:
    p_dir = WORKSPACE_DIR / project_name
    for sub in ["assets/audio", "assets/subs", "assets/images", "output"]:
        (p_dir / sub).mkdir(parents=True, exist_ok=True)
    return p_dir


# --- MODELS DỮ LIỆU ---
class TTSRequest(BaseModel):
    project_name: str
    voice_id: Optional[str] = "default"
    ref_audio_path: Optional[str] = None
    ref_text: Optional[str] = None


class GenerateImageRequest(BaseModel):
    project_name: str
    scene_id: int
    width: int = 1280
    height: int = 720
    remove_bg: bool = False


class InpaintRequest(BaseModel):
    project_name: str
    scene_id: int
    image_type: str = "bg"  # "bg" hoặc "fg"
    mask_base64: str


# --- 1. KHỞI TẠO DỰ ÁN & QUẢN LÝ STORYBOARD ---
def split_text_to_storyboard(project_name: str, raw_text: str, style_preset: str) -> dict:
    """Chuyển đổi kịch bản thô hoặc văn bản Markdown thành cấu trúc storyboard.json"""
    clean_text = re.sub(r"[#*`>-]", "", raw_text).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", clean_text) if len(s.strip()) > 5]

    scenes = []
    cursor = 0.0
    for idx, sentence in enumerate(sentences, start=1):
        est_duration = max(3.0, round(len(sentence) * 0.075, 1))
        scenes.append({
            "scene_id": idx,
            "narration_segment": sentence,
            "start_sec": round(cursor, 2),
            "end_sec": round(cursor + est_duration, 2),
            "background_prompt": f"Cinematic illustration representing: {sentence[:120]}, clean composition, high detail, no text",
            "foreground_prompt": "",
            "animation_type": "zoom_in_slow",
            "approved": False,
        })
        cursor += est_duration

    return {
        "project_name": project_name,
        "aspect_ratio": "16:9",
        "fps": 30,
        "style_preset": style_preset,
        "full_narration": " ".join(sentences),
        "scenes": scenes,
    }


def generate_script_with_ollama(topic_prompt: str, duration_sec: int) -> str:
    """Gọi Ollama local (nếu đang chạy) để tự viết kịch bản tiếng Việt"""
    try:
        prompt = (
            f"Viết kịch bản thuyết minh video ngắn khoảng {duration_sec} giây bằng tiếng Việt "
            f"về chủ đề: '{topic_prompt}'. Chỉ trả về lời thoại tự nhiên chia thành 5-7 câu ngắn gọn, "
            f"không ghi tiêu đề hay giải thích thêm."
        )
        res = requests.post(
            "http://127.0.0.1:11434/api/generate",
            json={"model": "qwen2.5:7b", "prompt": prompt, "stream": False},
            timeout=30,
        )
        if res.status_code == 200:
            return res.json().get("response", "").strip()
    except Exception:
        pass
    return f"{topic_prompt}. Đây là một chủ đề thú vị mang lại nhiều góc nhìn thực tiễn. Hãy cùng khám phá những điểm cốt lõi nhất ngay sau đây."


@app.post("/api/create-project")
async def create_project_from_ui(
    project_name: str = Form(...),
    mode: str = Form("prompt"),  # "prompt" hoặc "markdown"
    prompt_text: str = Form(""),
    duration_sec: int = Form(45),
    style_preset: str = Form("minimalist 2d vector illustration, soft lighting, clean background"),
    md_file: Optional[UploadFile] = File(None),
):
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", project_name.strip()) or f"video_{int(time.time())}"
    p_dir = get_project_dir(safe_name)

    if mode == "markdown" and md_file is not None:
        content = (await md_file.read()).decode("utf-8")
    else:
        content = generate_script_with_ollama(prompt_text, duration_sec)

    (p_dir / "input.md").write_text(content, encoding="utf-8")
    sb_data = split_text_to_storyboard(safe_name, content, style_preset)
    (p_dir / "storyboard.json").write_text(
        json.dumps(sb_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {"status": "created", "project_name": safe_name, "storyboard": sb_data}


@app.get("/api/projects")
def list_projects():
    return [d.name for d in WORKSPACE_DIR.iterdir() if d.is_dir()]


@app.get("/api/storyboard/{project_name}")
def get_storyboard(project_name: str):
    sb_path = get_project_dir(project_name) / "storyboard.json"
    if not sb_path.exists():
        raise HTTPException(status_code=404, detail="Chưa tìm thấy storyboard.json")
    return json.loads(sb_path.read_text(encoding="utf-8"))


@app.post("/api/storyboard/{project_name}")
def save_storyboard(project_name: str, data: dict = Body(...)):
    sb_path = get_project_dir(project_name) / "storyboard.json"
    sb_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "saved", "path": str(sb_path)}


# --- 2. TẠO GIỌNG ĐỌC (TTS) & TÁCH PHỤ ĐỀ (STT) ---
async def synthesize_with_edge_tts(text: str, out_wav: Path, voice: str = "vi-VN-HoaiMyNeural"):
    temp_mp3 = out_wav.with_suffix(".mp3")
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(temp_mp3))
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(temp_mp3), "-ar", "24000", "-ac", "1", str(out_wav)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    if temp_mp3.exists():
        temp_mp3.unlink()


@app.post("/api/tts")
async def generate_tts(req: TTSRequest):
    p_dir = get_project_dir(req.project_name)
    sb_path = p_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8"))

    full_text = sb.get("full_narration") or " ".join(
        s["narration_segment"] for s in sb["scenes"]
    )
    out_wav = p_dir / "assets/audio/voice.wav"

    try:
        tts = get_tts()
        if req.ref_audio_path and os.path.exists(req.ref_audio_path):
            audio_arr, sr = tts.clone(
                text=full_text,
                ref_audio=req.ref_audio_path,
                ref_text=req.ref_text or "",
            )
        else:
            audio_arr, sr = tts.synthesize(text=full_text, voice=req.voice_id)
        sf.write(str(out_wav), audio_arr, sr)
    except Exception as e:
        print(f"[Cảnh báo] VieNeuTTS gặp lỗi ({e}), tự động chuyển sang Edge-TTS...")
        await synthesize_with_edge_tts(full_text, out_wav)

    return {"status": "success", "audio_url": f"/files/{req.project_name}/assets/audio/voice.wav"}


def format_srt_time(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


@app.post("/api/stt/{project_name}")
def generate_subtitles_and_sync(project_name: str):
    p_dir = get_project_dir(project_name)
    wav_path = p_dir / "assets/audio/voice.wav"
    srt_path = p_dir / "assets/subs/subs.srt"
    sb_path = p_dir / "storyboard.json"

    if not wav_path.exists():
        raise HTTPException(status_code=400, detail="Chưa có file voice.wav")

    model = get_whisper()
    segments, _ = model.transcribe(str(wav_path), language="vi", beam_size=5)
    seg_list = list(segments)

    srt_lines = []
    for idx, seg in enumerate(seg_list, start=1):
        srt_lines.append(
            f"{idx}\n{format_srt_time(seg.start)} --> {format_srt_time(seg.end)}\n{seg.text.strip()}\n"
        )
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    if seg_list:
        total_duration = seg_list[-1].end
        total_chars = sum(len(s["narration_segment"]) for s in sb["scenes"]) or 1
        cursor = 0.0
        for scene in sb["scenes"]:
            ratio = len(scene["narration_segment"]) / total_chars
            dur = round(total_duration * ratio, 2)
            scene["start_sec"] = round(cursor, 2)
            scene["end_sec"] = round(cursor + dur, 2)
            cursor += dur
        sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"status": "success", "srt_url": f"/files/{project_name}/assets/subs/subs.srt", "storyboard": sb}


# --- 3. GỌI COMFYUI TẠO ẢNH & HẬU KỲ ---
def call_comfyui_and_wait(prompt_text: str, width: int, height: int) -> bytes:
    if not WORKFLOW_TEMPLATE_PATH.exists():
        WORKFLOW_TEMPLATE_PATH.write_text(
            json.dumps(DEFAULT_COMFY_WORKFLOW, indent=2), encoding="utf-8"
        )

    wf = json.loads(WORKFLOW_TEMPLATE_PATH.read_text(encoding="utf-8"))
    wf["6"]["inputs"]["text"] = prompt_text
    wf["5"]["inputs"]["width"] = width
    wf["5"]["inputs"]["height"] = height
    wf["3"]["inputs"]["seed"] = int(time.time() * 1000) % 1000000000

    client_id = str(uuid.uuid4())
    res = requests.post(f"{COMFYUI_URL}/prompt", json={"prompt": wf, "client_id": client_id})
    res.raise_for_status()
    prompt_id = res.json()["prompt_id"]

    while True:
        hist_res = requests.get(f"{COMFYUI_URL}/history/{prompt_id}").json()
        if prompt_id in hist_res:
            outputs = hist_res[prompt_id]["outputs"]
            for node_id in outputs:
                if "images" in outputs[node_id]:
                    img_info = outputs[node_id]["images"][0]
                    img_res = requests.get(
                        f"{COMFYUI_URL}/view",
                        params={
                            "filename": img_info["filename"],
                            "subfolder": img_info["subfolder"],
                            "type": img_info["type"],
                        },
                    )
                    return img_res.content
        time.sleep(1.0)


@app.post("/api/generate-image")
def generate_scene_image(req: GenerateImageRequest):
    p_dir = get_project_dir(req.project_name)
    sb_path = p_dir / "storyboard.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8"))

    target_scene = next((s for s in sb["scenes"] if s["scene_id"] == req.scene_id), None)
    if not target_scene:
        raise HTTPException(status_code=404, detail="Không tìm thấy Scene")

    style = sb.get("style_preset", "")
    results = {}

    if target_scene.get("background_prompt"):
        bg_prompt = f"{target_scene['background_prompt']}, {style}"
        bg_bytes = call_comfyui_and_wait(bg_prompt, req.width, req.height)
        bg_file = p_dir / f"assets/images/scene_{req.scene_id}_bg.png"
        bg_file.write_bytes(bg_bytes)
        target_scene["bg_image"] = f"assets/images/scene_{req.scene_id}_bg.png"
        results["bg"] = f"/files/{req.project_name}/{target_scene['bg_image']}"

    if target_scene.get("foreground_prompt"):
        fg_prompt = f"{target_scene['foreground_prompt']}, isolated on solid white background, {style}"
        fg_bytes = call_comfyui_and_wait(fg_prompt, 1024, 1024)
        fg_nobg = rembg_remove(fg_bytes)
        fg_file = p_dir / f"assets/images/scene_{req.scene_id}_fg.png"
        fg_file.write_bytes(fg_nobg)
        target_scene["fg_image"] = f"assets/images/scene_{req.scene_id}_fg.png"
        results["fg"] = f"/files/{req.project_name}/{target_scene['fg_image']}"

    sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "success", "images": results}


@app.post("/api/inpaint")
def inpaint_image(req: InpaintRequest):
    p_dir = get_project_dir(req.project_name)
    img_path = p_dir / f"assets/images/scene_{req.scene_id}_{req.image_type}.png"
    if not img_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh gốc")

    backup_path = p_dir / f"assets/images/scene_{req.scene_id}_{req.image_type}_bak.png"
    shutil.copy(img_path, backup_path)

    mask_data = base64.b64decode(req.mask_base64.split(",")[-1])
    mask_img = Image.open(BytesIO(mask_data)).convert("L")
    src_img = cv2.imread(str(img_path))
    mask_arr = np.array(mask_img.resize((src_img.shape[1], src_img.shape[0])))
    _, binary_mask = cv2.threshold(mask_arr, 127, 255, cv2.THRESH_BINARY)

    cleaned = cv2.inpaint(src_img, binary_mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    cv2.imwrite(str(img_path), cleaned)

    return {
        "status": "cleaned",
        "image_url": f"/files/{req.project_name}/assets/images/scene_{req.scene_id}_{req.image_type}.png?t={int(time.time())}",
    }


# --- 4. ĐÓNG GÓI SANG REMOTION & RENDER MP4 ---
@app.post("/api/export-and-render/{project_name}")
def export_and_render(project_name: str, auto_render: bool = True):
    p_dir = get_project_dir(project_name)
    REMOTION_PUBLIC_DIR.mkdir(parents=True, exist_ok=True)

    shutil.copy(p_dir / "storyboard.json", REMOTION_PUBLIC_DIR / "storyboard.json")
    target_assets = REMOTION_PUBLIC_DIR / "assets"
    if target_assets.exists():
        shutil.rmtree(target_assets)
    shutil.copytree(p_dir / "assets", target_assets)

    output_mp4 = p_dir / "output/final.mp4"
    if auto_render:
        engine_dir = BASE_DIR / "03-video-engine"
        cmd = f'npx remotion render MainVideo "{output_mp4}"'
        subprocess.run(cmd, cwd=str(engine_dir), shell=True, check=True)

    return {
        "status": "completed",
        "video_url": f"/files/{project_name}/output/final.mp4",
        "local_path": str(output_mp4),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
