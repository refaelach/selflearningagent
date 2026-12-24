'use strict';
const $ = id => document.getElementById(id);
const page = $('page'), top_ = $('top');
let me = {}, leave = [];                       // leave: what to stop when the screen changes

// Everything shown is text, never markup.
function h(tag, a = {}, ...kids) {
  const [name, ...cls] = tag.split('.'), el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(a)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== 'list') el[k] = v;
    else if (v != null) el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false));
  return el;
}
const show = (...x) => page.replaceChildren(...x);
const go = x => { if (location.hash === '#' + x) route(); else location.hash = x; };
const face = (n, s) => h('div.face' + (s ? '.s' : ''), { ariaHidden: 'true' }, (n || '?').trim()[0].toUpperCase());
const dots = () => h('span.dots', { ariaLabel: 'Working' }, h('i'), h('i'), h('i'));
const auto = t => h('span', { dir: 'auto' }, t);
let toastTimer;
function toast(t) {
  $('toast').textContent = t; $('toast').classList.add('on');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 4500);
}
async function api(path, body, method) {
  let r;
  try {
    r = await fetch('/api/' + path, body || method ? {
      method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : {});
  } catch { throw Error('No connection. Try again.'); }
  const d = await r.json().catch(() => ({ error: 'Something went wrong. Try again.' }));
  if (r.status === 401) { me.account = null; go('/'); }
  if (!r.ok) throw Error(d.error);
  return d;
}
const act = (fn, b) => async ev => {           // a button that does one thing and shows what went wrong
  ev?.preventDefault?.();
  const btn = b || ev?.submitter || ev?.currentTarget;
  if (btn) btn.disabled = true;
  try { await fn(); } catch (x) { toast(x.message); }
  if (btn) btn.disabled = false;
};
function every(ms, fn) {
  let on = true, t;
  const turn = async () => { try { if (await fn() === false) on = false; } catch {} if (on) t = setTimeout(turn, ms); };
  t = setTimeout(turn, ms);
  leave.push(() => { on = false; clearTimeout(t); });
}

// ---- login ----
function door(mode = 'signup') {
  top_.replaceChildren();
  const f = {}, up = mode === 'signup';
  const field = (id, label, a = {}) => h('label', {}, label, f[id] = h('input', { id, required: true, dir: 'auto', ...a }));
  show(h('.door', {},
    h('section.pitch', {}, h('h1', {}, 'Hire an employee who gets better every night'),
      h('ol', {},
        h('li', {}, h('b', {}, 'Answer a few questions'), h('span', {}, 'About your company and the job.')),
        h('li', {}, h('b', {}, 'Check what they know, and start'), h('span', {}, 'You can correct every line.')),
        h('li', {}, h('b', {}, 'Talk to them like anyone on the team'), h('span', {}, 'At night they go over the day and learn from it.')))),
    h('section', {}, h('h2', {}, up ? 'Create your company' : 'Log in'),
      h('form', { onsubmit: act(async () => {
        await api(mode, Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])));
        await start();
      }) },
        up && field('company', 'Company name', { autocomplete: 'organization' }),
        field('email', 'Email', { type: 'email', autocomplete: 'email' }),
        field('password', 'Password', { type: 'password', minLength: up ? 8 : 0, autocomplete: up ? 'new-password' : 'current-password' }),
        up && me.invite && field('invite', 'Invite code'),
        h('button.main', {}, up ? 'Create' : 'Log in')),
      h('div', {}, h('button.plain', { onclick: () => door(up ? 'login' : 'signup') },
        up ? 'I already have an account' : 'Create a new company')))));
}

function bar(...x) {
  top_.replaceChildren(h('button.plain', { onclick: () => go('/') }, '‹ Team'), ...x);
}

