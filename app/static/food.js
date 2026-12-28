/* Food mode: the inventory list, the expiry calendar, the add/edit pop-up and the morning alarm.
   Loaded before the main script (so its functions exist from the first calendar fetch); initFood() is called
   by the main script once the page is ready. Uses helpers from the main script ($, api, send, store ...). */

const FOOD_GREEN = '#2f9e5b';
const FOOD_STATE_LABEL = { expired: 'Expired', soon: 'Use soon', fresh: 'Fresh', used: 'Used up', tossed: 'Tossed' };
const enc = encodeURIComponent;

let mode = 'calendar';        // 'calendar' | 'food'
let foodItems = [];
let foodTypes = [];
let foodEditing = null;       // id of the item being edited, or null when adding
let foodSaving = false;       // a save is on its way: a second tap does nothing
let foodCal = null;           // the expiry calendar (created the first time it is shown)
let foodQuery = '', foodBy = 'keyword';
let foodLastEdited = 'days';  // which of "Expires on" / "lasts days" the user touched last
let foodLoadSeq = 0;
let suggestRun = 0;
let alarmShownDay = null;
let foodDay = null;           // the server's date at the last check: a new day redraws the list
let foodSelecting = false;    // "Select" mode in the list: tapping an item ticks it
const foodSel = new Map();    // id -> item

const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const isLive = it => it.state === 'expired' || it.state === 'soon' || it.state === 'fresh';
const dayDiff = (a, b) => Math.round((parseDT(b) - parseDT(a)) / 86400000);
const addDays = (s, n) => { const d = parseDT(s); d.setDate(d.getDate() + n); return ymd(d); };
const fmtDay = s => {   // the year is only shown when it isn't this year
  const day = parseDT(s), opts = { weekday: 'short', month: 'short', day: 'numeric' };
  if (day.getFullYear() !== new Date().getFullYear()) opts.year = 'numeric';
  return day.toLocaleDateString(undefined, opts);
};

function leftText(it) {
  if (it.state === 'used' || it.state === 'tossed') return `${FOOD_STATE_LABEL[it.state]}${it.status_on ? ' ' + fmtDay(it.status_on) : ''}`;
  const n = it.days_left;
  if (n < 0) return `expired ${-n} day${n === -1 ? '' : 's'} ago`;
  if (n === 0) return 'expires today';
  if (n === 1) return 'expires tomorrow';
  return `expires in ${n} days`;
}
const ownerName = it => (members.find(m => m.id === it.member_id) || {}).name || 'Everyone';
const memberOptions = () => [['', 'Everyone'], ...members.map(m => [String(m.id), m.name])];

/* ---------- Calendar | Food ---------- */
function setMode(m) {
  mode = m === 'food' ? 'food' : 'calendar';
  if (foodSelecting) setFoodSelecting(false);
  if (typeof selecting !== 'undefined' && selecting) setSelecting(false);
  store.set('cal.mode', mode);
  root.dataset.mode = mode;   // CSS shows/hides the calendar-only and food-only parts
  $('modeCal').setAttribute('aria-selected', String(mode === 'calendar'));
  $('modeFood').setAttribute('aria-selected', String(mode === 'food'));
  $('openAdd').querySelector('span').textContent = mode === 'food' ? 'Add food' : 'Add new';
  $('quickAdd').setAttribute('aria-label', mode === 'food' ? 'Add food' : 'Add new');
  $('searchInput').value = ''; foodQuery = ''; hideResults();
  applySettings();            // food mode uses its own (green) accent
  syncSearchMode();
  if (mode === 'food') { loadFood(); if (foodCal && !$('foodCalWrap').hidden) foodCal.updateSize(); }
  else { cal.updateSize(); cal.refetchEvents(); }
}

/* ---------- list ---------- */
// A picture for each card: the food's own when its name says what it is, else one for its type
const FOOD_ICONS = [
  [/milk|cream(?!.*cheese)|latte/, '🥛'], [/egg/, '🥚'], [/cheese|cheddar|mozzarella|parmesan|brie|feta/, '🧀'],
  [/yog(h)?urt/, '🥣'], [/butter/, '🧈'], [/strawberr|raspberr/, '🍓'], [/blueberr|grape/, '🍇'], [/banana/, '🍌'],
  [/apple/, '🍎'], [/orange|mandarin|clementine/, '🍊'], [/lemon|lime/, '🍋'], [/avocado/, '🥑'], [/tomato/, '🍅'],
  [/carrot/, '🥕'], [/broccoli/, '🥦'], [/lettuce|spinach|kale|salad|cabbage|bok choy|greens|herb/, '🥬'], [/potato/, '🥔'],
  [/onion|garlic/, '🧅'], [/corn/, '🌽'], [/pepper|chili/, '🌶️'], [/cucumber/, '🥒'], [/mushroom/, '🍄'], [/pea\b|peas|bean/, '🫛'],
  [/melon/, '🍉'], [/peach|nectarine/, '🍑'], [/pear/, '🍐'], [/pineapple/, '🍍'], [/mango/, '🥭'], [/cherr/, '🍒'],
  [/chicken|turkey|wing|thigh|drumstick/, '🍗'], [/beef|steak|pork|lamb|meat|mince/, '🥩'], [/bacon|ham/, '🥓'], [/sausage|hot dog/, '🌭'],
  [/salmon|tuna|fish|cod|tilapia/, '🐟'], [/shrimp|prawn/, '🦐'], [/tofu/, '🧊'],
  [/bread|sourdough|baguette|loaf|toast/, '🍞'], [/bagel/, '🥯'], [/croissant|pastry/, '🥐'], [/cake|muffin|cupcake/, '🧁'], [/cookie/, '🍪'],
  [/pho|ramen|noodle|soup/, '🍜'], [/rice/, '🍚'], [/pasta|spaghetti/, '🍝'], [/pizza/, '🍕'], [/dumpling/, '🥟'], [/sushi/, '🍣'],
  [/juice/, '🧃'], [/ice cream/, '🍨'], [/hummus|dip|sauce|salsa/, '🫙'], [/kimchi|pickle/, '🫙'],
];
const TYPE_ICONS = { 'Produce': '🥬', 'Dairy': '🥛', 'Meat & fish': '🥩', 'Bakery': '🍞', 'Frozen': '🧊', 'Leftovers': '🍱',
                     'Pantry': '🥫', 'Drinks': '🧃', 'Snacks': '🍪', 'Condiments': '🫙' };
