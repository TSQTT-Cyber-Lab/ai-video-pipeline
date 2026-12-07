import React, { useEffect, useRef, useState } from "react";
import {
  Layout, Select, Button, Card, Row, Col, Tag, Space,
  Modal, Slider, message, Spin, Typography, Divider, Input,
  Tabs, Upload, Form, InputNumber, Steps
} from "antd";
import {
  SoundOutlined, PictureOutlined, CheckCircleOutlined,
  ReloadOutlined, HighlightOutlined, VideoCameraOutlined,
  UndoOutlined, PlusOutlined, FileMarkdownOutlined, BulbOutlined
} from "@ant-design/icons";
import axios from "axios";

const { Header, Content } = Layout;
const { Title, Text } = Typography;
const API = "http://127.0.0.1:8000";

interface Scene {
  scene_id: number;
  narration_segment: string;
  start_sec: number;
  end_sec: number;
  background_prompt?: string;
  foreground_prompt?: string;
  bg_image?: string;
  fg_image?: string;
  approved?: boolean;
}

interface Storyboard {
  project_name: string;
  style_preset: string;
  full_narration: string;
  scenes: Scene[];
}

export default function App() {
  const [projects, setProjects] = useState<string[]>([]);
  const [currentProject, setCurrentProject] = useState<string>("");
  const [sb, setSb] = useState<Storyboard | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [audioUrl, setAudioUrl] = useState<string>("");
  const [videoUrl, setVideoUrl] = useState<string>("");

  // Modal Tạo dự án mới
  const [createOpen, setCreateOpen] = useState<boolean>(false);
  const [inputMode, setInputMode] = useState<string>("prompt");
  const [mdFile, setMdFile] = useState<File | null>(null);
  const [form] = Form.useForm();

  // Modal Xóa vật thể thừa
  const [editScene, setEditScene] = useState<Scene | null>(null);
  const [brushSize, setBrushSize] = useState<number>(24);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const isDrawing = useRef<boolean>(false);

  const refreshProjects = async (selectName?: string) => {
    const res = await axios.get(`${API}/api/projects`);
    setProjects(res.data);
    const target = selectName || res.data[0];
    if (target) await loadProject(target);
    else setCreateOpen(true);
  };

  useEffect(() => {
    refreshProjects();
  }, []);

  const loadProject = async (name: string) => {
    setCurrentProject(name);
    setVideoUrl("");
    try {
      const res = await axios.get(`${API}/api/storyboard/${name}`);
      setSb(res.data);
      setAudioUrl(`${API}/files/${name}/assets/audio/voice.wav?t=${Date.now()}`);
    } catch {
      setSb(null);
    }
  };

  const handleCreateProject = async (values: any) => {
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append("project_name", values.project_name);
      formData.append("mode", inputMode);
      formData.append("prompt_text", values.prompt_text || "");
      formData.append("duration_sec", String(values.duration_sec || 45));
      formData.append("style_preset", values.style_preset);
      if (inputMode === "markdown" && mdFile) {
        formData.append("md_file", mdFile);
      }

      const res = await axios.post(`${API}/api/create-project`, formData);
      message.success("Đã khởi tạo kịch bản phân cảnh!");
      setCreateOpen(false);
      form.resetFields();
      await refreshProjects(res.data.project_name);
    } catch (err: any) {
      message.error("Lỗi tạo dự án: " + err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateAudioAndSubs = async () => {
    setLoading(true);
    try {
      const ttsRes = await axios.post(`${API}/api/tts`, { project_name: currentProject });
      setAudioUrl(`${API}${ttsRes.data.audio_url}?t=${Date.now()}`);
      const sttRes = await axios.post(`${API}/api/stt/${currentProject}`);
      setSb(sttRes.data.storyboard);
      message.success("Đã tạo giọng đọc và đồng bộ phụ đề SRT!");
    } catch (err: any) {
      message.error("Lỗi tạo âm thanh: " + err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateSingleImage = async (sceneId: number) => {
    setLoading(true);
    try {
      await axios.post(`${API}/api/generate-image`, {
        project_name: currentProject,
        scene_id: sceneId,
      });
      await loadProject(currentProject);
      message.success(`Đã tạo xong ảnh Scene #${sceneId}`);
    } catch (err: any) {
      message.error("Lỗi gọi ComfyUI: " + err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateAllMissing = async () => {
    if (!sb) return;
    for (const s of sb.scenes) {
      if (!s.bg_image) await handleGenerateSingleImage(s.scene_id);
    }
  };

  const toggleApprove = async (sceneId: number) => {
    if (!sb) return;
    const updated = {
      ...sb,
      scenes: sb.scenes.map((s) =>
        s.scene_id === sceneId ? { ...s, approved: !s.approved } : s
      ),
    };
    setSb(updated);
    await axios.post(`${API}/api/storyboard/${currentProject}`, updated);
  };

  const openInpaintModal = (scene: Scene) => {
    setEditScene(scene);
    setTimeout(() => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "black";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
    }, 100);
  };

  const handleDraw = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!isDrawing.current || !canvasRef.current) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * canvasRef.current.width;
    const y = ((e.clientY - rect.top) / rect.height) * canvasRef.current.height;
    const ctx = canvasRef.current.getContext("2d")!;
    ctx.fillStyle = "white";
    ctx.beginPath();
    ctx.arc(x, y, brushSize, 0, Math.PI * 2);
    ctx.fill();
  };

  const submitInpaint = async () => {
    if (!editScene || !canvasRef.current) return;
    setLoading(true);
    try {
      const maskBase64 = canvasRef.current.toDataURL("image/png");
      await axios.post(`${API}/api/inpaint`, {
        project_name: currentProject,
        scene_id: editScene.scene_id,
        image_type: "bg",
        mask_base64: maskBase64,
      });
      await loadProject(currentProject);
      setEditScene(null);
      message.success("Đã xóa vùng chọn thành công!");
    } finally {
      setLoading(false);
    }
  };

  const handleRenderVideo = async () => {
    setLoading(true);
    try {
      const res = await axios.post(`${API}/api/export-and-render/${currentProject}?auto_render=true`);
      setVideoUrl(`${API}${res.data.video_url}?t=${Date.now()}`);
      message.success("Xuất bản video MP4 hoàn tất!");
    } catch (err: any) {
      message.error("Lỗi Render Remotion: " + err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout style={{ minHeight: "100vh", background: "#141414" }}>
      <Header style={{ display: "flex", alignItems: "center", justifyContent: "space-between", background: "#1f1f1f", padding: "0 24px" }}>
        <Space size="middle">
          <Title level={4} style={{ color: "#fff", margin: 0 }}>🎬 AI Video Studio</Title>
          <Select
            value={currentProject || undefined}
            placeholder="Chọn dự án video"
            style={{ width: 220 }}
            onChange={loadProject}
            options={projects.map((p) => ({ label: p, value: p }))}
          />
          <Button type="dashed" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            Tạo Video Mới
          </Button>
        </Space>

        <Space>
          <Button icon={<SoundOutlined />} onClick={handleGenerateAudioAndSubs} disabled={!sb} loading={loading}>
            1. Tạo Voice & Phụ đề
          </Button>
          <Button icon={<PictureOutlined />} onClick={handleGenerateAllMissing} disabled={!sb} loading={loading}>
            2. Sinh ảnh hàng loạt
          </Button>
          <Button type="primary" icon={<VideoCameraOutlined />} onClick={handleRenderVideo} disabled={!sb} loading={loading}>
            3. Xuất Video MP4
          </Button>
        </Space>
      </Header>

      <Content style={{ padding: 24 }}>
        <Spin spinning={loading}>
          {!sb ? (
            <Card style={{ textAlign: "center", padding: 48, background: "#1f1f1f", borderColor: "#303030" }}>
              <Title level={4} style={{ color: "#fff" }}>Bắt đầu dự án video AI đầu tiên của bạn</Title>
              <Text style={{ color: "#aaa", display: "block", marginBottom: 20 }}>
                Nhập ý tưởng ngắn gọn hoặc tải lên file kịch bản Markdown (.md) để tự động hóa toàn bộ quy trình.
              </Text>
              <Button type="primary" size="large" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
                Tạo Video Mới Ngay
              </Button>
            </Card>
          ) : (
            <>
              <Card size="small" style={{ marginBottom: 16, background: "#1f1f1f", borderColor: "#303030" }}>
                <Steps
                  size="small"
                  current={videoUrl ? 3 : sb.scenes.some((s) => s.bg_image) ? 2 : 1}
                  items={[
                    { title: <span style={{ color: "#fff" }}>Kịch bản ({sb.scenes.length} cảnh)</span> },
                    { title: <span style={{ color: "#fff" }}>Giọng đọc & SRT</span> },
                    { title: <span style={{ color: "#fff" }}>Duyệt hình ảnh</span> },
                    { title: <span style={{ color: "#fff" }}>Xuất bản MP4</span> },
                  ]}
                />
              </Card>

              {audioUrl && (
                <Card size="small" style={{ marginBottom: 16, background: "#1f1f1f", borderColor: "#303030" }}>
                  <Space>
                    <Text style={{ color: "#fff" }}>Giọng đọc tổng hợp:</Text>
                    <audio controls src={audioUrl} style={{ height: 32 }} />
                  </Space>
                </Card>
              )}

              {videoUrl && (
                <Card title="🎉 Video Thành Phẩm" style={{ marginBottom: 16 }}>
                  <video controls src={videoUrl} style={{ width: "100%", maxHeight: 480 }} />
                </Card>
              )}

              <Row gutter={[16, 16]}>
                {sb.scenes.map((scene) => (
                  <Col xs={24} md={12} lg={8} key={scene.scene_id}>
                    <Card
                      title={`Cảnh #${scene.scene_id} (${scene.start_sec}s - ${scene.end_sec}s)`}
                      extra={<Tag color={scene.approved ? "green" : "orange"}>{scene.approved ? "Đã duyệt" : "Chờ duyệt"}</Tag>}
                      actions={[
                        <Button type="text" icon={<ReloadOutlined />} onClick={() => handleGenerateSingleImage(scene.scene_id)}>Tạo lại</Button>,
                        <Button type="text" icon={<HighlightOutlined />} onClick={() => openInpaintModal(scene)} disabled={!scene.bg_image}>Xóa lỗi</Button>,
                        <Button type="text" icon={<CheckCircleOutlined />} onClick={() => toggleApprove(scene.scene_id)}>
                          {scene.approved ? "Bỏ duyệt" : "Duyệt"}
                        </Button>,
                      ]}
                    >
                      <div style={{ position: "relative", background: "#000", height: 200, marginBottom: 12, overflow: "hidden", borderRadius: 6 }}>
                        {scene.bg_image ? (
                          <img src={`${API}/files/${currentProject}/${scene.bg_image}?t=${Date.now()}`} alt="bg" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                        ) : (
                          <div style={{ color: "#666", textAlign: "center", paddingTop: 80 }}>Chưa có hình ảnh</div>
                        )}
                      </div>
                      <Text strong>Lời thoại: </Text><Text>{scene.narration_segment}</Text>
                      <Divider style={{ margin: "8px 0" }} />
                      <Input.TextArea
                        rows={2}
                        value={scene.background_prompt}
                        onChange={(e) => {
                          const val = e.target.value;
                          setSb((prev) => prev ? {
                            ...prev,
                            scenes: prev.scenes.map((item) => item.scene_id === scene.scene_id ? { ...item, background_prompt: val } : item),
                          } : null);
                        }}
                      />
                    </Card>
                  </Col>
                ))}
              </Row>
            </>
          )}
        </Spin>

        {/* Modal Tạo Video Mới */}
        <Modal
          title="Tạo Dự Án Video AI Mới"
          open={createOpen}
          onCancel={() => setCreateOpen(false)}
          onOk={() => form.submit()}
          okText="Khởi tạo Kịch bản"
          width={620}
        >
          <Form
            form={form}
            layout="vertical"
            onFinish={handleCreateProject}
            initialValues={{
              project_name: `video_${new Date().toISOString().slice(0, 10)}`,
              duration_sec: 45,
              style_preset: "minimalist 2d vector illustration, soft lighting, clean composition",
            }}
          >
            <Form.Item label="Tên dự án (viết liền không dấu)" name="project_name" rules={[{ required: true }]}>
              <Input placeholder="vd: giai_thich_ai_agent" />
            </Form.Item>

            <Tabs
              activeKey={inputMode}
              onChange={setInputMode}
              items={[
                {
                  key: "prompt",
                  label: <span><BulbOutlined /> Nhập Ý Tưởng Ngắn</span>,
                  children: (
                    <>
                      <Form.Item label="Mô tả chủ đề video bạn muốn làm" name="prompt_text" rules={[{ required: inputMode === "prompt", message: "Vui lòng nhập ý tưởng" }]}>
                        <Input.TextArea rows={4} placeholder="Ví dụ: Giải thích dễ hiểu về pin thể rắn và lý do nó giúp xe điện sạc đầy trong 10 phút..." />
                      </Form.Item>
                      <Form.Item label="Thời lượng dự kiến (giây)" name="duration_sec">
                        <InputNumber min={15} max={300} style={{ width: "100%" }} />
                      </Form.Item>
                    </>
                  ),
                },
                {
                  key: "markdown",
                  label: <span><FileMarkdownOutlined /> Tải File Kịch Bản (.md)</span>,
                  children: (
                    <Form.Item label="Chọn file kịch bản Markdown có sẵn">
                      <Upload.Dragger
                        accept=".md,.txt"
                        maxCount={1}
                        beforeUpload={(file) => {
                          setMdFile(file);
                          return false;
                        }}
                      >
                        <p><FileMarkdownOutlined style={{ fontSize: 28, color: "#1677ff" }} /></p>
                        <p>Nhấp hoặc kéo thả file <b>.md</b> vào đây</p>
                      </Upload.Dragger>
                    </Form.Item>
                  ),
                },
              ]}
            />

            <Form.Item label="Phong cách hình ảnh (Style Preset)" name="style_preset">
              <Select
                options={[
                  { label: "Minh họa Vector 2D tối giản (Giải thích kiến thức)", value: "minimalist 2d vector illustration, flat design, clean background, soft lighting" },
                  { label: "Điện ảnh chân thực (Photorealistic Cinematic)", value: "cinematic photography, 35mm lens, realistic lighting, high detail, 8k" },
                  { label: "Hoạt hình Anime hiện đại", value: "modern anime background art, vibrant colors, Makoto Shinkai style" },
                  { label: "Đồ họa 3D Isometric (Công nghệ / Sản phẩm)", value: "3d isometric render, blender cycles, studio lighting, clean pastel background" },
                ]}
              />
            </Form.Item>
          </Form>
        </Modal>

        {/* Modal Tô Vùng Xóa Vật Thể Thừa */}
        <Modal
          title={`Tô vào chi tiết thừa để xóa (Cảnh #${editScene?.scene_id})`}
          open={!!editScene}
          onCancel={() => setEditScene(null)}
          onOk={submitInpaint}
          okText="Xóa vùng đã tô"
          width={700}
        >
          <Space style={{ marginBottom: 12 }}>
            <Text>Kích thước cọ:</Text>
            <Slider min={5} max={60} value={brushSize} onChange={setBrushSize} style={{ width: 150 }} />
            <Button
              icon={<UndoOutlined />}
              onClick={() => {
                const ctx = canvasRef.current?.getContext("2d");
                if (ctx && canvasRef.current) {
                  ctx.fillStyle = "black";
                  ctx.fillRect(0, 0, canvasRef.current.width, canvasRef.current.height);
                }
              }}
            >
              Tô lại
            </Button>
          </Space>
          <div style={{ position: "relative", width: 640, height: 360 }}>
            {editScene?.bg_image && (
              <img src={`${API}/files/${currentProject}/${editScene.bg_image}?t=${Date.now()}`} alt="preview" style={{ position: "absolute", width: 640, height: 360 }} />
            )}
            <canvas
              ref={canvasRef}
              width={640}
              height={360}
              style={{ position: "absolute", opacity: 0.45, cursor: "crosshair" }}
              onMouseDown={() => (isDrawing.current = true)}
              onMouseUp={() => (isDrawing.current = false)}
              onMouseMove={handleDraw}
            />
          </div>
        </Modal>
      </Content>
    </Layout>
  );
}