// ---- the team ----
const STATUS = { writing: 'Getting ready', review: 'Waiting for your check', failed: 'Needs another try', working: 'At work' };
async function team() {
  const list = await api('employees');
  top_.replaceChildren(h('b.grow', { dir: 'auto' }, me.account.company),
    h('button.plain', { onclick: act(async () => { await api('logout', {}); me.account = null; door('login'); }) }, 'Log out'));
  show(h('.wrap', {},
    h('.row', {}, h('h1.grow', {}, list.length ? 'Your team' : 'Hire your first employee'),
      h('button.main', { onclick: () => go('/hire') }, 'Hire')),
    !list.length && h('p.soft', {}, 'A few questions, about three minutes.'),
    me.missing && h('p.red.small', {}, me.missing + ' Employees can’t start until this is set.'),
    h('.team', {}, list.map(e => h('button', { onclick: () => go('/e/' + e.id) }, face(e.name || e.job_title),
      h('.grow', {}, h('b', { dir: 'auto' }, e.name || 'New employee'), h('.soft.small', { dir: 'auto' }, e.job_title)),
      h('span.badge' + (e.status === 'review' ? '.go' : ''), {}, e.asleep ? 'Asleep' : STATUS[e.status]))))));
  if (list.some(e => e.status === 'writing' || e.asleep)) every(3000, async () => { await team(); return false; });
}

// ---- hiring, one question at a time ----
function hiring(n = 0) {
  const qs = me.questions, q = qs[n];
  let saved = {};
  try { saved = JSON.parse(sessionStorage.getItem('hire') || '{}'); } catch {}
  bar(h('b', {}, 'New employee'));
  const box = h(q.long ? 'textarea' : 'input', { id: 'answer', dir: 'auto', value: saved[q.id] || '', maxLength: 4000,
    placeholder: q.hint, ariaLabel: q.ask });
  const keep = () => { saved[q.id] = box.value; sessionStorage.setItem('hire', JSON.stringify(saved)); };
  const next = act(async () => {
    keep();
    if (!box.value.trim() && !q.skip) { box.focus(); throw Error('Please write an answer.'); }
    if (n < qs.length - 1) return hiring(n + 1);
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const { id } = await api('employees', { answers: saved, tz });
    sessionStorage.removeItem('hire');
    go('/e/' + id);
  });
  const chips = q.choices && h('.chips', {}, q.choices.map(c => h('button', { type: 'button', onclick: () => { box.value = c; box.focus(); } }, c)));
  show(h('.wrap', {}, h('.bar', { role: 'progressbar', ariaValueNow: n + 1, ariaValueMax: qs.length },
    h('i', { id: 'fill' })),
    h('form.ask', { onsubmit: next }, h('h1', {}, q.ask), chips, box,
      h('.row', {}, n > 0 && h('button', { type: 'button', onclick: () => { keep(); hiring(n - 1); } }, 'Back'),
        h('.grow'), q.skip && h('span.soft.small', {}, 'You can leave this empty'),
        h('button.main', {}, n < qs.length - 1 ? 'Next' : 'Create employee')))));
  $('fill').style.width = 100 * (n + 1) / qs.length + '%';
  box.focus();
}

// ---- one employee ----
async function employee(id, tab) {
  const e = await api('employees/' + id);
  if (e.status === 'writing') {
    bar();
    show(h('.wrap.wait', {}, dots(), h('h1', {}, 'Writing everything they need to start'),
      h('p.soft', {}, 'Who they are, the job, and what they know about your business. About a minute.')));
    return every(2000, async () => { if ((await api('employees/' + id)).status !== 'writing') { route(); return false; } });
  }
  if (e.status === 'failed') {
    bar();
    return show(h('.wrap.stack', {}, h('h1', {}, 'That didn’t work'), h('p', {}, e.error), h('.row', {},
      h('button.main', { onclick: act(async () => { await api(`employees/${id}/again`, {}); route(); }) }, 'Try again'),
      h('button', { onclick: act(() => letGo(e)) }, 'Delete'))));
  }
  if (e.status === 'review') return review(e);
  bar(face(e.name, 1), h('.grow', {}, h('b', { dir: 'auto' }, e.name), h('.soft.small', { dir: 'auto' }, e.job_title)));
  const tabs = { chat: ['Chat', chat], know: ['What they know', know], nights: ['Nights', nights], tools: ['Tools', tools] };
  if (!tabs[tab]) tab = 'chat';
  const desk = h('.desk', {}, h('nav', {}, Object.entries(tabs).map(([k, [name]]) =>
    h('button' + (k === tab ? '.on' : ''), { onclick: () => go(`/e/${id}/${k}`), ariaCurrent: k === tab ? 'page' : null }, name))));
  show(desk);
  await tabs[tab][1](e, desk);
}
async function letGo(e) {
  if (!confirm(`Delete ${e.name || 'this employee'}, the conversation and everything they know? This can't be undone.`)) return;
  await api('employees/' + e.id, null, 'DELETE'); go('/');
}

