'use strict';
const $ = id => document.getElementById(id);
const page = $('page'), top_ = $('top');

// The language is this browser's own choice; what an employee writes follows the conversation instead.
const kept = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };
let lang = kept('lang') || (/^(he|iw)/.test(navigator.language) ? 'he' : 'en');
const t = (s, v = {}) => ((lang === 'he' && HE[s]) || s || '').replace(/\{(\w+)\}/g, (_, k) => v[k]);
function speak(l) {
  lang = l; document.documentElement.lang = l; document.documentElement.dir = l === 'he' ? 'rtl' : 'ltr'; document.title = t('Your AI team');
}
const other = () => h('button.plain', { lang: lang === 'he' ? 'en' : 'he', onclick: () => { const l = lang === 'he' ? 'en' : 'he'; kept('lang', l); speak(l); route(); } }, lang === 'he' ? 'English' : 'עברית');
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
const face = (n, size) => h('img.face' + (size ? '.' + size : ''), { src: `/static/faces/${n}.svg`, alt: '' });
// The faces to choose from. people: [{face, name}]; the names are left out where only the face is chosen.
function faces(people, chosen, pick) {
  const box = h('.faces', { role: 'radiogroup', ariaLabel: t('Face') });
  const draw = () => box.replaceChildren(...people.map(p => h('button' + (p.face === chosen ? '.on' : ''), { type: 'button', role: 'radio', ariaChecked: String(p.face === chosen),
    ariaLabel: p.name || `${t('Face')} ${p.face}`, onclick: () => { chosen = p.face; pick(p); draw(); box.querySelector('.on').focus(); } }, face(p.face), p.name && h('span', {}, p.name))));
  draw(); return box;
}
const ALL = Array.from({ length: 12 }, (_, i) => ({ face: i + 1 }));
const dots = () => h('span.dots', { ariaLabel: t('Working') }, h('i'), h('i'), h('i'));
const auto = x => h('span', { dir: 'auto' }, x);
let toastTimer;
function toast(x) {
  $('toast').textContent = x; $('toast').classList.add('on');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 4500);
}
async function api(path, body, method) {
  let r;
  try {
    r = await fetch('/api/' + path, body || method ? {
      method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : {});
  } catch { throw Error(t('No connection. Try again.')); }
  const d = await r.json().catch(() => ({ error: 'Something went wrong. Please try again.' }));
  if (r.status === 401) { me.account = null; go('/'); }
  if (!r.ok) throw Error(t(d.error));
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
  let on = true, timer;
  const turn = async () => { try { if (await fn() === false) on = false; } catch {} if (on) timer = setTimeout(turn, ms); };
  timer = setTimeout(turn, ms);
  leave.push(() => { on = false; clearTimeout(timer); });
}

// ---- login ----
function door(mode = 'signup') {
  top_.replaceChildren(h('.grow'), other());
  const f = {}, up = mode === 'signup';
  const field = (id, label, a = {}) => h('label', {}, label, f[id] = h('input', { id, required: true, dir: 'auto', ...a }));
  show(h('.door', {},
    h('section.pitch', {}, h('h1', {}, t('Hire an employee who gets better every day')),
      h('ol', {},
        h('li', {}, h('b', {}, t('Answer a few questions')), h('span', {}, t('About your company and the job.'))),
        h('li', {}, h('b', {}, t('Check what they know, and start')), h('span', {}, t('You can correct every line.'))),
        h('li', {}, h('b', {}, t('Talk to them like anyone on the team')), h('span', {}, t('They learn from every conversation.'))))),
    h('section', {}, h('h2', {}, up ? t('Create your company') : t('Log in')),
      h('form', { onsubmit: act(async () => {
        await api(mode, Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])));
        await start();
      }) },
        up && field('company', t('Company name'), { autocomplete: 'organization' }),
        field('email', t('Email'), { type: 'email', autocomplete: 'email' }),
        field('password', t('Password'), { type: 'password', minLength: up ? 8 : 0, autocomplete: up ? 'new-password' : 'current-password' }),
        up && me.invite && field('invite', t('Invite code')),
        h('button.main', {}, up ? t('Create') : t('Log in'))),
      h('div', {}, h('button.plain', { onclick: () => door(up ? 'login' : 'signup') },
        up ? t('I already have an account') : t('Create a new company'))))));
}

