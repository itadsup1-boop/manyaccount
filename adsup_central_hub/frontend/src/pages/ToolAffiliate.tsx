import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

type AffiliateStudioTab = 'create' | 'batch' | 'queue' | 'outputs' | 'chrome';

function normalizeTab(raw: string | null): AffiliateStudioTab {
  const k = String(raw || '').trim().toLowerCase();
  if (k === 'create' || k === 'batch' || k === 'queue' || k === 'outputs' || k === 'chrome') {
    return k;
  }
  return 'create';
}

export default function ToolAffiliate() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = normalizeTab(searchParams.get('tab'));

  // Capture initial tab once so switching tabs via Sidebar uses postMessage without reloading the iframe
  const initialTabRef = useRef<AffiliateStudioTab>(activeTab);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const loadedRef = useRef(false);
  const [isLoaded, setIsLoaded] = useState(false);
  const [frameHeight, setFrameHeight] = useState<number>(960);

  // Push tab changes from Sidebar / URL into the embedded Studio
  useEffect(() => {
    if (!loadedRef.current) return;
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    try {
      win.postMessage({ type: 'adsup:affiliate-set-tab', tab: activeTab }, window.location.origin);
    } catch {
      // Ignore cross-frame race during unmount
    }
  }, [activeTab]);

  // Listen to height, tab sync, and auth expiry notifications from the embedded Studio
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      if (iframeRef.current && event.source !== iframeRef.current.contentWindow) return;
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;

      if (msg.type === 'adsup:affiliate-height' && typeof msg.height === 'number' && Number.isFinite(msg.height)) {
        setFrameHeight(Math.max(760, Math.ceil(msg.height)));
      } else if (msg.type === 'adsup:affiliate-tab-changed') {
        const nextTab = normalizeTab(msg.tab);
        setSearchParams(
          (prev) => {
            if (prev.get('tab') === nextTab) return prev;
            const next = new URLSearchParams(prev);
            next.set('tab', nextTab);
            return next;
          },
          { replace: true },
        );
      } else if (msg.type === 'adsup:affiliate-unauthorized') {
        window.dispatchEvent(new Event('adsup:unauthorized'));
      }
    };

    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [setSearchParams]);

  const handleLoad = () => {
    loadedRef.current = true;
    setIsLoaded(true);
    const win = iframeRef.current?.contentWindow;
    if (win) {
      try {
        win.postMessage({ type: 'adsup:affiliate-set-tab', tab: activeTab }, window.location.origin);
      } catch {
        // Ignore
      }
    }
  };

  const studioSrc = `/api/affiliate/studio-ui?embed=1&tab=${encodeURIComponent(initialTabRef.current)}`;

  return (
    <div
      className="affiliate-page-container"
      style={{ position: 'relative', width: '100%', paddingBottom: '2rem' }}
    >
      {!isLoaded && (
        <div
          className="clean-white-card"
          style={{
            padding: '28px 20px',
            textAlign: 'center',
            color: '#475569',
            fontSize: '14px',
            fontWeight: 600,
            marginBottom: '12px',
          }}
        >
          Đang tải Tool Video Affiliate Studio...
        </div>
      )}
      <iframe
        ref={iframeRef}
        src={studioSrc}
        title="Tool Video Affiliate — Adsup Studio"
        onLoad={handleLoad}
        style={{
          width: '100%',
          height: `${frameHeight}px`,
          minHeight: '760px',
          border: 'none',
          display: 'block',
          background: 'transparent',
          opacity: isLoaded ? 1 : 0,
          transition: 'opacity 0.15s ease',
        }}
      />
    </div>
  );
}