function foodIcon(it) {
  const n = (it.name || '').toLowerCase();
  for (const [re, icon] of FOOD_ICONS) if (re.test(n)) return icon;
  return TYPE_ICONS[it.category] || '🍽️';
}
function leftBadge(it) {   // the big number on the right of a card
  if (!isLive(it)) return [FOOD_STATE_LABEL[it.state], it.status_on ? fmtDay(it.status_on) : ''];
  const n = it.days_left;
  if (n < 0) return [String(-n), -n === 1 ? 'day ago' : 'days ago'];
  if (n === 0) return ['Today', 'last day'];
  return [String(n), n === 1 ? 'day left' : 'days left'];
}
function foodRow(it) {
  const b = h('button', `food-row ${it.state}`); b.type = 'button';
  const icon = h('span', 'f-ico', foodIcon(it)); icon.setAttribute('aria-hidden', 'true');
  const main = h('span', 'f-main');
  const top = h('span', 'top'); top.append(h('span', 'nm', it.name));
  const bits = it.place && it.place !== it.category ? [it.category, it.place] : [it.category];   // not "Pantry · Pantry"
  if (it.member_id != null) bits.push(ownerName(it));
  const sub = bits.join(' · ');
  let when = isLive(it) ? `Expires ${fmtDay(it.effective_expires)}` : leftText(it);
  if (isLive(it) && it.basis === 'opened') when += ` · opened`;
  main.append(top, h('span', 'sub', sub), h('span', 'sub when', when));
  const [big, small] = leftBadge(it);
  const left = h('span', 'f-left'); left.append(h('b', null, big), h('small', null, small));
  left.title = isLive(it) ? leftText(it) + (it.basis === 'opened' ? ` (opened, use within ${it.open_days} days)` : '') : leftText(it);
  b.append(icon, main, left);
  if (isLive(it)) {
    const bar = h('span', 'bar'), fill = document.createElement('i');
    fill.style.width = Math.max(3, Math.round(it.fraction_left * 100)) + '%';
    bar.append(fill); b.append(bar);
  }
  b.setAttribute('aria-label', `${it.name}, ${leftText(it)}`);
  if (foodSelecting) {
    b.classList.toggle('is-selected', foodSel.has(it.id));
    b.setAttribute('aria-pressed', String(foodSel.has(it.id)));
    b.onclick = () => toggleFoodSel(it, b);
  } else b.onclick = () => showFood(it);
  return b;
}

function renderFoodList() {
  const box = $('foodList'); box.replaceChildren();
  if (foodSelecting) {   // forget ticks on items the current filter no longer shows
    const shown = new Set(foodItems.map(i => i.id));
    for (const id of [...foodSel.keys()]) if (!shown.has(id)) foodSel.delete(id);
    updateFoodBar();
  }
  const counts = { expired: 0, soon: 0, fresh: 0 };
  foodItems.filter(isLive).forEach(i => counts[i.state]++);
  const sum = $('foodSummary'); sum.replaceChildren();
  for (const k of ['expired', 'soon', 'fresh']) sum.append(h('span', `pill ${k}`, `${FOOD_STATE_LABEL[k]} ${counts[k]}`));
  if (!foodItems.length) {
    const filtered = foodQuery || $('foodType').value || $('foodWhere').value || ($('foodStatus').value || 'active') !== 'active';
    box.append(h('div', 'muted', filtered ? 'Nothing matches this filter.' : 'No food yet.'));
    if (!filtered) {
      const add = h('button', 'primary', 'Add food'); add.type = 'button'; add.style.marginTop = '10px'; add.onclick = () => openFoodAdd();
      box.append(add);
    }
    return;
  }
  for (const st of ['expired', 'soon', 'fresh', 'used', 'tossed']) {
    const group = foodItems.filter(i => i.state === st);
    if (!group.length) continue;
    const sec = h('div', 'food-group');
    sec.append(h('h3', null, `${FOOD_STATE_LABEL[st]} (${group.length})`));
    const grid = h('div', 'food-cards');
    group.forEach(i => grid.append(foodRow(i)));
    sec.append(grid);
    box.append(sec);
  }
}

async function loadFood() {
  const seq = ++foodLoadSeq;
  let url = `/api/food?status=${enc($('foodStatus').value || 'active')}`;
  if ($('foodType').value) url += `&category=${enc($('foodType').value)}`;
  if ($('foodWhere').value) url += `&place=${enc($('foodWhere').value)}`;
  if ($('account').value) url += `&member=${enc($('account').value)}`;
  if (foodQuery) url += `&q=${enc(foodQuery)}&by=${foodBy}`;
  let items;
  try { items = await api(url); } catch (e) { $('foodList').textContent = e.message; return; }
  if (seq !== foodLoadSeq) return;   // a newer load already replaced this one
  foodItems = items;
  renderFoodList();
  if (foodCal && !$('foodCalWrap').hidden) foodCal.refetchEvents();
  refreshAlarm();
}
function afterFoodChange() {
  loadFood(); loadFoodNames();
  if (foodView() === 'shop') loadShopping(); else refreshShopCount();
  if (foodView() === 'stats') loadStats();
  if (foodOverlayOn()) cal.refetchEvents();
}

async function loadFoodTypes() {
  foodTypes = await api('/api/food/types');
  const opts = foodTypes.map(t => [t, t]);
  const type = $('foodType').value;
  fillSelect($('foodType'), [['', 'All types'], ...opts], store.get('cal.ftypeFood', ''));
  store.set('cal.ftypeFood', $('foodType').value);
  if (type !== $('foodType').value && mode === 'food') loadFood();
  fillSelect($('fdType'), [...opts, ['__new__', '+ New type...']], $('fdType').value || 'Other');
  $('foodTypeList').replaceChildren(...foodTypes.map(t => Object.assign(document.createElement('option'), { value: t })));
}
async function loadFoodNames() {
  try { $('foodNames').replaceChildren(...(await api('/api/food/names')).map(n => Object.assign(document.createElement('option'), { value: n }))); } catch {}
}