function lines(e, reload) {                     // what they know, with edit and delete on every line
  const call = (b) => api(`employees/${e.id}/knowledge`, b).then(reload);
  const from = i => i.source === 'you' ? 'You wrote this' : i.source.startsWith('night ') ? 'Learned on the night of ' + i.source.slice(6)
    : i.kind === 'open' ? 'Will ask you' : i.checked ? 'From your answers' : 'You didn’t say this. Right?';
  return Object.entries(me.kinds).map(([kind, title]) => {
    const items = e.knowledge.filter(i => i.kind === kind);
    const add = h('input', { ariaLabel: 'Add a line: ' + title, dir: 'auto', placeholder: 'Add a line', maxLength: 1000 });
    return h('.part', {}, h('h2', {}, title), h('ul.lines', {}, items.map(i => {
      const li = h('li' + (i.checked || kind === 'open' ? '' : '.guess'), {});
      const view = () => li.replaceChildren(...[h('.t', {}, auto(i.text), h('em', {}, from(i))),
        !i.checked && kind !== 'open' && h('button.plain', { onclick: act(() => call({ action: 'edit', item: i.id, kind, text: i.text })), ariaLabel: 'Yes, right: ' + i.text }, 'Yes'),
        h('button.plain', { onclick: edit, ariaLabel: 'Edit: ' + i.text }, 'Edit'),
        h('button.plain', { onclick: act(() => call({ action: 'remove', item: i.id })), ariaLabel: 'Delete: ' + i.text }, 'Delete')].filter(Boolean));
      const edit = () => {
        const box = h('input', { value: i.text, dir: 'auto', ariaLabel: 'Line', maxLength: 1000 });
        li.replaceChildren(h('form.row.grow', { onsubmit: act(() => call({ action: 'edit', item: i.id, kind, text: box.value })) },
          h('.grow', {}, box), h('button', {}, 'Save'), h('button.plain', { type: 'button', onclick: view }, 'Cancel')));
        box.focus();
      };
      view(); return li;
    })), h('form.row', { onsubmit: act(() => call({ action: 'add', kind, text: add.value })) }, h('.grow', {}, add), h('button', {}, 'Add')));
  });
}
function who(e, reload) {
  const f = {}, p = e.profile;
  const field = (k, label, long) => h('label', {}, label, f[k] = h(long ? 'textarea' : 'input', { value: p[k], dir: 'auto' }));
  return h('form.stack', { onsubmit: act(async () => {
    await api(`employees/${e.id}/edit`, Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])));
    toast('Saved'); await reload();
  }) }, field('name', 'Name'), field('job_title', 'Job title'), field('job', 'The job', 1), field('character', 'How they work and speak', 1),
    h('div', {}, h('button', {}, 'Save')));
}
const files = e => {
  const box = h('.stack', {});
  return h('details', { ontoggle: async ev => {
    if (!ev.currentTarget.open || box.children.length) return;
    try { box.replaceChildren(...(await api(`employees/${e.id}/files`)).map(f => h('div', {}, h('p.small', {}, h('b', {}, f.name), ' ' + f.about), h('pre', { dir: 'auto' }, f.text)))); }
    catch (x) { toast(x.message); }
  } }, h('summary', {}, 'See the files'), box);
};

function review(e) {
  bar(h('b', {}, 'Check before they start'));
  const at = page.scrollTop, reload = async () => { const s = page.scrollTop; review(await api('employees/' + e.id)); page.scrollTop = s; };
  const guessed = e.knowledge.filter(i => !i.checked && i.kind !== 'open').length;
  show(h('.wrap', {}, h('.row', {}, face(e.name), h('.grow', {}, h('h1', { dir: 'auto' }, 'Meet ' + e.name), h('p.soft', { dir: 'auto' }, `${e.job_title}, ${e.profile.company}`))),
    h('p', { className: 'part' }, auto('“' + e.profile.first_message + '”')),
    guessed > 0 && h('p.small', {}, `${guessed} ${guessed > 1 ? 'lines were' : 'line was'} guessed. Marked in yellow.`),
    lines(e, reload),
    h('.part', {}, h('h2', {}, 'Who they are'), h('details', {}, h('summary', {}, 'Read and change'), who(e, reload))),
    h('.part', {}, h('h2', {}, 'Tools'), toolCards()),
    h('.part', {}, files(e)),
    h('.end.row', {}, h('button.plain', { onclick: act(() => letGo(e)) }, 'Delete'), h('.grow'),
      h('button.main', { onclick: act(async () => { await api(`employees/${e.id}/start`, {}); go('/e/' + e.id + '/chat'); }) }, `Start ${e.name}`))));
  page.scrollTop = at;
}