function bar(...x) {
  top_.replaceChildren(h('button.plain', { onclick: () => go('/') }, '‹ ' + t('Team')), ...x);
}

// ---- the team ----
const STATUS = { writing: 'Getting ready', review: 'Waiting for your check', failed: 'Needs another try', working: 'At work' };
async function team() {
  const list = await api('employees');
  top_.replaceChildren(h('b.grow', {}, auto(me.account.company)), other(),
    h('button.plain', { onclick: act(async () => { await api('logout', {}); me.account = null; door('login'); }) }, t('Log out')));
  show(h('.wrap', {},
    h('.row', {}, h('h1.grow', {}, list.length ? t('Your team') : t('Hire your first employee')),
      h('button.plain', { onclick: () => go('/company') }, t('About the company')), h('button.main', { onclick: () => go('/hire') }, t('Hire'))),
    !list.length && h('p.soft', {}, t('Four questions, about two minutes.')),
    me.missing && h('p.red.small', {}, t(me.missing) + ' ' + t('Employees can’t start until this is set.')),
    h('.team', {}, list.map(e => h('button', { onclick: () => go('/e/' + e.id) }, face(e.face),
      h('.grow', {}, h('b', { dir: 'auto' }, e.name || t('New employee')), h('.soft.small', {}, auto(e.job_title))),
      h('span.badge' + (e.status === 'review' ? '.go' : ''), {}, t(STATUS[e.status])))))));
  if (list.some(e => e.status === 'writing')) every(3000, async () => { await team(); return false; });
}

// ---- questions, one at a time ----
const joining = first => asking(me.about, 'company', t('About the company'), async answers => {     // once, when a company joins
  await api('company', { answers }); me = await api('me');
  if (!first) toast(t('Saved. New employees will know this. Tell the others in the chat.'));
  go('/');
}, { ...me.account.about }, first);
const hiring = () => asking(me.questions, 'hire', t('New employee'), async answers => {              // every time they hire
  const { id } = await api('employees', { answers, tz: Intl.DateTimeFormat().resolvedOptions().timeZone });
  go('/e/' + id);
});
async function asking(qs, key, title, done, saved = {}, first = false, n = 0) {
  const q = qs[n], turn = to => asking(qs, key, title, done, saved, first, to);
  if (!n) try { Object.assign(saved, JSON.parse(sessionStorage.getItem(key) || '{}')); } catch {}
  if (first) top_.replaceChildren(h('b.grow', {}, title), other()); else bar(h('b', {}, title));
  const people = q.id === 'name' && await api('names', { answers: saved });
  if (people && !people.some(p => p.face === saved.face)) saved.face = people[0].face;
  if (people && !saved.name) saved.name = people.find(p => p.face === saved.face).name;
  const box = h(q.long ? 'textarea' : 'input', { id: 'answer', dir: 'auto', value: saved[q.id] || '', maxLength: 4000,
    placeholder: t(q.hint), ariaLabel: t(q.ask) });
  const keep = () => { saved[q.id] = box.value; sessionStorage.setItem(key, JSON.stringify(saved)); };
  const next = act(async () => {
    keep();
    if (!box.value.trim() && !q.skip) { box.focus(); throw Error(t('Please write an answer.')); }
    if (n < qs.length - 1) return turn(n + 1);
    await done(saved);
    sessionStorage.removeItem(key);
  });
  const pick = people && faces(people, saved.face, p => {
    if (!box.value.trim() || people.some(x => x.name === box.value.trim())) box.value = p.name;
    saved.face = p.face; keep();
  });
  const chips = q.choices && h('.chips', {}, q.choices.map(t).map(c => h('button', { type: 'button', onclick: () => { box.value = c; box.focus(); } }, c)));
  show(h('.wrap', {}, h('.bar', { role: 'progressbar', ariaValueNow: n + 1, ariaValueMax: qs.length },
    h('i', { id: 'fill' })),
    h('form.ask', { onsubmit: next }, h('h1', {}, t(q.ask)), chips, pick, people ? h('label', {}, t('Or write any name'), box) : box,
      h('.row', {}, n > 0 && h('button', { type: 'button', onclick: () => { keep(); turn(n - 1); } }, t('Back')),
        h('.grow'), q.skip && !people && h('span.soft.small', {}, t('You can leave this empty')),
        h('button.main', {}, n < qs.length - 1 ? t('Next') : key === 'hire' ? t('Create employee') : t('Save'))))));
  $('fill').style.width = 100 * (n + 1) / qs.length + '%';
  if (!people) box.focus();
}