/* ---------- select several, then Used up / Tossed / Restore / Delete together ---------- */
function setFoodSelecting(on) {
  foodSelecting = on;
  if (!on) foodSel.clear();
  root.toggleAttribute('data-food-selecting', on);
  $('foodSelBar').hidden = !on;
  $('foodSelBtn').setAttribute('aria-pressed', String(on));
  renderFoodList();
  updateFoodBar();
}

function toggleFoodSel(it, row) {
  if (foodSel.has(it.id)) foodSel.delete(it.id); else foodSel.set(it.id, it);
  row.classList.toggle('is-selected', foodSel.has(it.id));
  row.setAttribute('aria-pressed', String(foodSel.has(it.id)));
  updateFoodBar();
}

function updateFoodBar() {
  const items = [...foodSel.values()], n = items.length;
  const live = items.filter(isLive).length, done = n - live;
  $('foodSelCount').textContent = n ? `${n} selected` : 'Tap items to select them';
  $('foodSelCount').classList.toggle('hint', !n);
  // Used up / Tossed for food still in stock, Restore for used or tossed food
  $('foodSelUsed').hidden = $('foodSelTossed').hidden = n > 0 && !live;
  $('foodSelRestore').hidden = !done;
  $('foodSelMeal').hidden = n > 0 && !live;
  for (const id of ['foodSelUsed', 'foodSelTossed', 'foodSelRestore', 'foodSelShop', 'foodSelMeal', 'foodSelDelete', 'foodSelClear']) $(id).disabled = !n;
  $('foodSelDelete').textContent = n ? `Delete ${n}` : 'Delete';
}

const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

async function foodBulk(action, ids, on) {
  return api('/api/food/bulk', send('POST', { ids, action, on }));
}

async function markSelected(action) {
  const items = [...foodSel.values()];
  // Used up / Tossed only apply to food still in stock; Restore only to used or tossed food
  const targets = items.filter(it => (action === 'active') !== isLive(it));
  if (!targets.length) return;
  const before = new Map(targets.map(it => [it.id, [it.status, it.status_on]]));   // for Undo
  try { await foodBulk(action, targets.map(it => it.id)); } catch (e) { toast(e.message); return; }
  setFoodSelecting(false); afterFoodChange();
  const what = { used: 'used up', tossed: 'tossed', active: 'back in stock' }[action];
  const restock = action !== 'active' ? { label: 'Add to list', run: () => addToShopping(targets.map(it => it.name)) } : null;
  toast(`Marked ${plural(targets.length, 'item')} as ${what}.`, restock, {
    label: 'Undo',
    run: async () => {   // put each one back the way it was
      const groups = {};
      for (const [id, [st, on]] of before) {
        const key = JSON.stringify([st, on]);
        (groups[key] = groups[key] || []).push(id);
      }
      try {
        for (const [key, ids] of Object.entries(groups)) {
          const [st, on] = JSON.parse(key);
          await foodBulk(st, ids, on);
        }
      } catch (e) { toast(e.message); return; }
      afterFoodChange(); toast('Undone.');
    },
  });
}

async function deleteSelected() {
  const items = [...foodSel.values()], n = items.length; if (!n) return;
  $('toast').hidden = true;
  const names = [...new Set(items.map(it => it.name))];
  const list = names.slice(0, 4).map(t => `"${t}"`).join(', ') + (names.length > 4 ? ` and ${names.length - 4} more` : '');
  const ok = await confirmBox({
    title: `Delete ${plural(n, 'item')}?`,
    text: `${list} will be removed completely. To keep a record, use Used up or Tossed instead. This can't be undone.`,
    yes: `Delete ${n}`,
  });
  if (!ok) return;
  try { const r = await foodBulk('delete', items.map(it => it.id)); toast(`Deleted ${plural(r.changed, 'item')}.`); }
  catch (e) { toast(e.message); return; }
  setFoodSelecting(false); afterFoodChange();
}

/* ---------- details pop-up ---------- */
async function openFoodDetail(id) {
  try { showFood(await api(`/api/food/${id}`)); } catch {}
}
function showFood(it) {
  $('fdetTitle').textContent = it.name;
  const body = $('fdetBody'); body.replaceChildren();
  const line = h('div'); line.append(h('span', `pill ${it.state}`, FOOD_STATE_LABEL[it.state]), document.createTextNode('  ' + (isLive(it) ? leftText(it) : '')));
  body.append(line);
  if (isLive(it)) {
    const bar = h('div', `bar ${it.state}`), fill = document.createElement('i');
    fill.style.width = Math.round(it.fraction_left * 100) + '%'; bar.append(fill); body.append(bar);
  }
  body.append(h('div', 'muted', `${it.category} · ${it.place} · For: ${ownerName(it)}`));
  body.append(h('div', null, `Bought ${fmtDay(it.bought_on)}`));
  body.append(h('div', null, `Expires ${fmtDay(it.expires_on)}${it.shelf_days != null ? ` (lasts ${it.shelf_days} days)` : ''}`));
  if (it.open_days) {
    body.append(h('div', null, it.opened_on
      ? `Opened ${fmtDay(it.opened_on)}, use within ${it.open_days} days (by ${fmtDay(addDays(it.opened_on, it.open_days))})`
      : `Once opened, use within ${it.open_days} days`));
  }
  if (it.notes) body.append(h('div', 'desc', it.notes));

  const act = $('fdetActions'); act.replaceChildren();
  const btn = (text, fn, cls) => { const b = h('button', cls, text); b.type = 'button'; b.onclick = fn; act.append(b); return b; };
  const done = () => { $('foodDetail').close(); afterFoodChange(); };
  btn('Edit', () => { $('foodDetail').close(); startFoodEdit(it); });
  if (isLive(it)) {
    if (it.open_days && !it.opened_on) btn('Mark opened', async () => { await api(`/api/food/${it.id}/open`, send('POST', { opened: true })); done(); });
    if (it.opened_on) btn('Not opened', async () => { await api(`/api/food/${it.id}/open`, send('POST', { opened: false })); done(); });
    const finish = async status => {
      await api(`/api/food/${it.id}/status`, send('POST', { status })); done();
      toast(`${it.name}: ${FOOD_STATE_LABEL[status].toLowerCase()}.`,
        { label: 'Add to shopping list', run: () => addToShopping([it.name]) },
        { label: 'Undo', run: async () => { await api(`/api/food/${it.id}/status`, send('POST', { status: 'active' })); afterFoodChange(); } });
    };
    btn('Used up', () => finish('used'), 'primary');
    btn('Tossed', () => finish('tossed'));
  } else {
    btn('Restore', async () => { await api(`/api/food/${it.id}/status`, send('POST', { status: 'active' })); done(); }, 'primary');
  }
  btn('Delete', async () => {
    if (!await confirmBox({ title: `Delete "${it.name}"?`, text: 'This removes it completely. Use "Used up" or "Tossed" to keep a record instead.' })) return;
    await api(`/api/food/${it.id}`, { method: 'DELETE' }); done();
  }, 'danger');
  btn('Add to list', () => { $('foodDetail').close(); addToShopping([it.name]); });
  btn('Close', () => $('foodDetail').close());
  if (!$('foodDetail').open) $('foodDetail').showModal();
}

