/* Decorative effects never replace source numbers, labels, or scoring data. */
(() => {
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const seen = new WeakSet();
  const format = new Intl.NumberFormat('ru-RU');
  const counters = '.nv-ring b,.city-report-metrics dd,.sc-panel-stats b';
  let ringId = 0;
  function ring(el) {
    if(el.classList.contains('wm-ring-ready')) return;
    const value = Number(el.style.getPropertyValue('--p'));
    if(!Number.isFinite(value)) return;
    const id = 'wm-score-' + (++ringId);
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 112 112'); svg.setAttribute('width','112');svg.setAttribute('height','112');svg.setAttribute('aria-hidden','true');svg.classList.add('wm-ring-svg');
    // An actual chart also survives HTML-to-canvas PDF export, unlike conic gradients.
    const circumference = 2 * Math.PI * 51;
    svg.innerHTML = '<defs><linearGradient id="'+id+'" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#06b6d4"/><stop offset="1" stop-color="#10b981"/></linearGradient></defs><circle cx="56" cy="56" r="51" fill="none" stroke="#e2e8f0" stroke-width="10"/><circle cx="56" cy="56" r="51" fill="none" stroke="url(#'+id+')" stroke-width="10" stroke-dasharray="'+(Math.max(0,Math.min(100,value))*circumference/100)+' '+circumference+'" transform="rotate(-90 56 56)"/>';
    el.classList.add('wm-ring-ready');el.prepend(svg);
  }
  function count(el) {
    if(reducedMotion) return;
    if (seen.has(el) || !el.getClientRects().length || el.closest('.report-snapshot')) return;
    seen.add(el);
    const text = el.textContent;
    // Animate whole salary and vacancy counts only; percentages and ranges stay still.
    if (!/^\s*[\d\s\u00a0\u202f]+\s*(₽)?\s*$/.test(text)) return;
    const value = Number(text.replace(/[^\d]/g, ''));
    if (!Number.isFinite(value) || value <= 0) return;
    const overlay = document.createElement('span');
    overlay.className = 'wm-count-visual'; overlay.setAttribute('aria-hidden', 'true');
    el.classList.add('wm-counting'); el.append(overlay);
    let start;
    function frame(now) {
      start ??= now;
      const progress = Math.min(1, (now-start)/550);
      overlay.textContent = format.format(Math.round(value * (1-(1-progress)**3))) + (text.includes('₽') ? ' ₽' : '');
      if (progress < 1 && el.isConnected) requestAnimationFrame(frame);
      else { overlay.remove(); el.classList.remove('wm-counting'); }
    }
    requestAnimationFrame(frame);
  }
  function enhance(root) {
    if (!(root instanceof Element) || root.closest('.report-snapshot')) return;
    if(root.matches('.nv-ring'))ring(root);
    root.querySelectorAll('.nv-ring').forEach(ring);
    if (root.matches(counters)) count(root);
    root.querySelectorAll(counters).forEach(count);
    const cards = root.matches('.nv-verdict,.city-report,.nv-insights li') ? [root] : root.querySelectorAll('.nv-verdict,.city-report,.nv-insights li');
    cards.forEach(el => {if (!seen.has(el)) { seen.add(el); el.classList.add('wm-arrive'); }});
  }
  const main = document.querySelector('main'); if (!main) return;
  enhance(main);
  new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(enhance))).observe(main, {childList:true,subtree:true});
})();
