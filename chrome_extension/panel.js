import {api, buildJob, checkWorkflow, connect, imageUrl, outputUrl, upload} from './affiliate.js';

const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function notice(text, ok = false) {
  $('#message span').textContent = text;
  $('#message').classList.toggle('ok', ok);
  $('#message').hidden = !text;
}
$('#message button').onclick = () => notice('');
let busy = false, online = false, polling = false, view = 'create';
let queue = [], running = false, library = {}, category = 'models';
const pending = () => queue.filter(j => j.status === 'pending');
const processing = () => queue.some(j => j.status === 'processing');
function controls() {
  $('#run').disabled = busy || !online || running || processing();
  $('#enqueue').disabled = busy || !online || (!running && processing());
  $('#toggle').disabled = busy || !online || (!running && (processing() || !pending().length));
  $('#login').disabled = busy || !online || running || processing();
  $('#library').disabled = busy || !online;
  $('#cost').textContent = running
    ? 'Việc thêm vào hàng đợi đang chạy sẽ tự động bắt đầu khi đến lượt.'
    : processing() ? 'Đang dừng hàng đợi…'
    : 'Tạo nội dung có thể dùng tín dụng Google Flow.';
  $('#create').inert = busy;
}
async function action(fn) {
  if (busy) return;
  busy = true;
  controls();
  notice('');
  try { await fn(); }
  catch (error) { notice(error.message); }
  finally { busy = false; controls(); void refresh(); }
}
function ask(title, description) {
  const box = $('#confirm');
  $('#question').textContent = title;
  $('#description').textContent = description;
  box.returnValue = 'cancel';
  return new Promise(resolve => {
    box.onclose = () => resolve(box.returnValue === 'ok');
    box.showModal();
  });
}