/* ---------- add / edit pop-up ---------- */
function resetFoodForm() {
  suggestRun++;
  foodEditing = null;
  $('foodForm').reset();
  $('fdBought').value = ymd(new Date());
  $('fdType').value = 'Other';
  $('fdMember').value = '';                 // food is for Everyone unless you pick a person
  $('fdNewTypeRow').hidden = true; $('fdOpenedRow').hidden = true;
  $('foodHeading').textContent = 'Add food';
  $('fdSubmit').textContent = 'Add food'; $('fdAnother').hidden = false;
  $('fdMsg').textContent = ''; $('fdMsg').className = 'msg';
  foodLastEdited = 'days';
}
function openFoodAdd() {
  resetFoodForm(); loadFoodNames();
  $('foodDialog').showModal(); $('fdName').focus();
}
function startFoodEdit(it) {
  resetFoodForm();
  foodEditing = it.id;
  $('foodHeading').textContent = 'Edit food';
  $('fdSubmit').textContent = 'Save changes'; $('fdAnother').hidden = true;
  $('fdName').value = it.name;
  $('fdType').value = it.category;
  $('fdPlace').value = it.place;
  $('fdMember').value = it.member_id == null ? '' : String(it.member_id);
  $('fdBought').value = it.bought_on;
  $('fdExpires').value = it.expires_on;
  $('fdDays').value = it.shelf_days;
  $('fdOpenDays').value = it.open_days ?? '';
  $('fdOpened').value = it.opened_on || ''; $('fdOpenedRow').hidden = false;
  $('fdNotes').value = it.notes || '';
  $('foodDialog').showModal(); $('fdName').focus();
}

function foodFormBody() {
  const cat = $('fdType').value === '__new__' ? $('fdNewType').value.trim() : $('fdType').value;
  return {
    name: $('fdName').value, category: cat || 'Other', place: $('fdPlace').value,
    member_id: $('fdMember').value ? Number($('fdMember').value) : null,
    bought_on: $('fdBought').value || null,
    expires_on: $('fdExpires').value || null,
    shelf_days: $('fdDays').value !== '' ? Number($('fdDays').value) : null,
    open_days: $('fdOpenDays').value ? Number($('fdOpenDays').value) : null,
    opened_on: $('fdOpened').value || null,
    notes: $('fdNotes').value,
  };
}

async function submitFood(another) {
  if (foodSaving) return;
  const body = foodFormBody();
  const msg = $('fdMsg'); msg.className = 'msg';
  if (!body.expires_on && body.shelf_days == null) { msg.textContent = 'Fill in an expiry date or how many days it lasts (one is enough).'; return; }
  foodSaving = true;
  $('fdSubmit').disabled = $('fdAnother').disabled = true;
  try {
    if (foodEditing) await api(`/api/food/${foodEditing}`, send('PUT', body));
    else {
      const r = await api('/api/food', send('POST', body));
      if (r.ticked && r.ticked.length) toast(`Ticked ${r.ticked.join(', ')} off the shopping list.`);
    }
    await loadFoodTypes().catch(() => {});
    if (another && !foodEditing) {
      // keep type, place, owner and bought date so a whole grocery haul goes in quickly
      for (const id of ['fdName', 'fdExpires', 'fdDays', 'fdOpenDays', 'fdNotes']) $(id).value = '';
      msg.textContent = `Added ${body.name}. Next one:`; msg.className = 'msg ok';
      $('fdName').focus();
    } else $('foodDialog').close();
    afterFoodChange();
  } catch (err) { msg.textContent = err.message; }
  finally {
    foodSaving = false;
    $('fdSubmit').disabled = $('fdAnother').disabled = false;
  }
}

// "Expires on" and "lasts N days" are two ways to say the same thing; filling one fills the other
function syncDurationFromDate() {
  foodLastEdited = 'date';
  const b = $('fdBought').value, e = $('fdExpires').value;
  $('fdDays').value = b && e ? Math.max(0, dayDiff(b, e)) : '';
}
function syncDateFromDays() {
  foodLastEdited = 'days';
  const b = $('fdBought').value, n = $('fdDays').value;
  $('fdExpires').value = b && n !== '' ? addDays(b, Number(n)) : '';
}

