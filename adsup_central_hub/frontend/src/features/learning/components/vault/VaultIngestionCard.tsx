import { useState } from 'react';
import { BookOpen, Globe, Plus, Sparkles } from 'lucide-react';
import { learningApi } from '../../../../api/learningApi';
import { KNOWLEDGE_KIND_LABELS, type KnowledgeKind } from '../../types';
import { cardStyle, inputStyle } from './vaultStyles';

interface VaultIngestionCardProps {
  channelId: string;
  channelDisplayName: string;
  busy: string;
  setBusy: (value: string) => void;
  setBanner: (banner: { type: 'ok' | 'err'; text: string } | null) => void;
  waitForHarvestJob: <T = any>(initial: any, progressLabel: string) => Promise<T>;
  onReload: () => Promise<void>;
}

export function VaultIngestionCard({
  channelId,
  channelDisplayName,
  busy,
  setBusy,
  setBanner,
  waitForHarvestJob,
  onReload,
}: VaultIngestionCardProps) {
  const [ingestMode, setIngestMode] = useState<'url' | 'distill' | 'manual'>('url');
  const [ingestScope, setIngestScope] = useState<'channel' | '_global'>('channel');
  const [urlInput, setUrlInput] = useState('');
  const [urlLabel, setUrlLabel] = useState('');
  const [distillType, setDistillType] = useState<'operator_note' | 'competitor_video'>('operator_note');
  const [distillLabel, setDistillLabel] = useState('');
  const [distillText, setDistillText] = useState('');
  const [manualKind, setManualKind] = useState<KnowledgeKind>('domain_knowledge');
  const [manualTitle, setManualTitle] = useState('');
  const [manualContent, setManualContent] = useState('');
  const [manualExample, setManualExample] = useState('');
  const [manualTags, setManualTags] = useState('');
  const [manualSourceUrl, setManualSourceUrl] = useState('');
  const [manualPublisher, setManualPublisher] = useState('');

  const handleHarvestUrlSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim()) {
      setBanner({ type: 'err', text: 'Hãy dán đường link bài viết hoặc video YouTube cần học.' });
      return;
    }
    setBusy('harvest-url');
    setBanner({
      type: 'ok',
      text: `Đang khởi chạy học từ "${urlInput.trim()}" (chạy nền, không bị timeout Cloudflare)...`,
    });
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const started = await learningApi.harvestKnowledgeUrl<any>({
        channel_id: targetChannel,
        url: urlInput.trim(),
        source_label: urlLabel.trim(),
        force: true,
        background: true,
      });
      const res = await waitForHarvestJob<{
        status: string;
        source_kind?: string;
        title?: string;
        created?: number;
        reinforced?: number;
        model_used?: string;
        warning?: string;
        errors?: string[];
      }>(started, `"${urlInput.trim()}"`);
      const warn = res.warning ? ` (${res.warning})` : '';
      const errNote = res.errors?.length ? ` · Lưu ý: ${res.errors[0]}` : '';
      const kindLabel =
        res.source_kind === 'tiktok_channel'
          ? 'Kênh TikTok đối thủ'
          : res.source_kind === 'tiktok_video'
            ? 'Video TikTok viral'
            : res.source_kind === 'youtube'
              ? 'YouTube'
              : 'Web';
      setBanner({
        type: res.errors?.length && !(res.created || res.reinforced) ? 'err' : 'ok',
        text: `Đã học từ ${kindLabel} "${res.title || urlInput}": +${res.created ?? 0} thẻ mới, củng cố ${res.reinforced ?? 0} thẻ.${warn}${errNote}`,
      });
      setUrlInput('');
      setUrlLabel('');
      await onReload();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleDistillSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (distillText.trim().length < 20) {
      setBanner({ type: 'err', text: 'Hãy dán ít nhất 20 ký tự tài liệu hoặc kịch bản để AI bóc tách.' });
      return;
    }
    setBusy('distill');
    setBanner(null);
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const res = await learningApi.distillKnowledge<{
        created: number;
        reinforced: number;
        model_used: string;
        warning?: string;
      }>({
        channel_id: targetChannel,
        raw_text: distillText,
        source_type: distillType,
        source_label: distillLabel.trim(),
      });
      const warn = res.warning ? ` (${res.warning})` : '';
      setBanner({
        type: 'ok',
        text: `Đã bóc tách bằng ${res.model_used}: +${res.created} thẻ tri thức mới, củng cố ${res.reinforced} thẻ.${warn}`,
      });
      setDistillText('');
      setDistillLabel('');
      await onReload();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (manualContent.trim().length < 6) {
      setBanner({ type: 'err', text: 'Nội dung tri thức tối thiểu 6 ký tự.' });
      return;
    }
    setBusy('manual');
    setBanner(null);
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const res = await learningApi.createKnowledge<{ created: boolean }>({
        channel_id: targetChannel,
        kind: manualKind,
        title: manualTitle.trim(),
        content: manualContent.trim(),
        example_text: manualExample.trim(),
        tags: manualTags,
        source: 'operator_note',
        source_url: manualSourceUrl.trim() || undefined,
        publisher_name: manualPublisher.trim() || undefined,
      });
      setBanner({
        type: 'ok',
        text: res.created
          ? 'Đã thêm thẻ tri thức mới vào Kho Tri Thức (kèm embedding ngữ nghĩa & nguồn gốc).'
          : 'Thẻ tri thức tương tự đã tồn tại → chỉ cập nhật last_seen_at & duplicate_count (không bơm ảo điểm).',
      });
      setManualTitle('');
      setManualContent('');
      setManualExample('');
      setManualTags('');
      setManualSourceUrl('');
      setManualPublisher('');
      await onReload();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  return (
    <div style={cardStyle}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
          <BookOpen size={17} color="#7c3aed" />
          Nạp Kiến Thức Chủ Động (Trau Dồi AI)
        </h3>
        <div style={{ display: 'inline-flex', gap: 4, background: '#f1f5f9', padding: 3, borderRadius: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => setIngestMode('url')}
            style={{
              padding: '4px 10px',
              borderRadius: 6,
              border: 'none',
              fontSize: 12,
              fontWeight: 700,
              cursor: 'pointer',
              background: ingestMode === 'url' ? '#ea580c' : 'transparent',
              color: ingestMode === 'url' ? '#fff' : '#475569',
            }}
          >
            Học Từ Link (TikTok / YT / Web)
          </button>
          <button
            type="button"
            onClick={() => setIngestMode('distill')}
            style={{
              padding: '4px 10px',
              borderRadius: 6,
              border: 'none',
              fontSize: 12,
              fontWeight: 700,
              cursor: 'pointer',
              background: ingestMode === 'distill' ? '#7c3aed' : 'transparent',
              color: ingestMode === 'distill' ? '#fff' : '#475569',
            }}
          >
            AI Bóc Tách Text
          </button>
          <button
            type="button"
            onClick={() => setIngestMode('manual')}
            style={{
              padding: '4px 10px',
              borderRadius: 6,
              border: 'none',
              fontSize: 12,
              fontWeight: 700,
              cursor: 'pointer',
              background: ingestMode === 'manual' ? '#7c3aed' : 'transparent',
              color: ingestMode === 'manual' ? '#fff' : '#475569',
            }}
          >
            Thêm Nhanh 1 Thẻ
          </button>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 10, marginBottom: 10 }}>
        <label style={{ fontSize: 12, color: '#475569', display: 'flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
          <input type="radio" checked={ingestScope === 'channel'} onChange={() => setIngestScope('channel')} />
          Áp dụng cho kênh <strong>{channelDisplayName}</strong>
        </label>
        <label style={{ fontSize: 12, color: '#475569', display: 'flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
          <input type="radio" checked={ingestScope === '_global'} onChange={() => setIngestScope('_global')} />
          Áp dụng <strong>Toàn hệ thống</strong>
        </label>
      </div>

      {ingestMode === 'url' ? (
        <form onSubmit={handleHarvestUrlSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <input
            type="text"
            required
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="Dán link kênh TikTok (@theanh28entertainment, @beatvn), link video TikTok, YouTube hoặc bài báo..."
            style={inputStyle}
          />
          <input
            type="text"
            value={urlLabel}
            onChange={(e) => setUrlLabel(e.target.value)}
            placeholder="Nhãn gợi nhớ (tùy chọn — bỏ trống tự lấy tên kênh / tiêu đề)"
            style={inputStyle}
          />
          <p style={{ margin: 0, fontSize: 12, color: '#64748b', lineHeight: 1.45 }}>
            Tự nhận diện <strong>Kênh TikTok đối thủ</strong> (lọc Top 2 video viral nhất → Whisper tách thoại), <strong>Video TikTok lẻ</strong>, <strong>YouTube</strong> (phụ đề) hoặc <strong>Web</strong> → Gemini rút công thức kể chuyện &amp; Hook thu hút người nghe.
          </p>
          <button
            type="submit"
            disabled={!!busy}
            style={{
              alignSelf: 'flex-start',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#ea580c',
              color: '#fff',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Globe size={15} />
            {busy === 'harvest-url' ? 'Đang cào & chưng cất...' : 'Cào Link & Học Ngay'}
          </button>
        </form>
      ) : ingestMode === 'distill' ? (
        <form onSubmit={handleDistillSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <select
              value={distillType}
              onChange={(e) => setDistillType(e.target.value as 'operator_note' | 'competitor_video')}
              style={inputStyle}
            >
              <option value="operator_note">Tài liệu / ghi chú người vận hành (Active)</option>
              <option value="competitor_video">Kịch bản / phân tích video đối thủ (Quan sát)</option>
            </select>
            <input
              type="text"
              value={distillLabel}
              onChange={(e) => setDistillLabel(e.target.value)}
              placeholder="Nhãn nguồn (VD: Kiến thức vàng SJC / Kênh đối thủ X)"
              style={inputStyle}
            />
          </div>
          <textarea
            rows={5}
            value={distillText}
            onChange={(e) => setDistillText(e.target.value)}
            placeholder="Dán tài liệu chuyên sâu, ghi chú ngành, hoặc transcript video viral của đối thủ... Gemini sẽ tự chưng cất thành 3-6 thẻ tri thức ngắn gọn có gắn tag để RAG tự lôi ra đúng lúc."
            style={{ ...inputStyle, resize: 'vertical', lineHeight: 1.45 }}
          />
          <button
            type="submit"
            disabled={!!busy}
            style={{
              alignSelf: 'flex-start',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#7c3aed',
              color: '#fff',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Sparkles size={15} />
            {busy === 'distill' ? 'AI đang chưng cất tri thức...' : 'AI Tự Bóc Tách & Lưu Vào Kho'}
          </button>
        </form>
      ) : (
        <form onSubmit={handleManualSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <select value={manualKind} onChange={(e) => setManualKind(e.target.value as KnowledgeKind)} style={inputStyle}>
              {(Object.keys(KNOWLEDGE_KIND_LABELS) as KnowledgeKind[]).map((k) => (
                <option key={k} value={k}>
                  {KNOWLEDGE_KIND_LABELS[k]}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={manualTags}
              onChange={(e) => setManualTags(e.target.value)}
              placeholder="Tags (phân tách dấu phẩy: vàng, lãi suất, hook)"
              style={inputStyle}
            />
          </div>
          <input
            type="text"
            value={manualTitle}
            onChange={(e) => setManualTitle(e.target.value)}
            placeholder="Tiêu đề ngắn gọn (tùy chọn)"
            style={inputStyle}
          />
          <textarea
            rows={3}
            value={manualContent}
            onChange={(e) => setManualContent(e.target.value)}
            placeholder="Nội dung quy tắc / kiến thức chuyên ngành / công thức hook..."
            style={{ ...inputStyle, resize: 'vertical' }}
          />
          <input
            type="text"
            value={manualExample}
            onChange={(e) => setManualExample(e.target.value)}
            placeholder="Câu ví dụ minh họa / đoạn bằng chứng (tùy chọn)"
            style={inputStyle}
          />
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <input
              type="url"
              value={manualSourceUrl}
              onChange={(e) => setManualSourceUrl(e.target.value)}
              placeholder="URL nguồn kiểm tra lại (https://... tùy chọn)"
              style={inputStyle}
            />
            <input
              type="text"
              value={manualPublisher}
              onChange={(e) => setManualPublisher(e.target.value)}
              placeholder="Tên kênh / nhà xuất bản (VD: VnExpress, Biên tập viên)"
              style={inputStyle}
            />
          </div>
          <button
            type="submit"
            disabled={!!busy}
            style={{
              alignSelf: 'flex-start',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#0f172a',
              color: '#fff',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Plus size={15} />
            {busy === 'manual' ? 'Đang lưu...' : 'Lưu Thẻ Tri Thức'}
          </button>
        </form>
      )}
    </div>
  );
}
