/* 曲序 TrackOrder — 前端逻辑（原生 JS，无外部依赖） */

const S = {
  view: 'work',
  step: 1,
  settings: {},
  playlist: null,
  tracks: [],
  rows: [],
  stats: null,
  extra: [],
  plan: null,
  manual: {},
  filter: 'all',
  page: 0,
  pageSize: 100,
  q: '',
  selected: new Set(),
  logs: [],
  jobSince: 0,
  polling: null,
  decryptFiles: [],
  dirs: [],
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = n => (n ?? 0).toLocaleString('zh-CN');
const pct = v => Math.round((v || 0) * 100);

async function api(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  let data;
  try { data = await r.json(); } catch (e) { data = { ok: false, error: '服务返回异常' }; }
  return data;
}

/* 选文件 / 选目录。
   原生窗口（pywebview）里走系统对话框，直接拿到真实路径；
   浏览器兜底模式才回落到服务端接口。 */
async function pickPaths(mode) {
  if (window.pywebview && window.pywebview.api && window.pywebview.api.pick) {
    try {
      const r = await window.pywebview.api.pick(mode);
      if (r && r.ok) return r;
      if (r && r.error) console.warn('原生对话框失败：', r.error);
    } catch (e) {
      console.warn('原生对话框异常：', e);
    }
  }
  return await api('/api/pick', { mode, patterns: '*.ncm' });
}

function toast(msg, kind = 'info', ttl = 4200) {
  const el = document.createElement('div');
  if (kind === 'ok') document.querySelectorAll('#toasts .ok').forEach(x => x.remove());
  el.className = 'toast ' + kind;
  const icon = { ok: 'i-circle-check', err: 'i-circle-x', warn: 'i-circle-alert' }[kind] || 'i-info';
  el.innerHTML = `<svg class="ico ico-md" aria-hidden="true"><use href="#${icon}"/></svg><span>${esc(msg)}</span>`;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(14px)'; }, ttl);
  setTimeout(() => el.remove(), ttl + 300);
}

/* ───────────── 视图 / 步骤 ───────────── */
function setView(v, silent) {
  S.view = v;
  if (!silent) location.hash = v;
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.view === v));
  $('#view-work').classList.toggle('hidden', v !== 'work');
  $('#view-decrypt').classList.toggle('hidden', v !== 'decrypt');
  $('#view-settings').classList.toggle('hidden', v !== 'settings');
  $('#view-about').classList.toggle('hidden', v !== 'about');
  if (v === 'settings') renderJournals();
}

function setStep(n, silent) {
  S.step = n;
  if (!silent) location.hash = 's' + n;
  $('#step-count').textContent = '0' + n + ' / 04';
  if (n === 4) previewName();
  const cta = $('#btn-next');
  cta.disabled = n === 3 && !S.rows.length;
  const labels = { 1: '', 2: '扫描并匹配', 3: '生成整理方案', 4: '' };
  cta.textContent = labels[n];
  cta.classList.toggle('hidden', n === 1 || n === 4);
  $('#btn-apply').classList.toggle('primary', n === 4);
  $$('.step').forEach(el => {
    const s = +el.dataset.step;
    el.classList.toggle('active', s === n);
    el.setAttribute('aria-current', s === n ? 'step' : 'false');
    el.classList.toggle('done', s < n && stepDone(s));
  });
  $$('.stage > .panel').forEach(p => p.classList.toggle('active-panel', p.id === 'panel-' + n));
}

function stepDone(s) {
  if (s === 1) return !!S.playlist;
  if (s === 2) return S.tracks.length > 0;
  if (s === 3) return S.rows.length > 0;
  if (s === 4) return !!S.plan;
  return false;
}

function renderSteps() {
  if (!S.tracks.length) $('#s2-sub').textContent = S.dirs.length ? '等待扫描' : '指定音乐目录';
  if (!S.stats) $('#s3-sub').textContent = '确认对应关系';
  if (!S.plan) $('#s4-sub').textContent = '预览后执行';
  $('#btn-next').disabled = S.step === 3 && !S.rows.length;
  const b1 = $('#s1-badge'), b2 = $('#s2-badge'), b3 = $('#s3-badge'), b4 = $('#s4-badge');
  b1.textContent = S.playlist ? `${S.playlist.count}` : '—';
  b1.className = 'step-badge' + (S.playlist ? ' ok' : '');
  b2.textContent = S.tracks.length ? num(S.tracks.length) : '—';
  b2.className = 'step-badge' + (S.tracks.length ? ' ok' : '');
  if (S.stats) {
    b3.textContent = `${S.stats.matched}/${S.stats.total}`;
    b3.className = 'step-badge' + (S.stats.missing || S.stats.weak ? ' warn' : ' ok');
  } else { b3.textContent = '—'; b3.className = 'step-badge'; }
  b4.textContent = S.plan ? `${S.plan.warn.planned}` : '—';
  b4.className = 'step-badge' + (S.plan ? ' ok' : '');

  if (S.playlist) $('#s1-sub').textContent = S.playlist.name;
  if (S.tracks.length) $('#s2-sub').textContent = `${num(S.tracks.length)} 个文件`;
  if (S.stats) $('#s3-sub').textContent = `缺失 ${S.stats.missing} · 待确认 ${S.stats.weak}`;
  if (S.plan) $('#s4-sub').textContent = `${S.plan.warn.planned} 个待执行`;

  $('#ts-file').textContent = num(S.tracks.length);
  $('#ts-track').textContent = num(S.playlist ? S.playlist.count : 0);

  const stepEl = $$('.step');
  stepEl.forEach(el => el.classList.toggle('done', +el.dataset.step < S.step && stepDone(+el.dataset.step)));
}

/* ───────────── 步骤 1：歌单 ───────────── */
function renderPlaylist() {
  const pl = S.playlist;
  $('#pl-empty').classList.toggle('hidden', !!pl);
  $('#pl-card').classList.toggle('hidden', !pl);
  if (!pl) return;

  $('#btn-refetch').classList.toggle('hidden', pl.source === 'manual');
  $('#pl-name').textContent = pl.name;
  $('#pl-creator').textContent = pl.creator ? `by ${pl.creator}` : '未知创建者';
  $('#pl-count').textContent = `${pl.count} 首`;
  $('#pl-source').textContent = pl.source === 'manual' ? '手动粘贴' : '官方接口';

  const rows = pl.tracks.map(t => {
    const vip = t.fee === 1 || t.fee === 4;
    const removed = t.removed ? '<span class="pill bad"><i></i>已下架</span>' : (vip ? '<span class="pill vip"><i></i>VIP</span>' : '');
    return `<tr>
      <td class="mono">${t.idx}</td>
      <td class="title" title="${esc(t.title)}">${esc(t.title)}</td>
      <td title="${esc((t.artists || []).join(', '))}">${esc((t.artists || []).join(', ')) || '<span class="sub">—</span>'}</td>
      <td class="sub" title="${esc(t.album)}">${esc(t.album) || '—'}</td>
      <td>${removed}</td>
    </tr>`;
  }).join('');
  $('#pl-tbody').innerHTML = rows || '<tr><td colspan="5" class="sub">没有曲目</td></tr>';
}