let kind = 'video', seconds = 8;
const fields = ['prompt','ratio','videoModel','imageModel','age','outputs'];
const slots = {models:null, garments:null};
const sceneInputs = Array.from({length:4}, (_, i) => {
  const label = el('label');
  const input = el('textarea');
  input.rows = 2;
  input.id = 'scene' + i;
  input.placeholder = i ? 'Mô tả chuyển động tiếp theo…' : 'Người mẫu bước về phía máy quay, xoay nhẹ để thấy phom áo…';
  label.append(el('span','Cảnh ' + (i+1) + ' · ' + i*8 + '–' + (i+1)*8 + 's'),input);
  $('#scenes').append(label);
  return input;
});
function draft() {
  return {kind, seconds, scenes:sceneInputs.map(input => input.value), audio:$('#audio').value,
    ...Object.fromEntries(fields.map(id => [id, $('#' + id).value]))};
}
function remember() {
  const {audio, ...settings} = draft();
  chrome.storage.local.set({settings}).catch(() => notice('Không lưu được bản nháp trên Chrome.'));
}
function layout() {
  const video = kind === 'video';
  for (const b of all('[data-kind]')) b.ariaPressed = String(b.dataset.kind === kind);
  for (const b of all('[data-seconds]')) b.ariaPressed = String(+b.dataset.seconds === seconds);
  for (const id of ['motion','videoField','audioField']) $('#' + id).hidden = !video;
  sceneInputs.forEach((input,i) => {
    input.parentElement.hidden = i >= seconds / 8;
    input.previousElementSibling.hidden = seconds === 8;
    input.setAttribute('aria-label', 'Chuyển động cảnh ' + (i+1));
  });
  $('#durationLabel').textContent = seconds / 8 + ' cảnh × 8 giây';
  $('#gemini').hidden = seconds === 8;
  $('#run').textContent = video ? 'Tạo video · ' + seconds + 's' : 'Tạo ảnh';
}
for (const b of all('[data-kind],[data-seconds]')) b.onclick = () => {
  if (b.dataset.kind) kind = b.dataset.kind;
  else seconds = +b.dataset.seconds;
  layout();
  remember();
};
$('#create').oninput = e => { if (e.target.type !== 'file') remember(); };
$('#preset').onclick = async () => {
  if ($('#prompt').value.trim() && !await ask('Thay mô tả ảnh?', 'Mô tả hiện tại sẽ được thay bằng mẫu.')) return;
  $('#prompt').value = 'Giữ nguyên gương mặt và vóc dáng người mẫu. ' +
    (slots.garments ? 'Mặc trang phục ở ảnh thứ hai, giữ màu sắc và đường may. ' : 'Giữ nguyên trang phục. ') +
    'Chụp toàn thân trong studio sáng, nền màu kem, ánh sáng mềm từ bên trái.';
  remember();
};
function setSlot(category, item) {
  const slot = $('.slot[data-slot="' + category + '"]');
  const drop = slot.querySelector('.drop');
  const old = slots[category];
  if (old?.file) URL.revokeObjectURL(old.url);
  slots[category] = item;
  drop.querySelector('img')?.remove();
  for (const child of drop.children) child.toggleAttribute('hidden',!!item);
  if (item) {
    const img = el('img');
    img.alt = item.name;
    img.src = item.url || imageUrl(category,item.name);
    drop.append(img);
  }
  slot.querySelector('.clear').hidden = !item;
}
for (const slot of all('.slot')) {
  const category = slot.dataset.slot;
  const input = slot.querySelector('input'), drop = slot.querySelector('.drop');
  drop.onclick = () => input.click();
  slot.querySelector('.clear').onclick = () => setSlot(category, null);
  async function choose(files) {
    const file = files[0];
    if (!file) return;
    if (files.length !== 1 || !['image/jpeg','image/webp','image/png'].includes(file.type)) {
      return notice('Mỗi ô nhận một ảnh JPG, PNG hoặc WebP.');
    }
    try {
      const bitmap = await createImageBitmap(file);
      bitmap.close();
      setSlot(category,{file,name:file.name,url:URL.createObjectURL(file)});
      notice('');
    } catch { notice('Không đọc được ảnh. Hãy chọn tệp khác.'); }
  }
  input.onchange = () => { choose(input.files); input.value = ''; };
  drop.ondragover = e => {e.preventDefault();drop.classList.add('drag');};
  drop.ondragleave = () => drop.classList.remove('drag');
  drop.ondrop = e => {e.preventDefault();drop.classList.remove('drag');choose(e.dataTransfer.files);};
}
function gallery() {
  const box = $('#gallery');
  box.replaceChildren();
  for (const b of all('[data-category]')) b.ariaPressed = String(b.dataset.category === category);
  for (const item of library[category] || []) {
    if (!/\.(png|jpe?g|webp)$/i.test(item.name)) continue;
    const b = el('button'), img = el('img');
    img.loading = 'lazy';
    img.alt = b.title = item.name;
    img.src = imageUrl(category,item.name);
    b.append(img);
    b.onclick = () => {setSlot(category,item); $('#picker').close();};
    box.append(b);
  }
  if (!box.childElementCount) box.append(el('p','Chưa có ảnh trong mục này.','empty'));
}
async function loadFiles() {
  library = await api('files');
  const audio = $('#audio'), previous = audio.value;
  audio.replaceChildren(new Option('Giữ âm thanh gốc',''));
  for (const f of library.audios || []) audio.add(new Option(f.name,f.rel_path));
  if (previous && library.audios.some(f => f.rel_path === previous)) audio.value = previous;
}
$('#library').onclick = () => action(async () => {
  await loadFiles();
  category = slots.models ? 'garments' : 'models';
  gallery();
  $('#picker').showModal();
});
$('.close').onclick = () => $('#picker').close();
for (const b of all('[data-category]')) b.onclick = () => { category = b.dataset.category; gallery(); };

async function readQueue() {
  const status = await api('queue-status');
  queue = status.queue;
  running = status.is_rendering;
  const count = pending().length + queue.filter(j => j.status === 'processing').length;
  $('#count').hidden = !count;
  $('#count').textContent = count;
  if (view === 'jobs') renderJobs();
  controls();
}
async function refresh() {
  if (polling || busy) return;
  polling = true;
  const wasOnline = online;
  try {
    await connect();
    if (!busy) await readQueue();
    online = true;
    if (!wasOnline) {
      try { await loadFiles(); if (view === 'results') await results(); }
      catch (e) { notice(e.message); }
    }
    if (view === 'jobs' && $('#jobs details').open) await logs();
  } catch { online = false; }
  finally {
    $('#connection').className = 'plain ' + (online ? 'on' : 'off');
    $('#connection span').textContent = online ? 'Đã kết nối' : 'Mất kết nối';
    $('#offline').hidden = online;
    controls();
    polling = false;
  }
}
$('#connection').onclick = $('#retry').onclick = refresh;
$('#login').onclick = () => action(async () => {
  await api('chrome/profiles/google_flow/open','POST',{url:'https://flow.google.com/'});
  notice('Đăng nhập Flow rồi đóng cửa sổ Chrome vừa mở trước khi chạy.',true);
});
function show(next) {
  view = next;
  for (const b of all('nav button')) {
    const active = view === b.dataset.view;
    $('#' + b.dataset.view).hidden = !active;
    if (active) b.setAttribute('aria-current','page');
    else b.removeAttribute('aria-current');
  }
  $('footer').hidden = view !== 'create';
  $('main').scrollTop = 0;
  if (view === 'jobs') renderJobs();
  if (view === 'results') results().catch(e => notice(e.message));
  else $('#outputList').replaceChildren();
}
for (const b of all('nav button')) b.onclick = () => {notice('');show(b.dataset.view);void refresh();};

