import type { ChangeEvent } from 'react';
import {
  CheckCircle2,
  Eye,
  FileVideo,
  Image as ImageIcon,
  Mic,
  Plus,
  Upload,
  Video as VideoIcon,
} from 'lucide-react';
import type { AffiliateMediaFile } from '../types';

interface AffiliateMediaTabProps {
  images: AffiliateMediaFile[];
  videos: AffiliateMediaFile[];
  audios: AffiliateMediaFile[];
  selectedImage: AffiliateMediaFile | null;
  selectedVideo: AffiliateMediaFile | null;
  selectedAudio: AffiliateMediaFile | null;
  onSelectImage: (file: AffiliateMediaFile) => void;
  onSelectVideo: (file: AffiliateMediaFile) => void;
  onSelectAudio: (file: AffiliateMediaFile) => void;
  onPreview: (file: AffiliateMediaFile) => void;
  onFileUpload: (e: ChangeEvent<HTMLInputElement>, category: 'image' | 'video' | 'audio') => void;
  onAddToQueue: () => void;
}

export function AffiliateMediaTab({
  images,
  videos,
  audios,
  selectedImage,
  selectedVideo,
  selectedAudio,
  onSelectImage,
  onSelectVideo,
  onSelectAudio,
  onPreview,
  onFileUpload,
  onAddToQueue,
}: AffiliateMediaTabProps) {
  return (
    <div className="tab-pane-content">
      <div className="media-grid-layout">
        {/* Cột 1: Ảnh Nhân Vật */}
        <div className="media-card">
          <div className="media-card__head">
            <div className="card-title-group">
              <ImageIcon size={18} className="title-icon" />
              <h4>Ảnh Nhân Vật</h4>
            </div>
            <label className="btn-upload-subtle">
              <Upload size={14} /> Thêm Ảnh
              <input type="file" accept="image/*" multiple onChange={(e) => onFileUpload(e, 'image')} />
            </label>
          </div>

          <div className="media-card__body">
            {images.length === 0 ? (
              <div className="media-dropzone">
                <Upload size={28} className="dropzone-icon" />
                <p className="dropzone-text">Kéo thả hoặc click chọn Ảnh Nhân Vật (.jpg, .png)</p>
              </div>
            ) : (
              <div className="media-items-stack">
                {images.map((img) => (
                  <div
                    key={img.id}
                    className={`media-select-row ${selectedImage?.name === img.name ? 'is-selected' : ''}`}
                    onClick={() => onSelectImage(img)}
                  >
                    <div className="media-item-info">
                      <ImageIcon size={16} />
                      <span>{img.name}</span>
                    </div>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-preview-eye"
                        title="Xem Trước"
                        onClick={(e) => {
                          e.stopPropagation();
                          onPreview(img);
                        }}
                      >
                        <Eye size={15} />
                      </button>
                      {selectedImage?.name === img.name && <CheckCircle2 size={16} className="icon-checked" />}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Cột 2: Video Mẫu */}
        <div className="media-card">
          <div className="media-card__head">
            <div className="card-title-group">
              <VideoIcon size={18} className="title-icon" />
              <h4>Video Mẫu (Lấy Motion)</h4>
            </div>
            <label className="btn-upload-subtle">
              <Upload size={14} /> Thêm Video
              <input type="file" accept="video/*" multiple onChange={(e) => onFileUpload(e, 'video')} />
            </label>
          </div>

          <div className="media-card__body">
            {videos.length === 0 ? (
              <div className="media-dropzone">
                <Upload size={28} className="dropzone-icon" />
                <p className="dropzone-text">Kéo thả hoặc click chọn Video Mẫu (.mp4, .mov)</p>
              </div>
            ) : (
              <div className="media-items-stack">
                {videos.map((vid) => (
                  <div
                    key={vid.id}
                    className={`media-select-row ${selectedVideo?.name === vid.name ? 'is-selected' : ''}`}
                    onClick={() => onSelectVideo(vid)}
                  >
                    <div className="media-item-info">
                      <VideoIcon size={16} />
                      <span>{vid.name}</span>
                    </div>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-preview-eye"
                        title="Xem Trước Video"
                        onClick={(e) => {
                          e.stopPropagation();
                          onPreview(vid);
                        }}
                      >
                        <Eye size={15} />
                      </button>
                      {selectedVideo?.name === vid.name && <CheckCircle2 size={16} className="icon-checked" />}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Cột 3: Voice Lồng Tiếng */}
        <div className="media-card">
          <div className="media-card__head">
            <div className="card-title-group">
              <Mic size={18} className="title-icon" />
              <h4>Voice Lồng Tiếng</h4>
            </div>
            <label className="btn-upload-subtle">
              <Upload size={14} /> Thêm Voice
              <input type="file" accept="audio/*" multiple onChange={(e) => onFileUpload(e, 'audio')} />
            </label>
          </div>

          <div className="media-card__body">
            {audios.length === 0 ? (
              <div className="media-dropzone">
                <Upload size={28} className="dropzone-icon" />
                <p className="dropzone-text">Kéo thả hoặc click chọn Audio Voice (.mp3, .wav)</p>
              </div>
            ) : (
              <div className="media-items-stack">
                {audios.map((aud) => (
                  <div
                    key={aud.id}
                    className={`media-select-row ${selectedAudio?.name === aud.name ? 'is-selected' : ''}`}
                    onClick={() => onSelectAudio(aud)}
                  >
                    <div className="media-item-info">
                      <Mic size={16} />
                      <span>{aud.name}</span>
                    </div>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-preview-eye"
                        title="Nghe Thử Audio"
                        onClick={(e) => {
                          e.stopPropagation();
                          onPreview(aud);
                        }}
                      >
                        <Eye size={15} />
                      </button>
                      {selectedAudio?.name === aud.name && <CheckCircle2 size={16} className="icon-checked" />}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Live Preview Panel */}
      <div className="selected-preview-panel margin-top-md">
        <div className="panel-head">
          <h3><Eye size={18} /> Khung Xem Trước Media Đã Chọn (Live Preview)</h3>
          <p>Phần này giúp bạn kiểm tra hình ảnh, xem trước video chuyển động và phát thử audio trước khi thêm vào hàng chờ render.</p>
        </div>

        <div className="preview-grid-3">
          <div className="preview-box">
            <div className="box-title"><ImageIcon size={16} /> Xem Trực Tiếp Ảnh Nhân Vật</div>
            {selectedImage ? (
              <div className="media-container image">
                <img src={selectedImage.url} alt={selectedImage.name} />
                <div className="media-caption">{selectedImage.name}</div>
              </div>
            ) : (
              <div className="preview-empty">Chưa chọn Ảnh Nhân Vật</div>
            )}
          </div>

          <div className="preview-box">
            <div className="box-title"><FileVideo size={16} /> Xem Trực Tiếp Video Mẫu</div>
            {selectedVideo ? (
              <div className="media-container video">
                <video controls src={selectedVideo.url} key={selectedVideo.url} />
                <div className="media-caption">{selectedVideo.name}</div>
              </div>
            ) : (
              <div className="preview-empty">Chưa chọn Video Mẫu</div>
            )}
          </div>

          <div className="preview-box">
            <div className="box-title"><Mic size={16} /> Nghe Thử Voice Lồng Tiếng</div>
            {selectedAudio ? (
              <div className="media-container audio">
                <audio controls src={selectedAudio.url} key={selectedAudio.url} />
                <div className="media-caption">{selectedAudio.name}</div>
              </div>
            ) : (
              <div className="preview-empty">Chưa chọn Audio Voice</div>
            )}
          </div>
        </div>

        <div className="action-row-footer margin-top-md">
          <button type="button" className="btn-main-accent" onClick={onAddToQueue}>
            <Plus size={18} /> Thêm Vào Hàng Chờ Render
          </button>
        </div>
      </div>
    </div>
  );
}
