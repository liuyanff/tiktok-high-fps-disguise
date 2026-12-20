"""Optional Chrome end-to-end test. Run from the project root after the Node tests."""
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import server


OUTPUT = Path('test-results').resolve()


def exercise_motion(browser, base):
    page = browser.new_page(viewport={'width': 1366, 'height': 860}, reduced_motion='no-preference')
    page.set_default_timeout(6000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(base)
    page.wait_for_selector('#dropzone.scene-live')
    page.wait_for_function("document.querySelector('.viewfinder span').textContent > '00:00:01:00'")
    page.screenshot(path=OUTPUT / 'motion-home.png')
    page.click('#sceneToggle')
    stamp = page.inner_text('.viewfinder span')
    page.wait_for_function("getComputedStyle(document.querySelector('.flock')).animationPlayState === 'paused'")
    page.click('[data-mode="enhance"]')
    page.click('[data-mode="interpolate"]')
    page.click('[data-mode="frames"]')
    assert page.is_visible('#frameSettings') and page.inner_text('.viewfinder span') == stamp
    page.click('#sceneToggle')
    page.wait_for_function("stamp => document.querySelector('.viewfinder span').textContent !== stamp", arg=stamp)
    page.set_viewport_size({'width': 375, 'height': 810})
    page.wait_for_function("document.querySelector('.frame-visual').getAnimations({subtree:true}).length === 0")
    page.screenshot(path=OUTPUT / 'motion-mobile.png', full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.set_input_files('#fileInput', OUTPUT / 'mp4/60.mp4')
    page.wait_for_function("!document.querySelector('#dropzone').classList.contains('scene-live')")
    assert page.is_hidden('#sceneToggle')
    page.click('#processBtn')
    page.wait_for_selector('#downloadBtn')
    assert page.evaluate("getComputedStyle(document.querySelector('.result-check svg')).animationName === 'checkmark'")
    page.goto(base + 'history.html')
    page.wait_for_selector('.task-row.initial')
    page.click('#nextPage')
    page.wait_for_selector('.task-row.next')
    page.click('#prevPage')
    page.wait_for_selector('.task-row.previous')
    page.click('[data-status="failed"]')
    page.wait_for_selector('.task-row.filter')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors, errors
    page.close()
    print('Animated landscape, pause, resume, file selection, completion and history transitions passed')


def exercise(browser, base):
    page = browser.new_page(viewport={'width': 1366, 'height': 820}, reduced_motion='reduce')
    errors, requests = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda request: requests.append(request.url))
    page.on('response', lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None)
    page.set_default_timeout(6000)
    page.goto(base)
    page.wait_for_load_state('networkidle')
    page.click('#setupButton')
    page.wait_for_function("document.querySelector('#setupService').textContent === '已连接'")
    assert page.inner_text('#setupFfmpeg') == '已检测到'
    page.click('#closeSetup')
    page.route('**/api/health', lambda route: route.abort())
    page.click('#setupButton')
    page.wait_for_function("document.querySelector('#setupService').textContent === '未连接'")
    assert page.inner_text('#setupAi') == '无法检查'
    page.unroute('**/api/health')
    page.click('#checkSetup')
    page.wait_for_function("document.querySelector('#setupService').textContent === '已连接'")
    page.click('#closeSetup')
    assert page.is_hidden('#sceneToggle')
    assert page.evaluate("getComputedStyle(document.querySelector('.frame-arrow svg')).animationName === 'none'")
    assert not any('/api/jobs' in url for url in requests)
    page.click('[data-help]')
    page.click('#helpDone')
    page.click('[data-frame-output="legacy"]')
    assert page.is_hidden('#previewSettings') and '浏览器' in page.inner_text('#privacyLine')
    page.set_input_files('#fileInput', OUTPUT / 'mp4/60.mp4')
    page.click('#processBtn')
    page.wait_for_selector('#downloadBtn')
    assert page.get_attribute('#downloadBtn', 'href').startswith('blob:')
    assert not any('/api/uploads' in url for url in requests)
    print('Browser-only MP4 passed')

    page.click('[data-mode="enhance"]')
    page.set_input_files('#fileInput', OUTPUT / 'mp4/30.mp4')
    page.click('[data-look="warm"]')
    page.click('[data-preview="sample"]')
    page.click('#resetSettings')
    assert page.is_hidden('#sampleControls') and page.is_visible('[data-look="natural"].selected')
    page.click('[data-resolution="source"]')
    page.click('[data-preview="sample"]')
    page.fill('#previewStart', '0.2')
    for mode in ('enhance', 'interpolate'):
        if mode == 'interpolate':
            page.click('[data-mode="interpolate"]')
            page.click('[data-target-fps="120"]')
            page.click('#resetSettings')
            assert page.is_visible('[data-target-fps="60"].selected')
            page.click('[data-interpolation="cpu"]')
            page.click('[data-preview="sample"]')
            page.fill('#previewStart', '0.2')
        for width in (1366, 1024, 790, 390, 320, 1366):
            page.set_viewport_size({'width': width, 'height': 820})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (mode, width)
        page.screenshot(path=OUTPUT / (mode + '.png'), full_page=True)
        page.click('#processBtn')
        page.wait_for_selector('#resultPanel:not([hidden]), #errorBanner:not([hidden])', timeout=60000)
        assert page.is_hidden('#errorBanner'), page.inner_text('#errorText')
        page.click('#compareBtn')
        page.wait_for_selector('#compareControls')
        page.click('#nextFrame')
        page.wait_for_function('!beforeVideo.seeking && !afterVideo.seeking')
        before, after = page.evaluate('[beforeVideo.currentTime, afterVideo.currentTime]')
        expected = 1 / (60 if mode == 'interpolate' else 30)
        assert abs(after - expected) < .001 and abs(before - after - .2) < .001, (before, after)
        page.click('#previousFrame')
        assert page.evaluate('afterVideo.currentTime') < .001
        page.click('#comparePlay')
        page.wait_for_function('afterVideo.currentTime > .08')
        page.click('#comparePlay')
        assert page.evaluate('beforeVideo.paused && afterVideo.paused')
        assert page.evaluate('Math.abs(beforeVideo.currentTime - afterVideo.currentTime - .2) < .002')
        page.locator('#comparison').screenshot(path=OUTPUT / 'compare.png')
        page.set_viewport_size({'width': 320, 'height': 770})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.set_viewport_size({'width': 1366, 'height': 820})
        page.click('#compareBtn')
        assert page.get_attribute('#beforeVideo', 'src') is None
        print(mode, 'preview, synchronized playback and step passed', before, after)
    assert sum('/api/uploads' in url for url in requests) == 1
    page.click('#disguiseResult')
    page.wait_for_selector('#frameSettings')
    page.wait_for_selector('#processBtn:enabled')
    assert '60' in page.inner_text('#metricFps')

    # Generate a queue fixture without modifying the real library.
    with server.lock:
        seed = next(iter(server.jobs.values()))
        for i in range(9):
            jid = f'{i:032x}'
            (server.DATA / jid).mkdir()
            server.jobs[jid] = dict(seed, id=jid, status='failed', result=None, created=time.time() + i,
                                    name=f'sample-{i}.mp4', message='Test failure')
    with page.context.expect_page() as opened:
        page.click('nav a[href="/history.html"]')
    assert page.is_visible('#loadedPreview')
    page = opened.value
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('response', lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None)
    page.set_default_timeout(6000)
    page.wait_for_selector('.task-row')
    assert page.inner_text('[data-status="all"] span') == '12'
    assert page.locator('.task-row').count() == 8
    page.click('#nextPage')
    page.wait_for_function('document.querySelectorAll(".task-row").length === 4')
    page.click('[data-status="done"]')
    page.wait_for_function('document.querySelectorAll(".task-row").length === 3')
    page.select_option('#typeFilter', 'interpolate')
    page.wait_for_function('document.querySelectorAll(".task-row").length === 1')
    page.click('.task-name')
    page.wait_for_function('detailVideo.readyState >= 1')
    page.click('#closeDetail')
    page.select_option('#typeFilter', 'frames')
    page.wait_for_function('document.querySelector(".task-name")?.textContent === "60.mp4"')
    assert not page.locator('.row-download').count()
    page.click('[data-status="active"]')
    page.click('.empty-state button')
    page.fill('#search', 'sample-8')
    page.wait_for_function('document.querySelectorAll(".task-row").length === 1 && document.querySelector(".task-name").textContent === "sample-8.mp4"')
    page.click('.row-button')
    page.click('text=查看日志')
    page.wait_for_selector('#logDialog[open]')
    assert 'Test failure' in page.inner_text('#logMessage')
    page.click('#closeLog')
    page.click('.row-button')
    page.click('text=使用原设置重试')
    page.wait_for_function("document.querySelector('[data-status=all] span').textContent === '13'")
    page.wait_for_function("document.querySelector('[data-status=active] span').textContent === '0'", timeout=30000)
    assert page.inner_text('[data-status="done"] span') == '4'
    # Leave a job detail open as it moves out of the active filter.
    with server.lock:
        server.jobs[jid].update(status='running', progress=44, started=time.time() - 20)
    page.click('[data-status="active"]')
    page.wait_for_selector('progress')
    page.click('.task-name')
    page.wait_for_function('detailBody.textContent.includes("44%")')
    with server.lock:
        server.jobs[jid].update(status='done', progress=100, result=seed['result'], message='Complete')
    page.wait_for_function('detailVideo.readyState >= 1', timeout=10000)
    page.evaluate('detailVideo.currentTime = 0.1')
    page.wait_for_function('!detailVideo.seeking')
    page.evaluate("window.dispatchEvent(new StorageEvent('storage'))")
    page.wait_for_function('!document.querySelector("#refresh").disabled')
    assert page.evaluate('detailVideo.currentTime') >= .099
    page.click('#closeDetail')
    page.context.set_offline(True)
    page.click('#refresh')
    page.wait_for_selector('.connection.offline')
    page.click('[data-status="all"]')
    page.wait_for_function('document.querySelector(".task-name")?.textContent === "60.mp4"')
    page.context.set_offline(False)
    page.click('#refresh')
    page.wait_for_selector('.connection:not(.offline)')
    print('Live detail, preview continuity and offline fallback passed')
    assert not errors, errors
    print('History merging, filters, pagination, preview, logs and retry passed')
    page.close()


def exercise_export(browser, base):
    page = browser.new_page(viewport={'width': 1366, 'height': 820}, reduced_motion='reduce')
    errors, uploads = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda request: uploads.append(request.url) if '/api/uploads' in request.url else None)
    page.set_default_timeout(15000)
    page.goto(base)
    page.wait_for_selector('[data-frame-output="60"].selected')
    page.wait_for_function("document.querySelector('#setupFfmpeg').textContent === '已检测到'")
    page.set_input_files('#fileInput', OUTPUT / 'mp4/30.mp4')
    page.wait_for_selector('#errorBanner')
    assert page.is_disabled('#processBtn') and '30 FPS' in page.inner_text('#errorText')
    page.click('[data-frame-output="30"]')
    assert page.is_enabled('#processBtn') and page.is_hidden('#errorBanner')
    page.click('#resetSettings')
    page.set_input_files('#fileInput', OUTPUT / 'mp4/120.mp4')
    page.wait_for_selector('#processBtn:enabled')
    assert not uploads and '120' in page.inner_text('#fromFps') and page.inner_text('#toFps') == '60'
    for width in (320, 390, 1024, 1366):
        page.set_viewport_size({'width': width, 'height': 820})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=OUTPUT / 'export.png', full_page=True)
    page.click('[data-preview="sample"]')
    page.fill('#previewStart', '0.1')
    page.click('#processBtn')
    page.wait_for_selector('#prepareFull')
    assert '24 帧' in page.inner_text('#resultDescription'), page.inner_text('#resultDescription')
    page.click('[data-frame-output="30"]')
    page.click('#prepareFull')
    assert page.is_visible('[data-frame-output="60"].selected') and page.is_hidden('#sampleControls')
    page.click('#processBtn')
    page.wait_for_function("document.querySelector('#resultDescription').textContent.includes('30 帧')")
    assert '60 FPS' in page.inner_text('#resultDescription') and page.is_hidden('#disguiseResult')
    assert '60fps.mp4' in page.get_attribute('#downloadBtn', 'download')
    assert len(uploads) == 1
    page.click('#previewResult')
    assert page.inner_text('#videoBadge') == '原速版'
    page.click('#compareBtn')
    page.wait_for_selector('#compareControls')
    assert page.inner_text('#afterLabel') == '原速版'
    page.goto(base + 'history.html')
    page.select_option('#typeFilter', 'frames')
    page.wait_for_function("document.querySelector('#taskList').textContent.includes('原速导出')")
    page.click('.task-name')
    page.wait_for_selector('#detailActions .primary-button')
    assert 'AAC' in page.inner_text('#detailBody')
    assert not errors, errors
    page.close()
    print('Normal-speed export, validation, preview, full render, comparison and download history passed')


if __name__ == '__main__':
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with TemporaryDirectory(dir=OUTPUT) as folder, sync_playwright() as p:
        server.DATA = Path(folder)
        httpd = make_server('127.0.0.1', 0, server.app, threaded=True)
        Thread(target=httpd.serve_forever, daemon=True).start()
        browser = p.chromium.launch(channel='chrome')
        try:
            base = f'http://127.0.0.1:{httpd.server_port}/'
            exercise(browser, base)
            exercise_motion(browser, base)
            exercise_export(browser, base)
        finally:
            browser.close()
            httpd.shutdown()
            httpd.server_close()
            server.pool.shutdown(wait=True)