const TOOLS = [['Email', 'Read and send'], ['Calendar', 'Book and move meetings'], ['Files', 'Find and update documents'],
  ['Payroll', 'Hours, payslips, leave'], ['Invoices', 'Send and follow up'], ['WhatsApp', 'Talk to them there']];
const toolCards = () => h('.tools', {}, TOOLS.map(([n, t]) => h('div', {}, h('b', {}, n), h('span.soft.small', {}, t), h('span.badge', {}, 'Coming soon'))));
function tools(e, desk) {
  desk.append(h('.body', {}, h('.wrap.stack', {}, h('h1', {}, 'Tools'),
    h('p.soft', {}, `For now ${e.name} talks, plans, writes drafts and remembers. You send and book.`), toolCards())));
}
async function know(e, desk) {
  const body = h('.body', {}); desk.append(body);
  const draw = async () => {
    const s = body.scrollTop, x = await api('employees/' + e.id);
    body.replaceChildren(h('.wrap', {}, h('h1', { dir: 'auto' }, `What ${x.name} knows`), lines(x, draw),
      h('.part', {}, h('h2', {}, 'Who they are'), h('details', {}, h('summary', {}, 'Read and change'), who(x, draw))),
      h('.part', {}, files(x)),
      h('.part', {}, h('div', {}, h('button.plain.red', { onclick: act(() => letGo(x)) }, `Delete ${x.name}`)))));
    body.scrollTop = s;
  };
  await draw();
}

// ---- chat ----
async function chat(e, desk) {
  const talk = h('.talk', { role: 'log' }), body = h('.body', {}, talk);
  const box = h('textarea', { id: 'say', rows: 1, dir: 'auto', placeholder: `Message ${e.name}`, ariaLabel: 'Message', maxLength: 8000 });
  const send = h('button.main', {}, 'Send');
  const form = h('form', {}, h('.grow', {}, box), send);
  desk.append(body, h('.write', {}, form));
  let last = 0, day = '', busy = false;
  const down = () => { body.scrollTop = body.scrollHeight; };
  const bubble = m => {
    const d = new Date(m.created * 1000).toDateString();
    if (d !== day) { day = d; talk.append(h('.day', {}, d === new Date().toDateString() ? 'Today' : new Date(d).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' }))); }
    const b = h('.msg.' + m.who + (m.status === 'failed' ? '.failed' : ''), { dir: 'auto' }, m.status === 'typing' ? dots() : m.text || 'This answer was lost. Please ask again.');
    talk.append(b); return b;
  };
  const load = async () => {
    const all = await api(`employees/${e.id}/messages?after=${last}`);
    for (const m of all) { if (m.status === 'typing') { waitFor(m, bubble(m)); } else bubble(m); last = m.id; }
    if (all.length) down();
  };
  const waitFor = (m, b) => every(2000, async () => {      // the page was reloaded while they were answering
    const x = (await api(`employees/${e.id}/messages?after=${m.id - 1}`))[0];
    if (x.status !== 'typing') { b.textContent = x.text; b.classList.toggle('failed', x.status === 'failed'); return false; }
  });
  const fit = () => { box.style.height = 'auto'; box.style.height = box.scrollHeight + 2 + 'px'; };
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const text = box.value.trim();
    if (!text || busy) return;
    busy = send.disabled = true; box.value = ''; fit();
    const now = Date.now() / 1000, mine = bubble({ who: 'person', text, created: now });
    const b = bubble({ who: 'employee', status: 'typing', created: now }); down();
    let got = '', id = 0;
    try {
      const r = await fetch(`/api/employees/${e.id}/chat`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
      if (!r.ok) throw Error((await r.json()).error);
      const rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
      for (let buf = ''; ;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += value;
        const parts = buf.split('\n\n'); buf = parts.pop();
        for (const p of parts) {
          if (!p.startsWith('data: ')) continue;
          const d = JSON.parse(p.slice(6)), near = body.scrollHeight - body.scrollTop - body.clientHeight < 80;
          if (d.id) last = id = d.id;
          if (d.text) b.textContent = got += d.text;
          if (d.doing && got) got += '\n';
          if (d.done) { b.textContent = d.done.text; b.classList.toggle('failed', d.done.status === 'failed'); }
          if (near) down();
        }
      }
    } catch (x) {
      if (id) { b.replaceChildren(dots()); waitFor({ id }, b); }        // they are still answering
      else { mine.remove(); b.remove(); box.value = text; fit(); toast(x.message || 'No connection. Try again.'); }
    }
    busy = send.disabled = false; box.focus();
  });
  box.addEventListener('input', fit);
  box.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } });
  await load();
  every(5000, () => busy ? null : load());
  box.focus();
}

