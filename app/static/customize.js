/* The look of the app, the way ScrapeArc does it:
   - colours and layout (background fade, see-through panels, corners) are saved in THIS browser, so each device can
     look different; a small script in <head> applies them before the first paint (no flash);
   - the name, icon and the two background pictures (computer / phone) live on the server, shared by every device.
   dkLook is the colour engine; the Customize screen (a large pop-up with a live preview) and the background crop
   tool are built on it. Loaded after the main script, so it can use its helpers ($, api, send, settings ...). */
(function () {
  const KEY = 'dk-look', LAYOUT = ['theme', 'dim', 'alpha', 'radius'];
  let st = {}; try { st = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch {}
  let cfg = { groups: [], roles: [], pairs: {}, setups: [] };

  const raw = k => getComputedStyle(root).getPropertyValue('--' + k).trim();
  const hex6 = v => /^#[0-9a-f]{6}$/i.test(v);
  function lum(h) {
    const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2];
  }
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch {} };

  function apply() {
    for (const k of cfg.roles) root.style.removeProperty('--' + k);
    for (const k of ['dim', 'panel-alpha', 'radius']) root.style.removeProperty('--' + k);
    for (const [k, v] of Object.entries(st)) {
      if (k === 'theme') continue;
      if (k === 'alpha') root.style.setProperty('--panel-alpha', v + '%');
      else if (k === 'radius') root.style.setProperty('--radius', v + 'px');
      else root.style.setProperty('--' + k, v);
    }
    if (st.theme === 'light' || st.theme === 'dark') root.dataset.theme = st.theme; else root.removeAttribute('data-theme');
    document.dispatchEvent(new Event('dk-look'));
  }

  window.dkLook = {
    get: k => st[k], raw, hex6, ratio, readable,
    accent: () => raw('calacc') || '#e88426',
    started: () => localStorage.getItem(KEY) !== null,
    set(k, v) { if (v === undefined || v === null || v === '') delete st[k]; else st[k] = v; apply(); save(); },
    load(colors, scheme, dim) {   // a ready-made setup: its colours, light/dark and fade; your corners and panels stay
      const keep = {}; for (const k of ['alpha', 'radius']) if (st[k] !== undefined) keep[k] = st[k];
      st = Object.assign({}, colors, keep, { theme: scheme }); if (dim !== undefined) st.dim = dim; apply(); save();
    },
    defaults(theme) { const keep = {}; for (const k of ['alpha', 'radius']) if (st[k] !== undefined) keep[k] = st[k]; st = keep; if (theme !== 'auto') st.theme = theme; apply(); save(); },
    reset() { st = {}; apply(); save(); },
    check(k) { const p = cfg.pairs[k]; if (!p) return null; const a = raw(k), b = raw(p[0]); return hex6(a) && hex6(b) ? { r: ratio(a, b), need: p[1] } : null; },
    /* the first time this browser opens the new Customize, it takes over the look that was saved for the whole home */
    seed(s) {
      if (this.started()) return;
      const n = {};
      if (s.accent && s.accent.toLowerCase() !== '#e88426') { n.calacc = s.accent; n.calaccfg = readable(s.accent); }
      if (s.theme === 'light' || s.theme === 'dark') n.theme = s.theme;
      const a = Math.round(parseFloat(s.panel_opacity) * 100);
      if (a && a !== 85) n.alpha = String(a);
      st = n; apply(); save();
    },
  };
  apply();

  /* ---------- backgrounds: one for computers, one for phones (a phone without its own uses the computer's) ---------- */
  window.dkSetBgCss = s => {
    const d = s.bg ? `url("/api/background?v=${encodeURIComponent(s.bg)}")` : 'none';
    const m = s.bg_mobile ? `url("/api/background?slot=mobile&v=${encodeURIComponent(s.bg_mobile)}")` : d;
    $('bgcss').textContent = `:root{--bg-image:${d}}@media (max-width:760px){:root{--bg-image:${m}}}`;
  };
  const isPhone = () => matchMedia('(max-width:760px)').matches;

  /* ---------- background crop tool ---------- */
  const img = $('bgedImg'), crop = $('bgedCrop'), doCrop = $('bgedDoCrop'), shapeSel = $('bgedRatio'), maxdim = $('bgedMax'), slotSel = $('bgedSlot');
  const MIN = 24; let R = { x: 0, y: 0, w: 0, h: 0 }, drag = null, srcUrl = null;
  const scr = () => [Math.max(screen.width, screen.height), Math.min(screen.width, screen.height)];
  function shape(kind) { const [a, b] = scr(); if (kind === 'phone') return isPhone() ? b / a : 9 / 19.5; return isPhone() ? 16 / 9 : a / b; }
  const r = () => { const v = shapeSel.value; return v === 'free' ? null : v === 'desktop' ? shape('desktop') : v === 'phone' ? shape('phone') : parseFloat(v); };
  function draw() { Object.assign(crop.style, { left: R.x + 'px', top: R.y + 'px', width: R.w + 'px', height: R.h + 'px' }); out(); }
  function out() {
    if (!img.clientWidth) return;
    const sx = img.naturalWidth / img.clientWidth;
    const w = doCrop.checked ? R.w * sx : img.naturalWidth, h = doCrop.checked ? R.h * sx : img.naturalHeight;
    const s = Math.min(1, parseInt(maxdim.value) / Math.max(w, h));
    $('bgedOut').textContent = '→ ' + Math.round(w * s) + '×' + Math.round(h * s) + ' px';
  }
  function resetBox() {
    const W = img.clientWidth, H = img.clientHeight, q = r(); lastW = W; R = { x: 0, y: 0, w: W, h: H };
    if (q) { if (W / H > q) { R.w = H * q; R.x = (W - R.w) / 2; } else { R.h = W / q; R.y = (H - R.h) / 2; } }
    draw();
  }
  let lastW = 0;
  new ResizeObserver(() => { const W = img.clientWidth; if (!W) return; if (lastW && W !== lastW && R.w) { const k = W / lastW; R = { x: R.x * k, y: R.y * k, w: R.w * k, h: R.h * k }; draw(); } lastW = W; }).observe(img);
  function forSlot() {
    const phone = slotSel.value === 'mobile';
    shapeSel.value = phone ? 'phone' : 'desktop'; doCrop.checked = true; crop.hidden = false; shapeSel.disabled = false;
    $('bgedHint').textContent = `Cropped to a ${phone ? 'phone' : 'computer'} screen; drag the box to choose the part to keep.`;
    if (img.naturalWidth) resetBox();
  }
  slotSel.onchange = forSlot;
  doCrop.onchange = () => { crop.hidden = !doCrop.checked; shapeSel.disabled = !doCrop.checked; if (doCrop.checked) resetBox(); out(); };
  shapeSel.onchange = resetBox; maxdim.onchange = out;
  const stage = $('bgedStage');
  stage.addEventListener('pointerdown', e => {
    if (crop.hidden) return; e.preventDefault(); stage.setPointerCapture(e.pointerId);
    const b = img.getBoundingClientRect(); drag = { h: e.target.dataset.h, px: e.clientX, py: e.clientY, R: { ...R }, bx: b.left, by: b.top };
  });
  stage.addEventListener('pointermove', e => {
    if (!drag) return; const W = img.clientWidth, H = img.clientHeight, o = drag.R;
    if (!drag.h) { R.x = Math.min(Math.max(0, o.x + e.clientX - drag.px), W - o.w); R.y = Math.min(Math.max(0, o.y + e.clientY - drag.py), H - o.h); draw(); return; }
    const ax = drag.h.includes('w') ? o.x + o.w : o.x, ay = drag.h.includes('n') ? o.y + o.h : o.y;
    const px = Math.min(Math.max(0, e.clientX - drag.bx), W), py = Math.min(Math.max(0, e.clientY - drag.by), H);
    const east = px >= ax, south = py >= ay; let w = Math.abs(px - ax), h = Math.abs(py - ay); const q = r();
    if (q) { w = Math.min(w, east ? W - ax : ax); h = Math.min(h, south ? H - ay : ay); if (w / h > q) w = h * q; else h = w / q; }
    w = Math.max(w, MIN); h = Math.max(h, MIN); R = { x: east ? ax : ax - w, y: south ? ay : ay - h, w, h };
    R.x = Math.max(0, Math.min(R.x, W - R.w)); R.y = Math.max(0, Math.min(R.y, H - R.h)); draw();
  });
  ['pointerup', 'pointercancel'].forEach(t => stage.addEventListener(t, () => { drag = null; }));
  const closeEditor = () => { $('bgedDialog').close(); if (srcUrl) { URL.revokeObjectURL(srcUrl); srcUrl = null; } };
  $('bgedCancel').onclick = closeEditor;
  $('bgedOk').onclick = () => {
    const sx = img.naturalWidth / img.clientWidth; let x = 0, y = 0, sw = img.naturalWidth, sh = img.naturalHeight;
    if (doCrop.checked) { x = R.x * sx; y = R.y * sx; sw = R.w * sx; sh = R.h * sx; }
    const s = Math.min(1, parseInt(maxdim.value) / Math.max(sw, sh)), cv = document.createElement('canvas');
    cv.width = Math.max(1, Math.round(sw * s)); cv.height = Math.max(1, Math.round(sh * s));
    cv.getContext('2d').drawImage(img, x, y, sw, sh, 0, 0, cv.width, cv.height);
    const slot = slotSel.value; closeEditor(); brandMsg('Saving...');
    cv.toBlob(async blob => {
      const fd = new FormData(); fd.append('file', blob, 'background.jpg');
      try { settings = await api(`/api/background?slot=${slot}`, { method: 'POST', body: fd }); applyBrand(); brandMsg(`${slot === 'mobile' ? 'Phone' : 'Computer'} background set for all your devices.`, true); }
      catch (err) { brandMsg('Could not save the background: ' + err.message); }
    }, 'image/jpeg', 0.88);
  };
  function openEditor(file, slot) {
    srcUrl = URL.createObjectURL(file); slotSel.value = slot;
    img.onload = forSlot; img.src = srcUrl; $('bgedDialog').showModal();
  }

  /* ---------- Customize pop-up: name, icon, backgrounds (shared) ---------- */
  function brandMsg(text, ok) { $('brandMsg').textContent = text; $('brandMsg').className = 'msg' + (ok ? ' ok' : ''); }
  document.querySelectorAll('.bgfile').forEach(inp => inp.onchange = () => { const f = inp.files[0]; inp.value = ''; if (f) openEditor(f, inp.dataset.slot); });
  document.querySelectorAll('.bgclear').forEach(b => b.onclick = async () => {
    try { settings = await api(`/api/background?slot=${b.dataset.slot}`, { method: 'DELETE' }); applyBrand(); brandMsg('Removed.', true); }
    catch (e) { brandMsg(e.message); }
  });
  $('nameSave').onclick = async () => {
    try { settings = await busy($('nameSave'), 'Saving…', () => api('/api/settings', send('PUT', { app_name: $('appName').value }))); applyBrand(); brandMsg('Name saved.', true); }
    catch (e) { brandMsg(e.message); }
  };
  $('appName').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('nameSave').click(); } };
  $('iconFile').onchange = async () => {
    const f = $('iconFile').files[0]; $('iconFile').value = ''; if (!f) return;
    const pic = new Image(), url = URL.createObjectURL(f);
    pic.onload = async () => {
      URL.revokeObjectURL(url);
      const side = Math.min(pic.naturalWidth, pic.naturalHeight), sx = (pic.naturalWidth - side) / 2, sy = (pic.naturalHeight - side) / 2;
      const fd = new FormData();
      for (const n of [512, 192, 180, 64]) {   // the middle square of the picture, at each size phones and browsers ask for
        const cv = document.createElement('canvas'); cv.width = cv.height = n;
        const g = cv.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(pic, sx, sy, side, side, 0, 0, n, n);
        fd.append('i' + n, await new Promise(res => cv.toBlob(res, 'image/png')), `icon-${n}.png`);
      }
      try { settings = await api('/api/icon', { method: 'POST', body: fd }); applyBrand(); brandMsg('Icon saved.', true); }
      catch (e) { brandMsg(e.message); }
    };
    pic.onerror = () => { URL.revokeObjectURL(url); brandMsg('That file is not a picture this browser can open.'); };
    pic.src = url;
  };
  $('iconReset').onclick = async () => {
    try { settings = await api('/api/icon', { method: 'DELETE' }); applyBrand(); brandMsg('Back to the built-in icon.', true); }
    catch (e) { brandMsg(e.message); }
  };

  /* ---------- Customize screen: setups, colours by box, layout, with a live preview ---------- */
  function badge(k, el) {
    const c = dkLook.check(k); if (!c) { el.textContent = ''; el.className = ''; return; }
    const v = (Math.floor(c.r * 10) / 10).toFixed(1) + ':1', good = c.r >= c.need;
    el.className = good ? 'ok' : 'bad'; el.textContent = good ? '✓ ' + v : '⚠ ' + v + ' (aim ' + c.need + ')';
    el.title = good ? 'Readable on its box' : 'Hard to read on its box';
  }
  function buildSetups() {
    const box = $('lookSetups'); box.replaceChildren();
    const card = (name, desc, sw, onpick) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'setup';
      const strip = document.createElement('span'); strip.className = 'sw';
      for (const c of sw) { const i = document.createElement('i'); i.style.background = c; strip.append(i); }
      b.append(strip, Object.assign(document.createElement('b'), { textContent: name }), Object.assign(document.createElement('small'), { textContent: desc }));
      b.onclick = () => { onpick(); buildColors(); syncLayout(); }; box.append(b);
    };
    card('Default', 'Warm and light, or dark when your device is', ['#f4f2ee', '#ffffff', '#e88426', '#141210', '#1e1b18'], () => dkLook.defaults('auto'));
    card('Default light', 'The built-in colours, always light', ['#f4f2ee', '#ffffff', '#f8f6f3', '#e88426', '#27864c'], () => dkLook.defaults('light'));
    card('Default dark', 'The built-in colours, always dark', ['#141210', '#1e1b18', '#252220', '#e88426', '#27864c'], () => dkLook.defaults('dark'));
    for (const s of cfg.setups) card(s.name, s.desc, ['bg', 'surface', 'surface-2', 'calacc', 'foodacc'].map(k => s.colors[k]), () => dkLook.load(s.colors, s.scheme, s.dim));
  }
  function buildColors() {
    const host = $('lookColors'); host.replaceChildren();
    for (const [title, fields] of cfg.groups) {
      const h = document.createElement('div'); h.className = 'cgroup'; h.textContent = title; h.dataset.group = title; host.append(h);
      for (const [k, label] of fields) {
        const row = document.createElement('div'); row.className = 'cs-row';
        const name = Object.assign(document.createElement('span'), { textContent: label }), b = document.createElement('em');
        const inp = Object.assign(document.createElement('input'), { type: 'color' }); inp.setAttribute('aria-label', `${title}: ${label}`);
        const back = Object.assign(document.createElement('button'), { type: 'button', textContent: '↺', title: 'Back to default' });
        const v = raw(k); inp.value = dkLook.get(k) || (hex6(v) ? v : '#888888');
        inp.oninput = () => { dkLook.set(k, inp.value); host.querySelectorAll('em[data-k]').forEach(e => badge(e.dataset.k, e)); };
        back.onclick = () => { dkLook.set(k, null); buildColors(); };
        if (cfg.pairs[k]) { b.dataset.k = k; badge(k, b); }
        row.append(name, b, inp, back); host.append(row);
      }
    }
  }
  const num = (k, cssVar, d) => { const v = dkLook.get(k); return v !== undefined ? v : (parseFloat(raw(cssVar)) || d); };
  function syncLayout() {
    $('lookDim').value = num('dim', 'dim', 0);
    $('lookAlpha').value = num('alpha', 'panel-alpha', 85);
    $('lookRadius').value = num('radius', 'radius', 14);
  }
  $('lookDim').oninput = e => dkLook.set('dim', e.target.value);
  $('lookAlpha').oninput = e => dkLook.set('alpha', e.target.value);
  $('lookRadius').oninput = e => dkLook.set('radius', e.target.value);
  document.querySelectorAll('[data-lookreset]').forEach(b => b.onclick = () => { dkLook.set(b.dataset.lookreset, null); syncLayout(); });
  $('lookReset').onclick = async () => {
    if (await confirmBox({ title: 'Reset the look?', text: 'All colours and layout settings in this browser go back to the defaults. Name, icon and backgrounds stay.', yes: 'Reset' })) {
      dkLook.reset(); buildColors(); syncLayout();
    }
  };
  $('lookDone').onclick = $('lookX').onclick = () => $('lookDialog').close();
  document.querySelectorAll('#lookPreview [data-g]').forEach(el => el.addEventListener('click', e => {
    e.stopPropagation(); e.preventDefault();
    const h = document.querySelector(`.cgroup[data-group="${CSS.escape(el.dataset.g)}"]`); if (!h) return;
    h.scrollIntoView({ behavior: 'smooth', block: 'start' }); h.classList.remove('flash'); void h.offsetWidth; h.classList.add('flash');
    const first = h.nextElementSibling && h.nextElementSibling.querySelector('input[type=color]'); if (first) setTimeout(() => first.focus({ preventScroll: true }), 400);
  }));
  window.openLookScreen = async () => {
    if (!cfg.setups.length) { try { cfg = await api('/api/themes'); } catch (e) { brandMsg(e.message); return; } }
    $('settings').close(); buildSetups(); buildColors(); syncLayout(); $('lookDialog').showModal();
  };
  $('openLook').onclick = () => openLookScreen();
  api('/api/themes').then(c => { cfg = c; apply(); }).catch(() => {});   // knows every role, so a reset clears them all
})();
