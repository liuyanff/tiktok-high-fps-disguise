"""Local video enhancement server. Run: python server.py"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from job_query import query_jobs

ROOT = Path(__file__).resolve().parent
DATA = ROOT / '.data'
FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')
AI_EXE = next(iter((ROOT / 'tools').rglob('realesrgan-ncnn-vulkan.exe')), None)
RIFE_EXE = next(iter((ROOT / 'tools').rglob('rife-ncnn-vulkan.exe')), None)
RIFE_MODEL = RIFE_EXE.parent / 'rife-v4.6' if RIFE_EXE else None
app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 ** 3 + 1024 ** 2
pool = ThreadPoolExecutor(max_workers=1)
jobs: dict[str, dict] = {}
cleanup_plans: dict[str, dict] = {}
lock = threading.RLock()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
MIN_FREE_BYTES = 512 * 1024 ** 2


@app.before_request
def protect_local_api():
    # Reject DNS-rebinding Hosts and cross-site requests, including multipart forms.
    try:
        host = urlsplit('http://' + request.host)
        if host.username or host.password or host.path or host.query or host.fragment or host.hostname not in {'localhost', '127.0.0.1', '::1'}:
            return jsonify(error='只允许从本机访问'), 403
        host_port = host.port or 80
        origin_value = request.headers.get('Origin')
        if request.path.startswith('/api/'):
            if request.headers.get('Sec-Fetch-Site', '').lower() == 'cross-site':
                return jsonify(error='拒绝跨站请求'), 403
            if origin_value:
                origin = urlsplit(origin_value)
                if (origin.scheme != 'http' or origin.username or origin.password or origin.path or
                    origin.query or origin.fragment or origin.hostname != host.hostname or
                    (origin.port or 80) != host_port):
                    return jsonify(error='请求来源与本机页面不一致'), 403
            elif request.method not in {'GET', 'HEAD', 'OPTIONS'}:
                return jsonify(error='修改请求必须来自本机页面'), 403
    except ValueError:
        return jsonify(error='请求地址无效'), 403


class Stopped(Exception):
    pass


def valid_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{32}', value):
        raise ValueError('文件或任务编号无效')
    return value


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def public(job):
    return {k: v for k, v in job.items() if not k.startswith('_')}


def job_view(job):
    data = public(job)
    if job['status'] == 'queued':
        data['ahead'] = sum(1 for other in jobs.values() if other['id'] != job['id'] and
                            (other['status'] in {'running', 'canceling'} or
                             (other['status'] == 'queued' and other['created'] < job['created'])))
    if job['status'] == 'running' and job.get('started') and job.get('progress', 0) >= 10:
        elapsed = time.time() - job['started']
        if elapsed >= 10:
            data['eta_seconds'] = max(0, round(elapsed * (100 - job['progress']) / job['progress']))
    return data


def update(job, **values):
    with lock:
        job.update(values)
        write_json(DATA / job['id'] / 'job.json', public(job))


def checked_cleanup(path):
    target = path.resolve()
    if DATA.resolve() not in target.parents:
        raise RuntimeError('拒绝清理工作目录以外的文件')
    if target.exists():
        shutil.rmtree(target)


def probe(path, *, stream_details=False):
    if not FFPROBE:
        raise ValueError('未安装 FFmpeg / ffprobe，请先按 README 安装')
    p = subprocess.run([FFPROBE, '-v', 'error', '-show_streams', '-show_format',
                        '-of', 'json', str(path)], capture_output=True, timeout=60,
                       creationflags=NO_WINDOW)
    if p.returncode:
        raise ValueError('无法读取视频，请确认文件完整且为有效视频格式')
    data = json.loads(p.stdout)
    video = next((s for s in data['streams'] if s['codec_type'] == 'video'
                  and not s.get('disposition', {}).get('attached_pic')), None)
    if not video:
        raise ValueError('这个文件没有可用的视频轨道')
    num, den = (video.get('avg_frame_rate') or '0/1').split('/')
    fps = float(num) / (float(den) or 1)
    duration = float(data['format'].get('duration') or video.get('duration') or 0)
    if not math.isfinite(duration) or not math.isfinite(fps) or duration <= 0 or fps <= 0:
        raise ValueError('无法读取视频时长或帧率')
    width, height = int(video['width']), int(video['height'])
    rotation = next((s.get('rotation', 0) for s in video.get('side_data_list', [])
                     if 'rotation' in s), 0)
    if abs(int(rotation)) % 180 == 90:
        width, height = height, width
    audio = next((s for s in data['streams'] if s['codec_type'] == 'audio'), None)
    info = dict(width=width, height=height, fps=round(fps, 4), duration=duration,
                has_audio=audio is not None)
    if stream_details:
        info.update(video_codec=video.get('codec_name'), pixel_format=video.get('pix_fmt'),
                    frame_count=int(video.get('nb_frames') or 0),
                    video_duration=float(video.get('duration') or 0))
        if audio:
            info.update(audio_codec=audio.get('codec_name'), sample_rate=int(audio.get('sample_rate') or 0),
                        audio_duration=float(audio.get('duration') or 0))
    return info


def verify_export(info, fps, duration, has_audio):
    # Check the actual tracks as well as the container, which may report the longest track.
    if info['video_codec'] != 'h264' or info['pixel_format'] != 'yuv420p':
        raise ValueError('导出的视频编码校验失败')
    if info['fps'] != fps or abs(info['frame_count'] - duration * fps) > 1:
        raise ValueError('导出帧率或帧数异常，请使用未改过时间标记的原片')
    if not all(abs(info[key] - duration) <= .08 for key in ('duration', 'video_duration')):
        raise ValueError('导出时长与原片不一致，请检查原片时间轴')
    if info['has_audio'] != has_audio:
        raise ValueError('导出音轨与原片不符，请检查原片音轨')
    if has_audio:
        if info['audio_codec'] != 'aac' or info['sample_rate'] != 48000:
            raise ValueError('导出音频编码校验失败')
        if not math.isclose(info['audio_duration'], info['video_duration'], abs_tol=.08):
            raise ValueError('导出音画时长不一致，请检查原片音轨')


def source_info(source_id):
    source_id = valid_id(source_id)
    path = DATA / source_id / 'source.json'
    if not path.exists():
        raise ValueError('素材不存在，请重新上传')
    return read_json(path)


def thumbnail(source, output, duration, start=0):
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-ss', str(start + min(.25, duration / 3)),
                    '-i', str(source), '-frames:v', '1', '-vf', 'scale=960:-2',
                    '-q:v', '2', str(output)], capture_output=True, timeout=45,
                   creationflags=NO_WINDOW)


@app.get('/')
def home():
    return send_file(ROOT / 'index.html')


@app.get('/<name>')
def asset(name):
    if name not in {'styles.css', 'theme.css', 'history.css', 'history.js', 'history.html', 'common.js', 'script.js', 'mp4.js', 'favicon.svg',
                    'gsap.min.js', 'motion.js', 'upload-atmosphere.webp', 'upload-cortex.webp', 'studio-lake.webp'}:
        return jsonify(error='页面不存在'), 404
    return send_file(ROOT / name, max_age=0,
                     mimetype='image/webp' if name.endswith('.webp') else None)


@app.get('/api/health')
def health():
    return jsonify(ffmpeg=bool(FFMPEG and FFPROBE), ai=bool(AI_EXE),
                   rife=bool(RIFE_EXE and RIFE_MODEL.is_dir()),
                   ai_model='Real-ESRGAN · animevideov3', local=True,
                   disk_free=shutil.disk_usage(DATA).free)


def require_work_space():
    if shutil.disk_usage(DATA).free < MIN_FREE_BYTES:
        raise RuntimeError('本机可用空间不足 512 MB，处理已停止。请清理空间后重试')


@app.post('/api/uploads')
def upload():
    if not FFMPEG or not FFPROBE:
        raise ValueError('视频处理需要 FFmpeg，请先安装后重启服务')
    file = request.files.get('file')
    if not file or not file.filename:
        raise ValueError('请选择一个视频文件')
    ext = Path(file.filename).suffix.lower()
    if ext not in {'.mp4', '.mov', '.mkv', '.webm', '.m4v', '.avi'}:
        raise ValueError('支持 MP4、MOV、MKV、WebM、M4V 和 AVI 视频')
    sid = uuid.uuid4().hex
    folder = DATA / sid
    folder.mkdir()
    path = folder / ('source' + ext)
    try:
        file.save(path)
        info = probe(path)
        if info['duration'] > 600:
            raise ValueError('当前版本单条视频最长支持 10 分钟')
        if max(info['width'], info['height']) > 4096 or info['fps'] > 241:
            raise ValueError('当前支持最高 4K、240 FPS 的源视频')
        info.update(id=sid, name=Path(file.filename).name, size=path.stat().st_size,
                    extension=ext, url=f'/api/sources/{sid}',
                    poster=f'/api/sources/{sid}/poster')
        write_json(folder / 'source.json', info)
        thumbnail(path, folder / 'poster.jpg', info['duration'])
        return jsonify(info)
    except Exception:
        checked_cleanup(folder)
        raise


@app.get('/api/sources/<sid>')
def source_file(sid):
    info = source_info(sid)
    return send_file(DATA / sid / ('source' + info['extension']), conditional=True)


@app.get('/api/sources/<sid>/poster')
def source_poster(sid):
    source_info(sid)
    path = DATA / sid / 'poster.jpg'
    if not path.exists():
        return '', 404
    return send_file(path)


@app.get('/api/sources/<sid>/info')
def source_metadata(sid):
    return jsonify(source_info(sid))


def output_size(source, resolution):
    width, height = source['width'], source['height']
    if resolution == 'source':
        return max(2, round(width / 2) * 2), max(2, round(height / 2) * 2)
    target = int(resolution)
    short = min(width, height)
    ratio = target / short
    return max(2, round(width * ratio / 2) * 2), max(2, round(height * ratio / 2) * 2)


@app.post('/api/jobs')
def create_job():
    return submit_job(request.get_json(silent=True) or {})


def submit_job(data):
    source = source_info(data.get('source_id'))
    engine, resolution = data.get('engine', 'standard'), str(data.get('resolution', '1440'))
    if engine not in {'standard', 'ai', 'interpolate', 'export'} or resolution not in {'source', '1080', '1440', '2160'}:
        raise ValueError('处理模式或输出分辨率无效')
    target_fps = data.get('target_fps', 60)
    preview = data.get('preview', False)
    if not isinstance(preview, bool):
        raise ValueError('试处理参数无效')
    start = float(data.get('preview_start', 0)) if preview else 0.0
    preview_seconds = float(data.get('preview_seconds', 5)) if preview else source['duration']
    if not math.isfinite(start) or start < 0 or start >= source['duration']:
        raise ValueError('试处理起点必须在视频时长范围内')
    if not math.isfinite(preview_seconds) or (preview and preview_seconds not in (3, 5)):
        raise ValueError('试处理时长仅支持 3 秒或 5 秒')
    clip_duration = min(preview_seconds, source['duration'] - start)
    if clip_duration < 0.1:
        raise ValueError('试处理片段过短，请将起点往前移动')
    interpolation_method = data.get('interpolation_method', 'cpu')
    if engine == 'export':
        if type(target_fps) is not int or target_fps not in (30, 60):
            raise ValueError('原速导出仅支持 30 或 60 FPS')
        if source['fps'] < target_fps - .1:
            raise ValueError('原片帧率低于目标，请选择更低的帧率或使用视频补帧')
        resolution = 'source'
    if engine == 'interpolate':
        if isinstance(target_fps, bool) or target_fps not in (60, 120):
            raise ValueError('补帧目标仅支持 60 或 120 FPS')
        if source['fps'] >= target_fps - 0.1:
            raise ValueError('目标帧率必须高于源视频帧率，请选择更高的目标帧率')
        if interpolation_method not in {'cpu', 'rife'}:
            raise ValueError('补帧引擎无效')
        if interpolation_method == 'rife' and not (RIFE_EXE and RIFE_MODEL.is_dir()):
            raise ValueError('RIFE 引擎未安装，请先运行 python setup_rife.py 或选择标准补帧')
        resolution = 'source'
    if engine == 'ai' and not AI_EXE:
        raise ValueError('AI 引擎尚未安装，请使用标准增强或运行 python setup_ai.py')
    if engine == 'ai' and clip_duration > 60:
        raise ValueError('AI 模式当前支持 60 秒以内的视频；更长的视频可使用标准增强')
    enhance = engine in {'standard', 'ai'}
    look = data.get('look', 'natural') if enhance else 'natural'
    if look not in {'natural', 'vivid', 'cool', 'warm'}:
        raise ValueError('调色预设无效')
    strength = float(data.get('strength', .45)) if enhance else 0
    if not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError('锐化强度必须在 0 到 1 之间')
    width, height = output_size(source, resolution)
    if max(width, height) > 7680:
        raise ValueError('视频比例过于狭长，请选择保持原分辨率')
    with lock:
        source_info(source['id'])  # Recheck after acquiring the cleanup/job lock.
        if sum(j['status'] in {'queued', 'running', 'canceling'} for j in jobs.values()) >= 4:
            raise ValueError('最多同时保留 4 个待处理任务，请等待当前任务完成')
        jid = uuid.uuid4().hex
        (DATA / jid).mkdir()
        job = dict(id=jid, source_id=source['id'], name=source['name'], status='queued',
                   progress=0, message='等待处理', created=time.time(),
                   options=dict(engine=engine, resolution=resolution, look=look,
                                strength=strength, denoise=enhance and bool(data.get('denoise', True)),
                                target_fps=None if enhance else target_fps,
                                interpolation_method=interpolation_method if engine == 'interpolate' else None,
                                preview=preview, preview_start=start, preview_seconds=preview_seconds if preview else None,
                                clip_duration=clip_duration),
                   width=width, height=height, _cancel=threading.Event(), _process=None)
        jobs[jid] = job
        update(job)
        pool.submit(render_job, job)
        return jsonify(public(job)), 202


def run_ffmpeg(job, args, duration, base, span):
    if job['_cancel'].is_set():
        raise Stopped()
    with (DATA / job['id'] / 'ffmpeg.log').open('ab') as err:
        proc = subprocess.Popen([FFMPEG, '-hide_banner', '-v', 'error', '-y', '-nostdin',
                                 '-progress', 'pipe:1', '-nostats'] + args,
                                stdout=subprocess.PIPE, stderr=err, text=True,
                                encoding='utf-8', errors='replace', creationflags=NO_WINDOW)
        job['_process'] = proc
        try:
            for line in proc.stdout:
                if job['_cancel'].is_set():
                    proc.terminate()
                    break
                if line.startswith('out_time_us='):
                    require_work_space()
                    try:
                        fraction = min(1, max(0, int(line.strip().split('=')[1]) / 1e6 / duration))
                        update(job, progress=round(base + span * fraction, 1))
                    except ValueError:
                        pass
            code = proc.wait()
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
            proc.stdout.close()
            job['_process'] = None
    if job['_cancel'].is_set():
        raise Stopped()
    if code:
        raise RuntimeError('视频处理失败。请尝试更低的分辨率或更换源视频。')


def render_job(job):
    work = DATA / job['id']
    frames, enhanced = work / 'frames', work / 'enhanced'
    outcome = {}
    try:
        if job['_cancel'].is_set():
            raise Stopped()
        source = source_info(job['source_id'])
        path = DATA / source['id'] / ('source' + source['extension'])
        options = job['options']
        start = options.get('preview_start', 0)
        clip_duration = options.get('clip_duration', source['duration'])
        clip_input = ['-ss', str(start), '-t', str(clip_duration), '-i', str(path)]
        update(job, status='running', message='正在准备视频', progress=1, started=time.time())
        filters = []
        if options['denoise']:
            filters.append('hqdn3d=1.2:1.2:3:3')
        base, span = 2, 94
        if options['engine'] == 'ai':
            require_work_space()
            frames.mkdir(); enhanced.mkdir()
            update(job, message='提取原始画面')
            extract = ','.join(filters + [f'fps={source["fps"]}'])
            run_ffmpeg(job, clip_input + ['-vf', extract, '-start_number', '1',
                             str(frames / '%08d.png')], clip_duration, 2, 13)
            filters = []
            total = len(list(frames.glob('*.png')))
            update(job, message='AI 正在重建画面细节', progress=15)
            with (work / 'ai.log').open('wb') as log:
                proc = subprocess.Popen([str(AI_EXE), '-i', str(frames), '-o', str(enhanced),
                                         '-m', str(AI_EXE.parent / 'models'),
                                         '-n', 'realesr-animevideov3', '-s', '2', '-t', '256',
                                         '-j', '1:1:1', '-f', 'png'], stdout=log, stderr=log,
                                        cwd=AI_EXE.parent, creationflags=NO_WINDOW)
                job['_process'] = proc
                try:
                    while proc.poll() is None:
                        if job['_cancel'].wait(.5):
                            proc.terminate()
                            break
                        require_work_space()
                        done = len(list(enhanced.glob('*.png')))
                        update(job, progress=round(15 + 62 * done / max(1, total), 1),
                               message=f'AI 重建细节 · {done} / {total} 帧')
                    code = proc.wait()
                finally:
                    if proc.poll() is None:
                        proc.terminate(); proc.wait(timeout=10)
                    job['_process'] = None
            if job['_cancel'].is_set():
                raise Stopped()
            if code or len(list(enhanced.glob('*.png'))) != total:
                raise RuntimeError('AI 引擎处理失败，请检查显卡驱动，或切换标准增强')
            inputs = ['-framerate', str(source['fps']), '-start_number', '1', '-i',
                      str(enhanced / '%08d.png')] + clip_input + ['-map', '0:v:0', '-map', '1:a:0?']
            base, span = 77, 19
        elif options['engine'] == 'interpolate' and options.get('interpolation_method') == 'rife':
            require_work_space()
            frames.mkdir(); enhanced.mkdir()
            update(job, message='提取视频画面')
            run_ffmpeg(job, clip_input + ['-vf', f'fps={source["fps"]}', '-start_number', '1',
                                        str(frames / '%08d.png')], clip_duration, 2, 13)
            count = len(list(frames.glob('*.png')))
            if count < 2:
                raise ValueError('片段至少需要两帧画面，请选择更长的片段')
            output_count = max(2, round(count * options['target_fps'] / source['fps']))
            update(job, message='RIFE 正在生成中间帧', progress=15)
            with (work / 'rife.log').open('wb') as log:
                proc = subprocess.Popen([str(RIFE_EXE), '-i', str(frames), '-o', str(enhanced),
                                         '-m', str(RIFE_MODEL), '-n', str(output_count),
                                         '-j', '1:1:1', '-f', '%08d.png'], stdout=log, stderr=log,
                                        cwd=RIFE_EXE.parent, creationflags=NO_WINDOW)
                job['_process'] = proc
                try:
                    while proc.poll() is None:
                        if job['_cancel'].wait(.5):
                            proc.terminate(); break
                        require_work_space()
                        done = len(list(enhanced.glob('*.png')))
                        update(job, progress=round(15 + 62 * done / output_count, 1),
                               message=f'RIFE 正在生成中间帧 · {done} / {output_count}')
                    code = proc.wait()
                finally:
                    if proc.poll() is None:
                        proc.terminate(); proc.wait(timeout=10)
                    job['_process'] = None
            if job['_cancel'].is_set():
                raise Stopped()
            if code or len(list(enhanced.glob('*.png'))) != output_count:
                raise RuntimeError('RIFE 补帧失败，请检查显卡驱动或切换标准补帧')
            inputs = ['-framerate', str(options['target_fps']), '-start_number', '1', '-i',
                      str(enhanced / '%08d.png')] + clip_input + ['-map', '0:v:0', '-map', '1:a:0?']
            base, span = 77, 19
        else:
            inputs = clip_input + ['-map', '0:V:0', '-map', '0:a:0?']
        exporting = options['engine'] == 'export'
        if exporting:
            # Sample the original timeline without changing playback speed.
            filters.append(f'fps={options["target_fps"]}:start_time=0')
            if source['has_audio']:
                inputs += ['-af', 'aresample=48000:async=1:first_pts=0,apad', '-ac', '2']
        elif options['engine'] == 'interpolate' and options.get('interpolation_method') != 'rife':
            # Pad the tail before interpolation to provide future frames for the last
            # source frames, then trim to the original duration. Without this,
            # minterpolate drops several frames at EOF.
            filters.extend(['setpts=PTS-STARTPTS', 'tpad=stop_mode=clone:stop_duration=0.5',
                            f'minterpolate=fps={options["target_fps"]}:mi_mode=mci:mc_mode=aobmc:me_mode=bilat:me=epzs:scd=fdiff',
                            f'trim=duration={clip_duration}'])
        filters.append(f'scale={job["width"]}:{job["height"]}:flags=lanczos')
        filters.append('setsar=1')
        strength = options['strength'] * .9
        if strength:
            filters.append(f'unsharp=5:5:{strength:.3f}:5:5:0')
        looks = {'natural': '', 'vivid': 'eq=contrast=1.06:saturation=1.15:brightness=0.008',
                 'cool': 'colorbalance=bs=0.03:rs=-0.02',
                 'warm': 'colorbalance=rs=0.035:bs=-0.025'}
        if looks[options['look']]:
            filters.append(looks[options['look']])
        output = work / 'output.mp4'
        stage = {'interpolate': '运动补帧并编码视频', 'export': '按原速编码恒定帧率视频'}
        update(job, message=stage.get(options['engine'], '编码高清成片'))
        run_ffmpeg(job, inputs + ['-vf', ','.join(filters), '-c:v', 'libx264', '-preset', 'fast',
                                 '-crf', '18', '-pix_fmt', 'yuv420p', '-threads', '6',
                                 '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
                                 '-t', str(clip_duration), str(output)],
                   clip_duration, base, span)
        update(job, message='正在校验导出文件' if exporting else '正在生成预览', progress=97)
        info = probe(output, stream_details=exporting)
        if exporting:
            verify_export(info, options['target_fps'], clip_duration, source['has_audio'])
        thumbnail(output, work / 'poster.jpg', info['duration'])
        if options.get('preview'):
            thumbnail(path, work / 'before.jpg', info['duration'], start)
        if job['_cancel'].is_set():
            raise Stopped()
        complete = {'interpolate': '补帧完成', 'export': '原速导出完成，帧率与音轨校验通过'}
        outcome = dict(status='done', progress=100, message=complete.get(options['engine'], '画质提升完成'), finished=time.time(),
                       result=dict(**info, size=output.stat().st_size, url=f'/api/jobs/{job["id"]}/output',
                                   poster=f'/api/jobs/{job["id"]}/poster'))
    except Stopped:
        outcome = dict(status='canceled', message='已取消处理', finished=time.time())
    except Exception as error:
        app.logger.exception('Enhancement failed')
        outcome = dict(status='failed', message=str(error), finished=time.time())
    finally:
        try:
            checked_cleanup(frames)
            checked_cleanup(enhanced)
            if outcome.get('status') in {'failed', 'canceled'}:
                # Preserve logs and metadata for diagnosis; remove incomplete outputs.
                for name in ('output.mp4', 'poster.jpg', 'before.jpg'):
                    partial = work / name
                    if partial.exists() and partial.resolve().parent == work.resolve():
                        partial.unlink()
        except OSError:
            app.logger.exception('Could not clean intermediate frames')
        update(job, **outcome)


def managed_directory(identifier):
    valid_id(identifier)
    path = DATA / identifier
    if path.is_symlink() or (hasattr(os.path, 'isjunction') and os.path.isjunction(path)):
        raise ValueError('不能清理链接目录')
    if path.resolve().parent != DATA.resolve():
        raise ValueError('存储目录不安全')
    return path


def clean_job_artifacts(job):
    """Remove transient frames and incomplete results after completion or recovery."""
    folder = managed_directory(job['id'])
    for name in ('frames', 'enhanced'):
        checked_cleanup(folder / name)
    if job['status'] in {'queued', 'running', 'canceling', 'failed', 'canceled'}:
        for name in ('output.mp4', 'poster.jpg', 'before.jpg'):
            path = folder / name
            if path.exists() and not path.is_symlink() and path.resolve().parent == folder.resolve():
                path.unlink()


def directory_bytes(path):
    total = 0
    if not path.is_dir():
        return total
    for base, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(base) / name).is_symlink() and
                   not (hasattr(os.path, 'isjunction') and os.path.isjunction(Path(base) / name))]
        for name in files:
            try:
                item = Path(base) / name
                if not item.is_symlink():
                    total += item.stat().st_size
            except OSError:
                pass
    return total


@app.get('/api/storage')
def storage_info():
    usage = shutil.disk_usage(DATA)
    return jsonify(used=directory_bytes(DATA), free=usage.free, total=usage.total)


@app.post('/api/storage/plan')
def storage_plan():
    data = request.get_json(silent=True) or {}
    days = data.get('days', 7)
    if isinstance(days, bool) or days not in (0, 7, 30):
        raise ValueError('清理期限无效')
    include_sources = data.get('include_sources', False)
    if not isinstance(include_sources, bool):
        raise ValueError('素材清理选项无效')
    cutoff = time.time() - days * 86400
    with lock:
        job_ids = [j['id'] for j in jobs.values() if j['status'] in {'done', 'failed', 'canceled'}
                   and j.get('finished', j.get('created', 0)) <= cutoff]
        retained_refs = {j['source_id'] for j in jobs.values() if j['id'] not in job_ids}
        source_ids = []
        if include_sources:
            for info in DATA.glob('*/source.json'):
                sid = info.parent.name
                if re.fullmatch(r'[a-f0-9]{32}', sid) and sid not in retained_refs:
                    try:
                        managed_directory(sid)
                        if info.stat().st_mtime <= cutoff:
                            source_ids.append(sid)
                    except (OSError, ValueError):
                        continue
        paths = [managed_directory(i) for i in job_ids + source_ids]
        total = sum(directory_bytes(p) for p in paths)
        token = uuid.uuid4().hex
        cleanup_plans.clear()
        cleanup_plans[token] = dict(jobs=job_ids, sources=source_ids, expires=time.time()+120)
        return jsonify(token=token, job_count=len(job_ids), source_count=len(source_ids), bytes=total)


@app.post('/api/storage/cleanup')
def storage_cleanup():
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    with lock:
        plan = cleanup_plans.pop(token, None) if isinstance(token, str) else None
        if not plan or plan['expires'] < time.time():
            raise ValueError('清理预览已过期，请重新预览')
        job_ids, source_ids = plan['jobs'], plan['sources']
        if any(i not in jobs or jobs[i]['status'] not in {'done', 'failed', 'canceled'} for i in job_ids):
            raise ValueError('任务状态已变化，请重新预览清理范围')
        if any(j['source_id'] in source_ids and j['id'] not in job_ids for j in jobs.values()):
            raise ValueError('有新任务引用了素材，请重新预览清理范围')
        paths = [managed_directory(i) for i in job_ids + source_ids]
        for path in paths:
            checked_cleanup(path)
            jobs.pop(path.name, None)
        return jsonify(deleted_jobs=len(job_ids), deleted_sources=len(source_ids),
                       deleted_job_ids=job_ids, deleted_source_ids=source_ids)


@app.get('/api/jobs')
def job_list():
    try:
        limit = int(request.args.get('limit', 30))
        offset = int(request.args.get('offset', 0))
    except ValueError:
        raise ValueError('分页参数无效')
    with lock:
        page, total, counts = query_jobs(
            jobs.values(), query=request.args.get('q', ''), status=request.args.get('status', 'all'),
            kind=request.args.get('type', 'all'), limit=limit, offset=offset)
        items = [job_view(job) for job in page]
    return jsonify(jobs=items, total=total, counts=counts)


@app.get('/api/jobs/<jid>')
def job_info(jid):
    valid_id(jid)
    with lock:
        if jid not in jobs:
            return jsonify(error='任务不存在'), 404
        return jsonify(job_view(jobs[jid]))


@app.get('/api/jobs/<jid>/logs')
def job_logs(jid):
    valid_id(jid)
    if jid not in jobs:
        return jsonify(error='任务不存在'), 404
    folder = managed_directory(jid)
    sections = []
    for name in ('ffmpeg.log', 'ai.log', 'rife.log'):
        path = folder / name
        if path.is_file() and not path.is_symlink():
            with path.open('rb') as file:
                file.seek(0, os.SEEK_END)
                length = file.tell()
                file.seek(max(0, length - 12000))
                text = file.read(12000).decode('utf-8', 'replace').strip()
            if text:
                sections.append(name + '\n' + text)
    return jsonify(message=jobs[jid].get('message', ''), logs='\n\n'.join(sections) or '没有额外日志')


@app.post('/api/jobs/<jid>/retry')
def retry_job(jid):
    valid_id(jid)
    with lock:
        old = jobs.get(jid)
        if not old or old['status'] not in {'failed', 'canceled'}:
            raise ValueError('只有失败或已取消的任务可以重试')
        options = dict(old['options'])
        options['source_id'] = old['source_id']
        if options.get('preview') and options.get('preview_seconds') not in (3, 5):
            options['preview_seconds'] = 3 if options.get('clip_duration', 0) <= 3 else 5
    return submit_job(options)


@app.post('/api/jobs/<jid>/cancel')
def cancel_job(jid):
    valid_id(jid)
    with lock:
        job = jobs.get(jid)
        if not job:
            return jsonify(error='任务不存在'), 404
        if job['status'] in {'queued', 'running', 'canceling'}:
            job['_cancel'].set()
            update(job, status='canceling', message='正在停止任务')
            proc = job['_process']
            if proc and proc.poll() is None:
                proc.terminate()
        return jsonify(public(job))


@app.get('/api/jobs/<jid>/<kind>')
def job_file(jid, kind):
    valid_id(jid)
    job = jobs.get(jid)
    if not job or job['status'] != 'done' or kind not in {'output', 'poster', 'before'}:
        return jsonify(error='文件尚未就绪'), 404
    if kind == 'poster':
        return send_file(DATA / jid / 'poster.jpg')
    if kind == 'before':
        path = DATA / jid / 'before.jpg'
        if not path.exists():
            return '', 404
        return send_file(path)
    engine = job.get('options', {}).get('engine')
    suffix = '_补帧' if engine == 'interpolate' else '_增强'
    if engine == 'export':
        suffix = f'_原速{job["options"]["target_fps"]}fps'
    if job.get('options', {}).get('preview'):
        suffix += '_试处理'
    name = Path(job['name']).stem + suffix + '.mp4'
    return send_file(DATA / jid / 'output.mp4', conditional=True,
                     as_attachment=request.args.get('download') == '1', download_name=name)


@app.errorhandler(Exception)
def handle_error(error):
    if isinstance(error, HTTPException):
        message = '文件太大，最大支持 2 GB' if error.code == 413 else error.description
        return jsonify(error=message), error.code
    if isinstance(error, (ValueError, TypeError)):
        return jsonify(error=str(error)), 400
    app.logger.exception('Request failed')
    return jsonify(error='处理请求失败，请检查本地服务日志'), 500


def restore_jobs():
    DATA.mkdir(exist_ok=True)
    for saved in DATA.glob('*/job.json'):
        try:
            job = read_json(saved)
            interrupted = job['status'] in {'queued', 'running', 'canceling'}
            if interrupted:
                job.update(status='failed', message='服务已重启，请重新提交任务')
            clean_job_artifacts(job)
            if interrupted:
                write_json(saved, job)
            job.update(_cancel=threading.Event(), _process=None)
            jobs[job['id']] = job
        except (ValueError, KeyError, OSError, RuntimeError):
            pass


if __name__ == '__main__':
    restore_jobs()
    print('liuyanff → http://localhost:4173')
    print('AI engine:', AI_EXE or 'not installed (run python setup_ai.py)')
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT', '4173')), threaded=True,
            debug=False, use_reloader=False)