// ---- nights ----
const RESULT = { kept: 'Learned', quiet: 'Nothing new to learn', 'not kept': 'Not kept', undone: 'Undone', failed: 'Didn’t work', asleep: 'Asleep' };
async function nights(e, desk) {
  const body = h('.body', {}); desk.append(body);
  let seen = '';
  const draw = async () => {
    const list = await api(`employees/${e.id}/nights`), key = JSON.stringify(list);
    const asleep = list[0]?.status === 'asleep';
    if (key === seen) return asleep;
    seen = key;
    const on = h('input', { type: 'checkbox', checked: e.nights_on, id: 'on', onchange: act(async () => { await api(`employees/${e.id}/nights_on`, { on: on.checked }); e.nights_on = on.checked; }) });
    on.className = 'tick';
    body.replaceChildren(h('.wrap.stack', {},
      h('.sleep', {}, h('h1', {}, asleep ? `${e.name} is asleep` : `What ${e.name} learns at night`),
        h('p.soft', {}, 'They go over the day, update what they know, and take a short test. Only what passes is kept.'),
        h('.row', {}, asleep ? dots() : h('button', { onclick: act(async () => { await api(`employees/${e.id}/sleep`, {}); await draw(); watch(); }) }, 'Sleep now'),
          h('label.row', { htmlFor: 'on' }, on, `Every night at ${String(me.night_hour).padStart(2, '0')}:00`))),
      h('div', {}, list.filter(n => n.status !== 'asleep').map(n => night(e, n, draw)),
        !list.length && h('p.soft', {}, 'No nights yet. Talk to them first.'))));
    return asleep;
  };
  const watch = () => every(2500, async () => (await draw()) || false);
  if (await draw()) watch();
}
function night(e, n, draw) {
  const r = n.report, t = r.test;
  const right = side => t.rows.filter(x => x[side + '_right']).length;
  return h('.night', {}, h('.row', {}, h('b.grow', {}, new Date(n.started * 1000).toLocaleString(undefined, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })),
    h('span.badge' + (n.status === 'kept' ? '.go' : ''), {}, RESULT[n.status])),
    r.summary && h('p', { dir: 'auto' }, r.summary),
    r.changes?.length > 0 && h('ul', {}, r.changes.map(c => h('li', { dir: 'auto' }, c.action !== 'add' && h('s', {}, c.was), c.action === 'replace' && ' → ', c.text))),
    t && h('details', {}, h('summary', {}, `Test: ${right('old')} of ${t.rows.length} before, ${right('new')} of ${t.rows.length} after`),
      h('.quiz', {}, t.rows.map(x => h('div', {}, h('b', { dir: 'auto' }, x.question), h('div', { dir: 'auto' }, (x.old_right ? '✓ ' : '✗ ') + 'Before: ' + x.old),
        h('div', { dir: 'auto' }, (x.new_right ? '✓ ' : '✗ ') + 'After: ' + x.new))))),
    n.can_undo && h('div', {}, h('button', { onclick: act(async () => { await api(`employees/${e.id}/nights/${n.id}/undo`, {}); toast('Undone'); await draw(); }) }, 'Undo this night')));
}

// ---- which screen ----
async function route() {
  leave.forEach(f => f()); leave = [];
  if (!me.account) return door();
  const [a, id, tab] = location.hash.slice(2).split('/');
  try {
    if (a === 'hire') hiring(); else if (a === 'e' && id) await employee(id, tab); else await team();
  } catch (x) { toast(x.message); if (me.account && a) go('/'); }
}
async function start() { me = await api('me'); await route(); }
addEventListener('hashchange', route);
start().catch(x => toast(x.message));
