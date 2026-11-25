(() => {
  'use strict';
  function initialize() {
    document.querySelectorAll('[data-home-leaf-stack]').forEach(root => {
      const stage = root.querySelector('[data-stack-stage]');
      const cards = Array.from(root.querySelectorAll('[data-stack-card]'));
      if (!stage || !cards.length) return;
      const pauseButton = root.querySelector('[data-stack-action="pause"]');
      const pauseIcon = root.querySelector('[data-stack-pause-icon]');
      const label = root.querySelector('[data-stack-label]');
      const count = root.querySelector('[data-stack-count]');
      const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
      let active = 0, stackStep = 1, direction = 'left', timer = null, frame = null;
      let animating = false, paused = motion.matches, hovered = false, focused = false, suspended = false;
      let pressed = false, dragging = false, pointer = null, startX = 0, startY = 0, delta = 0;

      function update() {
        cards.forEach((card, index) => {
          const position = ((index - active) * stackStep + cards.length) % cards.length;
          card.dataset.pos = String(Math.min(position, 3));
          card.setAttribute('aria-hidden', String(position !== 0));
        });
        if (label) label.textContent = cards[active].dataset.label || '';
        if (count) count.textContent = `${active + 1} / ${cards.length}`;
      }
      function stop() { clearInterval(timer); timer = null; }
      function play() {
        stop();
        if (cards.length < 2 || paused || hovered || focused || suspended || document.hidden || pressed) return;
        timer = setInterval(() => {
          if (advance(direction)) direction = direction === 'left' ? 'right' : 'left';
        }, 4500);
      }
      function updatePause() {
        if (!pauseButton) return;
        pauseButton.setAttribute('aria-label', paused ? pauseButton.dataset.playLabel : pauseButton.dataset.pauseLabel);
        pauseButton.setAttribute('aria-pressed', String(paused));
        if (pauseIcon) {
          pauseIcon.classList.toggle('bi-play-fill', paused);
          pauseIcon.classList.toggle('bi-pause-fill', !paused);
        }
      }
      function advance(exitDirection, step = 1) {
        if (animating || cards.length < 2) return false;
        animating = true;
        const outgoing = cards[active];
        outgoing.classList.remove('leaf-stack-dragging');
        outgoing.style.transform = '';
        outgoing.classList.add(exitDirection === 'left' ? 'leaf-stack-exit-left' : 'leaf-stack-exit-right');
        stackStep = step < 0 ? -1 : 1;
        active = (active + step + cards.length) % cards.length;
        update();
        setTimeout(() => {
          outgoing.classList.remove('leaf-stack-exit-left', 'leaf-stack-exit-right');
          animating = false;
        }, motion.matches ? 0 : 550);
        return true;
      }
      function finish(cancelled = false) {
        if (!pressed) return;
        pressed = false;
        if (frame !== null) cancelAnimationFrame(frame);
        frame = null;
        if (stage.hasPointerCapture(pointer)) stage.releasePointerCapture(pointer);
        const outgoing = cards[active];
        outgoing.classList.remove('leaf-stack-dragging');
        outgoing.style.transform = '';
        const threshold = Math.min(70, stage.getBoundingClientRect().width * .2);
        if (!cancelled && dragging && Math.abs(delta) > threshold) advance(delta < 0 ? 'left' : 'right', delta < 0 ? 1 : -1);
        dragging = false;
        pointer = null;
        play();
      }
      stage.addEventListener('pointerdown', event => {
        if (animating || pressed || cards.length < 2 || event.isPrimary === false || (event.button !== undefined && event.button !== 0)) return;
        pressed = true;
        pointer = event.pointerId;
        startX = event.clientX;
        startY = event.clientY;
        delta = 0;
        stage.setPointerCapture(pointer);
        stop();
      });
      stage.addEventListener('pointermove', event => {
        if (!pressed || event.pointerId !== pointer) return;
        delta = event.clientX - startX;
        const vertical = Math.abs(event.clientY - startY);
        if (!dragging && vertical > 10 && vertical > Math.abs(delta)) { finish(true); return; }
        if (!dragging && Math.abs(delta) > 8 && Math.abs(delta) > vertical) {
          dragging = true;
          stage.setPointerCapture(pointer);
          cards[active].classList.add('leaf-stack-dragging');
        }
        if (dragging && frame === null) {
          frame = requestAnimationFrame(() => {
            frame = null;
            if (dragging) cards[active].style.transform = `translate3d(${delta}px, 0, 0) rotate(${delta * .04}deg)`;
          });
        }
      });
      stage.addEventListener('pointerup', event => { if (event.pointerId === pointer) finish(); });
      stage.addEventListener('pointercancel', event => { if (event.pointerId === pointer) finish(true); });
      root.querySelector('[data-stack-action="previous"]')?.addEventListener('click', () => { advance('right', -1); play(); });
      root.querySelector('[data-stack-action="next"]')?.addEventListener('click', () => { advance('left'); play(); });
      pauseButton?.addEventListener('click', () => { paused = !paused; updatePause(); play(); });
      stage.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', ' '].includes(event.key)) return;
        event.preventDefault();
        if (event.key === ' ') { paused = !paused; updatePause(); }
        else advance(event.key === 'ArrowLeft' ? 'right' : 'left', event.key === 'ArrowLeft' ? -1 : 1);
        play();
      });
      root.addEventListener('mouseenter', () => { hovered = true; stop(); });
      root.addEventListener('mouseleave', () => { hovered = false; play(); });
      root.addEventListener('focusin', () => { focused = true; stop(); });
      root.addEventListener('focusout', event => { focused = root.contains(event.relatedTarget); play(); });
      document.addEventListener('visibilitychange', () => { if (document.hidden) finish(true); play(); });
      window.addEventListener('pagehide', () => { suspended = true; finish(true); stop(); });
      window.addEventListener('pageshow', () => { suspended = false; play(); });
      motion.addEventListener('change', () => { if (motion.matches) paused = true; updatePause(); play(); });
      if (cards.length < 2) root.querySelectorAll('button').forEach(button => { button.disabled = true; });
      update();
      updatePause();
      play();
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, { once: true });
  else initialize();
})();