// pre-fill from what you used last time for this food (or this type), only into empty boxes
async function suggestFor(fromName) {
  const run = ++suggestRun;
  if (foodEditing) return;
  const name = $('fdName').value, place = $('fdPlace').value, type = $('fdType').value;
  const cat = type === '__new__' ? '' : type;
  let s;
  try { s = await api(`/api/food/suggest?name=${enc(name.trim())}&category=${enc(cat)}`); } catch { return; }
  if (run !== suggestRun || foodEditing || $('fdName').value !== name) return;
  if (!s.from) return;
  if (fromName && s.from === 'name') {
    if ($('fdType').value === type && [...$('fdType').options].some(o => o.value === s.category)) $('fdType').value = s.category;
    if ($('fdPlace').value === place && s.place) $('fdPlace').value = s.place;
  }
  if ($('fdDays').value === '' && $('fdExpires').value === '' && s.shelf_days != null) { $('fdDays').value = s.shelf_days; syncDateFromDays(); }
  if (!$('fdOpenDays').value && s.open_days) $('fdOpenDays').value = s.open_days;
}

/* ---------- expiry calendar ---------- */
function ensureFoodCal() {
  if (foodCal) return;
  foodCal = new FullCalendar.Calendar($('foodCal'), {
    initialView: 'dayGridMonth', height: 'auto', eventDisplay: 'block', dayMaxEvents: false,
    headerToolbar: { left: 'prev,next today', center: 'title', right: 'dayGridMonth,listMonth' },
    buttonText: { today: 'Today', dayGridMonth: 'Month', listMonth: 'List' },
    events: (info, ok, fail) => {
      let url = `/api/food/events?start=${enc(info.startStr)}&end=${enc(info.endStr)}`;
      if ($('account').value) url += `&member=${enc($('account').value)}`;
      api(url).then(list => ok(list.map(e => ({ ...e, textColor: '#ffffff' })))).catch(fail);
    },
    eventClick: i => openFoodDetail(i.event.extendedProps.foodId),
    eventDidMount: i => { i.el.title = i.event.title; },
  });
  foodCal.render();
}
const FOOD_VIEWS = { list: ['fvList', 'foodList'], cal: ['fvCal', 'foodCalWrap'], shop: ['fvShop', 'foodShopWrap'], stats: ['fvStats', 'foodStatsWrap'] };
function setFoodView(v) {
  if (!FOOD_VIEWS[v]) v = 'list';
  store.set('cal.foodview', v);
  if (v !== 'list' && foodSelecting) setFoodSelecting(false);
  $('foodSelBtn').hidden = v !== 'list';   // selecting works on the list
  for (const [k, [tab, pane]] of Object.entries(FOOD_VIEWS)) { $(pane).hidden = k !== v; $(tab).setAttribute('aria-selected', String(k === v)); }
  if (v === 'cal') { ensureFoodCal(); foodCal.updateSize(); foodCal.refetchEvents(); }
  if (v === 'shop') loadShopping();
  if (v === 'stats') loadStats();
}
const foodView = () => Object.keys(FOOD_VIEWS).find(k => !$(FOOD_VIEWS[k][1]).hidden) || 'list';

/* ---------- shopping list ---------- */
let shopItems = [];
let shopRun = 0, shopShown = 0;   // number of the newest request, and of the one on screen: older answers are dropped
async function loadShopping() {
  const run = ++shopRun;
  let items;
  try { items = await api('/api/shopping'); } catch (e) {
    if (run < shopShown) return; shopShown = run;
    $('shopList').textContent = e.message; return;
  }
  if (run < shopShown) return; shopShown = run;
  shopItems = items;
  renderShopping();
}
function renderShopping() {
  const left = shopItems.filter(i => !i.done), done = shopItems.filter(i => i.done);
  $('shopCount').textContent = left.length; $('shopCount').hidden = !left.length;
  const box = $('shopList'); box.replaceChildren();
  if (!shopItems.length) { box.append(h('div', 'muted', 'Nothing on the list. Add things above, or press "Add to list" on food you\'ve used up.')); box.firstChild.style.marginTop = '16px'; return; }
  const groups = Object.create(null);
  for (const it of left) (groups[it.category] = groups[it.category] || []).push(it);
  for (const [cat, items] of Object.entries(groups)) {
    const head = h('div', 'group-head'); head.append(h('h3', null, `${cat} (${items.length})`));
    box.append(head, ...items.map(shopRow));
  }
  if (done.length) {
    const head = h('div', 'group-head'); head.append(h('h3', null, `In the basket (${done.length})`));
    const clear = h('button', null, 'Clear'); clear.type = 'button'; clear.title = 'Remove the ticked items from the list';
    clear.onclick = async () => { await api('/api/shopping/clear-done', { method: 'POST' }).catch(e => toast(e.message)); loadShopping(); };
    head.append(clear);
    box.append(head, ...done.map(shopRow));
  }
}
function shopRow(it) {
  const row = h('div', 'shop-row' + (it.done ? ' done' : ''));
  const tick = h('button', 'shop-tick'); tick.type = 'button';
  tick.setAttribute('aria-pressed', String(it.done));
  tick.title = it.done ? 'Put back on the list' : 'Tick off';
  tick.append(h('span', 'shop-name', it.name));
  if (it.note) tick.append(h('span', 'shop-note', it.note));
  tick.onclick = async () => {
    try { await api(`/api/shopping/${it.id}`, send('PATCH', { done: !it.done })); } catch (e) { toast(e.message); return; }
    loadShopping();
  };
  const x = h('button', 'shop-x', '\u00d7'); x.type = 'button'; x.title = 'Remove'; x.setAttribute('aria-label', `Remove ${it.name}`);
  x.onclick = async () => {
    try { await api(`/api/shopping/${it.id}`, { method: 'DELETE' }); } catch (e) { toast(e.message); return; }
    loadShopping();
    toast(`Removed ${it.name}.`, { label: 'Undo', run: async () => { await api('/api/shopping', send('POST', { name: it.name, category: it.category, note: it.note })); loadShopping(); } });
  };
  row.append(tick, x);
  return row;
}
async function addToShopping(names) {
  names = [...new Set(names)];
  try {
    const r = await api('/api/shopping/add-many', send('POST', { names }));
    const msg = r.added ? `Added ${plural(r.added, 'item')} to the shopping list` + (r.already ? ` (${r.already} already on it).` : '.')
                        : (r.already === 1 ? 'That\'s already on the shopping list.' : 'Those are already on the shopping list.');
    toast(msg, foodView() !== 'shop' ? { label: 'Show list', run: () => { setMode('food'); setFoodView('shop'); } } : null);
  } catch (e) { toast(e.message); return; }
  if (foodView() === 'shop') loadShopping(); else refreshShopCount();
}
async function refreshShopCount() {
  const run = ++shopRun;
  let items;
  try { items = await api('/api/shopping'); } catch { return; }
  if (run < shopShown) return; shopShown = run;
  shopItems = items;
  if (foodView() === 'shop') { renderShopping(); return; }
  const n = shopItems.filter(i => !i.done).length;
  $('shopCount').textContent = n; $('shopCount').hidden = !n;
}

