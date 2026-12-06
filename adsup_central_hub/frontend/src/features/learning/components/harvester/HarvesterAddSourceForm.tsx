import { useState } from 'react';
import { Plus } from 'lucide-react';
import { COMPETITOR_CHANNEL_TYPE_LABELS } from '../../types';

export interface AddKnowledgeSourcePayload {
  channel_id: string;
  url: string;
  source_type: string;
  label: string;
  max_items_per_run: number;
  country?: string;
  language?: string;
  topic?: string;
  channel_type?: string;
  priority?: number;
  allowlist?: string;
  blocklist?: string;
  list_status?: 'allowed' | 'excluded';
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '8px 11px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: 13,
  color: '#0f172a',
  background: '#fff',
};

export function HarvesterAddSourceForm({
  channelId,
  channelDisplayName,
  busy,
  onAddSource,
}: {
  channelId: string;
  channelDisplayName: string;
  busy: string;
  onAddSource: (payload: AddKnowledgeSourcePayload) => Promise<void>;
}) {
  const [newScope, setNewScope] = useState<'channel' | '_global'>('channel');
  const [newType, setNewType] = useState<string>('');
  const [newLabel, setNewLabel] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newMaxItems, setNewMaxItems] = useState<number>(2);
  const [newCountry, setNewCountry] = useState<string>('VN');
  const [newLanguage, setNewLanguage] = useState<string>('vi');
  const [newTopic, setNewTopic] = useState<string>('');
  const [newChannelType, setNewChannelType] = useState<string>('competitor_news');
  const [newPriority, setNewPriority] = useState<number>(4);
  const [newListStatus, setNewListStatus] = useState<'allowed' | 'excluded'>('allowed');
  const [newAllowlist, setNewAllowlist] = useState<string>('');
  const [newBlocklist, setNewBlocklist] = useState<string>('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUrl.trim()) return;
    await onAddSource({
      channel_id: newScope === '_global' ? '_global' : channelId,
      url: newUrl.trim(),
      source_type: newType,
      label: newLabel.trim(),
      max_items_per_run: newMaxItems,
      country: newCountry.trim() || 'VN',
      language: newLanguage.trim() || 'vi',
      topic: newTopic.trim(),
      channel_type: newChannelType,
      priority: newPriority,
      allowlist: newAllowlist.trim(),
      blocklist: newBlocklist.trim(),
      list_status: newListStatus,
    });
    setNewLabel('');
    setNewUrl('');
    setNewTopic('');
    setNewAllowlist('');
    setNewBlocklist('');
  };

  return (
    <form
      onSubmit={handleSubmit}
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
        gap: 8,
        padding: 12,
        borderRadius: 10,
        background: '#f8fafc',
        border: '1px solid #e2e8f0',
        alignItems: 'center',
      }}
    >
      <input
        type="text"
        required
        value={newUrl}
        onChange={(e) => setNewUrl(e.target.value)}
        placeholder="Link kênh TikTok (@theanh28entertainment, @beatvn) / RSS / YouTube..."
        style={{ ...inputStyle, gridColumn: 'span 2' }}
      />
      <input
        type="text"
        value={newLabel}
        onChange={(e) => setNewLabel(e.target.value)}
        placeholder="Tên gợi nhớ (VD: Đối thủ Theanh28)"
        style={inputStyle}
      />
      <select value={newType} onChange={(e) => setNewType(e.target.value)} style={inputStyle}>
        <option value="">Tự nhận diện loại nguồn</option>
        <option value="tiktok_channel">Kênh TikTok Đối Thủ (@username)</option>
        <option value="tiktok_video">Video TikTok Viral</option>
        <option value="rss">RSS Báo Chuyên Ngành</option>
        <option value="google_trends">Google Trends VN</option>
        <option value="youtube">YouTube (Phụ Đề)</option>
        <option value="url">Trang Web / Tài Liệu</option>
      </select>
      <select value={newScope} onChange={(e) => setNewScope(e.target.value as 'channel' | '_global')} style={inputStyle}>
        <option value="channel">Kênh {channelDisplayName}</option>
        <option value="_global">Toàn hệ thống</option>
      </select>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <input
          type="number"
          min={1}
          max={6}
          value={newMaxItems}
          onChange={(e) => setNewMaxItems(Math.max(1, Math.min(6, Number(e.target.value) || 2)))}
          title="Số bài tối đa học mỗi lượt"
          style={{ ...inputStyle, width: 62 }}
        />
        <button
          type="submit"
          disabled={!!busy}
          style={{
            flex: 1,
            display: 'inline-flex',
            justifyContent: 'center',
            alignItems: 'center',
            gap: 5,
            padding: '8px 12px',
            borderRadius: 8,
            border: 'none',
            background: '#0f172a',
            color: '#fff',
            fontWeight: 700,
            fontSize: 12,
            cursor: busy ? 'wait' : 'pointer',
            whiteSpace: 'nowrap',
          }}
        >
          <Plus size={14} /> Thêm Nguồn
        </button>
      </div>

      {/* P3 #16: Competitor market, language, topic, channel type, priority & allowlist/blocklist */}
      <select value={newCountry} onChange={(e) => setNewCountry(e.target.value)} style={inputStyle} title="Quốc gia thị trường">
        <option value="VN">Quốc gia: Việt Nam (VN)</option>
        <option value="US">Quốc gia: Mỹ (US — sẽ bị lọc)</option>
        <option value="TH">Quốc gia: Thái Lan (TH — sẽ bị lọc)</option>
      </select>
      <select value={newLanguage} onChange={(e) => setNewLanguage(e.target.value)} style={inputStyle} title="Ngôn ngữ nguồn">
        <option value="vi">Ngôn ngữ: Tiếng Việt (vi)</option>
        <option value="en">Ngôn ngữ: Tiếng Anh (en — sẽ bị lọc)</option>
      </select>
      <input
        type="text"
        value={newTopic}
        onChange={(e) => setNewTopic(e.target.value)}
        placeholder="Chủ đề (VD: tai_chinh, oto_xe_may, the_thao...)"
        style={inputStyle}
      />
      <select value={newChannelType} onChange={(e) => setNewChannelType(e.target.value)} style={inputStyle} title="Loại kênh đối thủ">
        {Object.entries(COMPETITOR_CHANNEL_TYPE_LABELS).map(([k, lbl]) => (
          <option key={k} value={k}>
            Loại: {lbl}
          </option>
        ))}
      </select>
      <select
        value={String(newPriority)}
        onChange={(e) => setNewPriority(Number(e.target.value) || 3)}
        style={inputStyle}
        title="Mức độ ưu tiên (1-5)"
      >
        <option value="5">Ưu tiên: P5 (Cao nhất)</option>
        <option value="4">Ưu tiên: P4 (Cao)</option>
        <option value="3">Ưu tiên: P3 (Trung bình)</option>
        <option value="2">Ưu tiên: P2 (Thấp)</option>
        <option value="1">Ưu tiên: P1 (Theo dõi nhẹ)</option>
      </select>
      <select
        value={newListStatus}
        onChange={(e) => setNewListStatus(e.target.value as 'allowed' | 'excluded')}
        style={inputStyle}
        title="Cho phép hoặc loại trừ đối thủ"
      >
        <option value="allowed">Danh sách: Cho phép học</option>
        <option value="excluded">Danh sách: Loại trừ (Chặn)</option>
      </select>
      <input
        type="text"
        value={newAllowlist}
        onChange={(e) => setNewAllowlist(e.target.value)}
        placeholder="Allowlist từ khóa/handle (phân cách bằng dấu phẩy)"
        style={inputStyle}
      />
      <input
        type="text"
        value={newBlocklist}
        onChange={(e) => setNewBlocklist(e.target.value)}
        placeholder="Blocklist từ khóa/handle loại trừ (VD: cá độ, game...)"
        style={inputStyle}
      />
    </form>
  );
}
