import { useCallback, useEffect, useState } from 'react';
import { facebookApi } from '../../api/facebookApi';
import {
  DEFAULT_FACEBOOK_CONTENT_PROFILE,
  FACEBOOK_DEFAULT_CHANNEL_ID,
  normalizeFacebookContentProfile,
} from './types';

export function useFacebookChannelConfig() {
  const [aiProvider, setAiProvider] = useState<string>('chatgpt');
  const [selectedChannel, setSelectedChannel] = useState(FACEBOOK_DEFAULT_CHANNEL_ID);
  const [channelConfig, setChannelConfig] = useState<any>({
    content_profile: DEFAULT_FACEBOOK_CONTENT_PROFILE,
  });
  const [voiceConfig, setVoiceConfig] = useState<Record<string, string>>({
    'Tích cực': '',
    'Trung tính': '',
    'Cảnh báo': '',
    'Đồng cảm': '',
  });

  const channelProfile = normalizeFacebookContentProfile(channelConfig.content_profile);

  useEffect(() => {
    facebookApi
      .getAiProvider()
      .then((data) => {
        if (data.provider) setAiProvider(data.provider);
      })
      .catch(() => {});
  }, []);

  const handleSetAiProvider = (provider: string) => {
    setAiProvider(provider);
    facebookApi.setAiProvider(provider).catch(() => {});
  };

  const handleOpenGeminiChrome = () => {
    facebookApi.openGeminiChrome().catch(() => {});
  };

  const handleChannelSelect = useCallback((channel: string) => {
    setSelectedChannel(channel);
    if (!channel) {
      setChannelConfig({ content_profile: DEFAULT_FACEBOOK_CONTENT_PROFILE });
      return;
    }
    facebookApi
      .getChannelConfig(channel)
      .then((data) =>
        setChannelConfig({
          ...data,
          content_profile: normalizeFacebookContentProfile(data.content_profile),
        }),
      )
      .catch(console.error);
  }, []);

  useEffect(() => {
    handleChannelSelect(FACEBOOK_DEFAULT_CHANNEL_ID);
  }, [handleChannelSelect]);

  const fetchVoiceConfig = useCallback(() => {
    facebookApi
      .getVoiceConfig()
      .then((data) => setVoiceConfig(data))
      .catch(console.error);
  }, []);

  const handleProfileUpdate = (key: string, value: string) => {
    setChannelConfig((prev: any) => ({
      ...prev,
      content_profile: {
        ...normalizeFacebookContentProfile(prev.content_profile),
        [key]: value,
      },
    }));
  };

  const handleConfigField = (key: string, value: string | number) => {
    setChannelConfig((prev: any) => ({ ...prev, [key]: value }));
  };

  const handleFacebookTitleEditorChange = (
    updates: Record<string, number | string>,
    mode: 'intro' | 'content',
  ) => {
    setChannelConfig((prev: any) => {
      const next = { ...prev, text_position_mode: 'manual' };
      if (updates.box_y_start !== undefined) {
        const y = Math.max(0, Math.min(0.92, Number(updates.box_y_start)));
        if (mode === 'intro') next.text_y1 = y;
        else next.text_y_content = y;
      }
      if (updates.box_y_end !== undefined && mode === 'intro') {
        next.text_y2 = Math.max(0.06, Math.min(0.98, Number(updates.box_y_end)));
      }
      if (updates.box_width_percentage !== undefined) {
        next.text_w = Math.max(0.25, Math.min(0.98, Number(updates.box_width_percentage)));
      }
      if (updates.box_x_offset !== undefined) next.text_x = Math.round(Number(updates.box_x_offset));
      if (updates.font_size !== undefined) next.text_size = Number(updates.font_size);
      if (updates.text_color !== undefined) next.text_color = String(updates.text_color);
      if (updates.stroke_width !== undefined) next.text_stroke = Number(updates.stroke_width);
      if (updates.stroke_color !== undefined) next.text_stroke_color = String(updates.stroke_color);
      if (updates.text_align !== undefined) next.text_align = String(updates.text_align);
      if (updates.font_filename !== undefined) next.text_font = String(updates.font_filename);
      return next;
    });
  };

  const handleVoiceConfigChange = (field: string, value: string) => {
    setVoiceConfig((prev) => ({ ...prev, [field]: value }));
  };

  const handleSaveVoiceConfig = () => {
    facebookApi
      .saveVoiceConfig(voiceConfig)
      .then(() => alert('Đã lưu cấu hình voice thành công!'))
      .catch((err) => alert('❌ Lỗi lưu voice: ' + String(err)));
  };

  const handleSaveChannelProfile = async () => {
    if (!selectedChannel) return;
    try {
      const { ok, status, data } = await facebookApi.saveChannelConfig(selectedChannel, channelConfig);
      if (ok && data.status === 'success') {
        alert('✅ Đã lưu cấu hình kênh Facebook thành công!');
      } else {
        alert('❌ Lỗi lưu cấu hình: ' + (data.error || `HTTP ${status}`));
      }
    } catch (err) {
      alert('❌ Lỗi kết nối khi lưu cấu hình: ' + String(err));
    }
  };

  return {
    aiProvider,
    selectedChannel,
    channelConfig,
    channelProfile,
    voiceConfig,
    fetchVoiceConfig,
    handleSetAiProvider,
    handleOpenGeminiChrome,
    handleChannelSelect,
    handleProfileUpdate,
    handleConfigField,
    handleFacebookTitleEditorChange,
    handleVoiceConfigChange,
    handleSaveVoiceConfig,
    handleSaveChannelProfile,
  };
}