async function submit(start) {
  const values = draft();
  const job = buildJob(values,slots.models?.rel_path || slots.models?.name,slots.garments?.rel_path || slots.garments?.name);
  await connect();
  await checkWorkflow(!job.fashion_only_image);
  await readQueue();
  if ((running && start) || (!running && processing())) throw new Error('Trạng thái hàng đợi vừa thay đổi. Hãy kiểm tra lại.');
  const wasRunning = running;
  const previous = pending().map(j => j.id);
  if (start || wasRunning) {
    const info = job.fashion_only_image ? 'Chỉ tạo ảnh' : 'Video ' + job.duration + ' · ' + job.flow_video_model;
    const extra = wasRunning ? '\nViệc mới sẽ tự chạy khi đến lượt.' :
      previous.length ? '\nChạy cả ' + previous.length + ' việc đang chờ từ Video Affiliate.' : '';
    const gemini = job.video_scene_prompts.some(s => !s) ? '\nGemini sẽ viết các cảnh trống.' : '';
    if (!await ask('Bắt đầu trên Google Flow?', info + ' · ' + job.flow_aspect_ratio + '\n' +
      job.flow_image_model + ' × ' + job.flow_image_output_count + extra + gemini +
      '\nFlow có thể trừ tín dụng. Đóng cửa sổ đăng nhập riêng trước khi chạy.')) return;
  }
  for (const key of Object.keys(slots)) {
    if (slots[key]?.file) setSlot(key, await upload(key, slots[key].file));
  }
  job.image_file = slots.models.rel_path;
  job.garment_images = slots.garments ? [slots.garments.rel_path] : [];
  await loadFiles();
  for (const path of [job.image_file,...job.garment_images,values.audio && !job.fashion_only_image ? values.audio : ''].filter(Boolean)) {
    if (!library[path.split('/')[0]]?.some(item => item.rel_path === path)) {
      throw new Error('Tệp đã thay đổi. Vui lòng chọn lại ' + path);
    }
  }
  await readQueue();
  if (running !== wasRunning || (!running && processing())) throw new Error('Hàng đợi vừa thay đổi. Chưa thêm việc mới.');
  const response = await api('start-render','POST',job);
  if (response.job?.id !== job.id) throw new Error('Chưa xác nhận được yêu cầu. Kiểm tra hàng đợi.');
  queue.push(response.job);
  show('jobs');
  notice('Đã thêm vào hàng đợi.',true);
  if (start) {
    await readQueue();
    const expected = previous.concat(job.id);
    if (running || processing() || JSON.stringify(pending().map(j => j.id)) !== JSON.stringify(expected)) {
      return notice('Hàng đợi đã thay đổi. Đã thêm việc, hãy kiểm tra trước khi chạy.');
    }
    await api('start','POST');
    notice('Đã gửi lệnh chạy đến Video Affiliate.',true);
  }
}
$('#run').onclick = () => action(() => submit(true));
$('#enqueue').onclick = () => action(() => submit(false));
$('#toggle').onclick = () => action(async () => {
  const stop = running;
  const ids = pending().map(j => j.id);
  const ok = stop ? await ask('Dừng hàng đợi chung?', 'Việc hiện tại có thể bị ngắt và phải tạo lại. Tín dụng đã dùng có thể vẫn bị tính.')
    : await ask('Chạy ' + ids.length + ' việc đang chờ?', 'Áp dụng cho cả hàng đợi Video Affiliate. Các dịch vụ tạo ảnh và video có thể trừ tín dụng.');
  if (!ok) return;
  await readQueue();
  if (stop !== running || (!stop && (processing() || JSON.stringify(ids) !== JSON.stringify(pending().map(j => j.id))))) {
    throw new Error('Hàng đợi vừa thay đổi. Vui lòng kiểm tra lại.');
  }
  await api(stop ? 'stop' : 'start','POST');
});
const statuses = {pending:'Đang chờ',processing:'Đang chạy',completed:'Hoàn tất',failed:'Thất bại'};
function renderJobs() {
  $('#toggle').textContent = running ? 'Dừng hàng đợi' : 'Chạy hàng đợi';
  const list = $('#jobList');
  const ordered = [...queue].reverse().sort((a,b) => {
    const rank = j => j.status === 'processing' ? 0 : j.status === 'pending' ? 1 : 2;
    return rank(a)-rank(b) || (a.status === 'pending' ? a.row_index - b.row_index : 0);
  });
  list.replaceChildren();
  if (!queue.length) list.append(el('p','Chưa có việc nào trong hàng đợi.','empty'));
  for (const job of ordered) {
    const card = el('article'), row = el('div',undefined,'row');
    const title = (job.video_engine === 'grok' ? 'Grok' : 'Flow') + ' · ' + (job.fashion_only_image ? 'Ảnh' : job.duration);
    row.append(el('strong','#' + job.row_index + ' · ' + title),el('span',statuses[job.status] || job.status,job.status === 'failed' ? 'danger' : ''));
    card.append(row,el('small',job.created_at + ' · ' + job.flow_aspect_ratio),el('p', job.note));
    if (job.status === 'processing') {
      const bar = el('progress');
      bar.max = 100; bar.value = job.progress;
      bar.setAttribute('aria-label','Tiến độ ' + job.progress + '%');
      card.append(bar,el('small',job.progress + '%'));
    }
    if (job.status === 'pending' && !running && !processing()) {
      const remove = el('button','Bỏ khỏi hàng đợi');
      remove.onclick = () => action(async () => {
        if (await ask('Bỏ việc #' + job.row_index + '?','Ảnh trong thư viện vẫn được giữ lại.')) {
          await api('queue/' + encodeURIComponent(job.id),'DELETE');
        }
      });
      card.append(remove);
    }
    if (job.status === 'completed' && job.output_file) card.append(downloadButton(job.output_file));
    list.append(card);
  }
}
async function logs() {
  const box = $('#logs');
  const follow = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
  box.textContent = (await api('logs?limit=60')).logs.join('\n') || 'Chưa có nhật ký.';
  if (follow) box.scrollTop = box.scrollHeight;
}
$('#jobs details').ontoggle = () => {if ($('#jobs details').open) logs().catch(e => notice(e.message));};
function downloadButton(name) {
  const button = el('button','Tải về');
  button.onclick = async () => {
    button.disabled = true;
    try {
      const response = await fetch(outputUrl(name),{credentials:'omit',redirect:'error'});
      if (!response.ok) throw new Error('Không tìm thấy tệp trên máy.');
      const link = el('a');
      link.href = URL.createObjectURL(await response.blob());
      link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href),60000);
    } catch (error) { notice(error.message); }
    finally {button.disabled = false;}
  };
  return button;
}
async function results() {
  const {outputs} = await api('outputs');
  if (view !== 'results') return;
  const list = $('#outputList');
  list.replaceChildren();
  if (!outputs.length) list.append(el('p','Chưa có thành phẩm trên máy.','empty'));
  for (const item of outputs) {
    const card = el('article');
    const media = el(item.media_type === 'image' ? 'img' : 'video');
    if (media.tagName === 'VIDEO') {media.controls = true;media.preload = 'none';}
    else {media.alt = item.filename; media.loading = 'lazy';}
    media.src = outputUrl(item.filename);
    card.append(media,el('small',item.created_at + ' · ' + (item.size/1048576).toFixed(1) + ' MB'),downloadButton(item.filename));
    list.append(card);
  }
}
$('#reload').onclick = () => action(results);
document.addEventListener('scroll', e => {
  const target = e.target;
  if (!(target instanceof Element)) return;
  target.classList.add('is-scrolling');
  clearTimeout(target.scrollTimer);
  target.scrollTimer = setTimeout(() => target.classList.remove('is-scrolling'),700);
},true);
const {settings} = await chrome.storage.local.get('settings');
if (settings) {
  if (settings.kind === 'image') kind = 'image';
  if ([8,16,24,32].includes(settings.seconds)) seconds = settings.seconds;
  for (const id of fields) if (settings[id] !== undefined) $('#' + id).value = settings[id];
  sceneInputs.forEach((input,i) => {input.value = settings.scenes?.[i] || '';});
}
layout();
controls();
await refresh();
setInterval(refresh,3500);
