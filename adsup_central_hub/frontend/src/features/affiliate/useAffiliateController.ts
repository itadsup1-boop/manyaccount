import { useEffect, useState } from 'react';
import type { ChangeEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { affiliateApi } from '../../api/affiliateApi';
import type {
  AffiliateMediaFile,
  OutputVideoItem,
  RenderQueueItem,
} from './types';

export function useAffiliateController() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get('tab') || 'media';

  const setActiveTab = (tab: string) => {
    setSearchParams({ tab });
  };

  const [images, setImages] = useState<AffiliateMediaFile[]>([]);
  const [videos, setVideos] = useState<AffiliateMediaFile[]>([]);
  const [audios, setAudios] = useState<AffiliateMediaFile[]>([]);

  const [selectedImage, setSelectedImage] = useState<AffiliateMediaFile | null>(null);
  const [selectedVideo, setSelectedVideo] = useState<AffiliateMediaFile | null>(null);
  const [selectedAudio, setSelectedAudio] = useState<AffiliateMediaFile | null>(null);

  const [previewMedia, setPreviewMedia] = useState<AffiliateMediaFile | null>(null);

  const [motionPrompt, setMotionPrompt] = useState<string>(
    'Grok AI Analysis: Analyze subject movement, camera pan, zoom, body posture, lighting dynamics',
  );
  const [outfitDescription, setOutfitDescription] = useState<string>(
    'Trang phục hiện đại, lịch sự, phối màu hài hòa chuẩn phong cách Affiliate',
  );
  const [isSavingPrompt, setIsSavingPrompt] = useState<boolean>(false);
  const [promptNotice, setPromptNotice] = useState<string>('');

  const [queue, setQueue] = useState<RenderQueueItem[]>([]);
  const [outputs, setOutputs] = useState<OutputVideoItem[]>([]);
  const [isRendering, setIsRendering] = useState<boolean>(false);
  const [isGrokAnalyzing, setIsGrokAnalyzing] = useState<boolean>(false);
  const [chromeNotice, setChromeNotice] = useState<string>('');

  const fetchMediaFiles = async () => {
    try {
      const { ok, data } = await affiliateApi.getFiles();
      if (ok) {
        const imgs: AffiliateMediaFile[] = data.images || [];
        const vids: AffiliateMediaFile[] = data.videos || [];
        const auds: AffiliateMediaFile[] = data.audios || [];
        setImages(imgs);
        setVideos(vids);
        setAudios(auds);
        if (imgs.length > 0 && !selectedImage) setSelectedImage(imgs[0]);
        if (vids.length > 0 && !selectedVideo) setSelectedVideo(vids[0]);
        if (auds.length > 0 && !selectedAudio) setSelectedAudio(auds[0]);
      }
    } catch {
      console.warn('API affiliate/files fallback offline');
    }
  };

  const fetchQueueStatus = async () => {
    try {
      const { ok, data } = await affiliateApi.getQueueStatus();
      if (ok) {
        setQueue(data.queue || []);
        setIsRendering(data.is_rendering || false);
      }
    } catch {
      console.warn('API affiliate/queue-status fallback offline');
    }
  };

  const fetchMotionPrompt = async () => {
    try {
      const { ok, data } = await affiliateApi.getMotionPrompt();
      if (ok && data.prompt) setMotionPrompt(data.prompt);
    } catch {
      console.warn('API affiliate/prompt/motion fallback');
    }
  };

  const fetchOutputs = async () => {
    try {
      const { ok, data } = await affiliateApi.getOutputs();
      if (ok) setOutputs(data.outputs || []);
    } catch {
      console.warn('API affiliate/outputs fallback');
    }
  };

  useEffect(() => {
    fetchMediaFiles();
    fetchQueueStatus();
    fetchMotionPrompt();
    fetchOutputs();
  }, []);

  const handleOpenGrokChrome = async () => {
    setChromeNotice('Đang khởi động Chrome Grok...');
    try {
      const { ok, data } = await affiliateApi.openGrokChrome();
      if (ok) setChromeNotice(data.message || 'Đã mở Chrome Grok thành công');
    } catch {
      setChromeNotice('Lỗi khi mở Chrome Grok');
    } finally {
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleOpenNanoChrome = async () => {
    setChromeNotice('Đang khởi động Chrome Nano Banana...');
    try {
      const { ok, data } = await affiliateApi.openNanoChrome();
      if (ok) setChromeNotice(data.message || 'Đã mở Chrome Nano Banana thành công');
    } catch {
      setChromeNotice('Lỗi khi mở Chrome Nano Banana');
    } finally {
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleSaveMotionPrompt = async () => {
    setIsSavingPrompt(true);
    setPromptNotice('');
    try {
      const { ok } = await affiliateApi.saveMotionPrompt(motionPrompt);
      setPromptNotice(ok ? '✅ Đã lưu file Prompt thành công!' : '❌ Lỗi khi lưu file Prompt');
    } catch {
      setPromptNotice('❌ Không thể kết nối Server để lưu Prompt');
    } finally {
      setIsSavingPrompt(false);
      setTimeout(() => setPromptNotice(''), 4000);
    }
  };

  const handleFileUpload = async (
    e: ChangeEvent<HTMLInputElement>,
    category: 'image' | 'video' | 'audio',
  ) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      formData.append('files', files[i]);
    }
    formData.append('category', category);

    try {
      const { ok } = await affiliateApi.uploadMedia(formData);
      if (ok) fetchMediaFiles();
    } catch {
      const file = files[0];
      const newMediaItem: AffiliateMediaFile = {
        id: String(Date.now()),
        name: file.name,
        type: category,
        size: file.size,
        url: URL.createObjectURL(file),
      };
      if (category === 'image') {
        setImages((prev) => [...prev, newMediaItem]);
        setSelectedImage(newMediaItem);
      }
      if (category === 'video') {
        setVideos((prev) => [...prev, newMediaItem]);
        setSelectedVideo(newMediaItem);
      }
      if (category === 'audio') {
        setAudios((prev) => [...prev, newMediaItem]);
        setSelectedAudio(newMediaItem);
      }
    }
  };

  const handleRunGrokAnalysis = async () => {
    if (!selectedVideo) {
      alert('Vui lòng chọn 1 Video mẫu để phân tích chuyển động bằng Grok AI!');
      return;
    }
    setIsGrokAnalyzing(true);
    try {
      const { ok, data } = await affiliateApi.analyzeMotion(selectedVideo.name);
      if (ok) {
        setMotionPrompt(
          data.prompt || 'Phân tích Grok hoàn tất: Cinematic camera movement with smooth transition.',
        );
      }
    } catch {
      setMotionPrompt(
        `[Grok AI Prompt] Motion analysis for ${selectedVideo.name}: Character walks towards camera, smooth lighting shift, 4k ultra high detail.`,
      );
    } finally {
      setIsGrokAnalyzing(false);
    }
  };

  const handleAddToQueue = async () => {
    if (!selectedImage && !selectedVideo) {
      alert('Vui lòng chọn ít nhất Ảnh Nhân Vật hoặc Video Mẫu!');
      return;
    }

    const newItem: RenderQueueItem = {
      id: String(Date.now()),
      row_index: queue.length + 1,
      image_file: selectedImage ? selectedImage.name : 'Mặc định',
      video_file: selectedVideo ? selectedVideo.name : 'Mặc định',
      audio_file: selectedAudio ? selectedAudio.name : 'Mặc định',
      prompt: motionPrompt,
      outfit: outfitDescription,
      status: 'pending',
      note: 'Sẵn sàng render',
      progress: 0,
    };

    try {
      await affiliateApi.enqueueRender(newItem);
    } catch {
      // Local fallback
    }

    setQueue((prev) => [...prev, newItem]);
    setActiveTab('queue');
  };

  const handleToggleRenderQueue = async () => {
    const nextState = !isRendering;
    setIsRendering(nextState);
    try {
      await affiliateApi.toggleRenderQueue(nextState);
    } catch {
      // Toggle state fallback
    }
  };

  const handleRemoveQueueItem = (id: string) => {
    setQueue((prev) => prev.filter((q) => q.id !== id));
  };

  return {
    activeTab,
    setActiveTab,
    images,
    videos,
    audios,
    selectedImage,
    setSelectedImage,
    selectedVideo,
    setSelectedVideo,
    selectedAudio,
    setSelectedAudio,
    previewMedia,
    setPreviewMedia,
    motionPrompt,
    setMotionPrompt,
    outfitDescription,
    setOutfitDescription,
    isSavingPrompt,
    promptNotice,
    queue,
    outputs,
    isRendering,
    isGrokAnalyzing,
    chromeNotice,
    fetchQueueStatus,
    fetchOutputs,
    handleOpenGrokChrome,
    handleOpenNanoChrome,
    handleSaveMotionPrompt,
    handleFileUpload,
    handleRunGrokAnalysis,
    handleAddToQueue,
    handleToggleRenderQueue,
    handleRemoveQueueItem,
  };
}
