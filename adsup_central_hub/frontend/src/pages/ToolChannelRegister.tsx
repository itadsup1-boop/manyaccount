import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Layers, ListChecks, UserPlus } from 'lucide-react';
import { useChannelRegisterController } from '../features/channels/useChannelRegisterController';
import type { WizardStepId } from '../features/channels/types';
import StepIdentityEditorial from '../features/channels/components/StepIdentityEditorial';
import StepVoiceVisuals from '../features/channels/components/StepVoiceVisuals';
import StepMultiSources from '../features/channels/components/StepMultiSources';
import StepReviewAndResult from '../features/channels/components/StepReviewAndResult';
import RegisteredChannelsTab from '../features/channels/components/RegisteredChannelsTab';
import '../features/channels/channels.css';

const STEPS: Array<{ id: WizardStepId; num: number; title: string; subtitle: string }> = [
  { id: 'identity', num: 1, title: 'Định danh & Biên tập', subtitle: 'ID kênh, Profile AI, Auto-Router' },
  { id: 'voice_visuals', num: 2, title: 'Voice & Khung hình', subtitle: 'TTS 4 tone, Frame, Chữ & Sub' },
  { id: 'sources', num: 3, title: 'Gắn nhiều Nguồn', subtitle: 'TikTok, Facebook, Báo, VNE-GO' },
  { id: 'review', num: 4, title: 'Kiểm tra & Khởi tạo', subtitle: 'Đồng bộ 1 chạm tất cả nguồn' },
];

export default function ToolChannelRegister() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = searchParams.get('tab') === 'list' ? 'list' : 'register';
  const [activeTab, setActiveTab] = useState<'register' | 'list'>(initialTab);
  const controller = useChannelRegisterController();

  useEffect(() => {
    const tabParam = searchParams.get('tab');
    if (tabParam === 'list' || tabParam === 'register') {
      setActiveTab(tabParam);
    }
  }, [searchParams]);

  const switchTab = (next: 'register' | 'list') => {
    setActiveTab(next);
    setSearchParams({ tab: next });
  };

  const currentIdx = STEPS.findIndex((s) => s.id === controller.step);

  const handleSelectExistingForEdit = (channelId: string) => {
    controller.setIdentity((prev) => ({
      ...prev,
      channel_id: channelId,
      email: controller.options?.channel_presets?.[channelId]?.account_email || prev.email,
    }));
    controller.applyTemplateChannel(channelId);
    controller.setStep('identity');
    switchTab('register');
  };

  return (
    <section className="ch-page">
      <header className="ch-hero">
        <div>
          <h1><UserPlus size={22} /> Đăng Ký Kênh Mới (Đa Nguồn)</h1>
          <p>
            Khai báo kỹ toàn bộ thông số kênh 1 lần duy nhất (định vị AI, giọng đọc, khung hình, từ khóa phân luồng)
            và đồng bộ thẳng sang TikTok, Facebook, Bài Báo, Video Nhà Báo. Khi cần tinh chỉnh sâu hơn, vào từng nguồn sửa chi tiết.
          </p>
        </div>
        <div className="ch-mode-tabs">
          <button
            type="button"
            className={`ch-mode-tab ${activeTab === 'register' ? 'is-active' : ''}`}
            onClick={() => switchTab('register')}
          >
            <Layers size={15} /> Khởi tạo kênh mới
          </button>
          <button
            type="button"
            className={`ch-mode-tab ${activeTab === 'list' ? 'is-active' : ''}`}
            onClick={() => switchTab('list')}
          >
            <ListChecks size={15} /> Kênh đã đăng ký ({controller.registered.length})
          </button>
        </div>
      </header>

      {activeTab === 'list' ? (
        <RegisteredChannelsTab
          controller={controller}
          onSelectForEdit={handleSelectExistingForEdit}
        />
      ) : (
        <>
          <nav className="ch-stepper" aria-label="Các bước đăng ký kênh">
            {STEPS.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`ch-step-btn ${controller.step === s.id ? 'is-active' : ''}`}
                onClick={() => controller.setStep(s.id)}
              >
                <span className="ch-step-num">{s.num}</span>
                <div>
                  <strong>{s.title}</strong>
                  <small>{s.subtitle}</small>
                </div>
              </button>
            ))}
          </nav>

          {controller.step === 'identity' && <StepIdentityEditorial controller={controller} />}
          {controller.step === 'voice_visuals' && <StepVoiceVisuals controller={controller} />}
          {controller.step === 'sources' && <StepMultiSources controller={controller} />}
          {controller.step === 'review' && <StepReviewAndResult controller={controller} />}

          <div className="ch-footer-nav">
            <button
              type="button"
              className="ch-btn ch-btn--outline"
              disabled={currentIdx <= 0}
              onClick={() => controller.setStep(STEPS[Math.max(0, currentIdx - 1)].id)}
            >
              <ArrowLeft size={16} /> Bước trước
            </button>

            {currentIdx < STEPS.length - 1 && (
              <button
                type="button"
                className="ch-btn ch-btn--primary"
                onClick={() => controller.setStep(STEPS[Math.min(STEPS.length - 1, currentIdx + 1)].id)}
              >
                Tiếp theo: {STEPS[currentIdx + 1].title} <ArrowRight size={16} />
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
