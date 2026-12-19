const base = 'http://127.0.0.1:8765';
const root = base + '/api/affiliate/';
export const outputUrl = name => root + 'output-file/' + encodeURIComponent(name);
export const imageUrl = (category, name) => root + 'file/' + category + '/' + encodeURIComponent(name);

export async function api(path, method = 'GET', body) {
  const form = body instanceof FormData;
  let response;
  try {
    response = await fetch(path === 'health' ? base + '/health' : root + path, {
      method, credentials:'omit', cache:'no-store', redirect:'error',
      signal: AbortSignal.timeout(method === 'GET' ? 5000 : 45000),
      headers: form || !body ? {} : {'Content-Type':'application/json'},
      body: form ? body : JSON.stringify(body)
    });
  } catch {
    throw new Error('Không nhận được phản hồi từ Video Affiliate. Kiểm tra kết nối và hàng đợi trước khi thử lại.');
  }
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Lỗi Video Affiliate ' + response.status);
  return data;
}

export async function connect() {
  const health = await api('health');
  if (health.mode !== 'standalone_video_affiliate_only' || health.status !== 'ok') {
    throw new Error('Cổng 8765 đang chạy dịch vụ khác.');
  }
}

export async function checkWorkflow(video) {
  const {workflow} = await api('flow/custom-workflow');
  const actions = workflow?.steps?.map(step => step.action) || [];
  const required = ['upload_model','fill_prompt','wait_download_image'];
  if (video) required.push('configure_video_mode','fill_video_prompt','wait_download_video');
  const missing = required.find(action => !actions.includes(action));
  if (missing || !/^https:\/\/flow\.google\.com\/?$/.test(workflow?.start_url)) {
    throw new Error('Kiểm tra lại quy trình Flow chính trong Video Affiliate' + (missing ? ' (thiếu ' + missing + ').' : '.'));
  }
  if (!video && workflow.steps.some(s => s.action === 'fill_video_prompt' && s.value?.trim())) {
    throw new Error('Quy trình có sẵn lệnh tạo video. Hãy bỏ lệnh đó trước khi chỉ tạo ảnh.');
  }
}

export async function upload(category, file) {
  // The existing upload endpoint replaces files of the same name.
  const ext = {'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[file.type];
  if (!ext) throw new Error('Chọn ảnh JPG, PNG hoặc WebP.');
  const name = 'studio-' + crypto.randomUUID() + '.' + ext;
  const form = new FormData();
  form.append('category', category);
  form.append('files', file, name);
  const {saved_paths} = await api('upload','POST',form);
  if (saved_paths?.[0] !== category + '/' + name) throw new Error('Không xác nhận được ảnh đã lưu.');
  return {name, category, rel_path:saved_paths[0]};
}

export function buildJob(draft, model, garment) {
  const video = draft.kind === 'video';
  const scenes = video ? draft.scenes.slice(0,draft.seconds / 8).map(s => s.trim()) : [];
  if (!model) throw new Error('Chọn một ảnh người mẫu để tiếp tục.');
  if (!garment && !draft.prompt.trim()) throw new Error('Nhập mô tả ảnh hoặc chọn thêm ảnh trang phục.');
  if (video && !scenes.some(Boolean)) throw new Error('Nhập chuyển động cho ít nhất một cảnh.');
  const motion = scenes.length > 1
    ? scenes.map((text,i) => '--- CẢNH ' + (i+1) + ' ---\n' + text).join('\n')
    : scenes[0] || '';
  return {
    id: 'studio_' + crypto.randomUUID(),
    video_engine:'flow', flow_browser:'chrome', flow_mode:'custom_main_flow',
    flow_url:'https://flow.google.com/', custom_workflow:null,
    use_nano_banana:false, upload_drive:false,
    image_file:model, garment_images:garment ? [garment] : [],
    audio_file:video && draft.audio ? draft.audio : 'Mặc định',
    age_group:draft.age, duration:video ? draft.seconds + 's' : '8s',
    flow_aspect_ratio:draft.ratio, flow_image_model:draft.imageModel,
    flow_video_model:draft.videoModel, flow_image_output_count:Number(draft.outputs),
    fashion_only_image:!video,
    prompt:draft.prompt.trim() || 'Giữ nguyên gương mặt, tóc, vóc dáng và ánh sáng của người mẫu (' + draft.age + ') trong ảnh đầu. Thay trang phục theo ảnh thứ hai, giữ chính xác màu và chất liệu. Ảnh chân thực, tỷ lệ ' + draft.ratio + '.',
    video_prompt:motion, video_scene_prompts:scenes.length > 1 ? scenes : []
  };
}
