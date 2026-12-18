'use strict';

const Studio = (() => {
  const activeStates = ['queued', 'running', 'canceling'];
  const historyKey = 'ease.frame.history.v1';
  const frameLimit = 20;

  async function api(path, options) {
    let response;
    try {
      response = await fetch(path, options);
    } catch (error) {
      if (error.name === 'AbortError') throw error;
      throw new Error('无法连接本机服务，请确认服务已启动。');
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || data == null) {
      const failure = new Error(data?.error || `请求失败（${response.status}）`);
      failure.status = response.status;
      throw failure;
    }
    return data;
  }

  function fileSize(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let unit = 0;
    while (bytes >= 1024 && unit < units.length - 1) {
      bytes /= 1024;
      unit++;
    }
    return bytes.toFixed(unit === 0 ? 0 : unit < 3 ? 1 : 2) + ' ' + units[unit];
  }

  function newestFirst(left, right) {
    return right.created - left.created || (left.id < right.id ? 1 : left.id > right.id ? -1 : 0);
  }

  function frameMetadata(record) {
    if (record?.type !== 'frames' || record.status !== 'done' ||
        typeof record.id !== 'string' || typeof record.name !== 'string' ||
        !Number.isFinite(record.created)) return null;
    const { id, name, created, size, detail } = record;
    return { id, name, created, type: 'frames', status: 'done',
      size: Number.isFinite(size) ? size : undefined,
      detail: typeof detail === 'string' ? detail : '' };
  }

  function readFrames() {
    try {
      const records = JSON.parse(localStorage.getItem(historyKey) || '[]');
      if (Array.isArray(records)) {
        return records.map(frameMetadata).filter(Boolean).sort(newestFirst).slice(0, frameLimit);
      }
    } catch {}
    return [];
  }

  function saveFrame(record) {
    const frame = frameMetadata(record);
    if (!frame) return false;
    try {
      const others = readFrames().filter(item => item.id !== frame.id);
      localStorage.setItem(historyKey, JSON.stringify([frame, ...others].slice(0, frameLimit)));
      return true;
    } catch {
      return false;
    }
  }

  function selection({ page = 1, pageSize = 8, query = '', status = 'all', type = 'all' } = {}) {
    if (!Number.isSafeInteger(page) || page < 1 || !Number.isInteger(pageSize) ||
        pageSize < 1 || pageSize > 200 - frameLimit) throw new RangeError('分页参数无效');
    const frames = readFrames();
    const needle = query.trim().toLowerCase();
    const matches = (type === 'all' || type === 'frames') && (status === 'all' || status === 'done')
      ? frames.filter(item => item.name.toLowerCase().includes(needle)) : [];
    return { page, pageSize, query, status, type, matches, frameCount: frames.length };
  }

  function combine(view, offset, { jobs, total, counts }) {
    const { matches, frameCount, pageSize } = view;
    total += matches.length;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    const page = Math.min(view.page, pages);
    const start = (page - 1) * pageSize - offset;
    const items = [...jobs, ...matches].sort(newestFirst).slice(start, start + pageSize);
    return { items, total, page, pages, counts: {
      ...counts, all: counts.all + frameCount, done: counts.done + frameCount
    } };
  }

  function localPage(options) {
    return combine(selection(options), 0, {
      jobs: [], total: 0, counts: { all: 0, active: 0, done: 0, failed: 0 }
    });
  }

  async function loadPage(options) {
    const view = selection(options);
    const { pageSize, query, status, type, matches } = view;
    async function fetchWindow() {
      const offset = Math.max(0, (view.page - 1) * pageSize - matches.length);
      const limit = view.page * pageSize - offset;
      const params = new URLSearchParams({ q: query, type, status, limit, offset });
      return combine(view, offset, await api('/api/jobs?' + params));
    }
    const result = await fetchWindow();
    if (result.page === view.page) return result;
    view.page = result.page;
    return fetchWindow();
  }

  return { api, fileSize, historyKey, readFrames, saveFrame, activeStates, loadPage, localPage };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = Studio;
