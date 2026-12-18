const { test, beforeEach, afterEach } = require('node:test');
const assert = require('node:assert/strict');
const Studio = require('../common.js');

const originalFetch = globalThis.fetch;
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');

beforeEach(() => {
  const values = new Map();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) }
  });
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage);
  else delete globalThis.localStorage;
});

function frame(created, name = '视频.mp4') {
  return { id: 'frame-' + created, type: 'frames', status: 'done', created, name, size: 1182 };
}

function server(records, counts = { all: records.length, done: records.length, active: 0, failed: 0 }) {
  const requests = [];
  globalThis.fetch = async path => {
    const params = new URL(path, 'http://localhost').searchParams;
    requests.push(Object.fromEntries(params));
    const offset = Number(params.get('offset'));
    const jobs = records.slice(offset, offset + Number(params.get('limit')));
    return { ok: true, json: async () => ({ jobs, total: records.length, counts }) };
  };
  return requests;
}

test('mixed pages include each local and server record exactly once, even for tied timestamps', async () => {
  const remote = Array.from({ length: 102 }, (_, index) =>
    ({ id: 'server-' + index, created: 101 - index, name: '视频.mp4', status: 'done' }));
  const requests = server(remote);
  const timestamps = [120, 116, 99.5, 93, 85.3, 68.4, 24, 10.7, 1.5, 0];
  timestamps.forEach(time => Studio.saveFrame(frame(time)));
  const combined = [];
  for (let page = 1; page <= 14; page++) {
    const result = await Studio.loadPage({ page, pageSize: 8 });
    assert.equal(result.total, 112);
    assert.equal(result.pages, 14);
    assert.equal(result.items.length, 8);
    combined.push(...result.items);
  }
  assert.equal(new Set(combined.map(item => item.id)).size, 112);
  for (let index = 1; index < combined.length; index++) {
    const previous = combined[index - 1], next = combined[index];
    assert.ok(previous.created > next.created || previous.created === next.created && previous.id > next.id);
  }
  assert.equal(requests.length, 14);
  assert.ok(requests.every(request => Number(request.limit) <= 18));
  assert.equal(requests.at(-1).offset, '94');
});

test('filters and Unicode names change the result total but preserve global counts', async () => {
  Studio.saveFrame(frame(2, '猫&A.MP4'));
  Studio.saveFrame(frame(3, 'test.mp4'));
  const requests = server([], { all: 124, done: 100, active: 10, failed: 14 });
  const result = await Studio.loadPage({ query: '猫&a', type: 'frames', status: 'done' });
  assert.equal(result.total, 1);
  assert.equal(result.items[0].name, '猫&A.MP4');
  assert.deepEqual(result.counts, { all: 126, done: 102, active: 10, failed: 14 });
  assert.deepEqual(requests[0], { q: '猫&a', type: 'frames', status: 'done', limit: '8', offset: '0' });
  assert.equal((await Studio.loadPage({ type: 'enhance' })).total, 0);
  assert.equal((await Studio.loadPage({ status: 'failed' })).total, 0);
  assert.equal(Studio.localPage({ status: 'active' }).total, 0);
});

test('removing pages while browsing leaves the user on a valid page', async () => {
  const requests = server([{ id: 'server', created: 7, status: 'done' }]);
  Studio.saveFrame(frame(1));
  const result = await Studio.loadPage({ page: 9 });
  assert.equal(result.page, 1);
  assert.deepEqual(result.items.map(item => item.id), ['server', 'frame-1']);
  assert.deepEqual(requests.map(request => request.offset), ['63', '0']);
});

test('offline records only retain safe metadata and the newest 20 entries', () => {
  localStorage.setItem(Studio.historyKey, JSON.stringify([null, {}, { ...frame(10), status: 'running' }]));
  assert.equal(Studio.readFrames().length, 0);
  for (let time = 1; time <= 23; time++) {
    Studio.saveFrame({ ...frame(time), result: { url: 'unknown' }, url: 'blob:test' });
  }
  const first = Studio.localPage();
  assert.equal(first.total, 20);
  assert.equal(first.items[0].created, 23);
  assert.equal(Studio.localPage({ page: 3 }).items.at(-1).created, 4);
  assert.doesNotMatch(localStorage.getItem(Studio.historyKey), /url|result/);
});

test('HTTP errors expose the status code and server message', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 404, json: async () => ({ error: '任务不存在' }) });
  await assert.rejects(Studio.api('/api/jobs/expired'), { status: 404, message: '任务不存在' });
});