// ---- one employee ----
async function employee(id, tab) {
  const e = await api('employees/' + id);
  if (e.status === 'writing') {
    bar();
    show(h('.wrap.wait', {}, face(e.face, 'l'), dots(), h('h1', {}, t('Writing everything they need to start')),
      h('p.soft', {}, t('Who they are, the job, and what they know about your business. About a minute.'))));
    return every(2000, async () => { if ((await api('employees/' + id)).status !== 'writing') { route(); return false; } });
  }
  if (e.status === 'failed') {
    bar();
    return show(h('.wrap.stack', {}, h('h1', {}, t('That didn’t work')), h('p', {}, t(e.error)), h('.row', {},
      h('button.main', { onclick: act(async () => { await api(`employees/${id}/again`, {}); route(); }) }, t('Try again')),
      h('button', { onclick: act(() => letGo(e)) }, t('Delete')))));
  }
  if (e.status === 'review') return review(e);
  bar(face(e.face, 's'), h('.grow', {}, h('b', { dir: 'auto' }, e.name), h('.soft.small', {}, auto(e.job_title))));
  const tabs = { chat: ['Chat', chat], know: ['What they know', know], tools: ['Tools', tools], channels: ['Channels', channels] };
  if (!tabs[tab]) tab = 'chat';
  const desk = h('.desk', {}, h('nav', {}, Object.entries(tabs).map(([k, [name]]) =>
    h('button' + (k === tab ? '.on' : ''), { onclick: () => go(`/e/${id}/${k}`), ariaCurrent: k === tab ? 'page' : null }, t(name)))));
  show(desk);
  await tabs[tab][1](e, desk);
}
async function letGo(e) {
  if (!confirm(t('Delete {name}, the conversation and everything they know? This can’t be undone.', { name: e.name }))) return;
  await api('employees/' + e.id, null, 'DELETE'); go('/');
}