async function fetchPlaylist() {
  const link = $('#link').value.trim();
  if (!link) { toast('先粘贴歌单链接', 'warn'); return; }
  const btn = $('#btn-fetch');
  if (btn.disabled) return;
  btn.disabled = true; btn.classList.add('loading'); btn.textContent = '读取中…';
  S.logs = [];
  try {
    const res = await api('/api/playlist', { link, use_cookie: $('#use-cookie').checked });
    if (!res.ok) throw new Error(res.error || '读取失败');
    S.playlist = res.playlist;
    resetResults();
    renderPlaylist();
    toast(`已读取《${res.playlist.name}》，共 ${res.playlist.count} 首`, 'ok');
    setStep(2);
  } catch (e) {
    toast(e.message, 'err', 7000);
  } finally {
    btn.disabled = false; btn.classList.remove('loading'); btn.textContent = '读取歌单';
  }
}

async function fetchManual() {
  const text = $('#manual-text').value;
  if (!text.trim()) { toast('先粘贴几行曲目', 'warn'); return; }
  const res = await api('/api/playlist/manual', { text });
  if (!res.ok) { toast(res.error || '解析失败', 'err'); return; }
  S.playlist = res.playlist; resetResults();
  renderPlaylist();
  toast(`已按粘贴顺序生成 ${res.playlist.count} 首`, 'ok');
  setStep(2);
}

