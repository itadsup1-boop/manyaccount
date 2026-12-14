import { Search } from 'lucide-react';
import type { ChromeProfileSource } from '../types';

interface Props {
  query: string;
  onQuery: (value: string) => void;
  source: string;
  onSource: (value: string) => void;
  status: string;
  onStatus: (value: string) => void;
  sources: ChromeProfileSource[];
}

export default function ChromeProfileFilters(props: Props) {
  return (
    <div className="cpm-filters">
      <label className="cpm-search">
        <Search size={17} />
        <input value={props.query} onChange={(event) => props.onQuery(event.target.value)} placeholder="Tìm tên profile, kênh hoặc nguồn..." />
      </label>
      <select value={props.source} onChange={(event) => props.onSource(event.target.value)} aria-label="Lọc theo nguồn">
        <option value="all">Tất cả nguồn</option>
        {props.sources.map((source) => <option key={source.id} value={source.id}>{source.label} ({source.count})</option>)}
      </select>
      <select value={props.status} onChange={(event) => props.onStatus(event.target.value)} aria-label="Lọc theo trạng thái">
        <option value="all">Tất cả trạng thái</option>
        <option value="ready">Sẵn sàng</option>
        <option value="needs_login">Cần đăng nhập</option>
        <option value="in_use">Đang sử dụng</option>
      </select>
    </div>
  );
}