function lines(e, reload) {                     // what they know, with edit and delete on every line
  const call = (b) => api(`employees/${e.id}/knowledge`, b).then(reload);
  const from = i => i.source === 'you' ? t('You wrote this') : i.source.startsWith('night ') ? t('Learned from your chats')
    : i.kind === 'open' ? t('Will ask you') : i.checked ? t('From your answers') : t('You didn’t say this. Right?');
  return Object.entries(me.kinds).map(([kind, title]) => {
    const items = e.knowledge.filter(i => i.kind === kind);
    const add = h('input', { ariaLabel: t('Add a line') + ': ' + title, dir: 'auto', placeholder: t('Add a line'), maxLength: 1000 });
    return h('.part', {}, h('h2', {}, t(title)), h('ul.lines', {}, items.map(i => {
      const li = h('li' + (i.checked || kind === 'open' ? '' : '.guess'), {});
      const view = () => li.replaceChildren(...[h('.t', {}, auto(i.text), h('em', {}, from(i))),
        !i.checked && kind !== 'open' && h('button.plain', { onclick: act(() => call({ action: 'edit', item: i.id, kind, text: i.text })), ariaLabel: t('Yes') + ': ' + i.text }, t('Yes')),
        h('button.plain', { onclick: edit, ariaLabel: t('Edit') + ': ' + i.text }, t('Edit')),
        h('button.plain', { onclick: act(() => call({ action: 'remove', item: i.id })), ariaLabel: t('Delete') + ': ' + i.text }, t('Delete'))].filter(Boolean));
      const edit = () => {
        const box = h('input', { value: i.text, dir: 'auto', ariaLabel: t('Line'), maxLength: 1000 });
        li.replaceChildren(h('form.row.grow', { onsubmit: act(() => call({ action: 'edit', item: i.id, kind, text: box.value })) },
          h('.grow', {}, box), h('button', {}, t('Save')), h('button.plain', { type: 'button', onclick: view }, t('Cancel'))));
        box.focus();
      };
      view(); return li;
    })), h('form.row', { onsubmit: act(() => call({ action: 'add', kind, text: add.value })) }, h('.grow', {}, add), h('button', {}, t('Add'))));
  });
}
function who(e, reload) {
  const f = {}, p = e.profile;
  const field = (k, label, long) => h('label', {}, label, f[k] = h(long ? 'textarea' : 'input', { value: p[k], dir: 'auto' }));
  let look = e.face;
  return h('form.stack', { onsubmit: act(async () => {
    await api(`employees/${e.id}/edit`, { face: look, ...Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])) });
    toast(t('Saved')); await reload(); $('top').querySelector('img')?.replaceWith(face(look, 's'));
  }) }, faces(ALL, look, p => { look = p.face; }), field('name', t('Name')), field('job_title', t('Job title')), field('job', t('The job'), 1), field('character', t('How they work and speak'), 1),
    h('div', {}, h('button', {}, t('Save'))));
}
const files = e => {
  const box = h('.stack', {});
  return h('details', { ontoggle: async ev => {
    if (!ev.currentTarget.open || box.children.length) return;
    try { box.replaceChildren(...(await api(`employees/${e.id}/files`)).map(f => h('div', {}, h('p.small', {}, h('b', {}, t(f.name)), ' ' + t(f.about)), h('pre', { dir: 'auto' }, f.text)))); }
    catch (x) { toast(x.message); }
  } }, h('summary', {}, t('See the files')), box);
};

function review(e) {
  bar(h('b', {}, t('Check before they start')));
  const at = page.scrollTop, reload = async () => { const s = page.scrollTop; review(await api('employees/' + e.id)); page.scrollTop = s; };
  const guessed = e.knowledge.filter(i => !i.checked && i.kind !== 'open').length;
  show(h('.wrap', {}, h('.row', {}, face(e.face, 'l'), h('.grow', {}, h('h1', {}, t('Meet {name}', e)), h('p.soft', {}, auto(`${e.job_title}, ${e.profile.company}`)))),
    h('p', { className: 'part' }, auto('“' + e.profile.first_message + '”')),
    guessed > 0 && h('p.small', {}, guessed === 1 ? t('1 line was guessed. Marked in yellow.') : t('{n} lines were guessed. Marked in yellow.', { n: guessed })),
    lines(e, reload),
    h('.part', {}, h('h2', {}, t('Who they are')), h('details', {}, h('summary', {}, t('Read and change')), who(e, reload))),
    h('.part', {}, h('h2', {}, t('Tools')), cards(TOOLS)),
    h('.part', {}, h('h2', {}, t('Channels')), cards(CHANNELS)),
    h('.part', {}, files(e)),
    h('.end.row', {}, h('button.plain', { onclick: act(() => letGo(e)) }, t('Delete')), h('.grow'),
      h('button.main', { onclick: act(async () => { await api(`employees/${e.id}/start`, {}); go('/e/' + e.id + '/chat'); }) }, t('Start {name}', e)))));
  page.scrollTop = at;
}

const TOOLS = [['Email', 'Read and send'], ['Calendar', 'Book and move meetings'], ['Files', 'Find and update documents'],
  ['Payroll', 'Hours, payslips, leave'], ['Invoices', 'Send and follow up']];