/* ---------- waste statistics ---------- */
const svgEl = (tag, attrs) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
const monthName = (k, long) => new Date(+k.slice(0, 4), +k.slice(5) - 1, 1).toLocaleDateString(undefined, long ? { month: 'long', year: 'numeric' } : { month: 'short' });
async function loadStats() {
  let st;
  let url = `/api/food/stats?months=${$('statsMonths').value}`;
  if ($('account').value) url += `&member=${enc($('account').value)}`;
  try { st = await api(url); } catch (e) { $('statsBody').textContent = e.message; return; }
  const body = $('statsBody'); body.replaceChildren();

  const tiles = h('div', 'tiles');
  const tile = (k, v, sub) => { const t = h('div', 'tile'); t.append(h('div', 'k', k), h('div', 'v', v), h('div', 's', sub || '')); tiles.append(t); };
  tile('Used up', String(st.used), 'eaten or finished');
  tile('Tossed', String(st.tossed), 'thrown away');
  tile('Wasted', st.waste_pct == null ? '-' : st.waste_pct + '%', 'of finished food');
  tile('Expired now', String(st.expired_now), 'still in stock');
  body.append(tiles);

  if (!st.used && !st.tossed) {
    body.append(h('div', 'muted', 'Nothing used up or tossed in this time yet. Mark food Used up or Tossed (instead of deleting it) and it shows here.'));
    body.lastChild.style.marginTop = '14px';
    return;
  }
  body.append(monthChart(st.months));

  if (st.top_tossed.length) {
    const card = h('div', 'stats-card'); card.append(h('h4', null, 'Tossed most often'));
    const max = st.top_tossed[0].count;
    for (const t of st.top_tossed) {
      const r = h('div', 'hbar'), tr = h('div', 'track'), bar = document.createElement('i');
      bar.style.cssText = `width:${t.count / max * 100}%; background:var(--tossed)`;
      tr.append(bar); r.append(h('span', 'nm', t.name), tr, h('span', 'n', String(t.count)));
      r.title = `${t.name}: tossed ${plural(t.count, 'time')}`;
      card.append(r);
    }
    body.append(card);
  }
  if (st.by_type.length) {
    const card = h('div', 'stats-card'); card.append(h('h4', null, 'By type'), legend());
    const max = Math.max(...st.by_type.map(t => t.used + t.tossed));
    for (const t of st.by_type) {
      const r = h('div', 'hbar'), tr = h('div', 'track');
      for (const k of ['used', 'tossed']) if (t[k]) {
        const bar = document.createElement('i'); bar.style.cssText = `width:${t[k] / max * 100}%; background:var(--${k})`; tr.append(bar);
      }
      const pct = Math.round(100 * t.tossed / (t.used + t.tossed));
      r.append(h('span', 'nm', t.category), tr, h('span', 'n', `${pct}% tossed`));
      r.title = `${t.category}: ${t.used} used up, ${t.tossed} tossed`;
      card.append(r);
    }
    body.append(card);
  }
}
function legend() {
  const l = h('div', 'legend');
  for (const [k, t] of [['used', 'Used up'], ['tossed', 'Tossed']]) { const s = h('span'); const i = document.createElement('i'); i.style.background = `var(--${k})`; s.append(i, t); l.append(s); }
  return l;
}
function monthChart(months) {
  const card = h('div', 'stats-card'); card.append(h('h4', null, 'Each month'), legend());
  // drawn at the width it is shown at, so the labels stay readable on a phone
  const W = Math.max(280, Math.round(($('statsBody').clientWidth || 600) - 30)), H = 190, top = 10, bottom = 24, left = 28, right = 6;
  const max = Math.max(1, ...months.map(m => m.used + m.tossed));
  const step = Math.max(1, Math.ceil(max / 4)), yMax = step * Math.ceil(max / step);
  const y = v => top + (H - top - bottom) * (1 - v / yMax);
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Food used up and tossed each month' });
  for (let v = 0; v <= yMax; v += step) {
    svg.append(svgEl('line', { x1: left, x2: W - right, y1: y(v), y2: y(v), class: 'grid' }));
    const t = svgEl('text', { x: left - 6, y: y(v) + 4, 'text-anchor': 'end' }); t.textContent = v; svg.append(t);
  }
  const slot = (W - left - right) / months.length, bw = Math.min(44, slot * 0.6);
  const wrap = h('div', 'chart'), tip = h('div', 'tip'); tip.hidden = true;
  months.forEach((m, i) => {
    const x = left + slot * i + (slot - bw) / 2;
    let base = 0;
    for (const k of ['used', 'tossed']) {
      if (!m[k]) continue;
      const y0 = y(base), y1 = y(base + m[k]);
      const gap = base ? 2 : 0;   // a 2px surface gap between the two parts of a bar
      const hgt = Math.max(1, y0 - y1 - gap);
      // rounded top on the topmost part only
      const isTop = k === 'tossed' || !m.tossed;
      const r = isTop ? Math.min(4, hgt) : 0;
      const yy = y1, bot = y0 - gap;
      svg.append(svgEl('path', { class: k, d: `M${x},${bot} V${yy + r} Q${x},${yy} ${x + r},${yy} H${x + bw - r} Q${x + bw},${yy} ${x + bw},${yy + r} V${bot} Z` }));
      base += m[k];
    }
    const lab = svgEl('text', { x: x + bw / 2, y: H - 6, 'text-anchor': 'middle' }); lab.textContent = monthName(m.month); svg.append(lab);
    const hit = svgEl('rect', { class: 'hit', x: left + slot * i, y: top, width: slot, height: H - top - bottom, rx: 6 });
    const show = () => {
      tip.replaceChildren(h('b', null, monthName(m.month, true)), h('div', null, `Used up: ${m.used}`), h('div', null, `Tossed: ${m.tossed}`));
      const r = svg.getBoundingClientRect(), k = r.width / W;
      tip.style.left = `${(x + bw / 2) * k}px`; tip.style.top = `${y(m.used + m.tossed) * k}px`;
      tip.hidden = false;
    };
    hit.addEventListener('mouseenter', show); hit.addEventListener('click', show);
    hit.addEventListener('mouseleave', () => { tip.hidden = true; });
    svg.append(hit);
  });
  wrap.append(svg, tip);
  card.append(wrap);
  // the same numbers as a table, for screen readers and anyone who prefers it
  const det = document.createElement('details'); det.className = 'table';
  det.append(h('summary', null, 'Show as a table'));
  const tbl = document.createElement('table'), hr = document.createElement('tr');
  for (const t of ['Month', 'Used up', 'Tossed']) hr.append(h('th', null, t));
  tbl.append(hr);
  for (const m of months) { const tr = document.createElement('tr'); tr.append(h('td', null, monthName(m.month, true)), h('td', null, String(m.used)), h('td', null, String(m.tossed))); tbl.append(tr); }
  det.append(tbl); card.append(det);
  return card;
}