/* ───────────── 步骤 2：曲库 ───────────── */
function dirCounts() {
  // 每个目录（含子目录）下的音频数量，用于目录行右侧的提示
  const m = {};
  (S.tracks || []).forEach(t => {
    const d = (t.dir || '').toLowerCase().replace(/\//g, '\\');
    for (const root of S.dirs) {
      const r = root.toLowerCase().replace(/\//g, '\\').replace(/[\\/]+$/, '');
      if (d === r || d.startsWith(r + '\\') || d.startsWith(r + '/')) {
        m[root] = (m[root] || 0) + 1;
      }
    }
  });
  return m;
}

function renderDirs() {
  const box = $('#dir-list');
  if (!S.dirs.length) {
    box.innerHTML = `<div class="dir-empty">
      <svg class="ico ico-2xl" aria-hidden="true"><use href="#i-folder"/></svg>
      <b>还没有添加目录</b>
      <span>在下面粘贴路径回车，或点「浏览…」选择。通常就是网易云的下载目录，含 <code>VipSongsDownload</code> 子目录的那个。</span>
    </div>`;
    return;
  }
  const counts = dirCounts();
  box.innerHTML = S.dirs.map((d, i) => {
    const n = counts[d];
    return `<div class="dir-item">
      <span class="dir-ico"><svg class="ico ico-md" aria-hidden="true"><use href="#i-folder"/></svg></span>
      <code title="${esc(d)}">${esc(d)}</code>
      <span class="cnt">${n ? num(n) + ' 个文件' : '未扫描'}</span>
      <span class="dir-actions">
        <button class="icon-btn" data-open="${esc(d)}" title="在资源管理器中打开"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-open"/></svg></button>
        <button class="icon-btn danger" data-rm="${i}" title="移除这个目录"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-x"/></svg></button>
      </span>
    </div>`;
  }).join('');
  $$('#dir-list [data-rm]').forEach(b => b.onclick = () => {
    S.dirs.splice(+b.dataset.rm, 1);
    renderDirs();
    persistDirs();
  });
  $$('#dir-list [data-open]').forEach(b => b.onclick = () => api('/api/open', { path: b.dataset.open }));
}

function dirFeedback(msg, kind) {
  const el = $('#dir-feedback');
  el.textContent = msg || '';
  el.className = 'dir-feedback' + (msg ? ' show' : '') + (kind ? ' ' + kind : '');
}

function normalizePath(p) {
  return (p || '').trim().replace(/^["']|["']$/g, '').replace(/[\\/]+$/, '');
}

function resetResults(clearLibrary = false) {
  planVersion++;
  Object.assign(S, {rows: [], manual: {}, plan: null, stats: null, extra: [], page: 0, filter: 'all', q: ''});
  $('#match-q').value = '';
  $$('#match-filter button').forEach(b => b.classList.toggle('on', b.dataset.f === 'all'));
  if (clearLibrary) {
    S.tracks = [];
    renderScanTiles({});
    renderDirs();
    renderFileTable();
  }
  renderSteps(); renderMatch(); renderPlan();
}

async function persistDirs() {
  resetResults(true);
  $('#set-dirs').value = S.dirs.join(';');
  await api('/api/settings', { settings: { dirs: S.dirs } });
}

async function addDirFromInput() {
  const raw = normalizePath($('#dir-input').value);
  if (!raw) { dirFeedback('先填一个目录路径', 'warn'); $('#dir-input').focus(); return; }
  if (S.dirs.some(d => d.toLowerCase() === raw.toLowerCase())) {
    dirFeedback('这个目录已经在列表里了', 'warn');
    return;
  }
  const btn = $('#btn-add-dir');
  btn.disabled = true;
  const chk = await api('/api/dir/check', { path: raw });
  btn.disabled = false;
  if (!chk.ok) { dirFeedback(chk.error || '检查失败', 'err'); return; }
  if (!chk.exists) { dirFeedback('路径不存在：' + raw, 'err'); return; }
  if (!chk.is_dir) { dirFeedback('这是个文件，不是目录：' + raw, 'err'); return; }
  S.dirs.push(chk.path || raw);
  $('#dir-input').value = '';
  dirFeedback(chk.files
    ? `已添加，目录内 ${num(chk.files)} 个音频文件${chk.subdirs ? `、${chk.subdirs} 个子目录` : ''}`
    : '已添加，但目录内没有直接的音频文件（子目录会在扫描时递归处理）', chk.files ? 'ok' : 'warn');
  renderDirs();
  persistDirs();
}

function renderScanTiles(st) {
  if (!st) return;
  $('#t-files').textContent = num(st.files);
  $('#t-flac').textContent = num(st.flac);
  $('#t-ncm').textContent = num(st.ncm);
  $('#t-lrc').textContent = num(st.lrc);
  $('#t-dup').textContent = num(st.dups);
}

function renderFileTable() {
  const q = ($('#file-q').value || '').toLowerCase();
  let list = S.tracks;
  if (q) {
    list = list.filter(t => (t.name + ' ' + t.title + ' ' + (t.artists || []).join(' ') + ' ' + t.dir)
      .toLowerCase().includes(q));
  }
  $('#file-sum').textContent = S.tracks.length
    ? `共 ${num(S.tracks.length)} 个文件${q ? ` · 命中 ${num(list.length)}` : ''}${list.length > 300 ? ' · 显示前 300 条' : ''}`
    : '尚未扫描';
  const srcLabel = { ncm: 'NCM 元数据', tag: '音频标签', filename: '文件名' };
  const slice = list.slice(0, 300);
  $('#file-tbody').innerHTML = slice.map((t, i) => {
    const base = t.dir.split(/[\\/]/).filter(Boolean).pop() || t.dir;
    const isRoot = S.dirs.some(d => d.toLowerCase() === t.dir.toLowerCase());
    const isVip = /vipsongs/i.test(t.dir);
    return `<tr>
      <td class="mono sub">${i + 1}</td>
      <td title="${esc(t.name)}"><span class="title">${esc(t.name)}</span></td>
      <td title="${esc(t.title)}">${esc(t.title)}</td>
      <td title="${esc((t.artists || []).join(', '))}">${esc((t.artists || []).join(', ')) || '<span class="sub">—</span>'}</td>
      <td>${isVip ? '<span class="pill vip"><i></i>VIP 目录</span>'
        : `<span class="sub dircell"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-folder"/></svg>${isRoot ? '主目录' : esc(base)}</span>`}</td>
      <td><span class="pill">${srcLabel[t.src] || (t.kind === 'ncm' ? 'NCM 元数据' : '文件名')}</span></td>
    </tr>`;
  }).join('') || '<tr><td colspan="6" class="sub" style="padding:22px;text-align:center">没有匹配的文件</td></tr>';
}

async function browseDir() {
  const res = await pickPaths('folder');
  const p = (res.paths || [])[0];
  if (!p) return;                     // 用户取消
  $('#dir-input').value = p;
  await addDirFromInput();
}

async function scanLibrary() {
  if (!S.dirs.length) { toast('先添加音乐目录', 'warn'); return; }
  const btn = $('#btn-scan');
  if (btn.disabled) return;
  btn.disabled = true; btn.classList.add('loading'); btn.textContent = '扫描中…';
  try {
    const res = await api('/api/library/scan', {
      dirs: S.dirs, include_ncm: $('#include-ncm').checked,
    });
    if (!res.ok) throw new Error(res.error || '扫描失败');
    S.tracks = res.tracks || [];
    resetResults(); renderDirs();
    renderScanTiles(res.stats);
    renderFileTable();
    renderSteps();
    toast(`扫描完成：${num(res.stats.files)} 个文件`, 'ok');
    if (S.playlist && S.tracks.length) { setStep(3); await doMatch(); }
  } catch (e) {
    toast(e.message, 'err', 6000);
  } finally {
    btn.disabled = false; btn.classList.remove('loading');
    btn.innerHTML = '<svg class="ico ico-sm" aria-hidden="true"><use href="#i-refresh"/></svg> 重新扫描';
  }
}

/* ───────────── 步骤 3：匹配 ───────────── */
function matchRowsForView() {
  let rows = S.rows;
  if (S.filter === 'extra') rows = S.extra.map(file => ({extra:true, file, status:'extra'}));
  else if (S.filter === 'matched') rows = rows.filter(r => ['matched','pinned'].includes(r.status));
  else if (S.filter === 'missing') rows = rows.filter(r => ['missing','dupe'].includes(r.status));
  else if (S.filter !== 'all') rows = rows.filter(r => r.status === S.filter);
  if (!S.q) return rows;
  const words = S.q.toLowerCase().split(/\s+/);
  return rows.filter(({entry, file, i}) => {
    const text = [i, entry?.title, ...(entry?.artists || []), file?.title,
      ...(file?.artists || []), file?.name, file?.path].join(' ').toLowerCase();
    return words.every(w => text.includes(w));
  });
}

function statusPill(r) {
  const map = {
    matched: '<span class="pill ok"><i></i>已匹配</span>',
    pinned: '<span class="pill info"><i></i>手动指定</span>',
    weak: '<span class="pill warn"><i></i>待确认</span>',
    missing: '<span class="pill bad"><i></i>缺失</span>',
    dupe: '<span class="pill warn"><i></i>重复条目</span>',
    ignored: '<span class="pill"><i></i>已忽略</span>',
    extra: '<span class="pill info"><i></i>未使用</span>',
  };
  return map[r.status] || '<span class="pill">—</span>';
}

function renderMatch() {
  const tbody = $('#match-tbody');
  tbody.closest('.table-wrap').scrollTop = 0;
  if (!S.stats) {
    $$('#match-tiles b').forEach(b => b.textContent = '0');
    tbody.innerHTML = `<tr><td colspan="7"><div class="empty" style="border:0;background:none;padding:36px">
      <b>还没有匹配结果</b><span>先读取歌单、扫描曲库，再点「重新匹配」。</span></div></td></tr>`;
    $('#match-pager').innerHTML = '';
    return;
  }
  $('#m-matched').textContent = num(S.stats.matched);
  $('#m-weak').textContent = num(S.stats.weak);
  $('#m-missing').textContent = num(S.stats.missing);
  $('#m-extra').textContent = num(S.stats.extra);

  const rows = matchRowsForView();
  const totalPages = Math.max(1, Math.ceil(rows.length / S.pageSize));
  if (S.page >= totalPages) S.page = totalPages - 1;
  const slice = rows.slice(S.page * S.pageSize, (S.page + 1) * S.pageSize);

  tbody.innerHTML = slice.map(r => {
    if (r.extra) {
      const f = r.file;
      return `<tr>
        <td class="mono sub">—</td>
        <td class="title">${esc(f.title)}</td>
        <td>${esc((f.artists || []).join(', ')) || '<span class="sub">—</span>'}</td>
        <td><span class="title">${esc(f.name)}</span><div class="sub mono">${esc(f.dir)}</div></td>
        <td class="sub">—</td>
        <td>${statusPill(r)}</td>
        <td></td></tr>`;
    }
    const cls = r.status === 'weak' ? 'row-weak' : (r.status === 'missing' ? 'row-missing' : '');
    const sc = pct(r.score);
    const scCls = sc >= 86 ? 's2' : sc >= 62 ? 's1' : 's0';
    const fileCell = r.file
      ? `<span class="title" title="${esc(r.file.path)}">${esc(r.file.name)}</span>
         <div class="sub mono" title="${esc(r.file.dir)}">${esc(r.file.dir)}${r.file.kind === 'ncm' ? ' · NCM 未解密' : ''}</div>`
      : `<span class="sub">${r.status === 'missing' ? '本地没有找到' : (r.note || '未绑定')}</span>`;
    const scoreCell = r.uid
      ? `<span class="score ${scCls}">${sc}%</span><div class="bar-mini ${scCls}" style="color:var(--${sc >= 86 ? 'ok' : sc >= 62 ? 'warn' : 'bad'})"><i style="width:${sc}%"></i></div>`
      : '<span class="sub">—</span>';
    return `<tr class="${cls}" data-i="${r.i}">
      <td class="mono">${r.i}</td>
      <td class="title" title="${esc(r.entry.title)}">${esc(r.entry.title)}${r.entry.removed ? ' <span class="sub">(已下架)</span>' : ''}</td>
      <td>${esc((r.entry.artists || []).join(', ')) || '<span class="sub">—</span>'}</td>
      <td>${fileCell}</td>
      <td>${scoreCell}</td>
      <td>${statusPill(r)}</td>
      <td><button class="link-btn" data-bind="${r.i}">改绑</button></td>
    </tr>`;
  }).join('') || `<tr><td colspan="7" class="sub" style="padding:24px;text-align:center">没有符合条件的曲目　<button class="link-btn" id="clear-match">清除筛选</button></td></tr>`;

  if ($('#clear-match')) $('#clear-match').onclick = () => {
    S.q = $('#match-q').value = '';
    $('#match-filter [data-f=all]').click();
  };
  $$('#match-tbody [data-bind]').forEach(b => b.onclick = () => openBind(+b.dataset.bind));

  $('#match-pager').innerHTML = rows.length
    ? `<span>共 ${num(rows.length)} 行 · 第 ${S.page + 1}/${totalPages} 页</span>
       <button ${S.page === 0 ? 'disabled' : ''} data-pg="prev"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-chevron-left"/></svg>上一页</button>
       <button ${S.page >= totalPages - 1 ? 'disabled' : ''} data-pg="next">下一页<svg class="ico ico-xs" aria-hidden="true"><use href="#i-chevron-right"/></svg></button>`
    : '';
  $$('#match-pager [data-pg]').forEach(b => b.onclick = () => {
    S.page += b.dataset.pg === 'next' ? 1 : -1; renderMatch();
  });
}

async function doMatch() {
  if (!S.playlist) { toast('先读取歌单', 'warn'); setStep(1); return; }
  if (!S.tracks.length) { toast('先扫描曲库', 'warn'); setStep(2); return; }
  const btn = $('#btn-rematch');
  if (btn.disabled) return;
  btn.disabled = true; btn.classList.add('loading');
  try {
    const res = await api('/api/match', { manual: S.manual });
    if (!res.ok) throw new Error(res.error || '匹配失败');
    S.rows = res.rows; S.stats = res.stats; S.extra = res.extra || [];
    planVersion++; S.plan = null; S.page = 0;
    renderMatch(); renderSteps(); renderPlan();
    toast(`匹配完成：${S.stats.matched} 首命中`, 'ok');
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    btn.disabled = false; btn.classList.remove('loading');
    btn.innerHTML = '<svg class="ico ico-sm" aria-hidden="true"><use href="#i-refresh"/></svg> 重新匹配';
  }
}

function openBind(i) {
  const row = S.rows.find(r => r.i === i);
  if (!row) return;
  const cands = (row.candidates || []).map(c => {
    const f = findTrack(c.uid);
    return f ? `<div class="cand" data-uid="${c.uid}">
      <span class="nm">${esc(f.name)}<div class="sub mono" style="font-size:11px">${esc(f.dir)}</div></span>
      <span class="sc">${pct(c.score)}%</span></div>` : '';
  }).join('');
  const body = `
    <div style="margin-bottom:10px">
      <b>${esc(row.entry.title)}</b>
      <span class="sub"> · ${esc((row.entry.artists || []).join(', ') || '未知艺人')}</span>
    </div>
    ${row.file ? `<div class="hint" style="margin-bottom:10px">当前绑定：${esc(row.file.name)}</div>` : ''}
    ${cands || '<div class="hint">没有其他候选文件</div>'}
    <div style="margin-top:12px" class="hint">忽略后此曲目不会参与整理，可随时恢复自动匹配。</div>`;
  showModal('更改绑定的本地文件', body, [
    { label: '恢复自动匹配', cls: 'btn quiet', onClick: () => setPin(i, undefined) },
    { label: '忽略此曲', cls: 'btn quiet', onClick: () => setPin(i, null) },
    { label: '取消', cls: 'btn quiet', onClick: closeModal },
  ]);
  $$('#modal-body .cand').forEach(el => el.onclick = () => setPin(i, el.dataset.uid));
}

function findTrack(uid) {
  return S.tracks.find(t => t.uid === uid) || null;
}

async function setPin(i, uid) {
  if (uid === undefined) delete S.manual[i]; else S.manual[i] = uid;
  closeModal();
  await doMatch();
}

/* ───────────── 步骤 4：方案 ───────────── */
function renderTplChips(presets) {
  const box = $('#tpl-chips');
  box.innerHTML = (presets || []).map(p =>
    `<button class="chip" data-tpl="${esc(p.tpl)}">${esc(p.label)}</button>`).join('');
  $$('#tpl-chips .chip').forEach(c => c.onclick = () => {
    $('#tpl').value = c.dataset.tpl;
    $$('#tpl-chips .chip').forEach(x => x.classList.remove('on'));
    c.classList.add('on');
    optionsChanged();
  });
}

let previewTimer, revision = 0;
function previewName() {
  const id = ++revision;
  clearTimeout(previewTimer);
  const template = $('#tpl').value.trim();
  const out = $('#name-preview');
  $('#overwrite-risk').classList.toggle('hidden', $('#conflict').value !== 'overwrite');
  $$('#tpl-chips .chip').forEach(c => c.classList.toggle('on', c.dataset.tpl === template));
  previewTimer = setTimeout(async () => {
    try {
      const r = await api('/api/name-preview', {template, pad: +$('#pad').value});
      if (id !== revision) return;
      out.textContent = r.ok ? (r.sample ? '示例 · ' : '首个匹配 · ') + r.name : '预览失败';
      out.title = out.textContent;
    } catch {
      if (id === revision) out.textContent = '预览服务未连接';
    }
  }, 140);
}

let planVersion = 0;
function optionsChanged() {
  planVersion++;
  previewName();
  if (S.plan) {
    S.plan = null;
    renderPlan(); renderSteps();
    $('#plan-sum').textContent = '规则已更改，请重新生成预览';
  }
}

async function buildPlan() {
  if ($('#btn-plan').disabled) return;
  const version = ++planVersion;
  if (!S.rows.length) { toast('还没有匹配结果', 'warn'); return; }
  const body = {
    template: $('#tpl').value.trim() || '{idx}. {orig}',
    pad: +$('#pad').value,
    target_mode: $$('input[name=tmode]').find(x => x.checked)?.value || 'gather',
    target_dir: $('#target-dir').value.trim(),
    conflict: $('#conflict').value,
    rename_lrc: $('#rename-lrc').checked,
  };
  $('#btn-plan').disabled = true;
  $('#btn-apply').disabled = true;
  S.plan = null;
  renderPlan(); renderSteps();
  let res;
  try {
    res = await api('/api/plan', body);
  } catch {
    toast('生成预览失败，请检查本地服务', 'err'); return;
  } finally {
    $('#btn-plan').disabled = false;
  }
  if (!res.ok) { toast(res.error || '生成失败', 'err'); return; }
  if (version !== planVersion) return;
  S.plan = res.plan;
  S.selected = new Set(S.plan.items.filter(it => ['move', 'rename', 'copy'].includes(it.action)).map(it => it.key));
  renderPlan(); renderSteps();
  toast(`已生成方案：${S.plan.warn.planned} 个动作`, 'ok');
}

function renderPlan() {
  const p = S.plan;
  const btn = $('#btn-apply');
  const all = $('#plan-all');
  all.checked = all.indeterminate = false;
  all.disabled = true;
  btn.textContent = '执行整理';
  if (!p) {
    $('#plan-tbody').innerHTML = `<tr><td colspan="6"><div class="empty" style="border:0;background:none;padding:36px">
      <b>还没有方案</b><span>调好命名模板后点右上角「生成预览」，会列出每首歌的新文件名。</span></div></td></tr>`;
    $('#plan-sum').textContent = '尚未生成';
    $('#plan-warn').classList.add('hidden');
    btn.disabled = true;
    return;
  }
  const items = p.items;
  $('#plan-sum').textContent = `${p.warn.planned} 个动作 · 序号 ${p.warn.pad} 位 · ` +
    (p.mode === 'copy' ? '复制副本' : p.mode === 'gather' ? '归并到主目录' : '原地改名');

  const w = [];
  if (p.warn.conflicts) w.push(`${p.warn.conflicts} 个目标重名，已自动加 (2) 后缀`);
  if (p.warn.overwrite) w.push(`${p.warn.overwrite} 个文件将被覆盖`);
  if (p.warn.skip) w.push(`${p.warn.skip} 个因重名跳过`);
  if (p.warn.same) w.push(`${p.warn.same} 个已在目标位置`);
  const strip = $('#plan-warn');
  strip.classList.toggle('hidden', !w.length);
  strip.innerHTML = w.map(x => `<span>· ${esc(x)}</span>`).join('');

  const actLabel = { move: '移动', rename: '改名', copy: '复制', skip: '跳过', same: '不变' };
  const actCls = { move: 'info', rename: 'info', copy: 'ok', skip: 'warn', same: '' };
  $('#plan-tbody').innerHTML = items.map(it => {
    const checked = S.selected.has(it.key) ? 'checked' : '';
    const disabled = ['move', 'rename', 'copy'].includes(it.action) ? '' : 'disabled';
    return `<tr data-key="${it.key}">
      <td class="w-chk"><input type="checkbox" ${checked} ${disabled} aria-label="选择第 ${it.i} 首" data-sel="${it.key}"></td>
      <td class="mono">${it.i}</td>
      <td title="${esc(it.src)}"><span class="old">${esc(it.src_name)}</span></td>
      <td class="arrow"><svg class="ico ico-sm" aria-hidden="true"><use href="#i-arrow-right"/></svg></td>
      <td title="${esc(it.dst)}"><span class="new">${esc(it.dst_name)}</span>
        ${it.note ? `<div class="sub" style="font-size:11px">${esc(it.note)}</div>` : ''}</td>
      <td><span class="pill ${actCls[it.action] || ''}"><i></i>${actLabel[it.action] || it.action}</span></td>
    </tr>`;
  }).join('');

  const boxes = $$('#plan-tbody [data-sel]:enabled');
  function syncSelection() {
    const size = S.selected.size;
    all.disabled = !boxes.length;
    all.checked = size > 0 && size === boxes.length;
    all.indeterminate = size > 0 && size < boxes.length;
    btn.disabled = !size;
    btn.textContent = '执行整理 (' + size + ')';
  }
  all.onchange = () => {
    boxes.forEach(cb => cb.checked = all.checked);
    S.selected = new Set(boxes.filter(cb => cb.checked).map(cb => cb.dataset.sel));
    syncSelection();
  };
  boxes.forEach(cb => cb.onchange = () => {
    if (cb.checked) S.selected.add(cb.dataset.sel); else S.selected.delete(cb.dataset.sel);
    syncSelection();
  });
  syncSelection();
}

async function applyPlan() {
  if (!S.plan || !S.selected.size) return;
  const keys = Array.from(S.selected);
  const mode = S.plan.mode;
  const text = mode === 'copy'
    ? `将复制 ${keys.length} 个文件到目标目录，原文件保留。`
    : `将移动/改名 ${keys.length} 个文件，操作会写入日志，可整批撤销。`;
  const warning = S.plan.warn.overwrite ? '<p class="risk">已选择覆盖策略，被替换的文件无法通过撤销恢复。</p>' : '';
  showModal('确认执行', `${warning}<p style="margin:0 0 8px">${esc(text)}</p>
      <p class="hint" style="margin:0">${mode === 'gather' ? 'VIP 目录里的歌会被搬出来，与普通歌曲放到同一目录。' : ''}</p>`,
    [{ label: '取消', cls: 'btn quiet', onClick: closeModal },
     { label: '执行', cls: 'btn primary', onClick: () => { closeModal(); runApply(keys); } }]);
}

async function runApply(keys) {
  const res = await api('/api/apply', { keys });
  if (!res.ok) { toast(res.error || '执行失败', 'err'); return; }
  startPolling(() => {
    const r = S.lastJobResult;
    if (r && !r.error) {
      toast(`执行完成：${r.count} 个文件操作`, r.errors && r.errors.length ? 'warn' : 'ok', 6000);
      S.plan = null; S.rows = []; S.stats = null;
      renderPlan(); renderMatch(); renderSteps();
      scanLibrary();
      renderJournals();
    }
  });
}

/* ───────────── 任务轮询 ───────────── */
function startPolling(onDone) {
  S.jobSince = 0;
  S.pollDone = onDone;
  $('#job-progress').classList.remove('hidden');
  $('#job-dot').className = 'sdot run';
  if (S.polling) clearInterval(S.polling);
  S.polling = setInterval(tickJob, 420);
  tickJob();
}

async function tickJob() {
  const r = await fetch(`/api/job?since=${S.jobSince}`).then(x => x.json()).catch(() => null);
  if (!r) return;
  (r.logs || []).forEach(l => {
    S.logs.push(l);
    appendLog(l);
  });
  S.jobSince = r.log_count || S.jobSince + (r.logs || []).length;

  if (r.total) {
    const p = Math.min(100, Math.round(r.done / r.total * 100));
    $('#job-bar').style.width = p + '%';
    $('#job-text').textContent = `${labelOf(r.kind)} ${r.done}/${r.total} · ${r.label || ''}`;
  } else if (r.running) {
    $('#job-text').textContent = labelOf(r.kind) + '…';
  }

  if (r.running) {
    $('#job-dot').className = 'sdot run';
    return;
  }
  clearInterval(S.polling); S.polling = null;
  $('#job-dot').className = 'sdot ' + (r.result && r.result.error ? 'err' : 'ok');
  $('#job-text').textContent = r.result && r.result.error
    ? '失败：' + r.result.error
    : `${labelOf(r.kind)}完成，用时 ${r.elapsed}s`;
  setTimeout(() => { $('#job-progress').classList.add('hidden'); }, 1400);
  S.lastJobResult = r.result;
  const cb = S.pollDone; S.pollDone = null;
  if (cb) cb(r.result);
  const dp = $('#dec-progress');
  if (r.kind === 'decrypt') {
    dp.classList.remove('hidden');
    $('#dec-bar').style.width = '100%';
    const res = r.result || {};
    $('#dec-label').textContent = `成功 ${res.ok || 0} · 失败 ${res.fail || 0}`;
  }
}

function labelOf(kind) {
  return { scan: '扫描曲库', match: '匹配', apply: '整理', decrypt: '解密' }[kind] || '任务';
}

function appendLog(l) {
  const body = $('#log-body');
  const d = document.createElement('div');
  d.className = 'l-' + (l.l || 'info');
  d.innerHTML = `<span class="t">${esc(l.t)}</span>${esc(l.m)}`;
  body.appendChild(d);
  body.scrollTop = body.scrollHeight;
}

/* ───────────── 解密 ───────────── */
function renderDecryptList() {
  const box = $('#decrypt-list');
  box.innerHTML = S.decryptFiles.map((p, i) => `
    <div class="file-item">
      <svg class="ico ico-sm" aria-hidden="true"><use href="#i-lock"/></svg>
      <span class="nm">${esc(p)}</span>
      <button class="icon-btn" data-del="${i}"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-x"/></svg></button>
    </div>`).join('');
  $$('#decrypt-list [data-del]').forEach(b => b.onclick = () => {
    S.decryptFiles.splice(+b.dataset.del, 1); renderDecryptList();
  });
}

async function addDecryptFiles() {
  const res = await pickPaths('files');
  (res.paths || []).forEach(p => {
    if (!S.decryptFiles.includes(p)) S.decryptFiles.push(p);
  });
  renderDecryptList();
}

async function runDecrypt() {
  if (!S.decryptFiles.length) { toast('先添加 .ncm 文件或目录', 'warn'); return; }
  const res = await api('/api/decrypt', {
    paths: S.decryptFiles,
    outdir: $('#decrypt-out').value.trim(),
    threads: +$('#threads').value,
    delete_src: $('#delete-src').checked,
  });
  if (!res.ok) { toast(res.error || '启动失败', 'err'); return; }
  $('#dec-progress').classList.remove('hidden');
  $('#dec-bar').style.width = '0%';
  startPolling(() => {
    const r = S.lastJobResult || {};
    toast(`解密完成：成功 ${r.ok || 0}，失败 ${r.fail || 0}`, r.fail ? 'warn' : 'ok', 6000);
    renderDecryptResults(r.outputs || []);
    S.decryptFiles = [];
    renderDecryptList();
  });
}

function renderDecryptResults(items) {
  if (!items || !items.length) return;
  $('#dec-sum').textContent = `成功 ${items.length} 个，最近一次解密`;
  $('#dec-tbody').innerHTML = items.map(it => `
    <tr>
      <td title="${esc(it.path)}"><span class="title">${esc(it.path.split(/[\\/]/).pop())}</span></td>
      <td><span class="pill ${it.fmt === 'flac' ? 'ok' : ''}">${esc((it.fmt || '').toUpperCase())}</span></td>
      <td class="mono">${((it.size || 0) / 1048576).toFixed(1)} MB</td>
      <td><button class="link-btn" data-reveal="${esc(it.path)}"><svg class="ico ico-xs" aria-hidden="true"><use href="#i-open"/></svg>打开</button></td>
    </tr>`).join('');
  $$('#dec-tbody [data-reveal]').forEach(b => b.onclick = async () => {
    const p = b.dataset.reveal.replace(/[^\\/]*$/, '');
    await api('/api/open', { path: p });
  });
}

/* ───────────── 日志 / 设置 ───────────── */
async function renderJournals() {
  const r = await fetch('/api/journals').then(x => x.json()).catch(() => ({ items: [] }));
  const items = r.items || [];
  $('#journal-tbody').innerHTML = items.length ? items.map(j => `
    <tr>
      <td class="mono">${esc(j.created)}</td>
      <td class="mono">${j.count}</td>
      <td>${j.undone ? '<span class="pill"><i></i>已撤销</span>' : '<span class="pill ok"><i></i>已生效</span>'}</td>
      <td>${j.undone ? '' : `<button class="link-btn" data-undo="${esc(j.file)}">撤销</button>`}</td>
    </tr>`).join('') : '<tr><td colspan="4" class="sub" style="padding:20px;text-align:center">还没有整理记录</td></tr>';
  $$('#journal-tbody [data-undo]').forEach(b => b.onclick = () => undoJournal(b.dataset.undo));
}

async function undoJournal(file) {
  const res = await api('/api/undo', { file });
  if (!res.ok) { toast(res.error || '撤销失败', 'err'); return; }
  const r = res.result || {};
  toast(`已回滚 ${r.count} 个动作${r.errors.length ? `，${r.errors.length} 个失败` : ''}`,
    r.errors.length ? 'warn' : 'ok', 6000);
  renderJournals();
  if (S.dirs.length) scanLibrary();
}

async function undoLast() {
  const r = await fetch('/api/journals').then(x => x.json()).catch(() => ({ items: [] }));
  const last = (r.items || []).find(j => !j.undone);
  if (!last) { toast('没有可撤销的记录', 'warn'); return; }
  showModal('撤销上次整理', `<p style="margin:0">将按日志 <code>${esc(last.file)}</code> 把 ${last.count} 个文件操作反向执行。</p>
    <p class="hint" style="margin-top:8px">只回滚文件名和位置，不会删除任何文件。</p>`,
    [{ label: '取消', cls: 'btn quiet', onClick: closeModal },
     { label: '撤销', cls: 'btn primary', onClick: () => { closeModal(); undoJournal(last.file); } }]);
}

/* ───────────── 弹窗 ───────────── */
function showModal(title, bodyHTML, buttons) {
  $('#modal-title').textContent = title;
  $('#modal-body').innerHTML = bodyHTML;
  const foot = $('#modal-foot');
  foot.innerHTML = '';
  (buttons || []).forEach(b => {
    const el = document.createElement('button');
    el.className = b.cls || 'btn';
    el.textContent = b.label;
    el.onclick = b.onClick;
    foot.appendChild(el);
  });
  modalOrigin = document.activeElement;
  $('#modal').classList.remove('hidden');
  $('#modal-x').focus();
}
let modalOrigin;
function closeModal() {
  $('#modal').classList.add('hidden');
  modalOrigin?.focus();
}

/* ───────────── 初始化 ───────────── */
async function boot() {
  const b = await fetch('/api/bootstrap').then(x => x.json());
  S.settings = b.settings || {};
  S.dirs = (S.settings.dirs || []).slice();
  S.playlist = b.playlist;
  S.tracks = b.tracks || [];
  S.rows = b.rows || [];
  S.stats = b.stats || null;
  if (b.scan) renderScanTiles(b.scan.stats);
  S.extra = b.extra || [];
  S.manual = b.manual || {};
  S.plan = b.plan;
  if (S.plan) {
    S.selected = new Set(S.plan.items.filter(it => ['move', 'rename', 'copy'].includes(it.action)).map(it => it.key));
  }
  renderTplChips(b.presets);
  $('#tpl').value = S.settings.template || '{idx}. {orig}';
  $('#pad').value = String(S.settings.pad || 0);
  $('#conflict').value = S.settings.conflict || 'suffix';
  $('#rename-lrc').checked = S.settings.rename_lrc !== false;
  $('#include-ncm').checked = S.settings.include_ncm !== false;
  const mode = S.settings.target_mode || 'gather';
  const radio = $(`input[name=tmode][value="${mode}"]`);
  if (radio) radio.checked = true;
  $('#target-dir').value = S.settings.target_dir || '';
  $('#threads').value = S.settings.decrypt_threads || 4;
  $('#threads-out').value = $('#threads').value;
  $('#delete-src').checked = !!S.settings.delete_src_after_decrypt;
  $('#set-cookie').value = S.settings.cookie || '';
  $('#set-proxy').value = S.settings.proxy || '';
  $('#set-dirs').value = (S.settings.dirs || []).join(';');
  $('#about-data').textContent = (b.paths && b.paths.data) || '—';
  $('#about-ver').textContent = 'v' + (b.version || '1.0.3');
  $('#app-ver').textContent = 'v' + (b.version || '1.0.3');

  if (S.playlist) {
    if (S.playlist.source !== 'manual') {
      $('#link').value = `https://music.163.com/playlist?id=${S.playlist.id}`;
    } else {
      $('#manual-text').value = S.playlist.tracks.map(t => t.manual || t.title).join('\n');
    }
    renderPlaylist();
  } else {
    renderPlaylist();
  }
  renderDirs();
  renderFileTable();
  renderMatch();
  renderPlan();
  renderSteps();

  if (!b.scan && S.dirs.length) {
    // 上次的曲库记录在服务端已清空，提示重新扫描
    $('#s2-sub').textContent = '需要重新扫描';
  }
  if (S.rows.length) setStep(3, true);
  else if (S.playlist) setStep(2, true);
  else setStep(1, true);
  $('#target-dir').disabled = ($$('input[name=tmode]').find(x => x.checked)?.value || 'gather') !== 'gather';
  setView('work', true);
}

function bindUI() {
  $('#open-about').onclick = () => setView('about');
  let copiedTimer;
  $('#copy-qq').onclick = async e => {
    const button = e.currentTarget;
    const number = $('#author-qq');
    try {
      await navigator.clipboard.writeText(number.textContent);
      button.textContent = '已复制';
      clearTimeout(copiedTimer);
      copiedTimer = setTimeout(() => button.textContent = '复制 QQ 号', 1800);
    } catch {
      const range = document.createRange();
      range.selectNodeContents(number);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      toast('已选中 QQ 号，请按 Ctrl+C 复制', 'info');
    }
  };
  $$('.tab').forEach(t => t.onclick = () => setView(t.dataset.view));
  $$('.step').forEach(el => el.onclick = () => setStep(+el.dataset.step));

  $('#btn-fetch').onclick = fetchPlaylist;
  $('#link').onkeydown = e => { if (e.key === 'Enter') fetchPlaylist(); };
  $('#toggle-manual').onclick = $('#paste-list').onclick = () => {
    const hidden = $('#manual-box').classList.toggle('hidden');
    $('#toggle-manual').textContent = hidden ? '粘贴歌曲列表' : '收起歌曲列表';
    $('#paste-list').classList.toggle('hidden', !hidden);
    $(hidden ? '#link' : '#manual-text').focus();
  };
  $('#include-ncm').onchange = () => resetResults(true);
  $('#panel-4 .opt-grid').addEventListener('input', optionsChanged);
  $$('.step, .tokens code').forEach(el => {
    el.tabIndex = 0;
    el.setAttribute('role','button');
    el.onkeydown = e => {
      if (['Enter',' '].includes(e.key)) { e.preventDefault(); el.click(); }
    };
  });
  document.addEventListener('keydown', e => {
    if (e.isComposing) return;
    if (!$('#modal').classList.contains('hidden')) {
      if (e.key === 'Escape') closeModal();
      return;
    }
    if (S.view !== 'work') return;
    if (e.ctrlKey && e.key.toLowerCase() === 'f' && [2,3].includes(S.step)) {
      e.preventDefault();
      const field = $(S.step === 2 ? '#file-q' : '#match-q');
      field.focus(); field.select();
    }
  });
  $('#btn-manual').onclick = fetchManual;
  $('#btn-refetch').onclick = fetchPlaylist;
  $('#manual-text').onkeydown = e => {
    if (e.ctrlKey && e.key === 'Enter' && !e.isComposing) {
      e.preventDefault(); fetchManual();
    }
  };

  $('#btn-add-dir').onclick = addDirFromInput;
  $('#btn-browse-dir').onclick = browseDir;
  $('#dir-input').onkeydown = e => { if (e.key === 'Enter') addDirFromInput(); };
  $('#btn-set-dirs-browse').onclick = async () => {
    const res = await pickPaths('folder');
    const p = (res.paths || [])[0];
    if (!p) return;
    const cur = $('#set-dirs').value.trim();
    $('#set-dirs').value = cur ? cur.replace(/;?$/, ';') + p : p;
  };
  $('#btn-scan').onclick = scanLibrary;
  $('#btn-rematch').onclick = doMatch;
  $('#toggle-options').onclick = e => {
    const folded = $('#options').classList.toggle('hidden');
    e.currentTarget.textContent = folded ? '展开规则' : '收起规则';
    e.currentTarget.setAttribute('aria-expanded', String(!folded));
    $('#panel-4').scrollTop = 0;
  };
  $('#btn-plan').onclick = buildPlan;
  $('#btn-apply').onclick = applyPlan;
  $('#btn-next').onclick = async () => {
    if (S.step === 1) { fetchPlaylist(); }
    else if (S.step === 2) {
      if (!S.playlist) { setStep(1); toast('先导入歌单', 'warn'); return; }
      if (!$('#btn-scan').disabled) await scanLibrary();
    }
    else if (S.step === 3) { setStep(4); buildPlan(); }
  };
  $('#btn-undo').onclick = undoLast;

  $('#btn-target-dir').onclick = async () => {
    const res = await pickPaths('folder');
    if (res.paths?.[0]) { $('#target-dir').value = res.paths[0]; optionsChanged(); }
  };

  $$('#match-filter button').forEach(b => b.onclick = () => {
    $$('#match-filter button').forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    S.filter = b.dataset.f; S.page = 0; renderMatch();
  });
  $('#match-q').oninput = e => { S.q = e.target.value.trim(); S.page = 0; renderMatch(); };
  $('#file-q').oninput = () => renderFileTable();

  $$('input[name=tmode]').forEach(r => r.onchange = () => {
    $('#target-dir').disabled = r.value !== 'gather' || !r.checked;
  });

  $$('.tokens code').forEach(c => c.onclick = () => {
    const input = $('#tpl');
    input.setRangeText(c.textContent, input.selectionStart, input.selectionEnd, 'end');
    input.focus();
    optionsChanged();
  });

  $('#btn-log').onclick = () => $('#log-drawer').classList.toggle('open');
  $('#log-close').onclick = () => $('#log-drawer').classList.remove('open');
  $('#modal-x').onclick = closeModal;

  $('#drop').onclick = addDecryptFiles;
  ['dragenter', 'dragover'].forEach(ev => $('#drop').addEventListener(ev, e => {
    e.preventDefault(); $('#drop').classList.add('over');
  }));
  ['dragleave', 'drop'].forEach(ev => $('#drop').addEventListener(ev, e => {
    e.preventDefault(); $('#drop').classList.remove('over');
  }));
  $('#drop').addEventListener('drop', async e => {
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length) {
      toast('浏览器拖拽拿不到真实路径，已打开文件选择框，请从那里选', 'warn', 5000);
      addDecryptFiles();
    }
  });
  $('#btn-decrypt').onclick = runDecrypt;
  $('#btn-decrypt-dir').onclick = async () => {
    const res = await pickPaths('folder');
    if ((res.paths || [])[0]) $('#decrypt-out').value = res.paths[0];
  };
  $('#threads').oninput = e => $('#threads-out').value = e.target.value;

  $('#btn-save-settings').onclick = async () => {
    const settings = {
      cookie: $('#set-cookie').value.trim(),
      proxy: $('#set-proxy').value.trim(),
      dirs: $('#set-dirs').value.split(';').map(s => s.trim()).filter(Boolean),
      template: $('#tpl').value,
      pad: +$('#pad').value,
      target_mode: $$('input[name=tmode]').find(x => x.checked)?.value,
      target_dir: $('#target-dir').value.trim(),
      conflict: $('#conflict').value,
      rename_lrc: $('#rename-lrc').checked,
      include_ncm: $('#include-ncm').checked,
      decrypt_threads: +$('#threads').value,
      delete_src_after_decrypt: $('#delete-src').checked,
    };
    const r = await api('/api/settings', { settings });
    if (r.ok) {
      S.settings = r.settings;
      if (JSON.stringify(S.dirs) !== JSON.stringify(r.settings.dirs)) resetResults(true);
      S.dirs = r.settings.dirs.slice();
      renderDirs();
      toast('设置已保存', 'ok');
    }
  };
  $('#btn-quit').onclick = async () => {
    await api('/api/quit', {});
    document.body.innerHTML = '<div style="display:grid;place-items:center;height:100vh;color:#7b8494;font:14px system-ui">程序已退出，可以关闭这个窗口。</div>';
  };
}

function applyHash() {
  const h = (location.hash || '').replace('#', '');
  if (!h) return;
  if (h.startsWith('s') && /^s[1-4]$/.test(h)) { setView('work', true); setStep(+h.slice(1), true); }
  else if (['work', 'decrypt', 'settings', 'about'].includes(h)) setView(h, true);
}

window.addEventListener('hashchange', applyHash);
window.addEventListener('DOMContentLoaded', async () => {
  bindUI();
  await boot();
  applyHash();

  // 浏览器兜底模式没有 JS 桥：选目录拿不到真实路径，提示一次，别让人以为坏了
  setTimeout(() => {
    if (window.pywebview && window.pywebview.api) return;
    if (sessionStorage.getItem('noBridgeTip')) return;
    try { sessionStorage.setItem('noBridgeTip', '1'); } catch (e) { /* 隐私模式 */ }
    toast('当前是浏览器窗口模式：选目录请直接粘贴路径；装 pywebview 或用独立版可调出系统对话框', 'warn', 9000);
  }, 1600);
});


// Browser mode keeps its own frame; only install controls for the Windows bridge.
async function initFrame() {
  const bridge = window.pywebview?.api;
  const actions = $('.window-actions');
  if (!bridge?.chrome || !actions.classList.contains('hidden')) return;
  const toggle = $('[data-window=toggle]');
  function paint(max) {
    document.body.classList.toggle('maximized', max);
    toggle.title = max ? '还原' : '最大化';
    toggle.setAttribute('aria-label', toggle.title);
    $('path', toggle).setAttribute('d', max ?
      'M2.5 5.5h8v8h-8z M5.5 5.5v-3h8v8h-3' : 'M2.5 2.5h11v11h-11z');
  }
  const state = await bridge.chrome('state');
  if (state == null || !actions.classList.contains('hidden')) return;
  actions.classList.remove('hidden');
  paint(state);
  const command = async name => {
    const max = await bridge.chrome(name);
    if (name !== 'close') paint(max);
  };
  for (const button of actions.querySelectorAll('button')) {
    button.onclick = () => command(button.dataset.window);
  }
  const bar = $('.topbar');
  bar.ondblclick = e => { if (!e.target.closest('button')) command('toggle'); };
  bar.onmousedown = e => {
    if (e.button || e.target.closest('button')) return;
    e.preventDefault();
    const drag = ev => {
      if (!(ev.buttons & 1)) return stop();
      if (Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 4) return;
      stop();
      command('move');
    };
    function stop() {
      window.removeEventListener('mousemove', drag);
      window.removeEventListener('mouseup', stop);
    }
    window.addEventListener('mousemove', drag);
    window.addEventListener('mouseup', stop);
  };
  for (const side of ['left','right','top','bottom','tl','tr','bl','br']) {
    const edge = document.createElement('div');
    edge.className = 'edge ' + side;
    edge.onmousedown = e => { if (!e.button) { e.preventDefault(); command(side); } };
    document.body.append(edge);
  }
  let timer;
  window.addEventListener('resize', () => {
    clearTimeout(timer);
    timer = setTimeout(() => command('state'), 180);
  });
}
window.addEventListener('pywebviewready', initFrame);
window.addEventListener('DOMContentLoaded', initFrame);
