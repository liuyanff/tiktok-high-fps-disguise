/* Decorative effects are optional. No media or task state depends on animation. */
(() => {
  if (!window.gsap || !window.matchMedia) return;
  const media = gsap.matchMedia();
  const drop = document.querySelector('#dropzone');
  const art = drop.querySelector('.preview-art');
  const toggle = document.querySelector('#sceneToggle');
  const clock = drop.querySelector('.viewfinder span');
  const marker = drop.querySelector('.viewfinder b');
  let userPaused = false;
  let firstVisit = true;

  media.add('(prefers-reduced-motion: no-preference)', () => {
    const cleanup = [];
    const on = (node, event, fn) => {
      node.addEventListener(event, fn);
      cleanup.push(() => node.removeEventListener(event, fn));
    };

    if (firstVisit) {
      firstVisit = false;
      gsap.timeline({ defaults: { ease: 'power3.out', clearProps: 'opacity,transform' } })
        .from('.intro h1, .tool-navigation', { opacity: 0, y: 9, duration: .44, stagger: .05 })
        .from('.media-card, .settings-card', { opacity: 0, y: 18, duration: .56, stagger: .08 }, .07)
        .from('.drop-content > *', { opacity: 0, y: 12, duration: .48, stagger: .055 }, .19)
        .from('.viewfinder, .source-metrics > div', { opacity: 0, y: 5, duration: .4, stagger: .04 }, .3);
    }

    const drift = gsap.to(art, { scale: 1.055, duration: 14, ease: 'sine.inOut', yoyo: true, repeat: -1 });
    const pad = value => String(value).padStart(2, '0');
    let inView = true, running = false, elapsed = 0, start = 0, raf, lastFrame = -1;
    // A 24 fps viewfinder timecode for the empty preview only.
    function tick(now) {
      const position = ((elapsed + Math.max(0, now - start)) % 16000) / 16000;
      const frame = Math.floor(position * 16 * 24);
      if (frame !== lastFrame) {
        lastFrame = frame;
        clock.textContent = '00:00:' + pad(Math.floor(frame / 24)) + ':' + pad(frame % 24);
        marker.style.transform = 'translateX(' + position * 100 + '%)';
      }
      raf = requestAnimationFrame(tick);
    }
    function center() {
      art.style.removeProperty('--pan-x');
      art.style.removeProperty('--pan-y');
    }
    function update() {
      const play = !userPaused && !document.hidden && !drop.hidden && inView;
      drop.classList.toggle('scene-live', play);
      drift.paused(!play);
      if (running === play) return;
      running = play;
      if (play) {
        start = performance.now();
        raf = requestAnimationFrame(tick);
      } else {
        elapsed += performance.now() - start;
        cancelAnimationFrame(raf);
        center();
      }
    }
    function renderToggle() {
      toggle.title = userPaused ? '播放背景动画' : '暂停背景动画';
      toggle.setAttribute('aria-label', toggle.title);
      toggle.classList.toggle('paused', userPaused);
    }
    toggle.hidden = false;
    renderToggle();
    on(toggle, 'click', () => {
      userPaused = !userPaused;
      renderToggle();
      update();
    });
    const source = new MutationObserver(update);
    source.observe(drop, { attributes: true, attributeFilter: ['hidden'] });
    on(document, 'visibilitychange', update);
    if ('IntersectionObserver' in window) {
      const viewport = new IntersectionObserver(([entry]) => {
        inView = entry.isIntersecting;
        update();
      });
      viewport.observe(drop);
      cleanup.push(() => viewport.disconnect());
    }
    update();

    on(drop, 'pointermove', event => {
      if (!running || event.pointerType !== 'mouse') return;
      const rect = drop.getBoundingClientRect();
      art.style.setProperty('--pan-x', (0.5 - (event.clientX - rect.left) / rect.width) * 14 + 'px');
      art.style.setProperty('--pan-y', (0.5 - (event.clientY - rect.top) / rect.height) * 10 + 'px');
    });
    on(drop, 'pointerleave', center);
    return () => {
      cancelAnimationFrame(raf);
      source.disconnect();
      cleanup.forEach(remove => remove());
      toggle.hidden = true;
      drop.classList.remove('scene-live');
      center();
      clock.textContent = '00:00:00:00';
      marker.style.removeProperty('transform');
    };
  });
})();
