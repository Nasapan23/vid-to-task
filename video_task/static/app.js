const form = document.querySelector('#upload-form');
const input = document.querySelector('#file');
const zone = document.querySelector('#drop-zone');
const submit = document.querySelector('#submit');
const fileName = document.querySelector('#file-name');
const dropTitle = document.querySelector('#drop-title');
const modeInputs = [...document.querySelectorAll('input[name="mode"]')];
const jobs = document.querySelector('#jobs');
const template = document.querySelector('#job-template');
const count = document.querySelector('#job-count');
let activeFile;

function size(value) { return value < 1024 * 1024 ? `${Math.ceil(value / 1024)} KB` : `${(value / 1024 / 1024).toFixed(1)} MB`; }
function choose(file) { activeFile = file; submit.disabled = !file; fileName.textContent = file ? `${file.name} · ${size(file.size)}` : 'Files stay on this machine; only transcription audio and transcript text go to OpenAI.'; }
function selectedMode() { return modeInputs.find(item => item.checked)?.value || 'video_tasks'; }
function updateMode() {
  const transcriptOnly = selectedMode() === 'audio_transcript';
  dropTitle.textContent = transcriptOnly ? 'Drop an audio file here' : 'Drop a video here';
  submit.textContent = transcriptOnly ? 'Transcribe & extract tasks' : 'Analyze video';
}
modeInputs.forEach(item => item.addEventListener('change', updateMode));
updateMode();
input.addEventListener('change', () => choose(input.files[0]));
['dragenter', 'dragover'].forEach(kind => zone.addEventListener(kind, event => { event.preventDefault(); zone.classList.add('over'); }));
['dragleave', 'drop'].forEach(kind => zone.addEventListener(kind, event => { event.preventDefault(); zone.classList.remove('over'); }));
zone.addEventListener('drop', event => choose(event.dataTransfer.files[0]));

form.addEventListener('submit', async event => {
  event.preventDefault(); if (!activeFile) return;
  submit.disabled = true; submit.textContent = 'Adding to queue…';
  const data = new FormData(); data.append('file', activeFile); data.append('mode', selectedMode());
  try { const response = await fetch('/api/jobs', { method: 'POST', body: data }); if (!response.ok) throw new Error((await response.json()).detail || 'Upload failed'); choose(null); input.value = ''; await refresh(); }
  catch (error) { fileName.textContent = error.message; }
  finally { updateMode(); submit.disabled = !activeFile; }
});

async function retry(id, button) {
  button.disabled = true; button.textContent = 'Restarting…';
  const response = await fetch(`/api/jobs/${id}/retry`, { method: 'POST' });
  if (!response.ok) alert((await response.json()).detail || 'Unable to retry this job.');
  await refresh();
}

function render(items) {
  count.textContent = items.length ? `${items.length} jobs` : ''; jobs.innerHTML = '';
  if (!items.length) { jobs.innerHTML = '<p class="empty">Your completed analyses will appear here.</p>'; return; }
  for (const item of items) {
    const node = template.content.cloneNode(true);
    node.querySelector('h3').textContent = item.source_name;
    const modeLabel = item.mode === 'audio_transcript' ? 'Audio → transcript' : 'Video → tasks';
    node.querySelector('.detail').textContent = `${modeLabel} · ${size(item.source_size)} · ${new Date(item.created_at).toLocaleString()}`;
    const status = node.querySelector('.status'); status.textContent = item.status; status.classList.add(item.status);
    node.querySelector('.progress i').style.width = `${item.progress}%`;
    node.querySelector('.message').textContent = item.message || item.stage;
    if (item.error) { const error = node.querySelector('.error'); error.hidden = false; error.textContent = item.error; }
    if (item.status === 'failed') { const retryButton = node.querySelector('.retry'); retryButton.hidden = false; retryButton.addEventListener('click', () => retry(item.id, retryButton)); }
    const downloads = node.querySelector('.downloads');
    for (const file of item.downloads || []) { const link = document.createElement('a'); link.href = file.url; link.textContent = file.name; downloads.append(link); }
    jobs.append(node);
  }
}
async function refresh() { try { render(await (await fetch('/api/jobs')).json()); } catch (_) {} }
refresh(); setInterval(refresh, 2500);