// Tools are what they work with; channels are where people talk to them.
const CHANNELS = [['Chat', 'Here, in the browser', true], ['WhatsApp', 'Message them like anyone else']];
const cards = list => h('.tools', {}, list.map(([n, what, on]) => h('div', {}, h('b', {}, t(n)), h('span.soft.small', {}, t(what)), h('span.badge' + (on ? '.go' : ''), {}, on ? t('On') : t('Coming soon')))));
function tools(e, desk) {
  desk.append(h('.body', {}, h('.wrap.stack', {}, h('h1', {}, t('Tools')),
    h('p.soft', {}, t('For now {name} talks, plans, writes drafts and remembers. You send and book.', e)), cards(TOOLS))));
}
function channels(e, desk) {
  desk.append(h('.body', {}, h('.wrap.stack', {}, h('h1', {}, t('Channels')),
    h('p.soft', {}, t('Where you and your team talk to {name}.', e)), cards(CHANNELS))));
}
async function know(e, desk) {
  const body = h('.body', {}); desk.append(body);
  const draw = async () => {
    const s = body.scrollTop, x = await api('employees/' + e.id);
    body.replaceChildren(h('.wrap', {}, h('h1', {}, t('What {name} knows', x)), lines(x, draw),
      h('.part', {}, h('h2', {}, t('Who they are')), h('details', {}, h('summary', {}, t('Read and change')), who(x, draw))),
      h('.part', {}, files(x)),
      h('.part', {}, h('div', {}, h('button.plain.red', { onclick: act(() => letGo(x)) }, t('Delete {name}', x))))));
    body.scrollTop = s;
  };
  await draw();
}

// ---- chat ----
async function chat(e, desk) {
  const talk = h('.talk', { role: 'log' }), body = h('.body', {}, talk);
  const box = h('textarea', { id: 'say', rows: 1, dir: 'auto', placeholder: t('Message {name}', e), ariaLabel: t('Message'), maxLength: 8000 });
  const send = h('button.main', {}, t('Send'));
  const form = h('form', {}, h('.grow', {}, box), send);
  desk.append(body, h('.write', {}, form));
  let last = 0, day = '', busy = false;
  const down = () => { body.scrollTop = body.scrollHeight; };
  const bubble = m => {
    const d = new Date(m.created * 1000).toDateString();
    if (d !== day) { day = d; talk.append(h('.day', {}, d === new Date().toDateString() ? t('Today') : new Date(d).toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long' }))); }
    const b = h('.msg.' + m.who + (m.status === 'failed' ? '.failed' : ''), { dir: 'auto' }, m.status === 'typing' ? dots() : (m.status === 'failed' ? t(m.text) : m.text) || t('This answer was lost. Please ask again.'));
    talk.append(m.who === 'employee' ? h('.turn', {}, face(e.face, 's'), b) : b); return b;
  };
  const load = async () => {
    const all = await api(`employees/${e.id}/messages?after=${last}`);
    for (const m of all) { if (m.status === 'typing') { waitFor(m, bubble(m)); } else bubble(m); last = m.id; }
    if (all.length) down();
  };
  const waitFor = (m, b) => every(2000, async () => {      // the page was reloaded while they were answering
    const x = (await api(`employees/${e.id}/messages?after=${m.id - 1}`))[0];
    if (x.status !== 'typing') { b.textContent = x.status === 'failed' ? t(x.text) : x.text; b.classList.toggle('failed', x.status === 'failed'); return false; }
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
      if (!r.ok) throw Error(t((await r.json()).error));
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
          if (d.done) { b.textContent = d.done.status === 'failed' ? t(d.done.text) : d.done.text; b.classList.toggle('failed', d.done.status === 'failed'); }
          if (near) down();
        }
      }
    } catch (x) {
      if (id) { b.replaceChildren(dots()); waitFor({ id }, b); }        // they are still answering
      else { mine.remove(); b.parentElement.remove(); box.value = text; fit(); toast(x.message || t('No connection. Try again.')); }
    }
    busy = send.disabled = false; box.focus();
  });
  box.addEventListener('input', fit);
  box.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } });
  await load();
  every(5000, () => busy ? null : load());
  box.focus();
}

// ---- which screen ----
async function route() {
  leave.forEach(f => f()); leave = [];
  if (!me.account) return door();
  const [a, id, tab] = location.hash.slice(2).split('/');
  try {
    if (!me.account.about.business) await joining(true); else if (a === 'company') await joining(); else if (a === 'hire') await hiring(); else if (a === 'e' && id) await employee(id, tab); else await team();
  } catch (x) { toast(x.message); if (me.account && a) go('/'); }
}
async function start() { me = await api('me'); await route(); }
addEventListener('hashchange', route);
speak(lang);
start().catch(x => toast(x.message));
