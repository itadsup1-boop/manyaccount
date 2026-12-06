import { useCallback, useEffect, useState } from 'react';
import { Film, RefreshCw, Search } from 'lucide-react';
import { learningApi } from '../../../../api/learningApi';
import type { VideoDecisionLogItem, VideoDecisionLogListResponse } from '../../types';
import { DecisionLogDetail } from './DecisionLogDetail';
import { DecisionLogList } from './DecisionLogList';
import { cardStyle, inputStyle } from './styles';

interface VideoDecisionLogPanelProps {
  channelId: string;
  channelDisplayName: string;
}

export function VideoDecisionLogPanel({
  channelId,
  channelDisplayName,
}: VideoDecisionLogPanelProps) {
  const [items, setItems] = useState<VideoDecisionLogItem[]>([]);
  const [summary, setSummary] = useState<VideoDecisionLogListResponse['summary'] | null>(null);
  const [selectedId, setSelectedId] = useState<string>('');
  const [detail, setDetail] = useState<VideoDecisionLogItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [outcomeFilter, setOutcomeFilter] = useState<string>('');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [channelScope, setChannelScope] = useState<'current' | 'all'>('current');
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await learningApi.listDecisionLogs<VideoDecisionLogListResponse>({
        channel_id: channelScope === 'current' ? channelId : undefined,
        outcome_status: outcomeFilter || undefined,
        q: searchQuery.trim() || undefined,
        limit: 80,
      });
      const list = res.items || [];
      setItems(list);
      setSummary(res.summary || null);
      if (list.length > 0) {
        setSelectedId((prev) =>
          prev && list.some((it) => it.decision_id === prev) ? prev : list[0].decision_id,
        );
      } else {
        setSelectedId('');
        setDetail(null);
      }
    } catch (err) {
      setNotice({ type: 'err', text: `Không tải được Nhật Ký Quyết Định: ${err}` });
    } finally {
      setLoading(false);
    }
  }, [channelId, channelScope, outcomeFilter, searchQuery]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    learningApi
      .getDecisionLogDetail<{ decision: VideoDecisionLogItem }>(selectedId)
      .then((res) => {
        if (!cancelled && res?.decision) setDetail(res.decision);
      })
      .catch(() => {
        const local = items.find((i) => i.decision_id === selectedId) || null;
        if (!cancelled) setDetail(local);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, items]);

  const handleSync = async () => {
    setSyncing(true);
    setNotice(null);
    try {
      const res = await learningApi.syncDecisionLogs<{ synced_entries: number; metrics_linked: number }>({
        channel_id: channelScope === 'current' ? channelId : undefined,
        limit: 150,
      });
      setNotice({
        type: 'ok',
        text: `Đã đồng bộ ${res.synced_entries} nhật ký video từ Ledger/Jobs và khớp số liệu sau đăng cho ${res.metrics_linked} video.`,
      });
      await loadList();
    } catch (err) {
      setNotice({ type: 'err', text: `Lỗi đồng bộ nhật ký: ${err}` });
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={cardStyle}>
        <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: 17, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 8 }}>
              <Film size={19} color="#0f766e" />
              Nhật Ký Quyết Định Từng Video (Truy Ngược 7 Tầng Sản Xuất)
            </h2>
            <p style={{ margin: '4px 0 0', fontSize: 12.5, color: '#64748b' }}>
              Mở bất kỳ video nào để truy ngược: Bài báo đầu vào → Prompt/Model → Kiến thức RAG &amp; lý do Hermes chọn → Hook/Kịch bản → Asset hình ảnh → Experiment → Kết quả sau đăng.
            </p>
          </div>
          <button
            type="button"
            disabled={syncing}
            onClick={handleSync}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: '1px solid #0f766e',
              background: '#f0fdfa',
              color: '#0f766e',
              fontWeight: 700,
              fontSize: 13,
              cursor: syncing ? 'wait' : 'pointer',
            }}
          >
            <RefreshCw size={15} />
            {syncing ? 'Đang đồng bộ...' : 'Đồng bộ từ Ledger & Analytics'}
          </button>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 12, alignItems: 'center' }}>
          <select
            aria-label="Phạm vi kênh"
            value={channelScope}
            onChange={(e) => setChannelScope(e.target.value as 'current' | 'all')}
            style={inputStyle}
          >
            <option value="current">Riêng kênh {channelDisplayName}</option>
            <option value="all">Tất cả các kênh</option>
          </select>

          <select
            aria-label="Lọc kết quả sau đăng"
            value={outcomeFilter}
            onChange={(e) => setOutcomeFilter(e.target.value)}
            style={inputStyle}
          >
            <option value="">Tất cả kết quả</option>
            <option value="strong">Hiệu suất tốt</option>
            <option value="average">Trung bình</option>
            <option value="weak">Hiệu suất thấp</option>
            <option value="published_tracking">Đang theo dõi sau đăng</option>
            <option value="pending_publish">Chờ đăng / Chưa có số liệu</option>
          </select>

          <div style={{ position: 'relative', flex: '1 1 220px', maxWidth: 320 }}>
            <Search
              size={14}
              color="#64748b"
              style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)' }}
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Tìm tiêu đề, hook, job_id, experiment..."
              style={{ ...inputStyle, width: '100%', boxSizing: 'border-box', paddingLeft: 30 }}
            />
          </div>

          {summary && (
            <div style={{ marginLeft: 'auto', display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 11.5 }}>
              <span style={{ padding: '3px 8px', borderRadius: 99, background: '#f1f5f9', color: '#334155', fontWeight: 700 }}>
                Tổng: {summary.total} video
              </span>
              <span style={{ padding: '3px 8px', borderRadius: 99, background: '#dcfce7', color: '#166534', fontWeight: 700 }}>
                Tốt: {summary.by_outcome?.strong ?? 0}
              </span>
              <span style={{ padding: '3px 8px', borderRadius: 99, background: '#fee2e2', color: '#991b1b', fontWeight: 700 }}>
                Thấp: {summary.by_outcome?.weak ?? 0}
              </span>
            </div>
          )}
        </div>

        {notice && (
          <div
            style={{
              marginTop: 10,
              padding: '8px 12px',
              borderRadius: 8,
              fontSize: 13,
              background: notice.type === 'ok' ? '#ecfdf5' : '#fef2f2',
              border: `1px solid ${notice.type === 'ok' ? '#6ee7b7' : '#fca5a5'}`,
              color: notice.type === 'ok' ? '#065f46' : '#991b1b',
            }}
          >
            {notice.text}
          </div>
        )}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(290px, 370px) minmax(0, 1fr)', gap: 14, alignItems: 'start' }}>
        <DecisionLogList items={items} loading={loading} selectedId={selectedId} onSelect={setSelectedId} />
        <DecisionLogDetail detail={detail} />
      </div>
    </div>
  );
}