/* ---------- plan a meal that uses up the selected food ---------- */
let mealFood = [];
function openMeal() {
  mealFood = [...foodSel.values()].filter(isLive);
  if (!mealFood.length) return;
  const names = mealFood.map(it => it.name);
  $('mealTitle').value = 'Cook: ' + (names.length > 3 ? names.slice(0, 3).join(', ') + ' & more' : names.join(', ').replace(/, ([^,]*)$/, ' & $1'));
  $('mealDay').value = ymd(new Date());   // food that needs using is best used today
  $('mealTime').value = '18:00';
  $('mealItems').replaceChildren(...mealFood.map(it => h('div', null, `${it.name} · ${leftText(it)}`)));
  $('mealMsg').textContent = '';
  $('mealDialog').showModal(); $('mealTitle').focus();
}
async function submitMeal(e) {
  e.preventDefault();
  const day = $('mealDay').value, time = $('mealTime').value;
  const desc = 'Uses up:\n' + mealFood.map(it => `- ${it.name} (${leftText(it)})`).join('\n');
  const body = { title: $('mealTitle').value, description: desc, start: time ? `${day}T${time}` : day, all_day: !time, tag: 'Meals', remind: time ? 60 : 0 };
  try { await api('/api/local-events', send('POST', body)); } catch (err) { $('mealMsg').textContent = err.message; return; }
  $('mealDialog').close();
  setFoodSelecting(false);
  cal.refetchEvents(); loadMeta();
  toast(`Planned for ${fmtDay(day)}, with a reminder.`, { label: 'Show in calendar', run: () => { setMode('calendar'); cal.gotoDate(parseDT(day)); } });
}

/* ---------- show expiry dates on the main calendar (optional) ---------- */
const foodOverlayOn = () => settings.food_overlay === '1' && $('filterType').value === '';
async function foodOverlayEvents(info) {
  let url = `/api/food/events?start=${enc(info.startStr)}&end=${enc(info.endStr)}`;
  if ($('account').value) url += `&member=${enc($('account').value)}`;
  try { return (await api(url)).map(e => ({ ...e, classNames: ['food-overlay'] })); } catch { return []; }
}

/* ---------- morning alarm ---------- */
function showAlarm(a) {
  const list = $('alarmList'); list.replaceChildren();
  for (const it of a.items) {
    const r = h('div', 'alarm-item');
    r.append(h('span', `pill ${it.state}`, FOOD_STATE_LABEL[it.state]), h('b', null, it.name), h('span', 'muted', leftText(it)));
    list.append(r);
  }
  $('alarmTitle').textContent = a.items.length === 1 ? '1 food item is running low on time' : `${a.items.length} food items are running low on time`;
  $('alarmSub').textContent = `Use these first: ${a.pct}% or less of their time is left.`;
  $('alarmDialog').showModal();
}
function notifyOnce(a) {   // a desktop notification too, if the browser allows it (needs https or localhost)
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  if (store.get('cal.notified', '') === a.today) return;
  store.set('cal.notified', a.today);
  const names = a.items.slice(0, 4).map(i => i.name).join(', ') + (a.items.length > 4 ? ', ...' : '');
  try { new Notification('Food running low', { body: `${a.items.length} item(s): ${names}` }); } catch {}
}
async function refreshAlarm() {
  let a;
  try { a = await api('/api/food/alarm'); } catch { return; }
  $('foodBadge').textContent = a.items.length; $('foodBadge').hidden = !a.items.length;
  const changed = foodDay !== null && foodDay !== a.today;
  foodDay = a.today;
  if (changed && mode === 'food') {
    loadFood();
    if (foodCal) foodCal.refetchEvents();
  }
  if (!a.enabled || !a.fired || a.dismissed || !a.items.length) return;
  notifyOnce(a);
  // show the pop-up once per day per page load, and never on top of something you're typing into
  if (alarmShownDay !== a.today && !document.querySelector('dialog[open], .driver-popover')) { alarmShownDay = a.today; showAlarm(a); }
}

