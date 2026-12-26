import { useCallback, useEffect, useRef, useState } from 'react';
import type { ChangeEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { affiliateApi } from '../../api/affiliateApi';
import type {
  AffiliateChromeProfile,
  AffiliateMediaFile,
  AffiliateSettings,
  OutputVideoItem,
  RenderQueueItem,
} from './types';

const DEFAULT_SETTINGS: AffiliateSettings = {
  video_engine: 'flow',
  flow_url: 'https://flow.google.com/',
  flow_mode: 'custom_project',
  flow_aspect_ratio: '9:16',
  use_nano_banana: false,
  upload_drive: false,
};

export function useAffiliateController() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get('tab') || 'media';

  const setActiveTab = (tab: string) => {
    setSearchParams({ tab });
  };

  const [settings, setSettings] = useState<AffiliateSettings>(DEFAULT_SETTINGS);
  const [isSavingSettings, setIsSavingSettings] = useState<boolean>(false);

  const [images, setImages] = useState<AffiliateMediaFile[]>([]);
  const [videos, setVideos] = useState<AffiliateMediaFile[]>([]);
  const [audios, setAudios] = useState<AffiliateMediaFile[]>([]);

  const [selectedImage, setSelectedImage] = useState<AffiliateMediaFile | null>(null);
  const [selectedVideo, setSelectedVideo] = useState<AffiliateMediaFile | null>(null);
  const [selectedAudio, setSelectedAudio] = useState<AffiliateMediaFile | null>(null);

  const [previewMedia, setPreviewMedia] = useState<AffiliateMediaFile | null>(null);

  const [motionPrompt, setMotionPrompt] = useState<string>('');
  const [outfitDescription, setOutfitDescription] = useState<string>('');
  const [isSavingPrompt, setIsSavingPrompt] = useState<boolean>(false);
  const [promptNotice, setPromptNotice] = useState<string>('');

  const [queue, setQueue] = useState<RenderQueueItem[]>([]);
  const [outputs, setOutputs] = useState<OutputVideoItem[]>([]);
  const [chromeProfiles, setChromeProfiles] = useState<AffiliateChromeProfile[]>([]);
  const [isLoadingChrome, setIsLoadingChrome] = useState<boolean>(false);
  const [isRendering, setIsRendering] = useState<boolean>(false);
  const [isGrokAnalyzing, setIsGrokAnalyzing] = useState<boolean>(false);
  const [chromeNotice, setChromeNotice] = useState<string>('');
  const prevCompletedCountRef = useRef<number>(0);

  const fetchChromeProfiles = useCallback(async () => {
    setIsLoadingChrome(true);
    try {
      const { ok, data } = await affiliateApi.getChromeProfiles();
      if (ok && Array.isArray(data?.profiles)) {
        setChromeProfiles(data.profiles);
      }
    } catch {
      console.warn('API affiliate/chrome/profiles fallback');
    } finally {
      setIsLoadingChrome(false);
    }
  }, []);

  const fetchMediaFiles = useCallback(async () => {
    try {
      const { ok, data } = await affiliateApi.getFiles();
      if (ok) {
        const imgs: AffiliateMediaFile[] = data.images || [];
        const vids: AffiliateMediaFile[] = data.videos || [];
        const auds: AffiliateMediaFile[] = data.audios || [];
        setImages(imgs);
        setVideos(vids);
        setAudios(auds);
        setSelectedImage((prev) => prev ?? (imgs.length > 0 ? imgs[0] : null));
        setSelectedVideo((prev) => prev ?? (vids.length > 0 ? vids[0] : null));
        setSelectedAudio((prev) => prev ?? (auds.length > 0 ? auds[0] : null));
      }
    } catch {
      console.warn('API affiliate/files fallback offline');
    }
  }, []);

  const fetchOutputs = useCallback(async () => {
    try {
      const { ok, data } = await affiliateApi.getOutputs();
      if (ok) setOutputs(data.outputs || []);
    } catch {
      console.warn('API affiliate/outputs fallback');
    }
  }, []);

  const fetchQueueStatus = useCallback(async () => {
    try {
      const { ok, data } = await affiliateApi.getQueueStatus();
      if (ok) {
        const nextQueue: RenderQueueItem[] = data.queue || [];
        setQueue(nextQueue);
        setIsRendering(Boolean(data.is_rendering));
        const completedCount = nextQueue.filter((q) => q.status === 'completed').length;
        if (completedCount > prevCompletedCountRef.current) {
          prevCompletedCountRef.current = completedCount;
          fetchOutputs();
        }
      }
    } catch {
      console.warn('API affiliate/queue-status fallback offline');
    }
  }, [fetchOutputs]);

  const fetchSettings = useCallback(async () => {
    try {
      const { ok, data } = await affiliateApi.getSettings();
      if (ok && data.settings) {
        setSettings((prev) => ({ ...prev, ...data.settings }));
      }
    } catch {
      console.warn('API affiliate/settings fallback');
    }
  }, []);

  const fetchMotionPrompt = useCallback(async () => {
    try {
      const { ok, data } = await affiliateApi.getMotionPrompt();
      if (ok && data.prompt) setMotionPrompt(data.prompt);
    } catch {
      console.warn('API affiliate/prompt/motion fallback');
    }
  }, []);

  useEffect(() => {
    fetchSettings();
    fetchMediaFiles();
    fetchQueueStatus();
    fetchMotionPrompt();
    fetchOutputs();
    fetchChromeProfiles();
  }, [fetchSettings, fetchMediaFiles, fetchQueueStatus, fetchMotionPrompt, fetchOutputs, fetchChromeProfiles]);

  // Live polling while rendering so queue status & progress update automatically
  useEffect(() => {
    if (!isRendering) return;
    const timer = window.setInterval(() => {
      fetchQueueStatus();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [isRendering, fetchQueueStatus]);

  const handleUpdateSettings = async (patch: Partial<AffiliateSettings>) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    setIsSavingSettings(true);
    try {
      const { ok, data } = await affiliateApi.saveSettings(next);
      if (ok && data.settings) {
        setSettings((prev) => ({ ...prev, ...data.settings }));
      }
    } finally {
      setIsSavingSettings(false);
    }
  };

  const handleOpenGrokChrome = async () => {
    setChromeNotice('Đang khởi động Chrome Grok AI...');
    try {
      const { ok, data } = await affiliateApi.openGrokChrome();
      setChromeNotice(ok ? data.message || 'Đã mở Chrome Grok thành công' : data?.detail || 'Không mở được Chrome Grok');
      fetchChromeProfiles();
    } catch {
      setChromeNotice('Lỗi khi mở Chrome Grok');
    } finally {
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleOpenFlowChrome = async () => {
    setChromeNotice('Đang mở Chrome Google Flow...');
    try {
      const { ok, data } = await affiliateApi.openFlowChrome(settings.flow_url);
      setChromeNotice(ok ? data.message || 'Đã mở Chrome Google Flow' : data?.detail || 'Không mở được Chrome Google Flow');
      fetchChromeProfiles();
    } catch {
      setChromeNotice('Lỗi khi mở Chrome Google Flow');
    } finally {
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleOpenChromeProfile = async (profileId: string, url?: string) => {
    setChromeNotice('Đang mở cửa sổ Chrome...');
    try {
      const { ok, data } = await affiliateApi.openChromeProfile(profileId, url);
      setChromeNotice(ok ? data?.message || 'Đã mở Chrome thành công' : data?.detail || 'Không thể mở Chrome');
      fetchChromeProfiles();
    } catch {
      setChromeNotice('Lỗi kết nối khi mở Chrome');
    } finally {
      setTimeout(() => setChromeNotice(''), 5000);
    }
  };

  const handleImportChromeCookies = async (profileId: string, cookiesJson: string): Promise<boolean> => {
    setChromeNotice('Đang nạp Cookie JSON vào profile...');
    try {
      const { ok, data } = await affiliateApi.importChromeCookies(profileId, cookiesJson);
      setChromeNotice(ok ? data?.message || 'Đã nạp Cookie thành công' : data?.detail || 'Nạp Cookie thất bại');
      await fetchChromeProfiles();
      return Boolean(ok);
    } catch {
      setChromeNotice('Lỗi kết nối khi nạp Cookie JSON');
      return false;
    } finally {
      setTimeout(() => setChromeNotice(''), 6000);
    }
  };

  const handleResetChromeProfile = async (profileId: string) => {
    setChromeNotice('Đang xóa phiên Chrome cũ...');
    try {
      const { ok, data } = await affiliateApi.resetChromeProfile(profileId);
      setChromeNotice(ok ? data?.message || 'Đã reset profile Chrome' : data?.detail || 'Reset thất bại');
      await fetchChromeProfiles();
    } catch {
      setChromeNotice('Lỗi kết nối khi reset Chrome');
    } finally {
      setTimeout(() => setChromeNotice(''), 5000);
    }
  };

  const handleOpenNanoChrome = async () => {
    setChromeNotice('Đang mở Chrome Google Flow / Nano Banana...');
    try {
      const { ok, data } = await affiliateApi.openNanoChrome();
      if (ok) setChromeNotice(data.message || 'Đã mở Chrome Nano Banana');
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
      setChromeNotice('❌ Tải file lên server thất bại');
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleRunGrokAnalysis = async () => {
    if (!selectedVideo) {
      setPromptNotice('⚠️ Vui lòng chọn 1 Video mẫu ở tab Kho Media trước khi phân tích!');
      return;
    }
    setIsGrokAnalyzing(true);
    setPromptNotice('⏳ Đang gửi video mẫu lên Gemini AI để tạo Prompt chuyển động...');
    try {
      const { ok, data } = await affiliateApi.analyzeMotion(selectedVideo.name);
      if (ok && data?.prompt) {
        setMotionPrompt(data.prompt);
        setPromptNotice(
          `✅ Đã phân tích xong (${(data.scenes || []).length} cảnh) & lưu file ${data.saved_file || ''}!`,
        );
      } else {
        setPromptNotice(`❌ Phân tích thất bại: ${data?.detail || 'Không nhận được kết quả từ server'}`);
      }
    } catch (err: any) {
      setPromptNotice(`❌ Lỗi kết nối khi phân tích video: ${err?.message || 'Unknown error'}`);
    } finally {
      setIsGrokAnalyzing(false);
    }
  };

  const handleAddToQueue = async () => {
    if (!selectedImage && !selectedVideo) {
      setChromeNotice('⚠️ Vui lòng chọn ít nhất Ảnh Nhân Vật hoặc Video Mẫu!');
      setTimeout(() => setChromeNotice(''), 4000);
      return;
    }

    const payload = {
      image_file: selectedImage ? selectedImage.name : 'Mặc định',
      video_file: selectedVideo ? selectedVideo.name : 'Mặc định',
      audio_file: selectedAudio ? selectedAudio.name : 'Mặc định',
      video_engine: settings.video_engine,
      flow_url: settings.flow_url,
      flow_mode: settings.flow_mode,
      flow_aspect_ratio: settings.flow_aspect_ratio,
      use_nano_banana: settings.use_nano_banana,
      upload_drive: settings.upload_drive,
      prompt: motionPrompt,
      outfit: outfitDescription,
    };

    try {
      const { ok, data } = await affiliateApi.enqueueRender(payload);
      if (ok && data?.job) {
        await fetchQueueStatus();
        setActiveTab('queue');
        return;
      }
    } catch {
      setChromeNotice('❌ Không thể thêm job vào hàng đợi backend');
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleToggleRenderQueue = async () => {
    const nextState = !isRendering;
    try {
      const { ok } = await affiliateApi.toggleRenderQueue(nextState);
      if (ok) {
        setIsRendering(nextState);
        await fetchQueueStatus();
      }
    } catch {
      setChromeNotice('❌ Không thể điều khiển tiến trình render');
      setTimeout(() => setChromeNotice(''), 4000);
    }
  };

  const handleRemoveQueueItem = async (id: string) => {
    try {
      await affiliateApi.removeQueueItem(id);
      await fetchQueueStatus();
    } catch {
      setQueue((prev) => prev.filter((q) => q.id !== id));
    }
  };

  const handleClearFinishedQueue = async () => {
    try {
      await affiliateApi.clearFinishedQueue();
      await fetchQueueStatus();
    } catch {
      // ignore
    }
  };

  const handleDeleteOutput = async (filename: string) => {
    try {
      const { ok } = await affiliateApi.deleteOutputFile(filename);
      if (ok) fetchOutputs();
    } catch {
      // ignore
    }
  };

  return {
    activeTab,
    setActiveTab,
    settings,
    isSavingSettings,
    handleUpdateSettings,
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
    chromeProfiles,
    isLoadingChrome,
    isRendering,
    isGrokAnalyzing,
    chromeNotice,
    fetchQueueStatus,
    fetchOutputs,
    fetchChromeProfiles,
    handleOpenGrokChrome,
    handleOpenFlowChrome,
    handleOpenChromeProfile,
    handleImportChromeCookies,
    handleResetChromeProfile,
    handleOpenNanoChrome,
    handleSaveMotionPrompt,
    handleFileUpload,
    handleRunGrokAnalysis,
    handleAddToQueue,
    handleToggleRenderQueue,
    handleRemoveQueueItem,
    handleClearFinishedQueue,
    handleDeleteOutput,
  };
}
