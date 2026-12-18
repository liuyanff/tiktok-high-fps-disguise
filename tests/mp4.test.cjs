const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const MP4 = require('../mp4.js');
const root = path.resolve(__dirname, '../test-results/mp4');
fs.mkdirSync(root, { recursive: true });
function makeVideo(fps, name = String(fps), extra = []) {
  const output = path.join(root, name + '.mp4');
  execFileSync('ffmpeg', ['-hide_banner', '-v', 'error', '-y', '-f', 'lavfi', '-i',
    `testsrc2=size=160x90:rate=${fps}`, '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-t', '0.5', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
    '-c:a', 'aac', ...extra, output], { windowsHide: true });
  return { output, buffer: fs.readFileSync(output) };
}
function mdat(buffer) {
  let offset = 0;
  while (offset + 8 <= buffer.length) {
    let size = buffer.readUInt32BE(offset), head = 8;
    if (size === 1) { size = Number(buffer.readBigUInt64BE(offset + 8)); head = 16; }
    if (!size) size = buffer.length - offset;
    if (buffer.toString('ascii', offset + 4, offset + 8) === 'mdat') return buffer.subarray(offset + head, offset + size);
    offset += size;
  }
  throw new Error('Missing mdat');
}
for (const [fps, factor] of [[60, 2], [120, 4], ['60000/1001', 2], ['120000/1001', 4]]) {
  test(`real ${fps} FPS: correct timing, byte-identical media, no length change`, async () => {
    const source = makeVideo(fps, String(fps).replace('/', '-'));
    const file = new Blob([source.buffer]);
    const result = await MP4.process(file);
    assert.equal(result.factor, factor);
    const patched = Buffer.from(await result.blob.arrayBuffer());
    assert.equal(patched.length, source.buffer.length);
    assert.deepEqual(mdat(patched), mdat(source.buffer));
    const target = path.join(root, 'patched-' + path.basename(source.output)); fs.writeFileSync(target, patched);
    const streams = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-show_streams', '-of', 'json', target], { windowsHide: true })).streams;
    const video = streams.find(s => s.codec_type === 'video');
    const [n, d] = video.avg_frame_rate.split('/').map(Number);
    assert.ok(Math.abs(n / d - 30) < .1, video.avg_frame_rate);
    assert.ok(streams.some(s => s.codec_type === 'audio'));
    const probe = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0',
      '-count_frames', '-show_packets', '-show_streams', '-show_format', '-of', 'json', target], { windowsHide: true }));
    const packets = probe.packets.filter(p => p.pts_time != null);
    const first = Math.min(...packets.map(p => Number(p.pts_time)));
    const last = Math.max(...packets.map(p => Number(p.pts_time) + Number(p.duration_time || 0)));
    assert.ok(Math.abs((last - first) - Number(probe.format.duration)) < .08, `packet=${last-first}, duration=${probe.format.duration}`);
    assert.equal(Number(probe.streams[0].nb_read_frames), Number(video.nb_frames));
    assert.ok(Math.abs(Number(probe.format.duration) - .5 * factor) < .08);
    const audio = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'a:0',
      '-show_packets', '-show_streams', '-of', 'json', target], { windowsHide: true }));
    assert.ok(Math.abs(Number(audio.streams[0].duration) - Number(probe.format.duration)) < .08);
    assert.ok(audio.packets.length > 0);
    execFileSync('ffmpeg', ['-v', 'error', '-i', target, '-f', 'null', '-'], { windowsHide: true });
  });
}
test('30 FPS is rejected rather than modifying the source', async () => {
  const source = makeVideo(30);
  await assert.rejects(MP4.process(new Blob([source.buffer])), /仅支持/);
});
test('fragmented MP4 is rejected', async () => {
  const source = makeVideo(60, 'fragmented', ['-movflags', 'frag_keyframe+empty_moov']);
  await assert.rejects(MP4.process(new Blob([source.buffer])), /分段/);
});
test('malformed and empty input are rejected', async () => {
  await assert.rejects(MP4.process(new Blob([])), /文件为空/);
  const buffer = Buffer.alloc(24); buffer.writeUInt32BE(4000); buffer.write('moov', 4);
  await assert.rejects(MP4.process(new Blob([buffer])), /不完整/);
});
function box(type, ...children) {
  const body = Buffer.concat(children), header = Buffer.alloc(8);
  header.writeUInt32BE(body.length + 8); header.write(type, 4); return Buffer.concat([header, body]);
}
test('version-1 64-bit time headers and extended moov sizes', async () => {
  const time = () => { const b = Buffer.alloc(36); b[0] = 1; b.writeUInt32BE(60000, 20); b.writeBigUInt64BE(60000n, 24); return b; };
  const handler = Buffer.alloc(24); handler.write('vide', 8);
  const timing = Buffer.alloc(16); timing.writeUInt32BE(1, 4); timing.writeUInt32BE(120, 8); timing.writeUInt32BE(500, 12);
  const moovBody = Buffer.concat([box('mvhd', time()), box('trak', box('mdia', box('mdhd', time()), box('hdlr', handler), box('minf', box('stbl', box('stts', timing)))))]);
  const extended = Buffer.alloc(16); extended.writeUInt32BE(1); extended.write('moov', 4); extended.writeBigUInt64BE(BigInt(moovBody.length + 16), 8);
  const data = Buffer.concat([box('ftyp', Buffer.from('isom0000')), extended, moovBody, box('mdat', Buffer.from('media-must-not-change'))]);
  const result = await MP4.process(new Blob([data])); assert.equal(result.factor, 4);
  const info = await MP4.inspect(result.blob); assert.equal(info.fps, 30); assert.equal(info.duration, 4);
  assert.deepEqual(mdat(Buffer.from(await result.blob.arrayBuffer())), mdat(data));
});
