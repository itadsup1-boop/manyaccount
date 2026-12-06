import { useCallback, useRef, useState } from 'react';
import { facebookApi } from '../../api/facebookApi';

export function useFacebookViaAuth() {
  const [facebookAuth, setFacebookAuth] = useState<any>({
    logged_in: false,
    login_running: false,
    channel_vias: {},
  });
  const [selectedViaChannel, setSelectedViaChannel] = useState<string>('');
  const selectedViaChannelRef = useRef<string>('');
  const [showViaCookieBox, setShowViaCookieBox] = useState<boolean>(false);
  const [viaCookieText, setViaCookieText] = useState<string>('');

  const fetchFacebookAuth = useCallback((channelOverride?: string) => {
    const ch = channelOverride !== undefined ? channelOverride : selectedViaChannelRef.current;
    facebookApi
      .getAuthStatus(ch || undefined)
      .then((data) => setFacebookAuth(data))
      .catch(console.error);
  }, []);

  const handleSelectViaChannel = (channelId: string) => {
    setSelectedViaChannel(channelId);
    selectedViaChannelRef.current = channelId;
    fetchFacebookAuth(channelId);
  };

  const handleFacebookLogin = () => {
    const ch = selectedViaChannelRef.current;
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    facebookApi
      .openAuthLogin(ch || undefined)
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.detail || 'Không mở được cửa sổ đăng nhập');
        setFacebookAuth((current: any) => ({ ...current, login_running: true }));
        alert(
          `Đã mở cửa sổ Facebook Via cho ${label}. Bạn có thể đăng nhập trực tiếp hoặc bấm nút "🍪 Dán Cookie Via Facebook" ở góc phải dưới trình duyệt, phiên sẽ tự động lưu.`,
        );
      })
      .catch((error) => alert(`Không mở được Facebook: ${error}`));
  };

  const handleImportFacebookCookies = () => {
    if (!viaCookieText.trim()) {
      alert('Vui lòng dán Cookie Via Facebook (c_user=...; xs=... hoặc UID|PASS|2FA|COOKIE hoặc JSON)!');
      return;
    }
    const ch = selectedViaChannelRef.current;
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    facebookApi
      .importAuthCookies(ch, viaCookieText)
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.detail || data.message || 'Không thể nạp Cookie Via');
        setViaCookieText('');
        setShowViaCookieBox(false);
        fetchFacebookAuth(ch);
        alert(`✅ Đã nạp thành công Cookie Via cho ${label} (UID: ${data.c_user || 'OK'})!`);
      })
      .catch((error: any) => alert(`❌ Lỗi nạp Cookie Via: ${error.message || error}`));
  };

  return {
    facebookAuth,
    selectedViaChannel,
    showViaCookieBox,
    setShowViaCookieBox,
    viaCookieText,
    setViaCookieText,
    fetchFacebookAuth,
    handleSelectViaChannel,
    handleFacebookLogin,
    handleImportFacebookCookies,
  };
}