/* ---------- food reminder settings (Settings → Notifications & reminders) ---------- */
function applyFoodSettings() {
  $('alarmOn').checked = settings.food_alarm_on === '1';
  $('alarmTime').value = settings.food_alarm_time || '06:00';
  $('alarmPct').value = settings.food_alarm_pct || '20';
  $('foodOverlay').checked = settings.food_overlay === '1';
}
async function doSaveFoodSettings() {
  try {
    settings = await api('/api/settings', send('PUT', {
      food_alarm_on: $('alarmOn').checked, food_alarm_time: $('alarmTime').value || '06:00',
      food_alarm_pct: Number($('alarmPct').value) || 20, food_overlay: $('foodOverlay').checked,
    }));
    $('notifyMsg').textContent = '';
    cal.refetchEvents(); refreshAlarm(); if (mode === 'food') loadFood();
  } catch (e) { $('notifyMsg').textContent = e.message; }
}

/* ---------- wiring ---------- */
function initFood() {
  $('modeCal').onclick = () => setMode('calendar');
  $('modeFood').onclick = () => setMode('food');
  $('fvList').onclick = () => setFoodView('list');
  $('fvCal').onclick = () => setFoodView('cal');
  $('foodSelBtn').onclick = () => setFoodSelecting(!foodSelecting);
  $('foodSelDone').onclick = () => setFoodSelecting(false);
  $('foodSelClear').onclick = () => { foodSel.clear(); renderFoodList(); updateFoodBar(); };
  $('foodSelAll').onclick = () => { for (const it of foodItems) foodSel.set(it.id, it); renderFoodList(); updateFoodBar(); };
  $('foodSelUsed').onclick = () => markSelected('used');
  $('foodSelTossed').onclick = () => markSelected('tossed');
  $('foodSelRestore').onclick = () => markSelected('active');
  $('foodSelShop').onclick = () => { const names = [...foodSel.values()].map(it => it.name); setFoodSelecting(false); addToShopping(names); };
  $('foodSelMeal').onclick = openMeal;
  $('mealForm').onsubmit = submitMeal;
  $('closeMealX').onclick = $('mealCancel').onclick = () => $('mealDialog').close();
  $('fvShop').onclick = () => setFoodView('shop');
  $('fvStats').onclick = () => setFoodView('stats');
  $('statsMonths').onchange = loadStats;
  $('shopForm').onsubmit = async e => {
    e.preventDefault();
    const name = $('shopName').value.trim(); if (!name) return;
    try {
      const r = await api('/api/shopping', send('POST', { name, note: $('shopNote').value }));
      if (!r.added) toast(`${r.name} is already on the list.`);
    } catch (err) { toast(err.message); return; }
    $('shopName').value = $('shopNote').value = ''; $('shopName').focus();
    loadShopping();
  };
  $('foodSelDelete').onclick = deleteSelected;
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && foodSelecting && !document.querySelector('dialog[open]')) setFoodSelecting(false);
  });

  $('foodWhere').value = store.get('cal.fwhere', '');
  $('foodStatus').value = store.get('cal.fstatus', 'active');
  $('foodType').onchange = () => { store.set('cal.ftypeFood', $('foodType').value); loadFood(); };
  $('foodWhere').onchange = () => { store.set('cal.fwhere', $('foodWhere').value); loadFood(); };
  $('foodStatus').onchange = () => { store.set('cal.fstatus', $('foodStatus').value); loadFood(); };

  $('closeFood').onclick = $('fdCancel').onclick = () => $('foodDialog').close();
  $('foodDialog').addEventListener('close', () => { suggestRun++; foodEditing = null; });
  $('foodForm').onsubmit = e => { e.preventDefault(); submitFood(false); };
  $('fdAnother').onclick = () => { if ($('foodForm').reportValidity()) submitFood(true); };
  $('fdExpires').oninput = syncDurationFromDate;
  $('fdDays').oninput = syncDateFromDays;
  $('fdBought').onchange = () => { if (foodLastEdited === 'date') syncDurationFromDate(); else syncDateFromDays(); };
  $('fdName').onchange = () => suggestFor(true);
  $('fdType').onchange = () => {
    const isNew = $('fdType').value === '__new__';
    $('fdNewTypeRow').hidden = !isNew;
    if (isNew) $('fdNewType').focus(); else suggestFor(false);
  };

  $('closeFoodDetail').onclick = () => $('foodDetail').close();

  $('alarmOpen').onclick = () => { $('alarmDialog').close(); $('foodStatus').value = 'active'; store.set('cal.fstatus', 'active'); setMode('food'); };
  $('alarmDismiss').onclick = async () => { await api('/api/food/alarm/dismiss', { method: 'POST' }).catch(() => {}); $('alarmDialog').close(); };
  $('alarmClose').onclick = () => $('alarmDialog').close();
  const saveFoodSettings = debounce(doSaveFoodSettings, 400);   // built here: debounce lives in the main script
  for (const id of ['alarmOn', 'alarmTime', 'alarmPct', 'foodOverlay']) $(id).onchange = saveFoodSettings;
  $('alarmNotify').onclick = async () => {
    if (!('Notification' in window) || !window.isSecureContext) {
      $('notifyMsg').textContent = 'Browser notifications only work on https or localhost. The in-page pop-ups still appear while the page is open.';
      return;
    }
    const p = await Notification.requestPermission();
    $('notifyMsg').textContent = p === 'granted' ? '' : 'Notifications are blocked for this site in your browser settings.';
  };
  setInterval(refreshAlarm, 60000);

  loadFoodTypes(); loadFoodNames(); refreshShopCount();
  setFoodView(q.get('foodview') ?? store.get('cal.foodview', 'list'));
  setMode(q.get('mode') ?? store.get('cal.mode', 'calendar'));
  refreshAlarm();

  // optional URL hooks, handy for screenshots: ?fooddlg=add, ?foodopen=Milk, ?foodview=cal, ?mode=food
  if (q.get('fooddlg') === 'add') openFoodAdd();
  if (q.get('foodopen')) setTimeout(() => {
    const it = foodItems.find(i => i.name.startsWith(q.get('foodopen')));
    if (it) showFood(it);
  }, 2200);
  if (q.get('foodedit')) setTimeout(() => {
    const it = foodItems.find(i => i.name.startsWith(q.get('foodedit')));
    if (it) startFoodEdit(it);
  }, 2200);
}
