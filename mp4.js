/* MP4 timing tools. Encoded samples are never read into memory or modified. */
(function (root) {
  'use strict';
  const text = (bytes, at) => String.fromCharCode(...bytes.subarray(at, at + 4));
  const containers = new Set(['moov', 'trak', 'mdia', 'minf', 'stbl', 'edts']);
  function atoms(bytes, start = 0, end = bytes.length) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), result = [];
    let offset = start;
    while (offset + 8 <= end) {
      let size = view.getUint32(offset), head = 8;
      if (size === 1) {
        if (offset + 16 > end) throw new Error('MP4 文件头不完整');
        size = Number(view.getBigUint64(offset + 8)); head = 16;
      } else if (!size) size = end - offset;
      if (!Number.isSafeInteger(size) || size < head || offset + size > end) throw new Error('MP4 文件结构损坏');
      result.push({ type: text(bytes, offset + 4), start: offset, body: offset + head, end: offset + size });
      offset += size;
    }
    return result;
  }
  function walk(bytes, start, end, visitor) {
    for (const atom of atoms(bytes, start, end)) {
      visitor(atom);
      if (containers.has(atom.type)) walk(bytes, atom.body, atom.end, visitor);
    }
  }
  function fields(view, atom) {
    const version = view.getUint8(atom.body);
    if (version !== 0 && version !== 1) throw new Error('不支持的视频时间信息版本');
    const scale = atom.body + (version === 1 ? 20 : 12), duration = scale + 4;
    if (duration + (version === 1 ? 8 : 4) > atom.end) throw new Error('视频时间信息不完整');
    return { scale, duration, version };
  }
  function inspectHeader(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const movie = atoms(bytes)[0];
    if (!movie || movie.type !== 'moov') throw new Error('找不到 MP4 索引');
    if (atoms(bytes, movie.body, movie.end).some(a => a.type === 'mvex')) throw new Error('分段 MP4 暂不支持，请先重新封装为普通 MP4');
    const tracks = [];
    for (const track of atoms(bytes, movie.body, movie.end).filter(a => a.type === 'trak')) {
      let handler = '', timescale = 0, duration = 0, samples = 0, ticks = 0, width = 0, height = 0;
      const intervals = [];
      walk(bytes, track.body, track.end, atom => {
        if (atom.type === 'hdlr' && atom.body + 12 <= atom.end) handler = text(bytes, atom.body + 8);
        if (atom.type === 'mdhd') {
          const f = fields(view, atom); timescale = view.getUint32(f.scale);
          duration = f.version ? Number(view.getBigUint64(f.duration)) : view.getUint32(f.duration);
        }
        if (atom.type === 'tkhd' && atom.end - atom.body >= 84) {
          width = view.getUint32(atom.end - 8) / 65536; height = view.getUint32(atom.end - 4) / 65536;
        }
        if (atom.type === 'stts') {
          if (atom.body + 8 > atom.end) throw new Error('视频帧信息损坏');
          const length = view.getUint32(atom.body + 4);
          if (atom.body + 8 + length * 8 > atom.end) throw new Error('视频帧信息不完整');
          for (let n = 0; n < length; n++) {
            const count = view.getUint32(atom.body + 8 + n * 8), delta = view.getUint32(atom.body + 12 + n * 8);
            samples += count; ticks += count * delta; intervals.push([count, delta]);
          }
        }
      });
      if (handler === 'vide' && timescale && ticks) {
        let sixty = 0, high = 0;
        for (const [count, delta] of intervals) {
          const rate = timescale / delta;
          if (rate >= 108 && rate <= 132) high += count;
          else if (rate >= 54 && rate <= 66) sixty += count;
        }
        const averageFps = timescale * samples / ticks;
        const fps = high >= samples * .2 ? 120 : sixty >= samples * .2 ? 60 : averageFps;
        tracks.push({ fps, averageFps, duration: duration / timescale, width, height, samples });
      }
    }
    if (!tracks.length) throw new Error('没有找到可读取的视频帧信息');
    return { ...tracks[0], videoTracks: tracks.length };
  }
  async function locate(blob) {
    if (!blob || blob.size < 16) throw new Error('文件为空或不是有效的 MP4');
    let position = 0, movie = null;
    while (position + 8 <= blob.size) {
      const bytes = new Uint8Array(await blob.slice(position, position + 16).arrayBuffer());
      const view = new DataView(bytes.buffer);
      let size = view.getUint32(0), head = 8;
      if (size === 1) {
        if (bytes.length < 16) throw new Error('文件头不完整');
        size = Number(view.getBigUint64(8)); head = 16;
      } else if (!size) size = blob.size - position;
      if (!Number.isSafeInteger(size) || size < head || position + size > blob.size) throw new Error('文件不完整，无法读取 MP4');
      const type = text(bytes, 4);
      if (type === 'moof') throw new Error('分段 MP4 暂不支持，请先重新封装');
      if (type === 'moov') movie = { start: position, size };
      position += size;
    }
    if (!movie) throw new Error('请使用完整的 MP4 文件，当前文件没有视频索引');
    if (movie.size > 128 * 1024 ** 2) throw new Error('视频索引过大，无法安全处理');
    return movie;
  }
  async function inspect(blob) {
    const movie = await locate(blob);
    const header = new Uint8Array(await blob.slice(movie.start, movie.start + movie.size).arrayBuffer());
    return { ...inspectHeader(header), movie, header };
  }
  async function process(blob) {
    const info = await inspect(blob);
    if (info.videoTracks !== 1) throw new Error('当前只支持单视频轨道的 MP4');
    const fps = Math.round(info.fps), factor = fps === 60 ? 2 : fps === 120 ? 4 : 0;
    if (!factor) throw new Error(`检测到约 ${info.fps.toFixed(2)} FPS。高帧伪装仅支持 60 / 120 FPS（含 59.94 / 119.88）源视频`);
    const bytes = info.header, view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let changed = 0, movieHeaders = 0, mediaHeaders = 0;
    function multiplyDuration(at, version, end) {
      const size = version === 1 ? 8 : 4;
      if (at + size > end) throw new Error('视频时长信息不完整');
      if (version === 1) {
        const old = view.getBigUint64(at), max = 0xffffffffffffffffn;
        if (old === max) return;
        const next = old * BigInt(factor);
        if (next >= max) throw new Error('视频时长超出 MP4 时间字段范围');
        view.setBigUint64(at, next);
      } else {
        const old = view.getUint32(at), next = old * factor;
        if (old === 0xffffffff) return;
        if (next >= 0xffffffff) throw new Error('视频时长超出 MP4 时间字段范围');
        view.setUint32(at, next);
      }
    }
    walk(bytes, 0, bytes.length, atom => {
      if (atom.type === 'mdhd') {
        const f = fields(view, atom), scale = view.getUint32(f.scale);
        if (scale < factor || scale % factor) throw new Error('源视频时间精度不支持无损转换');
        // stts / ctts and mdhd duration are in media ticks. Keeping them intact
        // while halving the media timescale slows both samples and duration.
        view.setUint32(f.scale, scale / factor); mediaHeaders++; changed++;
      } else if (atom.type === 'mvhd') {
        const f = fields(view, atom); multiplyDuration(f.duration, f.version, atom.end); movieHeaders++; changed++;
      } else if (atom.type === 'tkhd') {
        const version = view.getUint8(atom.body);
        if (version !== 0 && version !== 1) throw new Error('不支持的视频轨道时间版本');
        multiplyDuration(atom.body + (version ? 28 : 20), version, atom.end); changed++;
      } else if (atom.type === 'elst') {
        const version = view.getUint8(atom.body);
        if ((version !== 0 && version !== 1) || atom.body + 8 > atom.end) throw new Error('不支持的视频编辑列表');
        const count = view.getUint32(atom.body + 4), entrySize = version ? 20 : 12;
        if (atom.body + 8 + count * entrySize > atom.end) throw new Error('视频编辑列表不完整');
        for (let n = 0; n < count; n++) {
          const at = atom.body + 8 + n * entrySize;
          const rateAt = at + (version ? 16 : 8);
          if (view.getInt16(rateAt) !== 1 || view.getInt16(rateAt + 2) !== 0) throw new Error('不支持含变速编辑的视频');
          multiplyDuration(at, version, atom.end);
        }
        changed++;
      }
    });
    if (movieHeaders !== 1 || !mediaHeaders) throw new Error('视频时间信息缺失，无法处理');
    const verified = inspectHeader(bytes);
    const tolerance = Math.max(.05, info.duration * .01);
    if (verified.samples !== info.samples || Math.abs(verified.duration - info.duration * factor) > tolerance ||
        Math.abs(verified.averageFps - info.averageFps / factor) > .01) throw new Error('输出时间信息校验失败，未生成文件');
    return { blob: new Blob([blob.slice(0, info.movie.start), bytes,
                             blob.slice(info.movie.start + info.movie.size)], { type: 'video/mp4' }),
             fps: info.fps, factor, targetFps: info.averageFps / factor, changed };
  }
  const api = { inspect, process, inspectHeader };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MP4Timing = api;
})(typeof window !== 'undefined' ? window : globalThis);
