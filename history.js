'use strict';
(() => {
  const $ = selector => document.querySelector(selector);
  const { api, fileSize: bytes, historyKey } = Studio;
  const active = new Set(Studio.activeStates);
  const labels = {done:'已完成', failed:'失败', canceled:'已取消', queued:'排队中', running:'处理中', canceling:'停止中'};
  const pageSize = 8;
  const tabs = [...document.querySelectorAll('[data-status]')];
  let page = 1, status = 'all', revision = 0, pollTimer, searchTimer, toastTimer;
  let online = false, lastStorageRead = 0, storagePending = false, cleaning = false;
  let renderedData = '', detailJob = null, submitting = false;
  const text = (tag, value, cls) => { const node = document.createElement(tag); node.textContent = value; if (cls) node.className = cls; return node; };
  const date = seconds => Number.isFinite(Number(seconds)) ? new Date(Number(seconds) * 1000).toLocaleString('zh-CN', {year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'}) : '—';
  const category = job => job.type === 'frames' || job.options?.engine === 'export'
    ? 'frames' : job.options?.engine === 'interpolate' ? 'interpolate' : 'enhance';
  function typeName(job) {
    if (job.type === 'frames') return '旧版高帧伪装';
    const options = job.options || {};
    if (options.engine === 'export') return `原速导出 · ${options.target_fps} FPS`;
    if (options.engine === 'interpolate') return `${options.interpolation_method === 'rife' ? 'RIFE' : '标准'}补帧${options.target_fps ? ' · ' + options.target_fps + ' FPS' : ''}`;
    return options.engine === 'ai' ? 'AI 画质提升' : '标准画质提升';
  }
  const message = value => { const node = $('#statusMessage'); node.hidden = !value; node.textContent = value; };

  function toast(value) {
    const node = $('#toast');
    node.textContent = value;
    node.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove('show'), 3200);
  }

  async function refreshSpace(force) {
    if (storagePending || (!force && Date.now() - lastStorageRead < 30000)) return;
    storagePending = true;
    try {
      const storage = await api('/api/storage');
      if (!online) return;
      $('#storageUsed').textContent = bytes(storage.used);
      $('#storageFree').textContent = bytes(storage.free);
      lastStorageRead = Date.now();
    } catch {
      $('#storageUsed').textContent = $('#storageFree').textContent = '—';
    } finally { storagePending = false; }
  }

  async function refresh({ quiet = false, entrance = '' } = {}) {
    clearTimeout(pollTimer);
    clearTimeout(searchTimer);
    const request = ++revision;
    const options = { page, pageSize, status, query: $('#search').value, type: $('#typeFilter').value };
    $('#refresh').disabled = true;
    let view, failure;
    try { view = await Studio.loadPage(options); }
    catch (error) { failure = error; view = Studio.localPage(options); }
    if (request !== revision) return;
    online = !failure;
    $('#refresh').disabled = false;
    $('#cleanupBtn').disabled = !online || cleaning;
    $('#connection').classList.toggle('offline', !online);
    $('#connection span').textContent = online ? '本机服务已连接' : '浏览器本地模式';
    message(failure ? failure.message + ' 当前仅显示浏览器中的高帧记录。' : '');
    if (online) refreshSpace(!quiet);
    else {
      lastStorageRead = 0;
      $('#storageUsed').textContent = $('#storageFree').textContent = '—';
    }
    render(view, entrance);
    if (online && active.has(detailJob?.status)) updateDetail(view, request);
    if (!document.hidden) {
      const delay = view.counts.active || active.has(detailJob?.status) ? 3500 : online ? 30000 : 10000;
      pollTimer = setTimeout(() => refresh({ quiet: true }), delay);
    }
  }

  async function updateDetail(view, request) {
    const id = detailJob.id;
    try {
      const job = view.items.find(item => item.id === id) || await api('/api/jobs/' + id);
      if (request === revision && detailJob?.id === id && !submitting) detail(job);
    } catch (error) {
      if (request === revision && detailJob?.id === id && error.status === 404) {
        $('#detailDialog').close();
        toast('该任务已不存在。');
      }
    }
  }

  function button(label, fn, cls = 'row-button') { const node = text('button', label, cls); node.type = 'button'; node.onclick = fn; return node; }
  function pill(job) { const state = text('span', labels[job.status] || job.status || '未知', 'status-pill'); if (active.has(job.status)) state.classList.add('active'); else if (['failed','canceled'].includes(job.status)) state.classList.add('failed'); return state; }
  function download(job) { const a = text('a', '下载', 'row-download'); a.href = job.result.url + '?download=1'; a.setAttribute('download', ''); return a; }
  function thumbnail(job) {
    const box = text('span', '', 'thumbnail ' + category(job));
    box.setAttribute('aria-hidden', 'true');
    const symbol = { frames: 'frames', interpolate: 'motion', enhance: 'spark' }[category(job)];
    box.innerHTML = '<svg><use href="#i-' + symbol + '"/></svg>';
    if (job.result?.poster) {
      const img = new Image();
      img.alt = '';
      img.loading = 'lazy';
      img.onerror = () => img.remove();
      img.src = job.result.poster;
      box.append(img);
    }
    return box;
  }

  const rowData = new WeakMap();
  function render(view, entrance) {
    page = view.page;
    const { items, total, counts, pages } = view;
    tabs.forEach(tab => tab.querySelector('span').textContent = counts[tab.dataset.status]);
    $('#pageInfo').textContent = `共 ${total} 条 · 第 ${page} / ${pages} 页`;
    $('#prevPage').disabled = page <= 1;
    $('#nextPage').disabled = page >= pages;
    const data = JSON.stringify([items, counts.all]);
    if (renderedData === data) return;
    renderedData = data;
    const list = $('#taskList');
    const focused = list.contains(document.activeElement) ? document.activeElement : null;
    const focusId = focused?.closest('.task-row')?.dataset.id;
    // Keep unchanged thumbnails and focused actions mounted during progress updates.
    const sameOrder = items.length && items.length === list.children.length &&
      items.every((job, index) => list.children[index].dataset.id === job.id);
    if (!sameOrder) list.replaceChildren();
    if (!items.length) {
      const empty = text('div', counts.all ? '没有符合条件的任务' : '还没有处理记录', 'empty-state');
      if (counts.all) empty.append(button('清除筛选', resetFilters, 'outline-button'));
      else {
        const start = text('a', '选择视频', 'primary-button');
        start.href = '/';
        empty.append(start);
      }
      if (entrance) empty.classList.add('row-enter');
      list.append(empty);
    }
    for (const [index, job] of items.entries()) {
      const existing = sameOrder ? list.children[index] : null;
      const signature = JSON.stringify(job);
      if (existing && rowData.get(existing) === signature) continue;
      const row = text('div', '', 'task-row');
      row.dataset.id = job.id;
      if (entrance && !sameOrder) {
        row.classList.add('row-enter', entrance);
        row.style.setProperty('--row-index', index);
      }
      const main = text('div', '', 'task-row-main');
      const title = button(job.name || '未命名素材', () => detail(job), 'task-name');
      title.title = title.textContent;
      main.append(title, text('small', `${typeName(job)}${job.options?.preview ? ' · 试处理' : ''}  ·  ${date(job.created)}`));
      if (job.status === 'running') {
        const meter = document.createElement('progress');
        meter.max = 100;
        meter.value = job.progress || 0;
        meter.setAttribute('aria-label', '处理进度');
        main.append(meter);
        if (job.eta_seconds != null) main.append(text('small', `预计还需 ${job.eta_seconds} 秒，仅供参考`));
      }
      const state = pill(job);
      if (existing?.querySelector('.status-pill.active') && !active.has(job.status)) state.classList.add('settled');
      if (job.status === 'queued' && job.ahead != null) state.textContent += ` · 前方 ${job.ahead} 个`;
      if (job.status === 'running') state.textContent += ` ${Math.round(job.progress || 0)}%`;
      const actions = text('div', '', 'task-row-actions');
      if (job.result?.url && job.status === 'done') actions.append(download(job));
      actions.append(button('详情', () => detail(job)));
      row.append(thumbnail(job), main, state, actions);
      rowData.set(row, signature);
      if (existing) existing.replaceWith(row);
      else list.append(row);
      if (job.id === focusId) row.querySelector('.' + focused.className)?.focus({preventScroll:true});
    }
  }

  function detail(job) {
    const dialog = $('#detailDialog'), body = $('#detailBody'), video = $('#detailVideo'), actions = $('#detailActions');
    const sameStatus = dialog.open && detailJob?.status === job.status;
    detailJob = job;
    $('#detailTitle').textContent = job.name || '任务详情';
    body.replaceChildren();
    if (!sameStatus) actions.replaceChildren();
    const grid = text('div', '', 'detail-grid');
    const add = (key, value) => { const item = document.createElement('div'); item.append(text('small', key), text('b', String(value ?? '—'))); grid.append(item); };
    add('处理方式', typeName(job)); add('任务状态', labels[job.status] || job.status || '未知'); add('创建时间', date(job.created));
    add('处理范围', job.options?.preview ? `试处理 · ${Number(job.options.preview_start || 0).toFixed(1)} 秒起 · ${Number(job.options.clip_duration || 0).toFixed(1)} 秒` : '完整视频');
    if (job.type !== 'frames') {
      add('输出尺寸', job.result ? `${job.result.width} × ${job.result.height}` : job.width && job.height ? `${job.width} × ${job.height}` : '—');
      add('结果大小', job.result?.size ? bytes(job.result.size) : '—');
      if (job.options?.engine === 'export' && job.result) {
        add('帧数与时长', `${job.result.frame_count} 帧 · ${job.result.duration.toFixed(2)} 秒`);
        add('音轨', job.result.has_audio ? 'AAC · 48 kHz' : '无音轨');
      }
      if (category(job) === 'enhance') { add('画面风格', ({natural:'自然',vivid:'鲜明',cool:'冷调',warm:'暖调'})[job.options?.look] || '—'); add('细节锐化', Number.isFinite(job.options?.strength) ? `${Math.round(job.options.strength * 100)}%` : '—'); }
    } else add('处理信息', job.detail || '—');
    body.append(grid);
    if (job.type === 'frames') body.append(text('p', '高帧伪装仅保留处理记录。离开原工作台后，如需再次导出，请重新选择素材处理。', 'detail-note'));
    else {
      let note = job.message || '';
      if (job.status === 'queued' && job.ahead != null) note += ` · 前面还有 ${job.ahead} 个任务`;
      if (job.status === 'running') note += ` · ${job.progress || 0}%${job.eta_seconds != null ? ` · 预计剩余 ${job.eta_seconds} 秒（仅供参考）` : ''}`;
      if (note) body.append(text('p', note, 'detail-note'));
      if (!sameStatus) {
        if (job.status === 'done' && job.result?.url) {
          video.src = job.result.url;
          video.hidden = false;
          const link = download(job);
          link.className = 'primary-button';
          actions.append(link);
        }
        if (['queued','running'].includes(job.status)) {
          actions.append(button('取消任务', () => submit(job, 'cancel'), 'outline-button'));
        }
        if (['failed','canceled'].includes(job.status)) {
          actions.append(button('查看日志', () => { dialog.close(); showLogs(job); }, 'outline-button'));
          actions.append(button('使用原设置重试', () => submit(job, 'retry'), 'primary-button'));
        }
      }
    }
    if (!dialog.open) dialog.showModal();
  }

  async function submit(job, action) {
    if (submitting) return;
    submitting = true;
    $('#detailActions').querySelectorAll('button').forEach(node => node.disabled = true);
    try {
      await api(`/api/jobs/${job.id}/${action}`, {method:'POST'});
      if (detailJob?.id === job.id) $('#detailDialog').close();
      if (action === 'retry') resetFilters();
      else refresh({quiet:true});
      toast(action === 'retry' ? '已按原设置提交新任务' : '已提交取消请求');
    } catch (error) {
      if (detailJob?.id === job.id) $('#detailDialog').close();
      toast(error.message);
    } finally { submitting = false; }
  }

  async function showLogs(job) {
    $('#copyLog').textContent = '复制错误与日志';
    try {
      const result = await api(`/api/jobs/${job.id}/logs`);
      $('#logMessage').textContent = result.message;
      $('#logText').textContent = result.logs;
      $('#logDialog').showModal();
    }
    catch (e) { toast(e.message); }
  }
  $('#closeDetail').onclick = () => $('#detailDialog').close();
  $('#detailDialog').addEventListener('close', () => {
    detailJob = null;
    const video = $('#detailVideo');
    video.pause();
    video.removeAttribute('src');
    video.load();
    video.hidden = true;
  });
  $('#closeLog').onclick = () => $('#logDialog').close();
  $('#copyLog').onclick = async () => { try { await navigator.clipboard.writeText($('#logMessage').textContent + '\n\n' + $('#logText').textContent); toast('日志已复制。'); $('#logDialog').close(); } catch { $('#copyLog').textContent = '复制失败，请手动选择日志复制'; } };
  $('#cleanupBtn').onclick = async () => {
    cleaning = true;
    $('#cleanupBtn').disabled = true;
    try {
      const plan = await api('/api/storage/plan', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({days:Number($('#cleanupDays').value), include_sources:$('#cleanupSources').checked})});
      if (!plan.job_count && !plan.source_count) { toast('没有符合条件的任务或素材。'); return; }
      if (!confirm(`将永久删除 ${plan.job_count} 个已结束任务和 ${plan.source_count} 个无引用素材，预计释放 ${bytes(plan.bytes)}。确认清理？`)) return;
      const result = await api('/api/storage/cleanup', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({token:plan.token})});
      lastStorageRead = 0; await refresh({quiet:true}); toast(`已清理 ${result.deleted_jobs} 个任务和 ${result.deleted_sources} 个素材。`);
    } catch (e) { toast(e.message); } finally { cleaning = false; $('#cleanupBtn').disabled = !online; }
  };
  function selectStatus(value) {
    status = value;
    tabs.forEach(tab => tab.setAttribute('aria-pressed', String(tab.dataset.status === status)));
    page = 1;
    refresh({ quiet:true, entrance:'filter' });
  }
  function resetFilters() {
    $('#search').value = '';
    $('#typeFilter').value = 'all';
    selectStatus('all');
  }
  tabs.forEach(tab => tab.onclick = () => selectStatus(tab.dataset.status));
  $('#typeFilter').onchange = () => selectStatus(status);
  $('#search').oninput = () => {
    ++revision;
    clearTimeout(pollTimer);
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => selectStatus(status), 180);
  };
  function changePage(delta) {
    page += delta;
    refresh({ quiet:true, entrance:delta > 0 ? 'next' : 'previous' });
    $('.task-panel').scrollIntoView({ block:'start' });
  }
  $('#prevPage').onclick = () => changePage(-1);
  $('#nextPage').onclick = () => changePage(1);
  $('#refresh').onclick = () => refresh();
  window.addEventListener('storage', event => {
    if (!document.hidden && (event.key === historyKey || event.key === null)) refresh({ quiet:true });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(pollTimer);
    else refresh({ quiet:true });
  });
  refresh({ entrance:'initial' });
})();
