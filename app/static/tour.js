/* The quick tour: a few small pop-ups that point at the real buttons, first on the Calendar side, then on Food.
   Offered once per browser in a small card, never started by itself; Settings -> Take the tour starts it any time.
   Each step names the side it belongs to; the page switches there for the step and back to where you were at the end.
   Uses $, store, setMode, setSide and narrow from index.html and food.js. */
(function () {
  const KEY = 'dk-tour';
  const shown = sel => [...document.querySelectorAll(sel)].find(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');

  function allSteps(phone) {
    const panel = '#toggleSide';   // on a phone the buttons are in the side panel, which starts closed
    return [
      { mode: 'calendar', at: '.modes', title: 'Calendar and Food', side: 'bottom',
        text: 'Two sides in one app. <b>Calendar</b> is for events, <b>Food</b> tracks what\'s in your kitchen and when it expires. A red number means something needs eating soon.' },
      phone
        ? { mode: 'calendar', at: panel, title: 'The side panel', side: 'bottom',
            text: 'Tap here to <b>add events</b>, pick whose calendar to show and open <b>Settings</b>.' }
        : { mode: 'calendar', at: '#openAdd', title: 'Add an event', side: 'right',
            text: 'Events can repeat and remind you before they start. To show your Google or Canvas calendar here too, choose <b>Feed URL</b> in the same window.' },
      { mode: 'calendar', at: '#cal .fc-toolbar-chunk:nth-child(3)', title: 'Change the view', side: 'bottom', align: 'end',
        text: 'See a month, a week, the hours of a day or a plain list. Click an event for its details; the ones you added can be changed or deleted there.' },
      phone
        ? { mode: 'food', at: panel, title: 'Add food', side: 'bottom',
            text: 'On the Food side, the same panel has <b>Add food</b> and <b>Scan with phone</b>, which uses your camera to read a barcode or an expiry date.' }
        : { mode: 'food', at: '#side .stack', title: 'Add food', side: 'right',
            text: '<b>Add food</b> by typing it, or open <b>Scan with phone</b> on your phone and point the camera at a barcode or an expiry date.' },
      { mode: 'food', at: '.food-tabs', title: 'Your food, four ways', side: 'bottom', align: 'end',
        text: 'The <b>List</b> puts what expires first at the top. <b>Shopping</b> ticks itself off as you add food, and <b>Stats</b> shows how much gets thrown away.' },
      { mode: 'calendar', at: phone ? panel : '#openSettingsMenu', title: 'Set it up for your home', side: phone ? 'bottom' : 'right',
        text: 'In <b>Settings</b> you can add the people you live with, set the morning food reminder and change the colours. This tour is there too, whenever you want it again.' },
    ];
  }

  function start() {
    document.getElementById('tourcard')?.remove();
    store.set(KEY, 'seen');
    const was = { mode: document.documentElement.dataset.mode, collapsed: $('side').classList.contains('collapsed') };
    setSide(narrow.matches);       // computers: the panel must be open to point into it; phones: closed, it would cover the page
    const visit = s => { if (document.documentElement.dataset.mode !== s.mode) setMode(s.mode); };
    const steps = allSteps(narrow.matches).filter(s => { visit(s); return shown(s.at); });
    if (!steps.length) return;
    const go = (d, i) => { visit(steps[i]); d.moveTo(i); };
    visit(steps[0]);
    driver.js.driver({
      popoverClass: 'dk-tour', showProgress: true, progressText: '{{current}} of {{total}}',
      nextBtnText: 'Next', prevBtnText: 'Back', doneBtnText: 'Done', closeBtnLabel: 'Close the tour',
      animate: !matchMedia('(prefers-reduced-motion: reduce)').matches, stagePadding: 6, stageRadius: 10,
      disableActiveInteraction: true, overlayClickBehavior: 'none',   // a stray tap neither ends the tour nor opens something
      onNextClick: (el, step, o) => { const i = o.driver.getActiveIndex(); if (i + 1 < steps.length) go(o.driver, i + 1); else o.driver.destroy(); },
      onPrevClick: (el, step, o) => { const i = o.driver.getActiveIndex(); if (i > 0) go(o.driver, i - 1); },
      onDestroyed: () => { if (document.documentElement.dataset.mode !== was.mode) setMode(was.mode); setSide(narrow.matches || was.collapsed); },
      steps: steps.map(s => ({ element: () => shown(s.at), popover: { title: s.title, description: s.text, side: s.side, align: s.align || 'start' } })),
    }).drive();
  }

  function offer() {
    if (store.get(KEY, '')) return;
    store.set(KEY + '-test', '1'); if (store.get(KEY + '-test', '') !== '1') return;   // can't remember the answer: don't ask
    try { localStorage.removeItem(KEY + '-test'); } catch {}
    const c = document.createElement('section'); c.id = 'tourcard'; c.className = 'panel tourcard'; c.setAttribute('aria-label', 'Tour');
    c.innerHTML = '<b>Want a quick tour?</b><p class="muted">It takes about a minute. You can find it in Settings later, too.</p>' +
      '<div><button type="button" data-no>No thanks</button><button type="button" class="primary" data-yes>Show me</button></div>';
    c.querySelector('[data-no]').onclick = () => { store.set(KEY, 'no'); c.remove(); };
    c.querySelector('[data-yes]').onclick = start;
    document.body.append(c);
  }

  $('menuTour').onclick = () => { $('settingsMenuDialog').close(); start(); };
  if (!location.search) offer();   // links with ?mode=... or ?date=... come from elsewhere (a dashboard, say): just show the page
})();
