import io
import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest
import uuid
from unittest.mock import patch

import server


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = server.ROOT / 'test-results' / ('pipeline-' + uuid.uuid4().hex)
        cls.root.mkdir(parents=True)
        cls.fixture = cls.root / 'source.mp4'
        subprocess.run([server.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x90:rate=60', '-f', 'lavfi', '-i',
                        'sine=frequency=500:sample_rate=48000', '-t', '0.2',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                        str(cls.fixture)], check=True, creationflags=server.NO_WINDOW)
        cls.storage = cls.root / 'storage'
        cls.storage.mkdir()
        cls.data_patch = patch.object(server, 'DATA', cls.storage)
        cls.jobs_patch = patch.object(server, 'jobs', {})
        cls.plans_patch = patch.object(server, 'cleanup_plans', {})
        cls.data_patch.start(); cls.jobs_patch.start(); cls.plans_patch.start()
        cls.client = server.app.test_client()
        cls.client.environ_base['HTTP_ORIGIN'] = 'http://localhost'

    @classmethod
    def tearDownClass(cls):
        # All asynchronous jobs have reached terminal status before restoring DATA.
        cls.data_patch.stop(); cls.jobs_patch.stop(); cls.plans_patch.stop()

    def upload(self):
        response = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(self.fixture.read_bytes()), '测试素材.mp4')})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['fps'], 60)
        return response.json

    def wait(self, jid, limit=120):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            job = self.client.get('/api/jobs/' + jid).json
            if job['status'] not in {'queued', 'running', 'canceling'}:
                return job
            time.sleep(.1)
        self.fail('Job exceeded test timeout')

    def test_export_keeps_speed_and_validates_output(self):
        for rate, target, audio in [('60', 60, True), ('120', 60, False),
                                    ('60000/1001', 60, True), ('120000/1001', 30, True)]:
            with self.subTest(rate=rate, target=target):
                video = self.root / 'export.mp4'
                inputs = ['-f', 'lavfi', '-i', f'testsrc2=size=160x90:rate={rate}']
                if audio:
                    inputs += ['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono', '-c:a', 'aac']
                subprocess.run([server.FFMPEG, '-v', 'error', '-y', *inputs, '-t', '1',
                                '-c:v', 'libx264', '-preset', 'ultrafast', str(video)],
                               check=True, creationflags=server.NO_WINDOW)
                source = self.client.post('/api/uploads', data={
                    'file': (io.BytesIO(video.read_bytes()), 'original.mp4')}).json
                request = dict(source_id=source['id'], engine='export', target_fps=target,
                               resolution='2160', look='warm', strength=1, denoise=True)
                response = self.client.post('/api/jobs', json=request)
                self.assertEqual(response.status_code, 202, response.json)
                job = self.wait(response.json['id'])
                self.assertEqual(job['status'], 'done', job)
                self.assertEqual(job['options']['resolution'], 'source')
                self.assertFalse(job['options']['denoise'])
                self.assertEqual(job['options']['strength'], 0)
                self.assertEqual(job['options']['look'], 'natural')
                result = job['result']
                self.assertEqual((result['width'], result['height']), (160, 90))
                self.assertEqual((result['fps'], result['frame_count']), (target, target))
                self.assertAlmostEqual(result['duration'], source['duration'], delta=.04)
                self.assertEqual(result['has_audio'], audio)
                if audio:
                    self.assertEqual((result['audio_codec'], result['sample_rate']), ('aac', 48000))
                    self.assertAlmostEqual(result['audio_duration'], result['video_duration'], delta=.04)
                output = self.storage / job['id'] / 'output.mp4'
                subprocess.run([server.FFMPEG, '-v', 'error', '-xerror', '-i', str(output),
                                '-f', 'null', '-'], check=True, creationflags=server.NO_WINDOW)
                packets = subprocess.run([server.FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                          '-show_entries', 'packet=pts', '-of', 'json', str(output)],
                                         capture_output=True, check=True, creationflags=server.NO_WINDOW)
                pts = sorted(p['pts'] for p in json.loads(packets.stdout)['packets'])
                self.assertEqual(len(pts), target)
                self.assertEqual(len({b - a for a, b in zip(pts, pts[1:])}), 1)
                with self.client.get(result['url'] + '?download=1') as download:
                    self.assertIn(f'{target}fps', download.headers['Content-Disposition'])
                page = self.client.get('/api/jobs?type=frames').json
                self.assertEqual(page['jobs'][0]['id'], job['id'])

    def test_export_rejects_invalid_rates_and_bad_output(self):
        source = self.upload()
        for target in (True, 120, '60', 0, 30.5):
            response = self.client.post('/api/jobs', json=dict(
                source_id=source['id'], engine='export', target_fps=target))
            self.assertEqual(response.status_code, 400, response.json)
        with patch.object(server, 'source_info', return_value=dict(source, fps=30)):
            response = self.client.post('/api/jobs', json=dict(
                source_id=source['id'], engine='export', target_fps=60))
            self.assertEqual(response.status_code, 400)
        info = server.probe(self.fixture, stream_details=True)
        for change in (dict(frame_count=2), dict(video_duration=2), dict(audio_duration=1),
                       dict(has_audio=False), dict(fps=30), dict(sample_rate=24000)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                server.verify_export(dict(info, **change), 60, source['duration'], True)

    def test_01_standard_2k_with_audio_and_download(self):
        source = self.upload()
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
            engine='standard', resolution='1440', look='vivid', strength=.4, denoise=True))
        self.assertEqual(response.status_code, 202)
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual((job['result']['width'], job['result']['height']), (2560, 1440))
        self.assertEqual(job['result']['fps'], 60)
        self.assertTrue(job['result']['has_audio'])
        self.assertLess(abs(job['result']['duration'] - source['duration']), .05)
        with self.client.get(job['result']['url'] + '?download=1') as download:
            self.assertEqual(download.status_code, 200)
            self.assertIn('attachment', download.headers['Content-Disposition'])
            self.assertGreater(len(download.data), 1000)
        with self.client.get(job['result']['url'], headers={'Range': 'bytes=0-99'}) as ranged:
            self.assertEqual(ranged.status_code, 206)
            self.assertEqual(len(ranged.data), 100)
        with self.client.get(job['result']['poster']) as poster:
            self.assertEqual(poster.status_code, 200)

    @unittest.skipUnless(server.AI_EXE, 'Portable AI engine not installed')
    def test_02_real_ai_with_audio(self):
        source = self.upload()
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
            engine='ai', resolution='source', look='natural', strength=.2, denoise=False))
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertTrue(job['result']['has_audio'])
        self.assertEqual(job['result']['fps'], 60)
        self.assertEqual((job['result']['width'], job['result']['height']), (160, 90))
        self.assertFalse((self.storage / job['id'] / 'frames').exists())
        self.assertFalse((self.storage / job['id'] / 'enhanced').exists())

    def test_03_invalid_file_and_invalid_options(self):
        response = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(b'not-a-video'), 'bad.mp4')})
        self.assertEqual(response.status_code, 400)
        source = self.upload()
        for values in [dict(resolution='9999'), dict(engine='shell-command'),
                       dict(look='invalid'), dict(strength=-2), dict(strength='NaN')]:
            response = self.client.post('/api/jobs', json=dict(source_id=source['id'], **values))
            self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.client.get('/api/sources/not-a-valid-id').status_code, 400)

    def test_04_cancel_queued_task(self):
        # Occupy the worker, ensuring cancellation is exercised before rendering begins.
        import threading
        gate = threading.Event()
        blocking = server.pool.submit(gate.wait, 10)
        source = self.upload()
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source'))
        jid = response.json['id']
        response = self.client.post('/api/jobs/' + jid + '/cancel')
        self.assertEqual(response.status_code, 200)
        gate.set(); blocking.result(timeout=10)
        job = self.wait(jid)
        self.assertEqual(job['status'], 'canceled', job)

    def test_05_portrait_sizing(self):
        self.assertEqual(server.output_size(dict(width=720, height=1280), '1440'), (1440, 2560))
        self.assertEqual(server.output_size(dict(width=1920, height=1080), '2160'), (3840, 2160))

    def test_06_silent_video_and_running_cancellation(self):
        silent = self.root / 'silent.mp4'
        subprocess.run([server.FFMPEG, '-v', 'error', '-y', '-i', str(self.fixture),
                        '-an', '-c:v', 'copy', str(silent)], check=True,
                       creationflags=server.NO_WINDOW)
        response = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(silent.read_bytes()), 'silent.mp4')})
        source = response.json
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source'))
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertFalse(job['result']['has_audio'])
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='2160'))
        jid = response.json['id']
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = self.client.get('/api/jobs/' + jid).json
            if current['status'] == 'running':
                break
            time.sleep(.01)
        self.assertEqual(current['status'], 'running')
        self.client.post('/api/jobs/' + jid + '/cancel')
        self.assertEqual(self.wait(jid)['status'], 'canceled')

    def test_07_motion_interpolation_adds_frames_and_preserves_audio(self):
        video = self.root / 'motion30.mp4'
        subprocess.run([server.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x90:rate=30', '-f', 'lavfi', '-i',
                        'sine=frequency=500:sample_rate=48000', '-t', '1',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                        str(video)], check=True, creationflags=server.NO_WINDOW)
        source = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(video.read_bytes()), 'motion30.mp4')}).json
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
            engine='interpolate', target_fps=60))
        self.assertEqual(response.status_code, 202, response.json)
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(job['result']['fps'], 60)
        self.assertEqual((job['result']['width'], job['result']['height']), (160, 90))
        self.assertTrue(job['result']['has_audio'])
        self.assertLess(abs(job['result']['duration'] - source['duration']), .04)
        output = self.storage / job['id'] / 'output.mp4'
        frames = subprocess.run([server.FFMPEG, '-v', 'error', '-i', str(output), '-map', '0:v:0',
                                 '-f', 'framemd5', '-'], check=True, capture_output=True,
                                creationflags=server.NO_WINDOW).stdout.decode().splitlines()
        hashes = [line.split(',')[-1].strip() for line in frames if line and not line.startswith('#')]
        self.assertEqual(len(hashes), 60)
        # Interpolated frames must contain new motion detail, not repeated adjacent frames.
        self.assertGreater(sum(hashes[i] != hashes[i-1] and hashes[i] != hashes[i+1]
                               for i in range(1, len(hashes)-1, 2)), 20)
        with self.client.get(job['result']['url'] + '?download=1') as download:
            self.assertEqual(download.status_code, 200)
            self.assertGreater(len(download.data), 1000)
        invalid = self.client.post('/api/jobs', json=dict(source_id=source['id'],
                                    engine='interpolate', target_fps=30))
        self.assertEqual(invalid.status_code, 400)
        high = self.upload()
        self.assertEqual(self.client.post('/api/jobs', json=dict(source_id=high['id'],
                         engine='interpolate', target_fps=60)).status_code, 400)
        response = self.client.post('/api/jobs', json=dict(source_id=high['id'],
                                    engine='interpolate', target_fps=120))
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(job['result']['fps'], 120)

    @unittest.skipUnless(server.RIFE_EXE and server.RIFE_MODEL.is_dir(), 'RIFE engine not installed')
    def test_08_rife_preview_gpu_real_frames_and_audio(self):
        video = self.root / 'preview-source.mp4'
        subprocess.run([server.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=160x90:rate=12', '-f', 'lavfi', '-i',
                        'aevalsrc=sin(2*PI*(300*t+150*t*t)):s=48000', '-t', '5',
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac',
                        str(video)], check=True, creationflags=server.NO_WINDOW)
        source = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(video.read_bytes()), 'preview-source.mp4')}).json
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
            engine='interpolate', interpolation_method='rife', target_fps=60,
            preview=True, preview_start=1, preview_seconds=3))
        self.assertEqual(response.status_code, 202, response.json)
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(job['result']['fps'], 60)
        self.assertTrue(job['result']['has_audio'])
        self.assertAlmostEqual(job['result']['duration'], 3, delta=.06)
        self.assertEqual(job['options']['preview_start'], 1)
        self.assertEqual(job['options']['clip_duration'], 3)
        self.assertFalse((self.storage / job['id'] / 'frames').exists())
        self.assertFalse((self.storage / job['id'] / 'enhanced').exists())
        output = self.storage / job['id'] / 'output.mp4'
        decoded = subprocess.run([server.FFMPEG, '-v', 'error', '-i', str(output), '-map', '0:v:0',
                                  '-f', 'framemd5', '-'], capture_output=True, check=True,
                                 creationflags=server.NO_WINDOW).stdout.decode().splitlines()
        hashes = [line.split(',')[-1].strip() for line in decoded if line and not line.startswith('#')]
        self.assertEqual(len(hashes), 180)
        self.assertGreater(len(set(hashes)), 60)
        def image_at(path, seconds):
            return subprocess.run([server.FFMPEG, '-v', 'error', '-ss', str(seconds), '-i', str(path),
                                   '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                  capture_output=True, check=True, creationflags=server.NO_WINDOW).stdout
        actual = image_at(output, 0)
        chosen = image_at(video, 1)
        beginning = image_at(video, 0)
        self.assertEqual(len(actual), len(chosen))
        error = lambda x, y: sum(abs(a-b) for a, b in zip(x, y))
        self.assertLess(error(actual, chosen), error(actual, beginning))
        def zero_crossings(path, seconds):
            import array
            raw = subprocess.run([server.FFMPEG, '-v', 'error', '-ss', str(seconds), '-i', str(path),
                                  '-t', '0.1', '-vn', '-ac', '1', '-f', 's16le', '-'],
                                 capture_output=True, check=True, creationflags=server.NO_WINDOW).stdout
            data = array.array('h'); data.frombytes(raw)
            return sum(data[i-1] < 0 <= data[i] for i in range(1, len(data)))
        result_tone = zero_crossings(output, .15)
        selected_tone = zero_crossings(video, 1.15)
        beginning_tone = zero_crossings(video, .15)
        self.assertLess(abs(result_tone - selected_tone), abs(result_tone - beginning_tone))
        with self.client.get(f'/api/jobs/{job["id"]}/before') as poster:
            self.assertEqual(poster.status_code, 200)
        log = (self.storage / job['id'] / 'rife.log').read_bytes().decode('utf-8', 'replace')
        self.assertIn('NVIDIA', log)

    def test_09_preview_bounds_and_end_of_file(self):
        source = self.upload()
        for fields in [dict(preview=True, preview_start=-1), dict(preview=True, preview_start=1),
                       dict(preview=True, preview_start=0, preview_seconds=2),
                       dict(preview=True, preview_start='NaN')]:
            r = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source', **fields))
            self.assertEqual(r.status_code, 400, r.json)
        r = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source',
                             preview=True, preview_start=0, preview_seconds=3))
        self.assertEqual(r.status_code, 202, r.json)
        job = self.wait(r.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertLessEqual(job['options']['clip_duration'], source['duration'])
        self.assertTrue(job['options']['preview'])

    @unittest.skipUnless(server.RIFE_EXE and server.RIFE_MODEL.is_dir(), 'RIFE engine not installed')
    def test_10_rife_120fps_and_cancel(self):
        source = self.upload()
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
                                    engine='interpolate', interpolation_method='rife', target_fps=120))
        job = self.wait(response.json['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(job['result']['fps'], 120)
        self.assertTrue(job['result']['has_audio'])
        video = self.root / 'cancel-rife.mp4'
        subprocess.run([server.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc2=size=320x180:rate=24', '-t', '4', '-c:v', 'libx264',
                        '-preset', 'ultrafast', str(video)], check=True, creationflags=server.NO_WINDOW)
        source = self.client.post('/api/uploads', data={
            'file': (io.BytesIO(video.read_bytes()), 'cancel-rife.mp4')}).json
        response = self.client.post('/api/jobs', json=dict(source_id=source['id'],
                                    engine='interpolate', interpolation_method='rife', target_fps=120))
        jid = response.json['id']
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            job = self.client.get('/api/jobs/' + jid).json
            if job['message'].startswith('RIFE 正在生成中间帧'):
                break
            if job['status'] not in {'queued', 'running'}:
                self.fail(f'RIFE exited before cancellation: {job}')
            time.sleep(.03)
        self.assertTrue(job['message'].startswith('RIFE 正在生成中间帧'), job)
        self.client.post('/api/jobs/' + jid + '/cancel')
        job = self.wait(jid)
        self.assertEqual(job['status'], 'canceled', job)
        self.assertFalse((self.storage / jid / 'frames').exists())
        self.assertFalse((self.storage / jid / 'enhanced').exists())

    def test_11_local_origin_and_host_protection(self):
        r = self.client.post('/api/uploads', data={'file': (io.BytesIO(b'x'), 'evil.mp4')},
                             headers={'Origin': 'https://evil.example'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.post('/api/jobs', json={},
                         headers={'Origin': 'http://localhost.evil.example'}).status_code, 403)
        self.assertEqual(self.client.post('/api/jobs', json={},
                         headers={'Origin': 'null'}).status_code, 403)
        self.assertEqual(self.client.post('/api/jobs', json={},
                         environ_overrides={'HTTP_ORIGIN': ''}).status_code, 403)
        self.assertEqual(self.client.get('/api/health',
                         headers={'Host': 'localhost.evil.example'}).status_code, 403)
        self.assertEqual(self.client.get('/api/health',
                         headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.client.get('/api/health').status_code, 200)

    def test_12_storage_cleanup_keeps_referenced_sources(self):
        source = self.upload()
        first = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source')).json
        second = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source')).json
        self.assertEqual(self.wait(first['id'])['status'], 'done')
        self.assertEqual(self.wait(second['id'])['status'], 'done')
        old = time.time() - 10 * 86400
        server.jobs[first['id']]['finished'] = old
        info = self.storage / source['id'] / 'source.json'
        import os
        os.utime(info, (old, old))
        plan = self.client.post('/api/storage/plan', json=dict(days=7, include_sources=True)).json
        self.assertGreaterEqual(plan['job_count'], 1)
        self.assertEqual(plan['source_count'], 0)
        response = self.client.post('/api/storage/cleanup', json=dict(token=plan['token']))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertFalse((self.storage / first['id']).exists())
        self.assertTrue(info.exists())
        self.assertTrue((self.storage / second['id']).exists())
        self.assertEqual(self.client.post('/api/storage/cleanup', json=dict(token=plan['token'])).status_code, 400)
        server.jobs[second['id']]['finished'] = old
        plan = self.client.post('/api/storage/plan', json=dict(days=7, include_sources=True)).json
        self.assertEqual(plan['source_count'], 1)
        response = self.client.post('/api/storage/cleanup', json=dict(token=plan['token']))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertFalse(info.exists())
        self.assertEqual(self.client.get('/api/storage').status_code, 200)

    def test_13_retry_logs_queue_and_expired_cleanup(self):
        import threading
        source = self.upload()
        gate = threading.Event()
        blocking = server.pool.submit(gate.wait, 10)
        first = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source')).json
        second = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source')).json
        self.assertGreaterEqual(self.client.get('/api/jobs/' + second['id']).json['ahead'], 1)
        self.client.post('/api/jobs/' + first['id'] + '/cancel')
        gate.set(); blocking.result(timeout=10)
        self.assertEqual(self.wait(first['id'])['status'], 'canceled')
        self.assertEqual(self.wait(second['id'])['status'], 'done')
        log_path = self.storage / first['id'] / 'ffmpeg.log'
        log_path.write_text('old' * 5000 + 'TAIL', encoding='utf-8')
        logs = self.client.get('/api/jobs/' + first['id'] + '/logs')
        self.assertEqual(logs.status_code, 200)
        self.assertIn('TAIL', logs.json['logs'])
        self.assertLess(len(logs.json['logs']), 12100)
        retry = self.client.post('/api/jobs/' + first['id'] + '/retry')
        self.assertEqual(retry.status_code, 202, retry.json)
        self.assertEqual(self.wait(retry.json['id'])['status'], 'done')
        self.assertEqual(self.client.post('/api/jobs/' + second['id'] + '/retry').status_code, 400)
        plan = self.client.post('/api/storage/plan', json=dict(days=0, include_sources=True)).json
        server.cleanup_plans[plan['token']]['expires'] = time.time() - 1
        self.assertEqual(self.client.post('/api/storage/cleanup', json=dict(token=plan['token'])).status_code, 400)

    def test_14_cleanup_rejects_new_reference(self):
        source = self.upload()
        plan = self.client.post('/api/storage/plan', json=dict(days=0, include_sources=True)).json
        self.assertIn(source['id'], server.cleanup_plans[plan['token']]['sources'])
        job = self.client.post('/api/jobs', json=dict(source_id=source['id'], resolution='source')).json
        self.assertEqual(self.client.post('/api/storage/cleanup', json=dict(token=plan['token'])).status_code, 400)
        self.assertEqual(self.wait(job['id'])['status'], 'done')
        self.assertTrue((self.storage / source['id'] / 'source.json').exists())

    def test_15_history_pagination_and_assets(self):
        fake = {f'{i:032x}': dict(id=f'{i:032x}', status='done', created=i)
                for i in range(45)}
        with patch.object(server, 'jobs', fake):
            first = self.client.get('/api/jobs').json
            self.assertEqual(first['total'], 45)
            self.assertEqual(len(first['jobs']), 30)
            second = self.client.get('/api/jobs?limit=20&offset=20').json
            self.assertEqual([j['created'] for j in second['jobs']], list(range(24, 4, -1)))
            self.assertEqual(self.client.get('/api/jobs?limit=201').status_code, 400)
            self.assertEqual(self.client.get('/api/jobs?offset=-1').status_code, 400)
        for path in ('/history.html', '/history.js', '/history.css', '/common.js', '/studio-lake.webp'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                if path.endswith('.webp'):
                    self.assertEqual(response.mimetype, 'image/webp')

    def test_16_recovery_cleans_transient_frames_only(self):
        done_id, failed_id = uuid.uuid4().hex, uuid.uuid4().hex
        for jid, status in ((done_id, 'done'), (failed_id, 'failed')):
            folder = self.storage / jid
            (folder / 'frames').mkdir(parents=True)
            (folder / 'enhanced').mkdir()
            (folder / 'frames' / '00000001.png').write_bytes(b'frame')
            (folder / 'enhanced' / '00000001.png').write_bytes(b'frame')
            (folder / 'output.mp4').write_bytes(b'partial')
            (folder / 'ffmpeg.log').write_text('diagnostic', encoding='utf-8')
            server.clean_job_artifacts(dict(id=jid, status=status))
            self.assertFalse((folder / 'frames').exists())
            self.assertFalse((folder / 'enhanced').exists())
            self.assertEqual((folder / 'output.mp4').exists(), status == 'done')
            self.assertTrue((folder / 'ffmpeg.log').exists())

    def test_17_filtered_job_page_has_global_counts(self):
        records = {}
        for number, (name, engine, status) in enumerate([
            ('旅行.MP4', 'ai', 'failed'), ('旅行.mp4', 'standard', 'canceled'),
            ('旅行.mp4', 'interpolate', 'failed'), ('旅行.mp4', 'standard', 'done'),
            ('夜景.mp4', 'ai', 'failed'), ('夜景.mp4', 'interpolate', 'queued'),
        ]):
            identifier = f'{number:032x}'
            records[identifier] = dict(id=identifier, name=name, created=number, status=status,
                                       options=dict(engine=engine), _cancel=object())
        with patch.object(server, 'jobs', records):
            params = dict(q=' 旅行.Mp4 ', status='failed', type='enhance', limit=1, offset=1)
            response = self.client.get('/api/jobs', query_string=params)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['total'], 2)
            self.assertEqual(response.json['counts'], dict(all=6, active=1, done=1, failed=4))
            self.assertEqual([item['created'] for item in response.json['jobs']], [0])
            self.assertNotIn('_cancel', response.json['jobs'][0])
            self.assertEqual(self.client.get('/api/jobs?type=frames').json['total'], 0)
            self.assertEqual(self.client.get('/api/jobs?status=invalid').status_code, 400)
            self.assertEqual(self.client.get('/api/jobs?type=invalid').status_code, 400)

    def test_18_startup_restores_history_and_marks_interrupted_jobs(self):
        storage = self.root / 'recovery'
        with patch.object(server, 'DATA', storage), patch.object(server, 'jobs', {}):
            server.restore_jobs()
            self.assertTrue(storage.is_dir())
            saved = {}
            for status in ('done', 'queued', 'running', 'canceling'):
                identifier = uuid.uuid4().hex
                folder = storage / identifier
                (folder / 'frames').mkdir(parents=True)
                (folder / 'output.mp4').write_bytes(b'output')
                server.write_json(folder / 'job.json', dict(id=identifier, status=status, created=1))
                saved[identifier] = 'done' if status == 'done' else 'failed'
            server.restore_jobs()
            self.assertEqual(set(server.jobs), set(saved))
            for identifier, expected in saved.items():
                folder = storage / identifier
                self.assertEqual(server.jobs[identifier]['status'], expected)
                self.assertEqual(server.read_json(folder / 'job.json')['status'], expected)
                self.assertEqual((folder / 'output.mp4').exists(), expected == 'done')
                self.assertFalse((folder / 'frames').exists())


if __name__ == '__main__':
    unittest.main()
