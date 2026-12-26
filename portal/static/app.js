'use strict';
const $ = id => document.getElementById(id), page = $('page');

// The language is this browser's own choice; what an employee writes follows the conversation instead.
const kept = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };
let lang = kept('lang') || (/^(he|iw)/.test(navigator.language) ? 'he' : 'en');
// Hebrew has a "she" and a "he" form, written {she|he}: the face the owner chose decides (odd faces are women).
// A Hebrew prefix before a Latin name takes a hyphen.
function t(s, v = {}) {
  if (lang !== 'he' || !HE[s]) return (s || '').replace(/\{(\w+)\}/g, (_, k) => v[k]);
  return HE[s].replace(/\{([^{}|]*)\|([^{}]*)\}/g, (_, she, he) => v.face % 2 ? she : he)
    .replace(/([ובלמשהכ]?)\{(\w+)\}/g, (_, p, k) => p + (p && /^[A-Za-z0-9]/.test(v[k]) ? '-' : '') + v[k]);
}
function speak(l) {
  lang = l; document.documentElement.lang = l; document.documentElement.dir = l === 'he' ? 'rtl' : 'ltr'; document.title = t('Your AI team');
}
const admin = () => me.account.admin;          // the others have only a conversation of their own
const other = () => h('button', { lang: lang === 'he' ? 'en' : 'he', onclick: () => { const l = lang === 'he' ? 'en' : 'he'; kept('lang', l); speak(l); route(); } }, lang === 'he' ? 'English' : 'עברית');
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
  el.append(...kids.flat(Infinity).filter(x => x != null && x !== false));
  return el;
}
const show = (...x) => page.replaceChildren(...x);
const go = x => { if (location.hash === '#' + x) route(); else location.hash = x; };
const face = n => h('img', { src: `/static/faces/${n}.svg`, alt: '' });
const dots = () => h('span.dots', { role: 'img', ariaLabel: t('Working') }, h('i'), h('i'), h('i'));
const auto = x => h('span', { dir: 'auto' }, x);
const ALL = Array.from({ length: 12 }, (_, i) => ({ face: i + 1 }));
// The faces to choose from. people: [{face, name}]; the names are left out where only the face is chosen.
function faces(people, chosen, pick) {
  const box = h('.faces', { role: 'radiogroup', ariaLabel: t('Face') });
  const draw = () => box.replaceChildren(...people.map(p => h('button' + (p.face === chosen ? '.on' : ''), { type: 'button', role: 'radio', ariaChecked: String(p.face === chosen),
    ariaLabel: p.name || `${t('Face')} ${p.face}`, onclick: () => { chosen = p.face; pick(p); draw(); box.querySelector('.on').focus(); } }, face(p.face))));
  draw(); return box;
}
let toastTimer;
function toast(x) {
  $('toast').textContent = x; $('toast').classList.add('on');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 4500);
}
const sure = (text, yes) => new Promise(done => {        // a question before something that can't be undone
  const box = h('dialog', { onclose: () => { box.remove(); done(box.returnValue === 'yes'); } }, h('form', { method: 'dialog' }, h('p', {}, text),
    h('.row', {}, h('button.go', { value: 'no' }, t('Cancel')), h('button.link', { value: 'yes' }, yes))));
  document.body.append(box); box.showModal();
});
// The product was updated while this page was open: load the new one, but never while someone is writing or an answer is coming.
let version = '', old = false;
const newer = r => { const v = r.headers.get('x-page'); if (v && version && v !== version) old = true; version ||= v || ''; };
const renew = () => { if (old && !document.querySelector('dialog[open]') && ![...document.querySelectorAll('textarea,input:not([type=file])')].some(x => x.value !== x.defaultValue) && !document.querySelector('.added button')) location.reload(); };
async function api(path, body, method) {
  let r;
  try {
    r = await fetch('/api/' + path, body || method ? {
      method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : {});
  } catch { throw Error(t('No connection. Try again.')); }
  newer(r);
  const d = await r.json().catch(() => ({ error: 'Something went wrong. Please try again.' }));
  if (r.status === 401 && path.startsWith('house')) { managers('login'); return new Promise(() => {}); }      // whatever asked is gone from the screen
  if (r.status === 401) { me.account = null; go('/'); }
  if (!r.ok) throw Error(t(d.error));
  return d;
}
const act = (fn, b) => async ev => {           // a button that does one thing and shows what went wrong
  ev?.preventDefault?.();
  const btn = b || ev?.submitter || (ev?.currentTarget?.tagName === 'BUTTON' && ev.currentTarget);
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
const wall = () => h('.wall', { ariaHidden: 'true' }, ALL.map(p => h('div.c' + p.face, {}, face(p.face))));
function door(mode = 'signup') {
  const f = {}, up = mode === 'signup';
  const field = (id, label, a = {}) => h('label', {}, label, f[id] = h('input', { id, required: true, dir: 'auto', ...a }));
  show(h('.half.door', {}, h('.words', {}, h('.top', {}, other()),
    h('section', {}, h('h1', {}, up ? t('Another employee. Not another salary.').replace('. ', '.\n') : t('Good to see you')),
      up && h('p', {}, t('An AI employee to run the office. Tell them about the business and they start today.')),
      h('form', { onsubmit: act(async () => {
        await api(mode, Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])));
        await start();
      }) },
        up && field('name', t('Your name'), { autocomplete: 'name', maxLength: 60 }),
        up && field('company', t('Company name'), { autocomplete: 'organization' }),
        field('email', t('Email'), { type: 'email', autocomplete: 'email' }),
        field('password', t('Password'), { type: 'password', minLength: up ? 8 : 0, autocomplete: up ? 'new-password' : 'current-password' }),
        up && me.invite && field('invite', t('Invite code')),
        h('.row', {}, h('button.go', {}, up ? t('Let’s start') : t('Log in')),
          h('button.link', { type: 'button', onclick: () => door(up ? 'login' : 'signup') }, up ? t('I already have an account') : t('Create a new company'))),
        h('p', {}, h('a.soft', { href: '/privacy' + (lang === 'he' ? '#he' : '') }, t('Privacy')))))),
    wall()));
}

// ---- the team ----
const SAYS = { writing: '{name} is getting ready', review: 'I have a question before I start', paused: 'Work here is on hold for now.', failed: 'Something went wrong. Press to try again.' };
const plain = x => x.replace(/\[([^\]\n]+)\]\(https?:[^\s)]+\)/g, '$1').replace(/https?:\/\/\S+/g, '').replace(/^[-=_*|: ]{3,}$/gm, '').replace(/^#+ |[*`]|^> /gm, '').replace(/\s+/g, ' ').trim();
let near = '';                                 // the employee we just came from
async function team() {
  const list = await api('employees');
  if (!list.length && admin()) return hiring(true);
  show(h('.top', {}, h('b', {}, auto(me.account.company)), h('span.end'), admin() && list.length > 3 && hire(), ...admin() ? [h('button', { onclick: () => go('/company') }, t('Settings'))] : [other(), out()]),
    list.length ? '' : h('p.top', {}, t('Nobody works here yet.')), me.account.paused ? h('p.top', {}, t('Work here is on hold for now.')) : '', me.missing ? h('.top', {}, t(me.missing) + ' ' + t('Employees can’t start until this is set.')) : '',
    h('.team', {}, list.map(e => h(`button.tile.c${e.face}` + (e.id === near ? '.moving' : ''), { id: 'e' + e.id, onclick: () => go('/e/' + e.id) },
      h('b', {}, auto(e.name)), auto(e.job_title), h('p', {}, SAYS[e.status] ? t(SAYS[e.status], e) : auto(plain(e.last))), face(e.face))),
      admin() && list.length < 4 && h('button.tile.new', { onclick: () => go('/hire') }, h('span', { ariaHidden: 'true' }, '+'), t('Hire'))));
  if (list.some(e => e.status === 'writing')) every(3000, async () => { await team(); return false; });
}
const hire = () => h('button', { onclick: () => go('/hire') }, '+ ' + t('Hire'));       // a full team: no block of its own
const out = () => h('button', { onclick: act(async () => { await api('logout', {}); me.account = null; history.replaceState(null, '', '/'); door('login'); }) }, t('Log out'));

// ---- a sentence with blanks: once about the company, and again for every employee ----
function blank(q, saved, keep) {
  const el = h('span.blank', { id: 'q-' + q.id, role: 'textbox', ariaLabel: t(q.ask), tabIndex: 0, 'data-hint': t(q.hint), spellcheck: false,
    oninput: () => { if (!el.textContent.trim()) el.textContent = ''; saved[q.id] = el.innerText.trim().slice(0, 4000); keep(); },
    onkeydown: ev => {
      if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing) return;
      ev.preventDefault();
      const all = [...page.querySelectorAll('.blank')], next = all[all.indexOf(el) + 1];
      if (next) next.focus(); else el.closest('form').requestSubmit();
    } });
  try { el.contentEditable = 'plaintext-only'; } catch { el.contentEditable = 'true'; }
  el.textContent = saved[q.id] || '';
  return el;
}
function telling(qs, key, saved) {               // what was typed stays if the page is closed halfway
  try { Object.assign(saved, JSON.parse(sessionStorage.getItem(key) || '{}')); } catch {}
  const keep = () => sessionStorage.setItem(key, JSON.stringify(saved));
  const b = Object.fromEntries(qs.map(q => [q.id, blank(q, saved, keep)]));
  const fill = (text, v = {}) => t(text, v).split(/(\[\w+\])/).map(x => b[x.slice(1, -1)] || x);
  const send = done => act(async () => {
    const empty = qs.find(q => !q.skip && !saved[q.id]);
    if (empty) { b[empty.id].focus(); throw Error(t('This part is still empty.')); }
    await done(saved);
    sessionStorage.removeItem(key);
  });
  return { b, fill, keep, send };
}
// ---- settings, for admins: what belongs to the company, and apart from it one's own account ----
const TELL = { company: 'About the company', people: 'Users', me: 'My account' };
async function settings(on, which) {
  const paper = h('.paper'), crew = (await api('employees')).slice(0, 5);
  show(h('.desk.set', {}, h('.side.moving', {}, home(), h('div', {}, h('.name', {}, auto(me.account.company)), h('.role', {}, t('Settings'))),
    h('nav', { ariaLabel: t('Settings') }, Object.entries(TELL).map(([to, name]) => h('button' + (to === on ? '.on' : '') + (to === 'me' ? '.own' : ''), { ariaCurrent: to === on ? 'page' : null, onclick: () => go('/' + to) }, t(name)))),
    h('.crew', { ariaHidden: 'true' }, crew.map(e => h(`span.c${e.face}`, {}, face(e.face))))), paper));
  await { company, people: which === 'new' ? inviting : which ? someone : everybody, me: myself }[on](paper, which);
}
// One thing that can be changed: what it is, how it stands, and a press turns it into a box. fields: [{ value, label, ... }]; save gets what was written.
function thing(label, value, save, fields = [{ value }], hint = '') {
  const row = h('.thing', {}, h('span.label', {}, label, hint && h('small', {}, hint)), h('span.value' + (value ? '' : '.soft'), { dir: 'auto' }, value || t('Not filled in yet')),
    save && h('button.link', { ariaLabel: `${t('Change')}: ${label}`, onclick: () => {
      const boxes = fields.map(({ long, ...a }) => h(long ? 'textarea' : 'input', { dir: 'auto', maxLength: 200, ariaLabel: a.placeholder || label, ...a }));
      const form = h('form.thing.open', { onsubmit: act(async () => { await save(...boxes.map(b => b.value.trim())); await route(); toast(t('Saved')); }), onkeydown: ev => { if (ev.key === 'Escape') form.replaceWith(row); } },
        h('span.label', {}, label), h('div', {}, boxes, h('.row', {}, h('button.go.small', {}, t('Save')), h('button.link', { type: 'button', onclick: () => form.replaceWith(row) }, t('Cancel')))));
      row.replaceWith(form); boxes[0].focus();
    } }, t(value ? 'Change' : 'Add')));
  return row;
}
const choice = (label, name, options, now, pick) => h('.thing', {}, h('span.label', {}, label), h('.pair', { role: 'radiogroup', ariaLabel: label }, Object.entries(options).map(([k, x]) =>
  h('label', {}, h('input', { type: 'radio', name, value: k, checked: k === now, onchange: () => pick(k) }), h('span', {}, x)))));

// ---- about the company: what every employee knows from day one ----
async function company(paper) {
  const site = await api('company/site'), all = await api('company/knowledge'), at = 'company/knowledge', about = me.account.about;
  const tell = k => async x => { if (!x && k === 'business') throw Error(t('This part is still empty.')); await api('company', { answers: { ...about, [k]: x } }); me = await api('me'); };
  const big = k => [{ value: about[k] || '', long: true, maxLength: 4000, rows: 2 }], theirs = all.filter(i => i.source !== 'site'), read = all.filter(i => i.source === 'site');
  paper.append(h('.sheet.company', {}, h('h1', {}, t('About the company')), h('p.soft', {}, t('Every employee knows what is written here, from day one.')), website(site),
    h('section', {}, thing(t('What does the company do?'), about.business, tell('business'), big('business')), thing(t('Who works there?'), about.people, tell('people'), big('people'))),
    h('section.part', {}, h('h2', {}, t('What everyone here knows')), adding(t('Something everyone should know'), at, route), theirs.map(i => line({ at }, i, route))),
    (read.length > 0 || site.topics.length > 0) && h('section.part', {}, h('h2', {}, t('From the website')), h('p.soft', {}, t('What people write or teach always wins over this.')), read.map(i => line({ at }, i, route)),
      site.topics.length > 0 && [h('p.soft.more', {}, t('Details that employees open only when somebody asks:')), site.topics.map(x => h('details.how', {}, h('summary.line', { dir: 'auto' }, x.title), h('ul', { dir: 'auto' }, x.lines.map(y => h('li', {}, y)))))])));
  if (site.status === 'reading') waiting();
}
const waiting = () => every(2000, async () => { if ((await api('company/site')).status !== 'reading') { await route(); return false; } });
const reads = address => act(async () => { await api('company/site', { action: 'read', address, lang }); await route(); });
const siteBox = site => h('input', { id: 'site', dir: 'ltr', required: true, maxLength: 200, inputMode: 'url', autocomplete: 'url', autocapitalize: 'off', spellcheck: false, value: site.status === 'failed' && site.trying || site.address || site.suggested || '', placeholder: 'carmel.co.il', ariaLabel: t('The address of the website') });
function website(site) {
  const box = siteBox(site), does = action => act(async () => { await api('company/site', { action }); await route(); });
  const ask = () => h('form.site', { onsubmit: ev => { ev.preventDefault(); reads(box.value)(ev); } }, h('b', {}, t(site.address ? 'The address of the website' : 'Is there a website?')), !site.address && h('p', {}, t('Enter its address, and what employees should know is filled in from there.')),
    site.status === 'failed' && h('p.wrong', { role: 'alert' }, t(site.error)), h('.row', {}, box, h('button.go', {}, t('Read the website'))));
  if (site.status === 'reading') return h('.site', { ariaLive: 'polite' }, h('b', {}, t('Reading the website')), h('p', {}, t('About a minute. You can leave this page.')), dots());
  if (!site.address || site.status === 'failed') return ask();
  const day = new Date(site.at * 1000), today = day.toDateString() === new Date().toDateString();
  const card = h('.site.have', {}, icon('internet'), h('div', {}, h('b', {}, h('a', { href: 'https://' + site.address, target: '_blank', rel: 'noopener noreferrer', dir: 'ltr' }, site.address)),
    h('small', {}, today ? t('Read today') : t('Read on {date}', { date: day.toLocaleDateString(lang, { day: 'numeric', month: 'long' }) }), site.undo && ' · ' + t(site.added === 1 ? 'one new line' : site.added ? '{n} new lines' : 'nothing new', { n: site.added }))),
    h('.row', {}, h('button.link', { onclick: reads(site.address) }, t('Read again')), site.undo && h('button.link', { onclick: does('undo') }, t('Undo')), h('button.link', { onclick: () => { card.replaceWith(ask()); box.focus(); } }, t('Another address')),
      h('button.link', { onclick: async () => { if (await sure(t('Remove everything that came from the website? What people wrote stays.'), t('Remove'))) does('forget')(); } }, t('Remove'))));
  return card;
}

// When the company joins: its website first, and then what is written here only needs a look. No website: the same two questions, empty.
async function joining() {
  const site = await api('company/site'), half = (...x) => show(h('.half', {}, h('.words', {}, h('.top', {}, h('span.end'), other(), out()), ...x), wall()));
  if (site.status === 'reading') {
    half(h('section.join', { ariaLive: 'polite' }, h('h1', {}, t('Reading the website')), h('p', {}, t('About a minute, and there will be almost nothing left to type.')), dots()));
    return waiting();
  }
  if (site.status !== 'done' && !sessionStorage.getItem('no-site')) {
    const box = siteBox(site);
    half(h('form.join', { onsubmit: ev => { ev.preventDefault(); reads(box.value)(ev); } }, h('h1', {}, t('What is the website of {company}?', { company: me.account.company })), h('p', {}, t('The details of the business are filled in from there, and you can change everything.')),
      site.status === 'failed' && h('p.wrong', { role: 'alert' }, t(site.error)), box, h('.row', {}, h('button.go', {}, t('Read the website')), h('button.link', { type: 'button', onclick: () => { sessionStorage.setItem('no-site', '1'); route(); } }, t(site.status === 'failed' ? 'I’ll fill it in myself' : 'We don’t have one')))));
    return box.focus();
  }
  const saved = { ...me.account.about }, { b, fill, keep, send } = telling(me.about, 'company', saved), at = 'company/knowledge', v = { company: me.account.company };
  for (const k of ['business', 'people']) if (!saved[k] && site[k]) b[k].textContent = saved[k] = site[k];
  keep();
  const more = h('section.found'), draw = async () => { const some = (await api(at)).filter(i => i.source === 'site'); more.replaceChildren(...some.length ? [h('h2', {}, t('More from the website')), ...some.map(i => line({ at }, i, draw, true))] : []); };
  await draw();
  half(h('form', { onsubmit: send(async answers => { await api('company', { answers }); me = await api('me'); go('/'); }) },
    h('.story', {}, h('p', {}, fill('We’re {company}: [business]', v)), h('p', {}, fill('On the team: [people]'))), h('.row', {}, h('button.go', {}, t('Next')), site.status !== 'done' && h('button.link', { type: 'button', onclick: () => { sessionStorage.removeItem('no-site'); route(); } }, t('There is a website after all')))), more);
  if (!saved.business) $('q-business').focus();
}

// ---- who can log in: a list, and a page for each ----
const ROLES = { admin: ['Admin', 'Hires, changes settings, and sees all the chats. Not one that another admin made private.'], user: ['User', 'Only a chat of their own with each employee.'] };
const sendLink = (name, link, words) => h('.made', {}, h('h2', {}, t('A link for {name}', { name })), h('p', {}, t('Send it only to them. Whoever opens it first gets in.')), h('p', { dir: 'ltr' }, h('bdi', {}, link)),
  h('.row', {}, h('a.go', { href: 'https://wa.me/?text=' + encodeURIComponent(words), target: '_blank', rel: 'noopener' }, t('Send on WhatsApp')), copy(() => link)));
const letter = p => h('span.icon.round', { ariaHidden: 'true' }, [...(p.name || p.email)][0].toUpperCase());
const invite = async (p, role, phone) => {
  const link = `${location.origin}/#/join/${(await api('people', { action: 'invite', name: p.name, email: p.email, role, phone })).word}`;
  return sendLink(p.name, link, t('Hi {name}, this is your link to {company}’s AI team. It works once, for a week:', { name: p.name, company: me.account.company }) + '\n' + link);
};
const role = p => t(p.boss && !p.alone ? 'The boss' : ROLES[p.role][0]);
async function everybody(paper) {
  const all = await api('people'), alone = all.people.length === 1;
  const row = p => h('li', {}, h('a' + (p.waits ? '.add' : '.on'), { href: p.me ? '#/me' : `#/people/${p.id}` }, letter(p), h('span.what', {}, h('b', {}, auto(p.name || p.email), p.me && h('small.you', {}, t('This is you'))), h('small', {}, auto(p.title || p.email))),
    h('span.word', {}, p.waits ? t('Invitation open') : role({ ...p, alone }))));
  paper.append(h('.sheet', {}, h('.titled', {}, h('h1', {}, t('Users')), h('button.go', { onclick: () => go('/people/new') }, t('Invite'))), h('p.soft', {}, t('Everyone here has a chat of their own with each employee.')),
    h('section.kit', {}, h('ul', {}, all.people.map(p => row({ ...p, waits: !p.joined })), all.invites.map(i => row({ ...i, waits: true })))),
    h('details.how.explain', {}, h('summary.line', {}, t('Who sees what?')), h('ul', {}, Object.values(ROLES).map(([name, what]) => h('li', {}, h('b', {}, t(name)), ': ', t(what))), h('li', {}, t('What an employee learns about the work is used with everyone. What is clearly private stays in its chat.')), h('li', {}, t('On WhatsApp, employees know people by the phone that stands here. Anyone else gets help with everyday things only.'))))));
}
// What stands about somebody, on their own page and on the page that an admin sees.
function theirs(p, alone) {
  const does = (action, f) => (...x) => api('people', { action, id: p.id, ...f(...x) }), named = (name, title) => ({ name, title });
  return [thing(t('Name'), p.name, p.waits ? null : does('name', x => named(x, p.title)), [{ value: p.name, maxLength: 60, required: true }]),
    !p.waits && thing(t('Role in the business'), p.title, does('name', x => named(p.name || p.email.split('@')[0], x)), [{ value: p.title, maxLength: 80, placeholder: t('For example, the owner') }]),
    thing(t('Phone'), p.phone ? '\u2066+' + p.phone + '\u2069' : '', does('phone', phone => ({ phone })), [{ type: 'tel', dir: 'ltr', maxLength: 30, value: p.phone ? '+' + p.phone : '', placeholder: '050-0000000' }], t('This is how employees know them on WhatsApp')),
    p.me ? thing(t('Login email'), p.email, async (email, password) => { await api('people', { action: 'email', email, password }); me = await api('me'); },
      [{ type: 'email', required: true, dir: 'ltr', autocomplete: 'off', placeholder: t('New email') }, { type: 'password', required: true, autocomplete: 'current-password', placeholder: t('Your password') }]) : thing(t('Login email'), p.email),
    p.me || p.first ? thing(t('Access'), t(ROLES[p.role][0])) : p.waits ? thing(t('Access'), t(ROLES[p.role][0])) : choice(t('Access'), 'role', Object.fromEntries(Object.entries(ROLES).map(([k, [name]]) => [k, t(name)])), p.role, act(async to => {
      if (await sure(t(to === 'admin' ? 'Make {name} an admin? They will be able to do everything here.' : 'Make {name} a user? They will only have a chat of their own.', { name: p.name || p.email }), t('Change'))) await api('people', { action: 'role', id: p.id, role: to });
      await route();
    })),
    !alone && p.role === 'admin' && !p.waits && h('.thing', {}, h('span.label', {}, t('The boss'), h('small', {}, t('Has the last word when people say different things'))), h('span.value' + (p.boss ? '' : '.soft'), {}, t(p.boss ? 'Yes' : 'No')), !p.boss && h('button.link', { onclick: act(async () => {
      if (await sure(t('Make {name} the boss? When two of you say different things, {name} has the last word. Everyone keeps full access.', { name: p.name || p.email }), t('Change'))) { await api('people', { action: 'boss', id: p.id }); await route(); } }) }, t('Make the boss')))].filter(Boolean);
}
async function someone(paper, id) {
  const all = await api('people'), p = all.people.find(x => x.id === id) || all.invites.find(x => x.id === id), back = h('a.up', { href: '#/people' }, lang === 'he' ? '→ ' : '← ', t('Users')), made = h('div');
  if (!p || p.me) return go(p ? '/me' : '/people');
  const open = all.invites.includes(p); p.waits = open || !p.joined;
  paper.append(h('.sheet.tool', {}, back, h('.head', {}, letter(p), h('div', {}, h('h1', {}, auto(p.name || p.email)), p.waits && h('small.soft', {}, t('Invitation open')))),
    p.waits && [h('.row', {}, h('button.go', { onclick: act(async () => { made.replaceChildren(await invite(p, p.role)); }) }, t('New link'))), made], h('section', {}, theirs(p)),
    !p.first && h('.row.last', {}, h('button.link', { onclick: act(async () => { if (await sure(t(open ? 'Remove the invitation for {name}?' : 'Remove {name}? They will be logged out right away.', { name: p.name || p.email }), t('Remove'))) { await api('people', { action: 'remove', id: p.id }); go('/people'); } }) }, t(open ? 'Remove the invitation' : 'Remove from the company')))));
}
async function inviting(paper) {
  const f = {}, field = (k, label, a = {}) => h('label', {}, label, f[k] = h('input', { dir: 'auto', maxLength: 200, ...a }));
  let as = 'user'; const what = h('p.soft', {}, t(ROLES.user[1]));
  const form = h('form.invite', { onsubmit: act(async () => { form.replaceWith(await invite({ name: f.name.value.trim(), email: f.email.value.trim() }, as, f.phone.value)); }) },
    field('name', t('Name'), { id: 'who', required: true, maxLength: 60 }), field('email', t('Email'), { id: 'mail', type: 'email', required: true }), field('phone', t('Phone, for WhatsApp'), { id: 'tel', type: 'tel', maxLength: 30, placeholder: t('Can wait') }),
    h('div', {}, choice(t('Access'), 'as', { user: t('User'), admin: t('Admin') }, 'user', k => { as = k; what.textContent = t(ROLES[k][1]); }), what), h('.row', {}, h('button.go', {}, t('Create a link'))));
  paper.append(h('.sheet.tool', {}, h('a.up', { href: '#/people' }, lang === 'he' ? '→ ' : '← ', t('Users')), h('.head', {}, h('h1', {}, t('Invite someone'))), form)); f.name.focus();
}
async function myself(paper) {
  const all = await api('people'), p = all.people.find(x => x.me);
  paper.append(h('.sheet', {}, h('h1', {}, t('My account')), h('p.soft', {}, t('Only yours. Everything else here belongs to the company.')), h('section.first', {}, theirs(p, all.people.length === 1),
    choice(t('Language of the site'), 'lang', { he: 'עברית', en: 'English' }, lang, l => { kept('lang', l); speak(l); route(); })), h('.row.last', {}, out())));
}
async function joinIn(word) {                    // the page an invitation opens
  const i = await api('join', { word }), box = h('input', { id: 'password', type: 'password', required: true, minLength: 8, dir: 'auto', autocomplete: 'new-password' });
  show(h('.half.door', {}, h('.words', {}, h('.top', {}, other()), h('section', {}, h('h1', {}, i.name ? t('Hi {name}', i) : t('Good to see you')), h('p', {}, t({ open: '{company}’s AI team is ready for you. Choose a password and you’re in.', password: 'Choose a new password for {company}.' }[i.kind] || 'You’re invited to {company}’s AI team. Choose a password and you’re in.', i)),
    h('form', { onsubmit: act(async () => { await api('join', { word, password: box.value }); history.replaceState(null, '', '/'); await start(); }) },
      h('label', {}, t('Email'), h('input', { id: 'email', type: 'email', value: i.email, readOnly: true, dir: 'auto', autocomplete: 'username' })), h('label', {}, t('Password'), box),
      h('.row', {}, h('button.go', {}, t(i.kind === 'open' ? 'Let’s start' : i.kind === 'password' ? 'Save' : 'Join')))))), wall()));
}

async function hiring(first) {
  const saved = {}, { b, fill, keep, send } = telling(me.questions.filter(q => q.id !== 'job'), 'hire', saved);
  const people = await api('names', { answers: me.account.about }), job = me.questions.find(q => q.id === 'job');
  if (!people.some(p => p.face === saved.face)) saved.face = people[0].face;
  if (!saved.name) b.name.textContent = saved.name = people.find(p => p.face === saved.face).name;
  const story = h('.story'), side = h('.who', {}), hire = h('button.go');
  const soon = h('p.soon', {}, t('Soon: {jobs}', { jobs: job.soon.map(x => t(x)).join(', ') }));   // one job for now
  const draw = () => {
    const v = { company: me.account.company, name: saved.name || t('New employee'), face: saved.face };
    page.firstChild?.setAttribute('class', 'half c' + saved.face);
    story.replaceChildren(h('p', {}, fill('[name] is joining {company} as office manager.', v)), soon, h('p', {}, fill('In a normal week: [week]', v)), h('p', {}, fill('Important to me: [way]', v)));
    hire.textContent = t('Hire {name}', v);
  };
  b.name.addEventListener('input', () => { hire.textContent = t('Hire {name}', { name: saved.name || t('New employee') }); });
  const big = h('img', { alt: '', src: `/static/faces/${saved.face}.svg` });
  side.append(faces(people, saved.face, p => {
    if (!saved.name || people.some(x => x.name === saved.name)) b.name.textContent = saved.name = p.name;
    saved.face = p.face; big.src = `/static/faces/${p.face}.svg`; keep(); draw();
  }), big);
  show(h('.half', {}, h('.words', {}, h('.top', {}, first ? h('button', { onclick: () => go('/company') }, h('b', {}, auto(me.account.company))) : home(), h('span.end'), other(), first && out()),
    h('form', { onsubmit: send(async answers => {
      const { id } = await api('employees', { answers: { ...answers, job: t('Office manager', { face: saved.face }) }, tz: Intl.DateTimeFormat().resolvedOptions().timeZone });
      go('/e/' + id);
    }) }, story, h('.row', {}, hire))), side));
  draw();
}
const home = () => h('button.back', { onclick: () => go('/'), ariaLabel: t('Team') }, lang === 'he' ? '→ ' : '← ', h('span', {}, t('Team')));

// ---- one employee ----
const TABS = { chat: 'Chat', know: 'What {name} knows', tools: 'Tools', channels: 'Channels' };
async function employee(id, tab, room) {
  const e = await api('employees/' + id);
  near = id;
  if (e.status === 'writing') {
    if (me.computer) return firstDay(e);
    show(h(`.full.moving.c${e.face}`, {}, h('h1', {}, t('{name} is getting to know {company}', { ...e, company: me.account.company })), h('p', {}, t('About a minute')), dots(), face(e.face)));
    return every(2000, async () => { if ((await api('employees/' + id)).status !== 'writing') { route(); return false; } });
  }
  if (e.status === 'failed') {
    return show(h(`.full.c${e.face}`, {}, h('h1', {}, t('That didn’t work')), h('p', {}, t(e.error)), h('.row', {},
      h('button.go', { onclick: act(async () => { await api(`employees/${id}/again`, {}); route(); }) }, t('Try again')),
      h('button.link', { onclick: act(() => letGo(e)) }, t('Delete'))), face(e.face)));
  }
  if (!admin() && e.status !== 'working' && e.status !== 'paused') return go('/');
  const ready = e.status === 'working' || e.status === 'paused', paper = h('.paper'), tabs = Object.entries(TABS).filter(([k]) => admin() || k === 'chat' || k === 'channels');
  if (ready && tab === 'email' && e.google) return signUp(e);
  if (!tabs.some(([k]) => k === tab)) tab = 'chat';
  show(h(`.desk.c${e.face}`, {}, h('.side.moving', {}, home(), h('div', {}, h('.name', {}, auto(e.name)), h('.role', {}, auto(e.job_title))),
    ready && h('nav', {}, tabs.map(([k, name]) => h('button' + (k === tab ? '.on' : ''), { onclick: () => go(`/e/${id}/${k}`), ariaCurrent: k === tab ? 'page' : null }, t(name, e), (k === 'tools' ? standing(e) : k === 'channels' ? [reach(e)] : []).some(x => x.group === 'needs') && h('i.mark', { role: 'img', ariaLabel: t('Needs you') })))),
    face(e.face)), paper));
  await (ready ? { chat, know, tools, channels }[tab] : review)(e, paper, room);
}
// Someone new gets a computer, opens the company's folder and reads about the company. A line is ticked when it has happened.
function mac(e, company) {                       // a new laptop: it opens, signs them in, opens the folder, takes notes
  const bars = n => Array.from({ length: n }, () => h('i'));
  return h('.mac', { ariaHidden: 'true' }, h('.lid', {}, h('.screen', {},
    h('.scene.sign-in', {}, face(e.face), h('b', { dir: 'auto' }, e.name), h('span', { dir: 'auto' }, company)),
    h('.scene.work', {}, h('.window', {}, h('.bar', {}, ...bars(3), h('span', { dir: 'auto' }, company)), h('.inside', {}, h('.folder', {}, h('i'), h('i')), h('.notes', {}, ...bars(5)))))),
    h('.notch')), h('.base'));
}
function firstDay(e) {
  const company = me.account.company, steps = ['Getting a computer', 'Opening the company’s folder', 'Getting to know {company}'];
  const lines = steps.map(x => h('li', {}, h('span.mark'), t(x, { ...e, company }))), wait = dots(), stage = h('.stage', {}, face(e.face), mac(e, company));
  let at = 0, since = 0;
  const draw = () => { since = Date.now(); lines.forEach((li, n) => { li.className = n < at ? 'done' : n > at ? 'later' : ''; }); lines[at] ? lines[at].firstChild.append(wait) : wait.remove(); stage.className = 'stage at' + at; };
  show(h(`.full.moving.c${e.face}`, {}, h('h1', {}, t('{name}’s first day', e)), h('ol.steps', { ariaLive: 'polite' }, lines), stage));
  draw();
  every(1500, async () => {
    if (at === 1 && Date.now() - since < 4500) return;       // time to see who signs in
    const now = await api('employees/' + e.id), written = now.status !== 'writing';
    if (at > 2 || (written && (now.status === 'failed' || !now.has_computer))) { route(); return false; }
    if (at < 2 ? now.has_computer : written) { at++; draw(); }
  });
}
async function letGo(e) {
  if (!await sure(t(me.computer ? 'Let {name} go? The chat, everything they know and their own folder will be deleted, and it can’t be undone. Company files stay.' : 'Let {name} go? The chat and everything they know will be deleted, and it can’t be undone.', e), t('Let {name} go', e))) return;
  await api('employees/' + e.id, null, 'DELETE'); near = ''; go('/');
}

const PARTS = { fact: 'About us', rule: 'How we work', preference: 'What people like', open: 'Still not clear' };
const forAll = i => i.id[0] === 'c';            // known to everyone at the company
function adding(label, at, reload) {
  const box = h('input', { id: 'add', dir: 'auto', placeholder: label, ariaLabel: label, maxLength: 1000 });
  return h('form.new-line', { onsubmit: act(async () => { if (box.value.trim()) { await api(at, { action: 'add', kind: 'fact', text: box.value }); await reload(); $('add').focus(); } }) }, box, h('button.link', {}, t('Add')));
}
// One line of what they know. Press it to change it. e.at: where its changes go.
function line(e, i, reload, learned) {        // learned: by itself, so one press takes it back. Nobody has to approve anything
  const call = b => api(e.at || `employees/${e.id}/knowledge`, { item: i.id, kind: i.kind, ...b }).then(reload);
  const team = e.id && !e.alone && e.status === 'working' && i.kind !== 'open';     // a second employee to share it with
  const text = i.text.replace(/^Find out: /, ''), change = () => edit(learned && row), linked = /https?:\/\//.test(text);
  const view = h(linked ? 'div.line' : 'button.line', { dir: side(text), title: t('Press to change'), onclick: ev => { if (!ev.target.closest('a')) change(); },
    ...(linked && { role: 'button', tabIndex: 0, onkeydown: ev => { if (ev.key === 'Enter' && ev.target === view) { ev.preventDefault(); change(); } } }) }, linked ? inline(text) : text,
    team && forAll(i) && h('small', { dir: lang === 'he' ? 'rtl' : 'ltr' }, t('everyone')));
  const edit = back => {
    const box = h('textarea', { rows: 1, value: i.text, dir: 'auto', ariaLabel: t('Line'), maxLength: 1000 });
    const form = h('form.line', { onsubmit: act(() => call({ action: 'edit', text: box.value })) }, box,
      h('.row', {}, h('button.link', {}, t('Save')), h('button.link', { type: 'button', onclick: () => form.replaceWith(back || view) }, t('Cancel')),
        team && h('button.link', { type: 'button', onclick: act(() => call({ action: forAll(i) ? 'own' : 'share' })) }, forAll(i) ? t('Only {name}', e) : t('Tell everyone')),
        h('button.link.end', { type: 'button', onclick: act(() => call({ action: 'remove' })) }, t('Delete'))));
    box.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } if (ev.key === 'Escape') form.replaceWith(back || view); });
    (back || view).replaceWith(form); box.focus(); box.setSelectionRange(box.value.length, box.value.length);
  };
  if (!learned) return view;
  const row = h('.learned', {}, view, h('button.link', { onclick: act(() => call({ action: 'remove' })), ariaLabel: `${t('Undo')}: ${i.text}` }, t('Undo')));
  return row;
}
const guessed = i => !i.checked && i.kind !== 'open';
const recent = i => i.source === 'chat' || i.mine !== false && i.source.startsWith('night ') && Date.now() - Date.parse(i.source.slice(6)) < 7 * 864e5;
function lines(e, reload) {
  const part = (title, items, learned) => items.length > 0 && h('section.part', {}, h('h2', {}, title), items.map(i => line(e, i, reload, learned)));
  e.knowledge.forEach(i => { i.mine = !forAll(i) || i.by === e.id; });      // new from a chat with this one
  const rest = e.knowledge.filter(i => !guessed(i) && !recent(i));
  return [part(t('New from your chats'), e.knowledge.filter(recent), true), ...Object.entries(PARTS).map(([kind, title]) => part(t(title), rest.filter(i => i.kind === kind)))];
}
// How they do whole jobs: the steps open on a press, and can be changed like a line.
const alone = s => !(s.made || s.source).startsWith('chat');         // the employee made it by itself, at night
function howTos(e, which, reload) {
  const one = s => {
    const call = b => api(`employees/${e.id}/how-tos`, { item: s.id, ...b }).then(reload), box = h('details.how');
    const list = (title, items) => items?.length > 0 && [h('h3', {}, t(title)), h('ul', { dir: 'auto' }, items.map(x => h('li', {}, x)))];
    const made = s.made || s.source, date = made.startsWith('night ') && new Date(made.slice(6) + 'T12:00').toLocaleDateString(lang, { day: 'numeric', month: 'long' });
    const steps = h('div', {}, (date || s.source === 'you') && h('p.soft.born', {}, [date && t('Made on {date}', { date }), s.source === 'you' && t('changed by you')].filter(Boolean).join(' · ')), s.when && h('p.soft', { dir: 'auto' }, s.when), h('ol', { dir: 'auto' }, s.steps.map(x => h('li', {}, x))),
      s.example && [h('h3', {}, t('Example')), h('p.example', { dir: 'auto' }, s.example)], list('Special cases', s.special_cases), list('Checks at the end', s.check), h('button.link', { onclick: () => edit() }, t('Edit')));
    const edit = () => {
      const box = (value, extra = 1) => h('textarea', { rows: value.split('\n').length + extra, value, dir: 'auto', maxLength: 4000 }), many = x => (x || []).join('\n');
      const parts = { title: h('input', { value: s.title, dir: 'auto', maxLength: 80, required: true }), when: box(s.when), text: box(many(s.steps)), example: box(s.example || ''), special_cases: box(many(s.special_cases)), check: box(many(s.check)) };
      const NAMES = { title: 'Name', when: 'When to use it', text: 'Steps, one per line', example: 'Example', special_cases: 'Special cases', check: 'Checks at the end' };
      const form = h('form.line.whole', { onsubmit: act(() => call({ action: 'edit', ...Object.fromEntries(Object.entries(parts).map(([k, x]) => [k, x.value])) })) },
        Object.entries(parts).map(([k, x]) => h('label', {}, t(NAMES[k]), x)), h('.row', {}, h('button.link', {}, t('Save')),
        h('button.link', { type: 'button', onclick: () => form.replaceWith(steps) }, t('Cancel')), h('button.link.end', { type: 'button', onclick: act(() => call({ action: 'remove' })) }, t('Delete'))));
      steps.replaceWith(form); parts.text.focus();
    };
    box.append(h('summary.line', { dir: 'auto' }, s.title), steps); return box;
  };
  return which.map(one);
}
// The ones that everybody comes with (portal/skills).
const COMES_WITH = e => [me.computer && ['Making office files', 'Word, Excel, CSV and PDF, well laid out and in the right direction for Hebrew.'],
  ['Creating a new skill', 'Asks how the job is done, writes the skill, tries it out and keeps it only if the work comes out better with it.'], e.website.length > 0 && ['What the company’s website says', 'Prices, services and common questions from the website. It stays closed until somebody asks about one of them.']].filter(Boolean);
const madeBy = e => e.made?.length > 0 && h('section.part', {}, h('h2', {}, t('Files {name} made', e)), e.made.map(f => h('p.line', { dir: side(f.name) }, web(f.link, f.name))));
const guesses = (e, reload) => e.knowledge.some(guessed) && h('section.part', {}, h('h2', {}, t('I worked this out myself')), e.knowledge.filter(guessed).map(i => line(e, i, reload, true)));
function about(e) {                              // name, face, job: closed until asked for
  const f = {}, p = e.profile, box = h('section.part');
  const field = (k, label, long) => h('label', {}, label, f[k] = h(long ? 'textarea' : 'input', { value: p[k], dir: 'auto' }));
  let look = e.face;
  const open = () => box.replaceChildren(h('form.about', { onsubmit: act(async () => {
    await api(`employees/${e.id}/edit`, { face: look, ...Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])) });
    await route(); toast(t('Saved'));
  }) }, faces(ALL, look, x => { look = x.face; }), field('name', t('Name')), field('job_title', t('Job title')), field('job', t('The job'), 1), field('character', t('How they work and speak'), 1),
    h('.row', {}, h('button.go', {}, t('Save')))));
  box.append(h('.row', {}, h('button.link', { onclick: open }, t('Change name, face or job')), h('button.link', { onclick: act(() => letGo(e)) }, t('Let {name} go', e))));
  return box;
}
function redraw(e, paper, draw) {
  const again = async () => { const s = paper.scrollTop; draw(await api('employees/' + e.id), again); paper.scrollTop = s; };
  draw(e, again);
}
const review = (first, paper) => redraw(first, paper, (e, reload) => paper.replaceChildren(h('.sheet', {},
  h('h1', {}, t('One minute before we start')),
  guesses(e, reload), lines(e, reload), about(e),
  h('.stick', {}, h('button.go', { onclick: act(async () => { await api(`employees/${e.id}/start`, {}); go(`/e/${e.id}/${e.google && e.google.status !== 'on' ? 'email' : 'chat'}`); }) }, t('Let’s get to work'))))));
const know = (first, paper) => redraw(first, paper, (e, reload) => {
  paper.replaceChildren(h('.sheet', {}, h('h1', {}, t('What {name} knows', e)),
    adding(t('Something else {name} should know', e), `employees/${e.id}/knowledge`, reload),
    guesses(e, reload), madeBy(e), e.how_tos.length > 0 && h('section.part', {}, h('h2', {}, t('How {name} does things', e)), e.how_tos.map(s => h('p.line', { dir: 'auto' }, s.title)), h('a.link', { href: `#/e/${e.id}/tools/skills` }, t('All the skills'))), lines(e, reload), about(e)));
});

// Every tool: its name, what it is for, and something to ask for that shows it.
const TOOLS = {
  google: ['{name}’s email and Google', 'Email, calendar, Drive, Docs, Sheets, Slides, Tasks and Contacts', 'What came in by email today?', 'Make a Google sheet for our petty cash'],
  calendar: ['The office’s email and calendar', 'Finds things in the email, keeps it in order, and arranges meetings', 'Which emails are waiting for an answer?', 'What do I have this week?'],
  books: ['iFreelance', 'Invoices, receipts and expenses', 'Who hasn’t paid yet?', 'Make a price quote for a customer'],
  files: ['Files', 'Opens yours, and makes Word, Excel and PDF files', 'Make an Excel file for tracking expenses', 'Go over the last file I added and tell me what matters'],
  signing: ['Sign documents', 'Signs PDF files for you, after your yes', 'I have a PDF to sign. What do you need from me?'],
  internet: ['Internet', 'Finds things online, and works on websites with a browser of their own', 'What is the dollar rate today?', 'Take me off this mailing list', 'Fill in the form at this link for me'],
  skills: ['Skills', 'The jobs {name} knows how to do the way you do them', 'Make a skill for how we send a price quote'],
  reminders: ['Reminders', 'At the time you say, once or every week', 'Remind me every Sunday at 9:00 to check who hasn’t paid'],
};
const LATER = ['Email', 'Calendar', 'Files', 'Invoices', 'Payroll'];
// Tools are what they work with; channels are where people talk to them.
const GOOGLE = { mail: 'Email', calendar: 'Calendar', drive: 'Drive', docs: 'Docs', sheets: 'Sheets', slides: 'Slides', tasks: 'Tasks', contacts: 'Contacts' };
const GOOGLE_APPS = Object.keys(GOOGLE);
const POWERS = { read: 'Read emails and files from outside the company', send: 'Send emails', meet: 'Add and change meetings, and answer invitations', cancel: 'Cancel meetings', speak: 'Send emails from the office’s address', tidy: 'Delete emails, or mark them as spam', share: 'Share files, or stop sharing them', change: 'Change files that others can open too',
  bill: 'Issue invoices, receipts and quotes', expense: 'Record expenses', post: 'Send documents to customers', web: 'Send forms on websites' };
const toGoogle = (e, whose, then, label, quiet) => h('button.' + (quiet ? 'link' : 'go'), { onclick: act(async () => { location.href = (await api(`employees/${e.id}/google`, { action: 'connect', whose, then })).go; }) }, label);
const unlink = (e, whose, question, reload) => h('button.link', { onclick: async () => { if (await sure(question, t('Disconnect'))) act(async () => { await api(`employees/${e.id}/google`, { action: 'disconnect', whose }); reload(); })(); } }, t('Disconnect'));
const newAddress = e => h('p', {}, t('Add {name} in Google Admin, like any new employee, then sign in to Google as {name}.', e), ' ', e.google.like && [t('For example:'), ' ', h('bdi', {}, e.google.like), '. '],
  h('a', { href: 'https://admin.google.com/ac/users', target: '_blank', rel: 'noopener' }, t('Open Google Admin')));
// Two answers in plain words for everything that others can see: it waits for a yes, or it is simply done.
const choices = (e, powers, where, ...more) => Object.keys(powers).length > 0 && [h('h2', {}, t('What may {name} do alone?', e)), h('p', {}, t('“Ask me first” means it waits in the chat until you press yes.', e)),
  Object.entries(powers).map(([k, how]) => h('.may', { role: 'radiogroup', ariaLabel: t(POWERS[k]) }, h('span', {}, t(POWERS[k])), h('.pair', {}, [['ask', 'Ask me first'], ['always', 'Just do it']].map(([v, text]) =>
    h('label', {}, h('input', { type: 'radio', name: k, value: v, checked: v === how, onchange: async ev => {
      const pair = ev.target.closest('.pair');
      try { await api(`employees/${e.id}/${where}`, { action: 'allow', power: k, how: v }); how = v; } catch (x) { pair.querySelector(`[value=${how}]`).checked = true; toast(x.message); }
    } }), h('span', {}, t(text, e))))))), more];
// How every tool is doing: needs = only a person can put it right; on; add = there to be connected.
const lacks = g => GOOGLE_APPS.filter(k => !g.can.includes(k));
const reading = g => g.theirs.status === 'on' && g.theirs.can.includes('mail') && !g.theirs.can.includes('tidy');       // connected before there was more to do in it
const half = g => !g.theirs.can.includes('mail') ? 'Calendar only' : !g.theirs.can.includes('calendar') && 'Email only';       // the person left one of the two out
function standing(e) {
  const g = e.google, b = e.books, broken = g && !g.checking ? g.down : [], busy = g?.checking && 'Checking';
  const state = (id, status, wrong, word) => ({ id, group: status === 'ended' || wrong ? 'needs' : status === 'on' ? 'on' : 'add', word: status === 'ended' ? 'Connect again' : wrong || word || (status === 'on' ? 'On' : 'Connect') });
  return [g && state('google', g.status, g.status === 'on' && (g.yours ? 'Wrong address' : lacks(g).length ? 'Something is missing' : broken.some(x => x !== 'theirs') && 'Google says no'), g.status === 'on' && busy),
    g && state('calendar', g.theirs.status, g.theirs.status === 'on' && (broken.includes('theirs') ? 'Google says no' : reading(g) && 'Connect again'), g.theirs.status === 'on' && (busy || half(g))),
    b && state('books', b.status), me.computer && state('files', 'on'), e.signing && state('signing', e.signing.mine ? 'on' : '', '', !e.signing.mine && 'Add your signature'), state('internet', e.internet ? 'on' : '', '', !e.internet && 'Off'),
    state('skills', 'on', '', '{n} skills'), state('reminders', 'on', '', e.plans.length > 0 && '{n} planned')].filter(Boolean);
}
const AWAY = 'Google can\'t be reached right now.';
const refused = e => e.google.trouble === AWAY ? h('p', {}, t('We couldn’t check with Google just now. We’re trying again, there’s nothing to do.')) : h('p.failed', {}, t('Google doesn’t let {name} in yet:', e), ' ', h('bdi', {}, t(e.google.trouble)));
const hears = (e, whose, told) => [h('p', {}, t('{name} looks for new email every minute, and writes in the chat when something needs an answer.', e)),       // one person hears of it, whoever looks at this page
  e.google.managers.length > 1 && h('label.lets.hears', {}, h('span', {}, t('Who hears of it?')), h('select', { onchange: ev => act(async () => { await api(`employees/${e.id}/google`, { action: 'tell', whose, to: ev.target.value }); toast(t('Saved')); })() },
    e.google.managers.map(m => h('option', { value: m.id, selected: m.id === told }, m.name))))];
const PAGES = {
  google(e) {                                    // their own account, with every app in it
    const g = e.google, missing = lacks(g), bad = GOOGLE_APPS.filter(k => g.can.includes(k) && g.down.includes(k)), fine = GOOGLE_APPS.filter(k => g.can.includes(k) && !bad.includes(k)), names = x => x.flatMap((k, n) => [n ? ', ' : '', h('bdi', {}, t(GOOGLE[k]))]);
    if (g.status !== 'on') return [h('p', {}, t(g.status === 'ended' ? 'The connection to Google has ended. Connect again to go on.' : 'An address of their own, with a calendar, Drive and Docs, like everyone at the company.', e)),
      g.status !== 'ended' && newAddress(e), h('.row', {}, toGoogle(e, 'own', 'tools', t('Connect {name}’s email', e)))];
    return [g.email && h('p', {}, h('bdi', {}, g.email)),
      g.yours && [h('p', {}, notHers(e)), h('.row', {}, toGoogle(e, 'own', 'tools', t('Connect {name}’s email', e)))],
      missing.length > 0 && !g.yours && [h('p', {}, t('Google gave permission for only part of it. Connect again and tick everything.')), h('.row', {}, toGoogle(e, 'own', 'tools', t('Add what’s missing')))],
      g.trouble && !g.checking && bad.length > 0 && refused(e),
      h('dl.apps', {}, [['Works', fine], [g.checking ? 'Checking' : 'Not yet', bad], ['No permission', missing]].map(([what, x]) => x.length > 0 && h('div', {}, h('dt', {}, t(what)), h('dd', {}, names(x)))).filter(Boolean)),
      g.can.includes('mail') && hears(e, 'own', g.told),
      choices(e, Object.fromEntries(Object.entries(g.powers).filter(([k]) => k !== 'speak')), 'google', g.powers.send && h('p', {}, t('When it starts with an email that came in, only an answer to whoever wrote goes out alone. Anything else waits for your yes.'))),
      h('.row.last', {}, unlink(e, 'own', t('Disconnect Google? {name} will no longer have email, files or a calendar.', e), route))];
  },
  calendar(e) {                                  // the mailbox and the calendar of the person they work for: one connection
    const g = e.google, mine = g.theirs, { read, meet, cancel, speak, tidy } = g.powers, mail = mine.can.includes('mail'), dates = mine.can.includes('calendar');
    if (mine.status !== 'on') return [h('p', {}, t(mine.status === 'ended' ? 'The connection to Google has ended. Connect again to go on.' : '{name} finds things in the office’s email and keeps the calendar, like a personal assistant. It belongs to the company: every manager can ask about it.', e)),
      h('.row', {}, toGoogle(e, 'theirs', 'tools', t('Connect the email and calendar')))];
    return [h('p', {}, h('bdi', {}, mine.email)), g.trouble && !g.checking && g.down.includes('theirs') && refused(e),
      half(g) && [h('p', {}, t(mail ? 'The calendar isn’t connected yet.' : '{name} sees only the calendar, not the email. Connect again and tick everything.', e)), h('.row', {}, toGoogle(e, 'theirs', 'tools', t(mail ? 'Add the calendar' : 'Add the email')))],
      reading(g) && [h('p', {}, t('Until now {name} could only read the email. Connect again once, and {name} can also put it in order, delete and send.', e)), h('.row', {}, toGoogle(e, 'theirs', 'tools', t('Connect again')))],
      mail && [h('p', {}, t('It belongs to the company: every manager can ask {name} about it, each in their own chat.', e)), hears(e, 'theirs', mine.told)],
      choices(e, { ...(mail && read && { read }), ...(mail && speak && { speak, tidy }), ...(dates && meet && { meet, cancel }) }, 'google'),
      h('.row.last', {}, unlink(e, 'theirs', t('Disconnect the office’s email and calendar? {name} will no longer see them.', e), route))];
  },
  books(e) {                                     // connected once, for everyone who works here. The key goes in and never comes out again
    const b = e.books, send = body => api(`employees/${e.id}/books`, body);
    if (b.status === 'on') return [h('p', {}, h('bdi', {}, b.email), !e.alone && [' · ', t('Everyone who works for you here uses it.')]), choices(e, b.powers, 'books'),
      h('.row.last', {}, h('button.link', { onclick: async () => { if (await sure(t('Disconnect iFreelance? No one who works for you here will reach the invoices any more.'), t('Disconnect'))) act(async () => { await send({ action: 'disconnect' }); await route(); })(); } }, t('Disconnect')))];
    const email = h('input', { type: 'email', required: true, autocomplete: 'off', dir: 'ltr', value: b.email }), key = h('input', { type: 'password', required: true, autocomplete: 'off', dir: 'ltr' });
    return [h('p', {}, t(b.status === 'ended' ? 'iFreelance no longer accepts the key. Connect again to go on.' : '{name} finds who hasn’t paid, issues invoices and receipts, and records expenses from a photo.', e), !e.alone && [' ', t('Connect once, and everyone who works for you here can use it.')]),
      h('ol.two-steps', {}, h('li', {}, h('b', {}, t('Copy your key')), h('p', {}, h('a', { href: 'https://pwa.ifreelance.co.il/api', target: '_blank', rel: 'noopener' }, t('Open the key page at iFreelance')))),
        h('li', {}, h('b', {}, t('Paste it here')), h('form', { onsubmit: act(async () => { await send({ action: 'connect', email: email.value, key: key.value }); await route(); toast(t('iFreelance is connected.')); }) },
          h('label', {}, t('The email you use at iFreelance'), email), h('label', {}, t('API key'), key), h('p.soft', {}, t('The key stays locked here. Nobody sees it again, {name} included.', e)), h('button.go', {}, t('Connect iFreelance')))))];
  },
  files: folders,
  signing,
  internet: e => [h('p', {}, t('{name} looks up what changes, such as exchange rates, prices, laws and opening hours, and gives a link to the source.', e)),
    h('button.power', { role: 'switch', ariaChecked: String(e.internet), onclick: act(async () => { await api(`employees/${e.id}/internet`, { on: !e.internet }); await route(); }) }, h('span', {}, t('{name} may use the internet', e)), h('i')),
    e.browser && [h('h2', {}, t('Browser')), h('p', {}, t('{name} has a screen, a mouse and a keyboard: opens websites, presses buttons, fills in forms and downloads files. Payments stay with you.', e)), e.logins && logins(e), choices(e, e.browser, 'browser')]],
  // Whole jobs, step by step. The employee opens the one that fits by itself.
  skills: e => [h('p', {}, t('A skill is a job that {name} knows step by step, and uses without being asked. {name} makes new ones from your work together, or when you ask in the chat.', e)),
    h('h2', {}, t('{name} made these alone', e)), h('p.soft', {}, t('From your work together. Everything here can be changed or deleted.')),
    e.how_tos.some(alone) ? h('div', {}, howTos(e, e.how_tos.filter(alone), route)) : h('p', {}, t('None yet. They come after {name} was shown how a job is done.', e)),
    e.how_tos.some(s => !alone(s)) && [h('h2', {}, t('Made in a chat with you')), h('div', {}, howTos(e, e.how_tos.filter(s => !alone(s)), route))],
    h('h2', {}, t('Comes with the job')), h('div', {}, COMES_WITH(e).map(([title, text]) => h('details.how', {}, h('summary.line', {}, t(title)), h('div', {}, h('p.soft', {}, t(text))))))],
  // What they will do or write at a set time, by themselves.
  reminders: e => [h('p', {}, t('Ask {name} in the chat to remind you of something, or to do something every day or week.', e)),
    e.plans.length > 0 && [h('h2', {}, t('What is planned')), h('ul.files.plans', {}, e.plans.map(p => h('li', {}, h('span', { dir: 'auto' }, p.text), whoGets(e, p),
      h('small', {}, [p.whose && t('Asked by {name}', { name: p.whose }), often(p), new Date(p.due * 1000).toLocaleString(lang, { ...(p.repeat !== 'day' && { weekday: p.repeat === 'week' ? undefined : 'short', day: 'numeric', month: 'short' }), hour: '2-digit', minute: '2-digit', hour12: false })].filter(Boolean).join(' · ')),
      h('button.link', { ariaLabel: `${t('Cancel')}: ${p.text}`, onclick: act(async () => { await api(`employees/${e.id}/plans`, { id: p.id }); await route(); }) }, t('Cancel')))))]],
};
const notHers = e => t('This is your own address. {name} needs a separate one: at Google, choose “Use another account” and sign in as {name}.', e);
// Right after hiring: an email address of their own, then your calendar. Both can wait.
function signUp(e) {
  const g = e.google, on = g.status === 'on' && !g.yours, kept = g.theirs.status === 'on', chat = () => go(`/e/${e.id}/chat`);
  const step = (done, title, ...rest) => h('li' + (done ? '.done' : ''), {}, h('span.mark'), h('div', {}, h('b', {}, title), ...rest));
  show(h(`.full.moving.c${e.face}`, {}, h('h1', {}, t(on ? '{name} has an email address' : '{name} needs an email address', e)), h('ol.steps.two', {},
    step(on, t('{name}’s own email', e), on ? h('p', {}, h('bdi', {}, g.email)) : [g.yours ? h('p', {}, h('bdi', {}, g.email), ' · ', notHers(e)) : newAddress(e), h('.row', {}, toGoogle(e, 'own', 'email', t('Connect {name}’s email', e)))]),
    step(kept, t('The office’s email and calendar'), kept ? h('p', {}, h('bdi', {}, g.theirs.email)) : [h('p', {}, t('{name} finds things in the office’s email and keeps the calendar, like a personal assistant. It belongs to the company: every manager can ask about it.', e)), h('.row', {}, toGoogle(e, 'theirs', 'email', t('Connect the email and calendar'), !on))])),
    h('.row', {}, on && kept ? h('button.go', { onclick: chat }, t('Start working with {name}', e)) : h('button.link', { onclick: chat }, t(on || kept ? 'Go on without it' : 'Later'))), face(e.face)));
  if (g.said) toast(t(g.said));
}
const inside = f => f.replace(/^@[^/]*\//, '');      // a file's name for people: without whose folder it is in
// A picture is seen in the chat; a press saves it.
const shown = f => { const a = link(f), p = h('p.file', {}, a); if (/\.(jpe?g|png)$/i.test(f)) { const i = h('img', { alt: inside(f) }); i.onload = () => a.replaceChildren(i); i.src = a.href; } return p; };
const link = (f, name = inside(f)) => h('a', { href: `/api/files/get?path=${encodeURIComponent(f)}`, download: f.split('/').pop() }, h('bdi', {}, name));
const size = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : `${(n / 1e6).toFixed(1)} MB`;
// Puts the files someone picked in a folder: an employee's own, one that was shared, or 'company'. -> what they are called there
async function put(files, to) {
  const names = [];
  for (const f of files) {
    if (f.size > 25e6) throw Error(t('This file is too big. Up to 25 MB.'));
    let r;
    try { r = await fetch(`/api/files/add?name=${encodeURIComponent(f.name)}&to=${encodeURIComponent(to)}`, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f }); } catch { throw Error(t('No connection. Try again.')); }
    const d = await r.json().catch(() => ({ error: 'Something went wrong. Please try again.' }));
    if (!r.ok) throw Error(t(d.error));
    names.push(d.path);
  }
  return names;
}
const picker = (then, to) => h('input', { type: 'file', multiple: true, hidden: true, onchange: async ev => {
  const input = ev.currentTarget;
  try { if (input.files.length) await then(await put(input.files, to)); } catch (x) { toast(x.message); }
  input.value = '';
} });
const GROUPS = { needs: 'Needs you', on: 'In use', add: 'You can add' };
const icon = id => h('span.icon', { ariaHidden: 'true' }, h('img', { src: `/static/tools/${id}.svg`, alt: '' }));
// Tools and channels look the same: a short list by how each is doing, and a page for each. all: [{ id, group, word, href, title, text }]
const kit = all => Object.entries(GROUPS).map(([group, name]) => { const some = all.filter(x => x.group === group);
  return some.length > 0 && h('section.kit', {}, h('h2', {}, t(name)), h('ul', {}, some.map(x => h('li', {}, h('a.' + group, { href: x.href }, icon(x.id),
    h('span.what', {}, h('b', {}, x.title), h('small', {}, x.text)), h('span.word', {}, x.word)))))); });
const kitPage = (x, back, all, parts, more) => { const end = parts.at(-1)?.matches('.last') ? parts.pop() : '';
  return h('.sheet.tool', {}, h('a.up', { href: back }, lang === 'he' ? '→ ' : '← ', t(all)), h('.head', {}, icon(x.id), h('h1', {}, x.title)), parts, more, end); };
let draft = '';                                  // what to write, brought to the chat from another page
async function tools(e, paper, which) {
  if (which === 'browser') which = 'internet';   // one tool since then; old links still lead here
  const g = e.google, all = standing(e), back = `#/e/${e.id}/tools`, one = all.find(x => x.id === which);
  if (g?.said) toast(t(g.said));
  if (g?.checking) every(2500, async () => { if (!(await api('employees/' + e.id)).google.checking) { route(); return false; } });
  else if (g?.trouble === AWAY) every(10000, async () => { const now = (await api('employees/' + e.id)).google; if (now.checking || now.trouble !== AWAY) { route(); return false; } });
  if (one) {
    const [, , ...tries] = TOOLS[which];
    return paper.append(kitPage({ id: which, title: t(TOOLS[which][0], e) }, back, 'Tools', (await PAGES[which](e)).flat(9).filter(Boolean),
      one.group === 'on' && [h('h2', {}, t('Try it')), h('.tries', {}, tries.map(x => h('button', { onclick: () => { draft = t(x, e); go(`/e/${e.id}/chat/me`); } }, t(x, e))))]));
  }
  const later = LATER.filter(x => !({ Email: g, Calendar: g, Invoices: e.books, Files: me.computer })[x]);
  paper.append(h('.sheet', {}, h('h1', {}, t('Tools')), kit(all.map(x => ({ ...x, href: `${back}/${x.id}`, title: t(TOOLS[x.id][0], e), text: t(TOOLS[x.id][1], e), word: t(x.word, { n: x.id === 'skills' ? e.how_tos.length + COMES_WITH(e).length : e.plans.length }) }))),
    h('p.later', {}, t('Coming later:'), ' ', later.map(x => t(x)).join(', '))));
}
// ---- signatures: drawn once by whoever they belong to, or cut out of a picture ----
function cut(from) {                             // without the empty space around it. -> a canvas, or null when there is nothing on it
  const { width: w, height: hi } = from, px = from.getContext('2d').getImageData(0, 0, w, hi).data; let x0 = w, y0 = hi, x1 = -1, y1 = -1;
  for (let y = 0; y < hi; y++) for (let x = 0; x < w; x++) if (px[(y * w + x) * 4 + 3] > 40) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 - x0 < 20 || y1 - y0 < 8) return null;
  const out = h('canvas', { width: x1 - x0 + 9, height: y1 - y0 + 9 }); out.getContext('2d').drawImage(from, 4 - x0, 4 - y0);
  return out;
}
async function lift(file) {                      // a photo or a scan on paper: the paper goes, also where a shadow falls on it
  const im = await createImageBitmap(file), scale = Math.min(1, 900 / Math.max(im.width, im.height)), w = Math.max(1, Math.round(im.width * scale)), hi = Math.max(1, Math.round(im.height * scale));
  const c = h('canvas', { width: w, height: hi }), g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(im, 0, 0, w, hi);
  const all = g.getImageData(0, 0, w, hi), d = all.data, light = i => d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11;
  for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return cut(c);         // it was cut out already
  const N = 16, small = h('canvas', { width: N, height: N }), sg = small.getContext('2d'), cells = sg.createImageData(N, N), most = new Float32Array(N * N);
  for (let y = 0; y < hi; y++) for (let x = 0; x < w; x++) { const k = (y * N / hi | 0) * N + (x * N / w | 0); most[k] = Math.max(most[k], light((y * w + x) * 4)); }
  most.forEach((v, k) => { cells.data.set([v, v, v, 255], k * 4); }); sg.putImageData(cells, 0, 0);
  const paper = h('canvas', { width: w, height: hi }), pg = paper.getContext('2d'); pg.drawImage(small, 0, 0, w, hi); const p = pg.getImageData(0, 0, w, hi).data;
  for (let i = 0; i < d.length; i += 4) d[i + 3] = Math.max(0, Math.min(1, (p[i] * .86 - light(i)) / (p[i] * .3))) * 255;
  g.putImageData(all, 0, 0);
  return cut(c);
}
function pad() {                                 // where to draw with a finger or a mouse
  const c = h('canvas.pad', { width: 1200, height: 440, role: 'img', ariaLabel: t('Draw your signature here') }), g = c.getContext('2d'); let last = null, mid = null;
  Object.assign(g, { lineCap: 'round', lineJoin: 'round', strokeStyle: '#14213d', fillStyle: '#14213d', lineWidth: 7 });
  const at = ev => { const r = c.getBoundingClientRect(); return [(ev.clientX - r.left) * c.width / r.width, (ev.clientY - r.top) * c.height / r.height]; };
  c.onpointerdown = ev => { ev.preventDefault(); c.setPointerCapture(ev.pointerId); last = mid = at(ev); g.beginPath(); g.arc(...last, 3.5, 0, 7); g.fill(); };
  c.onpointermove = ev => { if (!last) return; for (const x of ev.getCoalescedEvents?.() || [ev]) { const to = at(x), m = [(last[0] + to[0]) / 2, (last[1] + to[1]) / 2]; g.beginPath(); g.moveTo(...mid); g.quadraticCurveTo(...last, ...m); g.stroke(); last = to; mid = m; } };
  c.onpointerup = c.onpointercancel = () => { last = null; };
  return c;
}
const UNUSABLE = 'This picture can’t be used. Try another one.';
async function keepArt(what, picture) {              // what: mine or stamp. Mine is only ever saved for whoever is logged in
  if (!picture) throw Error(t(what === 'mine' ? 'There is no signature on it yet.' : UNUSABLE));
  const body = await new Promise(done => picture.toBlob(done, 'image/png')); let r;
  try { r = await fetch('/api/signature?what=' + what, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body }); } catch { throw Error(t('No connection. Try again.')); }
  if (!r.ok) throw Error(t((await r.json().catch(() => ({ error: 'Something went wrong. Please try again.' }))).error));
  toast(t('Saved'));
}
function fromPicture(what, label, after) {
  const pick = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: true, onchange: async () => {
    try { let art = null; try { art = await lift(pick.files[0]); } catch { throw Error(t(UNUSABLE)); } if (!art) throw Error(t(UNUSABLE)); await keepArt(what, art); await after(); } catch (x) { toast(x.message); } pick.value = ''; } });
  return [h('button.link', { type: 'button', onclick: () => pick.click() }, t(label)), pick];
}
function drawOne(after, ...more) {
  const c = pad();
  return [h('p.soft', {}, t('Draw it here, with a finger or the mouse.')), c, h('.row', {}, h('button.go', { onclick: act(async () => { await keepArt('mine', cut(c)); await after(); }) }, t('Save signature')),
    h('button.link', { onclick: () => c.getContext('2d').clearRect(0, 0, c.width, c.height) }, t('Start over')), fromPicture('mine', 'Use a picture instead', after), ...more)];
}
// ---- logins for websites: they go in here, and a password never comes out again ----
function loginForm(e, site, then, ...more) {     // site: the one that is asked for, or empty
  const f = {}, field = (k, label, type, a) => h('label', {}, t(label), f[k] = h('input', { type, required: true, autocomplete: 'off', dir: 'ltr', ...a }));
  const eye = h('button.link', { type: 'button', onclick: () => { const hidden = f.password.type === 'password'; f.password.type = hidden ? 'text' : 'password'; eye.textContent = t(hidden ? 'Hide' : 'Show'); } }, t('Show'));
  return h('form.login', { onsubmit: act(async () => { await api(`employees/${e.id}/browser`, { action: 'login', site: f.site.value, username: f.username.value, password: f.password.value }); toast(t('Saved')); await then(); }) },
    field('site', 'Website', 'text', { value: site, inputMode: 'url' }), field('username', 'User name', 'text'), field('password', 'Password', 'password', { required: false, autocomplete: 'new-password' }), h('.row.eye', {}, eye),
    h('p.soft', {}, t('Leave the password empty if the website only sends a code.')), h('p.soft', {}, t('It stays locked here, and is typed only on this website. {name} never sees the password.', e)),
    h('.row', {}, h('button.go', {}, t('Save')), more));
}
function logins(e) {
  const { have, wanted } = e.logins, box = h('.own'), open = (site = '') => box.replaceChildren(loginForm(e, site, route));
  if (wanted) open(wanted); else box.append(h('.row', {}, h('button.link', { onclick: () => { open(); box.querySelector('input').focus(); } }, t('Add a login'))));
  return [h('h2', {}, t('Logins')), !have.length && !wanted && h('p.soft', {}, t('With a login, {name} can also work on websites that you sign in to, such as suppliers and utilities.', e)),
    have.length > 0 && h('ul.files', {}, have.map(x => h('li', {}, h('bdi', {}, x.site), h('small', {}, h('bdi', {}, x.username), x.used > 0 && [' · ', t('Last used'), ' ', new Date(x.used * 1000).toLocaleDateString(lang, { day: 'numeric', month: 'short' })]),
      h('button.link', { ariaLabel: `${t('Delete')} ${x.site}`, onclick: async () => { if (await sure(t('Delete the login for {site}? {name} won’t be able to sign in there.', { ...e, site: x.site }), t('Delete'))) act(async () => { await api(`employees/${e.id}/browser`, { action: 'forget', site: x.site }); await route(); })(); } }, t('Delete'))))),
    box, have.length > 0 && h('p.soft', {}, t('Whoever manages {name} can ask for work on these websites. No one can see the passwords.', e))];
}
function signing(e) {
  const s = e.signing, from = (what, label) => fromPicture(what, label, route), draw = () => drawOne(route);
  const has = (what, at, question) => [h('img.sign', { src: `/api/signature?what=${what}&at=${at}`, alt: t(what === 'mine' ? 'Your signature' : 'Company stamp') }),
    h('.row', {}, what === 'mine' && h('button.link', { onclick: ev => { ev.target.closest('.own').replaceChildren(...draw()); } }, t('Draw a new one')), what === 'stamp' && from('stamp', 'Another picture'),
      h('button.link', { onclick: async () => { if (await sure(t(question, e), t('Remove'))) act(async () => { await api('signature?what=' + what, null, 'DELETE'); await route(); })(); } }, t('Remove')))];
  return [h('p', {}, t('Send {name} a PDF. {name} fills it in and signs it for you, and you see the signed page and say yes before anything is kept.', e)),
    h('h2', {}, t('Your signature')), h('.own', {}, s.mine ? has('mine', s.mine, 'Remove your signature? {name} won’t be able to sign for you.') : draw()),
    h('h2', {}, t('Company stamp')), s.stamp ? has('stamp', s.stamp, 'Remove the stamp? {name} won’t be able to stamp documents.') : [h('p.soft', {}, t('Only if you need one. A photo of the stamp on white paper is enough.')), h('.row', {}, from('stamp', 'Add a picture of the stamp'))],
    s.done.length > 0 && [h('h2', {}, t('Signed for you')), h('ul.files', {}, s.done.map(d => h('li', {}, h('bdi', {}, d.file), h('small', {}, new Date(d.at * 1000).toLocaleString(lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false })))))],
    h('p.soft', {}, t('Your signature stays locked here. Only you see it, only you can approve signing with it, and {name} asks you for every document.', e)),
    h('p.soft', {}, t('This is an ordinary electronic signature, which is enough for most agreements. Where a certified digital signature or a notary is required, it isn’t.'))];
}
// Their own folder and the company's, on the computer.
async function folders(e) {
  const files = (fs, redraw, empty, top = '') => {            // a list of files; the first eight, until someone wants all
    const list = h('ul.files'), row = f => h('li', {}, link(f.path, inside(f.path).slice(top.length)), h('small', {}, h('bdi', { dir: 'ltr' }, size(f.size)), ' · ', h('bdi', {}, new Date(f.changed * 1000).toLocaleDateString(lang, { day: 'numeric', month: 'short' }))),
      h('button.link', { ariaLabel: `${t('Delete')} ${inside(f.path)}`, onclick: async () => { if (await sure(t('Delete “{file}”? No one will be able to open it any more.', { file: inside(f.path) }), t('Delete'))) act(async () => { await api('files', { path: f.path }); await redraw(); })(); } }, t('Delete')));
    list.append(...fs.slice(0, 8).map(row)); if (!fs.length && empty) list.append(h('li', {}, t(empty)));
    const more = fs.length > 8 && h('button.link', { onclick: () => { list.append(...fs.slice(8).map(row)); more.remove(); } }, t('Show all'));
    return [list, more];
  };
  const CAN = { '': 'Can’t open it', see: 'Can open it', change: 'Can open and change it' }, open = new Set();
  const folder = (f, team, redraw) => {                       // one of theirs, or one that a colleague shared with them
    const who = f.from ? [t(f.can === 'change' ? 'From {from}, to open and change' : 'From {from}, to open', { from: f.from })]
      : team.filter(c => f.with[c.id]).map(c => t(f.with[c.id] === 'change' ? '{colleague} can change it' : '{colleague} can open it', { colleague: c.name }));
    const share = f.from ? [] : team.map(c => h('label.lets', {}, h('span', { dir: 'auto' }, c.name), h('select', { onchange: ev => act(async () => { await api(`employees/${e.id}/folders`, { action: 'share', folder: f.id, to: c.id, can: ev.target.value }); await redraw(f.name); })() },
      Object.entries(CAN).map(([v, text]) => h('option', { value: v, selected: v === (f.with[c.id] || '') }, t(text))))));
    const empty = !f.files.length && !f.from && h('button.link', { onclick: act(async () => { await api(`employees/${e.id}/folders`, { action: 'remove', folder: f.id }); await redraw(); }) }, t('Delete folder'));
    const box = h('details.how.drawer', { open: open.has(f.name), ontoggle: () => open[box.open ? 'add' : 'delete'](f.name) },
      h('summary.line', {}, h('b', { dir: 'auto' }, f.name), h('small', { dir: lang === 'he' ? 'rtl' : 'ltr' }, who.join(', ') || t('Private'))),
      share.length > 0 && h('.lets-all', {}, h('p', {}, t('Who else can open this folder?')), share), ...files(f.files, redraw, 'The folder is empty.', f.id[0] === '/' ? f.name + '/' : ''), empty);
    return box;
  };
  const own = h('.drawers'), all = h('div');
  const draw = async was => {
    const [mine, company] = await Promise.all([api(`employees/${e.id}/folders`), api('files')]);
    if (typeof was === 'string') open.add(was);
    own.replaceChildren(...mine.folders.map(f => folder(f, mine.team, draw)), ...files(mine.files, draw, mine.folders.length ? '' : 'The folder is empty.').filter(Boolean));
    all.replaceChildren(...files(company, draw, 'The folder is empty.').filter(Boolean));
  };
  const add = to => { const pick = picker(() => draw(), to); return h('.row', {}, h('button.go', { onclick: () => pick.click() }, t('Add files')), pick); };
  await draw();
  return [h('p', {}, t('{name} opens your files, looks at photos and scans, makes Word, Excel and PDF files, and works out the numbers. The computer itself is offline: no file leaves the company from it.', e)),
    h('h2', {}, t('{name}’s folder', e)), h('p', {}, t('Only you and {name} can open it. What you add in the chat is here too.', e), !e.alone && ' ' + t('Open a folder in it to share it with a colleague.')), add(e.id), own,
    h('h2', {}, t('Company files')), h('p', {}, t('One folder for the whole company. Everyone who works for you here can open it.')), add('company'), all];
}
const DAYS = { sun: 'Sunday', mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday', sat: 'Saturday' };
function whoGets(e, p) {                          // who a plan reaches, always said, and changed right there
  const names = p.to.map(x => x.kind === 'you' ? t('to you') : x.kind === 'group' ? x.name ? t('to the group {name}', x) : t('to a WhatsApp group') : t('to {name}', { name: x.name || t('whoever opened the company') }));
  const all = [...e.reach, ...p.to.filter(x => !e.reach.some(y => y.id === x.id))], box = h('div.gets');
  const said = () => box.replaceChildren(h('b', {}, `${t(p.job ? 'What comes out goes' : 'Goes')} ${names.join(', ')}`), e.reach.length > 1 ? h('button.link', { ariaLabel: `${t('Change')}: ${p.text}`, onclick: choose }, t('Change')) : '');
  const choose = () => {
    const boxes = all.map(x => h('input', { type: 'checkbox', checked: p.to.some(y => y.id === x.id), value: x.id }));
    box.replaceChildren(h('form', { onsubmit: act(async () => { await api(`employees/${e.id}/plans`, { id: p.id, to: boxes.filter(b => b.checked).map(b => b.value) }); await route(); }) },
      h('b', {}, t('Who gets it?')), all.map((x, i) => h('label', {}, boxes[i], h('span', {}, x.kind === 'group' ? x.name ? t('The group {name}', x) : t('A WhatsApp group') : p.to.some(y => y.id === x.id && y.kind === 'you') || x.id === e.me ? t('To me') : x.name || t('whoever opened the company')))),
      h('.row', {}, h('button.go', {}, t('Save')), h('button.link', { type: 'button', onclick: said }, t('Cancel')))));
  };
  said();
  return box;
}
const often = p => p.repeat === 'day' ? t('Every day') : p.repeat === 'month' ? t('Every month') : p.repeat === 'week' ? (p.days.length ? Object.keys(DAYS).filter(d => p.days.includes(d)).map(d => t(DAYS[d])).join(', ') : t('Every week')) : '';
const TROUBLE = { not_allowed: 'WhatsApp doesn’t let {name} write to this number yet. We have to add it first.', limit: 'Today’s limit for WhatsApp messages was reached. It goes on tomorrow.', failed: 'The last message didn’t reach your phone. It’s here in the chat.' };
const STUCK = { not_allowed: 'Not allowed yet', limit: 'Limit reached', failed: 'Last message failed' };
function reach(e) {                              // how WhatsApp is doing
  const w = e.whatsapp, is = (group, word) => ({ id: 'whatsapp', group, word });
  return e.status === 'paused' ? is('add', 'On hold') : w?.on ? w.trouble ? is('needs', STUCK[w.trouble]) : is('on', 'On') : w?.hook ? is('needs', 'One more step') : is('add', w || admin() ? 'Connect' : 'No number yet');
}
function whatsapp(e) {
  const w = e.whatsapp, call = (what, body) => api(`employees/${e.id}/whatsapp/${what}`, body), tel = n => h('bdi', { dir: 'ltr' }, '+' + n);
  const ask = (question, yes, label, then) => h('button.link', { onclick: async () => { if (await sure(question, yes)) act(async () => { await then(); await route(); })(); } }, label);
  const drop = w?.hook && admin() && ask(t('Remove this number? {name} will no longer be on WhatsApp.', e), t('Remove'), t('Remove this number'), () => call('number', { action: 'remove' }));
  if (e.status === 'paused') return [h('p', {}, t(SAYS.paused))];
  if (w?.on) return [w.trouble && h('p.failed', {}, t(TROUBLE[w.trouble], e)),
    h('dl.apps', {}, w.number && h('div', {}, h('dt', {}, t('{name}’s number', e)), h('dd', {}, tel(w.number))), w.phone && h('div', {}, h('dt', {}, t('Your phone')), h('dd', {}, tel(w.phone)))),
    h('p', {}, t('Reminders, and whatever {name} writes first, arrive there too.', e)),
    admin() && [h('h2', {}, t('Who gets an answer?')),
      h('button.power', { role: 'switch', ariaChecked: String(e.strangers), onclick: act(async () => { await call('strangers', { on: !e.strangers }); await route(); }) }, h('span', {}, t('{name} answers anyone who writes to this number', e)), h('i')),
      h('p.soft', {}, t('Customers, suppliers, anyone. {name} tells them only what every customer may know, and asks you about the rest. You see these chats under Chats.', e)),
      h('h2', {}, t('In groups')), h('p', {}, t('In a group that you are in, {name} answers whoever writes “{name}”, also without a tag, and takes in the photos and files that were sent there. Emails, the calendar and files stay closed to others: you are asked first.', e))],
    h('.row.last', {}, ask(t('Disconnect WhatsApp? {name} will no longer answer there.', e), t('Disconnect'), t('Disconnect'), () => call('off', {})), drop)];
  if (w) {
    const mine = !w.number ? [h('p', {}, t('Your own chat. From your phone, send this code to {name}’s number:', e)), h('p', {}, h('bdi', { dir: 'ltr' }, w.code))]
      : [h('p', {}, t('Your own chat, from your phone. Press, and send the message that is already written.')),
      h('.row', {}, h('a.go', { href: `https://wa.me/${w.number}?text=${encodeURIComponent(w.text)}`, target: '_blank', rel: 'noopener' }, t('Connect WhatsApp'))),
      h('p.soft', {}, t('Or from the phone itself, send this code:'), ' ', h('bdi', { dir: 'ltr' }, w.code), h('br'), t('{name}’s number:', e), ' ', tel(w.number))];
    return !w.hook ? mine : [h('ol.two-steps', {}, h('li', {}, h('b', {}, t('Pass on this address')), h('p', {}, t('It is only for {name}. Whoever runs the WhatsApp service sets it as WEBHOOK_URL.', e)), h('code', { dir: 'ltr' }, w.hook), h('.row', {}, copy(() => w.hook))),
      h('li', {}, h('b', {}, t('Connect your phone')), mine)), h('.row.last', {}, drop)];
  }
  if (!admin()) return [h('p', {}, t('{name} has no WhatsApp number yet. Someone who manages {name} can add one here.', e))];
  const f = {}, field = (k, label, type, more) => h('label', {}, t(label), f[k] = h('input', { type, required: true, autocomplete: 'off', dir: 'ltr', ...more }));
  return [h('p', {}, t('Write to {name} from your phone, in private or in a group.', e)),
    h('ol.two-steps', {}, h('li', {}, h('b', {}, t('Register {name} at the WhatsApp service', e)), h('p', {}, t('With this address as the WEBHOOK_URL. It is only for {name}.', e)), h('code', { dir: 'ltr' }, e.hook), h('.row', {}, copy(() => e.hook))),
      h('li', {}, h('b', {}, t('Copy three things from there')), h('form', { onsubmit: act(async () => { await call('number', Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value]))); await route(); toast(t('Saved')); }) },
        field('key', 'The agent’s key (AGENT_API_KEY)', 'password'), field('secret', 'The signing secret (WEBHOOK_SECRET)', 'password'), field('number_id', 'The number’s ID (number_id)', 'text'),
        h('p.soft', {}, t('The secrets stay locked here. Nobody sees them again, {name} included.', e)), h('button.go', {}, t('Go on')))))];
}
function channels(e, paper, which) {
  const back = `#/e/${e.id}/channels`, w = e.whatsapp;
  if (w && !w.on) every(3000, async () => { if ((await api('employees/' + e.id)).whatsapp?.on) { toast(t('WhatsApp is connected')); route(); return false; } });
  if (which === 'whatsapp') return paper.append(kitPage({ id: which, title: t('WhatsApp') }, back, 'Channels', whatsapp(e).flat(9).filter(Boolean)));
  const wa = reach(e);
  paper.append(h('.sheet', {}, h('h1', {}, t('Channels')), kit([{ id: 'chat', group: 'on', word: t('On'), href: `#/e/${e.id}/chat/me`, title: t('Chat'), text: t('Here on the site') },
    { ...wa, word: t(wa.word), href: back + '/whatsapp', title: t('WhatsApp'), text: t('From your phone, in private or in a group') }])));
}

// ---- what an employee writes: paragraphs, lists, tables and bold, built as text ----
const side = x => {                             // by most of its letters: a Hebrew line may well start with an English name, or hold a link
  x = x.replace(/https?:\S+/g, '').replace(/^(File|קובץ): .+$/gm, '$1').replace(/\S+\.[A-Za-z][A-Za-z0-9]{1,4}(?![\w.])/g, '');       // nor does the name of a file say anything
  const he = (x.match(/[א-ת]/g) || []).length, en = (x.match(/[A-Za-z]/g) || []).length;
  return he === en ? (lang === 'he' ? 'rtl' : 'ltr') : he > en ? 'rtl' : 'ltr';
};
// A link says where it goes: a file at Google by what it is, everything else by its whole address.
const FILES = { spreadsheets: 'Open in Google Sheets', document: 'Open in Google Docs', presentation: 'Open in Google Slides' };
const web = (url, name) => {
  let u; try { u = new URL(url); } catch { return name ? `${name} (${url})` : url; }
  const google = /^(docs|drive)\.google\.com$/.test(u.hostname) && u.protocol === 'https:';
  return h('a', { href: u.href, target: '_blank', rel: 'noopener noreferrer', title: u.href }, google ? h('bdi', {}, name || t(FILES[u.pathname.split('/')[1]] || 'Open in Google Drive')) : [name && name !== url && h('bdi', {}, name + ' '), h('bdi', { dir: 'ltr' }, url)]);
};
// "\*" is a star that means nothing. It goes under another number until the drawing is done.
const hide = x => x.replace(/\\([*_`#|~])/g, (_, c) => String.fromCharCode(0xE000 + c.charCodeAt(0)));
const bare = x => x.replace(/[\uE000-\uE07F]/g, c => String.fromCharCode(c.charCodeAt(0) - 0xE000));
// What a person wrote, as it is. The name of an added file keeps its own direction.
const typed = x => x.split(/^((?:File|קובץ): .+)$/m).map((p, i) => i % 2 ? [p.slice(0, p.indexOf(':') + 2), h('bdi', {}, p.slice(p.indexOf(':') + 2))] : [p]).flat();
const inline = (x, whole) => x.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>"'*`]*[^\s<>"'*`.,;:!?)\]])/).map(p => {
  if (/^\*\*.+\*\*$/.test(p)) return h('b', {}, inline(p.slice(2, -2), whole));
  if (/^`.+`$/.test(p)) return bare(p.slice(1, -1));
  const m = !whole && (/^\[(.+)\]\((https?:.+)\)$/.exec(p) || /^https?:\/\//.test(p) && [0, '', p]);
  return m ? web(bare(m[2]), bare(m[1])) : bare(p);
});
const copy = from => h('button.copy', { type: 'button', onclick: async ev => {
  const b = ev.currentTarget;
  try { await navigator.clipboard.writeText(from()); b.textContent = t('Copied'); setTimeout(() => { b.textContent = t('Copy'); }, 1500); } catch { toast(t('The browser didn’t allow copying.')); }
} }, t('Copy'));
// What gets copied: a link that shows as a name is of no use on paper.
const words = y => [...y.querySelectorAll('a')].filter(a => !a.innerText.includes('://')).reduce((s, a) => s.replace(a.innerText, () => a.href), y.innerText);
function rich(text, whole) {              // whole: text to copy and send keeps every address as it is
  const L = hide(text).split('\n'), out = [], cells = x => x.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  const table = (top, rows) => h('.wide', {}, h('table', { dir: side(text) }, h('thead', {}, h('tr', {}, cells(top).map(c => h('th', {}, inline(c, whole))))),
    h('tbody', {}, rows.filter(r => !/^[\s:|+-]+$/.test(r)).map(r => h('tr', {}, cells(r).map(c => h('td', {}, inline(c, whole))))))));
  const bars = x => /^\s*[-*•>]|^\s*$/.test(x) && !/^\s*:?-+:?\s*\|[\s:|-]*$/.test(x) ? 0 : (x.match(/\|/g) || []).length;
  const run = (re, i) => { let j = i; while (j < L.length && re.test(L[j])) j++; return j; };
  const draft = body => { const d = h('.draft', {}, rich(body, true)); d.append(copy(() => [...d.children].slice(0, -1).map(x => x.innerText).join('\n\n'))); return d; };
  const rule = /^\s*([-*_])\1{2,}\s*$/, two = L.filter(x => rule.test(x)).length >= 2;
  for (let i = 0, j; i < L.length; i = j) {
    const x = L[i]; j = i + 1;
    if (!x.trim()) continue;
    if (/^\s*```/.test(x)) { while (j < L.length && !/^\s*```/.test(L[j])) j++; out.push(draft(L.slice(i + 1, j).join('\n'))); j++; }
    else if (/^>/.test(x)) { j = run(/^>/, i); out.push(draft(L.slice(i, j).map(y => y.replace(/^> ?/, '')).join('\n'))); }
    else if (rule.test(x)) {                     // text between two rules is a draft to send
      const end = two && !out.some(y => y.className === 'draft') ? L.findIndex((y, k) => k > i && rule.test(y)) : -1;
      if (end > i + 1) { out.push(draft(L.slice(i + 1, end).join('\n'))); j = end + 1; } else out.push(h('hr'));
    }
    else if (/^\s*\|/.test(x) && /^\s*\|?[\s:|-]+$/.test(L[i + 1] || '')) {
      j = run(/^\s*\|/, i);
      out.push(table(x, L.slice(i + 2, j)));
    }
    else if (bars(x) && bars(x) === bars(L[i + 1] || '')) {       // a table typed as plain text: "a | b | c", line under line
      j = i + 1; while (j < L.length && bars(L[j]) === bars(x)) j++;
      out.push(table(x, L.slice(i + 1, j)));
    }
    else if (/^\s*([-*•]|\d+[.)])\s/.test(x)) {
      const n = x.match(/^\s*(\d+)[.)]\s/); j = run(/^\s*([-*•]|\d+[.)])\s/, i);
      out.push(h(n ? 'ol' : 'ul', { dir: side(x), ...(n && { start: +n[1] }) }, L.slice(i, j).map(y => h('li', {}, inline(y.replace(/^\s*([-*•]|\d+[.)])\s+/, ''), whole)))));
    }
    else if (/^#+ /.test(x)) out.push(h('p', { dir: side(x) }, h('b', {}, bare(x.replace(/^#+ /, '').replace(/\*\*/g, '')))));
    else { while (j < L.length && L[j].trim() && !/^\s*([-*•]|\d+[.)])\s|^\s*\||^>|^#+ |^\s*```/.test(L[j]) && !(bars(L[j]) && bars(L[j]) === bars(L[j + 1] || '')) && !rule.test(L[j])) j++; out.push(h('p', { dir: side(L.slice(i, j).join(' ')) }, inline(L.slice(i, j).join('\n'), whole))); }
  }
  return out;
}

// ---- chat ----
const STARTS = ['What can you take off my plate this week?', 'Write a message to a supplier for me', 'What else do you need to know?'];
// What {name} wants to do outside. Everything that will go out is on the card; nothing happens before a yes.
const ASKS = { add_signature: ['Add your signature', 'Save signature'], group: ['Do this and answer in the group?', 'Yes'], guest: ['Help with this and answer them?', 'Yes'], send_message: ['Send this email?', 'Send'], create_event: ['Add this meeting?', 'Add'], update_event: ['Change this meeting?', 'Change'],
  trash_emails: ['Delete these emails?', 'Delete'], spam_emails: ['Mark these emails as spam?', 'Mark as spam'], delete_label: ['Remove this label?', 'Remove'], delete_event: ['Cancel this meeting?', 'Cancel the meeting'], respond_to_event: ['Send this answer to the invitation?', 'Send'], google: ['Google asks', 'Yes'], read: ['Read what came from outside?', 'Yes'],
  share_file: ['Share this file?', 'Share'], stop_sharing: ['Stop sharing this file?', 'Stop sharing'], copy_file: ['Copy this file?', 'Copy'], update_file: ['Change this file?', 'Change'], update_doc: ['Change this document?', 'Change'],
  update_presentation: ['Change this presentation?', 'Change'], update_values: ['Write in this sheet?', 'Write'], append_values: ['Add to this sheet?', 'Add'], update_formulas: ['Write in this sheet?', 'Write'],
  update_spreadsheet: ['Change this sheet?', 'Change'],
  sign_document: ['Sign this document?', 'Sign'], issue_document: ['Issue this document?', 'Issue'], issue_receipt: ['Issue this receipt?', 'Issue'], record_expense: ['Record this expense?', 'Record'], send_document: ['Send this document?', 'Send'], send_form: ['Send this on the website?', 'Send'], save_login: ['Add a login for this website', 'Save'], use_login: ['Log in to this website?', 'Log in'] };
const WHAT = { site: 'Website', button: 'Button', sender: 'From', mailbox: 'Mailbox', emails: 'How many', senders: 'From', label: 'Label', to: 'To', cc: 'Cc', bcc: 'Bcc', subject: 'Subject', files: 'Files', summary: 'Title', title: 'Title', start: 'Starts', startTime: 'Starts', end: 'Ends', endTime: 'Ends',
  attendees: 'Invited', addedAttendees: 'Also invited', removedAttendeeEmails: 'No longer invited', location: 'Where', timeZone: 'Time zone', allDay: 'All day',
  addGoogleMeetUrl: 'Video link', recurrenceData: 'Repeats', calendarId: 'Calendar', responseStatus: 'Answer', responseComment: 'Message', whose: 'Whose calendar', file: 'File', emailAddress: 'With', who: 'With', permissionId: 'With', outside: 'From outside', role: 'They can', parentId: 'Folder', range: 'Cells', also: 'Also', asker: 'From', phone: 'Phone', pages: 'Signed pages', stamped: 'Company stamp',
  kind: 'Document', customer: 'Customer', supplier: 'Supplier', added: 'New in the books', vatNumber: 'VAT number', address: 'Address', email: 'Email', net: 'Before VAT', vat: 'VAT', total: 'Total', date: 'Date', due: 'To be paid by', paidBy: 'Paid by', paidOn: 'Paid on', bankDetails: 'Bank details', paymentNumber: 'Payment number', reference: 'Reference', remarks: 'Remarks', invoice: 'For invoice', closes: 'The invoice is closed', documentNumber: 'Number', details: 'What for', allocation: 'Allocation number', vatDate: 'In the VAT report of', category: 'Kind of expense', photo: 'Photo' };
const VALUES = { yes: 'Yes', no: 'No', accepted: 'Coming', declined: 'Not coming', tentative: 'Maybe', reader: 'Read', commenter: 'Read and comment', writer: 'Read and change', anyoneWithLink: 'Everyone who has the link',
  doc_quote: 'Price quote', doc_order: 'Order', doc_proforma: 'Proforma invoice', doc_delivery_note: 'Delivery note', doc_invoice: 'Tax invoice', doc_credit_invoice: 'Credit invoice', doc_receipt: 'Receipt', doc_invoice_receipt: 'Tax invoice and receipt', paid_cash: 'Cash', paid_cheque: 'Cheque', paid_card: 'Credit card', paid_transfer: 'Bank transfer', paid_paypal: 'PayPal' };
const NUMBERS = { eventId: 1, outside: 'Outside the company', replyThreadId: 'Answers an email in the same conversation' };   // of no use to a person
const when = x => {                              // as it was written, with a time zone only when it is not the one here
  const m = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d:\d\d)(?::[\d.]+)?(Z|[+-]\d\d:\d\d)?)?( .+)?$/.exec(x);
  if (!m) return x;
  const off = m[5] && (m[5] === 'Z' ? 0 : (m[5][0] === '-' ? -1 : 1) * (m[5].slice(1, 3) * 60 + +m[5].slice(4)));
  return [new Date(Date.UTC(m[1], m[2] - 1, m[3])).toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }), m[4],
    m[5] && off !== -new Date(x.slice(0, 25).split(' ')[0]).getTimezoneOffset() && `(UTC${m[5] === 'Z' ? '' : m[5]})`, m[6]].filter(Boolean).join(' ');
};
function askCard(e, a, then, who = '') {       // who: it was put to somebody else, and only they can answer
  const [title, yes] = ASKS[a.what.tool] || ['Do this?', 'Yes'], open = a.status === 'open';
  const say = (ok, always) => act(async () => { then(await api(`employees/${e.id}/answer`, { id: a.id, yes: ok, always })); if (always) toast(t('From now on without asking. You can change it on the Tools page.')); });
  const row = (k, v) => NUMBERS[k] === 1 ? null : NUMBERS[k] && !(k === 'outside' && a.what.tool === 'read') ? h('div.note', {}, t(NUMBERS[k])) : h('div', {}, h('dt', {}, WHAT[k] ? t(WHAT[k]) : k.replace(/([A-Z])/g, ' $1').toLowerCase()), h('dd', {}, h('bdi', {}, VALUES[v] ? t(VALUES[v]) : when(v))));
  const said = { yes: 'You said yes', no: 'You said no. Nothing was sent or changed.', late: 'No one answered in time. Nothing was sent or changed.', failed: a.what.tool in { issue_document: 1, issue_receipt: 1, record_expense: 1, send_document: 1 } ? 'You said yes, but it isn’t certain that it worked. Look in iFreelance.' : 'You said yes, but Google refused. Nothing was sent or changed.', told: 'Answered.', ...(a.what.tool === 'guest' && { no: 'You said no, and they got a kind answer.' }), ...(a.what.tool === 'add_signature' && { yes: 'Saved', no: 'Not now', late: 'No one answered in time.' }), ...(a.what.tool === 'save_login' && { yes: 'Saved', no: 'Not now', late: 'No one answered in time.' }), ...(a.what.tool === 'use_login' && { no: 'You said no.', late: 'No one answered in time.' }) }[a.status];
  if (a.what.tool === 'save_login' && open && !who) return h('section.ask', { ariaLabel: t(title) }, h('h2', {}, t(title)), loginForm(e, a.what.lines[0][1], async () => {}, h('button.link', { type: 'button', onclick: say(false) }, t('Not now'))));
  if (a.what.tool === 'add_signature' && open && !who) return h('section.ask', { ariaLabel: t(title) }, h('h2', {}, t(title)),
    h('p.note', {}, t('{name} needs it to sign “{file}” for you. You draw it once, and you still say yes to every document.', { ...e, file: a.what.lines[0][1] })),
    drawOne(async () => {}, h('button.link', { onclick: say(false) }, t('Not now'))));
  return h((open ? 'section' : 'details') + '.ask' + (open ? '' : '.closed'), { ariaLabel: t(title) }, open ? h('h2', {}, t(title)) : h('summary', {}, t(title) + ' ', h('span', {}, t(who ? { yes: 'Yes', no: 'No' }[a.status] || '' : said))),
    h('dl', {}, a.what.about && Object.entries(a.what.about).filter(([, v]) => v).map(([k, v]) => row(k, v)), a.what.lines.map(([k, v]) => row(k, v))),
    a.what.text && h('.letter', { dir: 'auto' }, a.what.text), open && a.what.look && signed(e, a.what),
    open && (who ? h('p.note', {}, t('Waiting for {who}.', { who })) : a.what.power ? [h('p.note', {}, t('“Always” means:'), ' ', t(POWERS[a.what.power])), h('.row', {}, h('button.go', { onclick: say(true, true) }, t('Yes, always')), h('button.link', { onclick: say(true) }, t('Just this once')), h('button.link', { onclick: say(false) }, t('No')))]
      : h('.row', {}, h('button.go', { onclick: say(true) }, t(yes)), h('button.link', { onclick: say(false) }, t('No')))));
}
// The pages as they will be signed, open at the signature.
function signed(e, { look, path }) {
  const box = h('.pages', { tabIndex: 0, role: 'group', ariaLabel: t('Signed pages') }, look.pages.map((n, i) => { const src = `/api/employees/${e.id}/look?id=${look.id}&page=${n}`;
    return h('a', { href: src, target: '_blank', rel: 'noopener' }, h('img', { src, alt: t('Page {n}', { n }), onload: i ? () => {} : ev => { box.scrollTop = ev.target.height * look.at / 100 - box.clientHeight * .62; } })); }));
  return [box, path && h('p', {}, h('a', { href: `/api/files/get?path=${encodeURIComponent(path)}`, download: path.split('/').pop() }, t('Open the whole document')))];
}
const called = r => r.kind === 'own' ? t('My chat') : r.kind === 'group' ? r.name || [t('Group'), ...r.with.slice(0, 3)].join(' · ') : r.with[0] || me.account.first;       // until the gateway tells what a group is called: who is in it
const phoneOf = r => r.kind === 'guest' && r.phone && !r.name.startsWith('+') && h('small', {}, h('bdi', { dir: 'ltr' }, '+' + r.phone));      // two people can have the same name
const roomOf = (e, r) => `#/e/${e.id}/chat/${r.kind === 'own' ? 'me' : encodeURIComponent(r.id)}`;
const lately = s => {                            // as short as it can be said: the hour today, the day this week, the date before that
  const d = new Date(s * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
  return days < 1 ? d.toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit', hour12: false }) : days === 1 ? t('Yesterday') : d.toLocaleDateString(lang, days < 7 ? { weekday: 'long' } : { day: 'numeric', month: 'numeric' });
};
let listAt = 0;                                  // how far down the list of conversations was
function chatList(e, open, shown) {              // open: the one beside it; shown(): is it really on the screen?
  const list = h('nav.chats', { ariaLabel: t('Chats'), onscroll: () => { listAt = list.scrollTop; } }); let was = '';
  const draw = all => {
    if (was === (was = JSON.stringify(all))) return;
    const held = [...list.children].indexOf(document.activeElement);
    list.replaceChildren(...all.map(r => {
      const m = r.last, fresh = r.new && !(r.id === open.id && shown()), text = m && m.text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/\*\*|`|^[#>*-]+ /gm, '').replace(/\s+/g, ' ');
      const by = !m ? '' : m.who === 'employee' ? r.kind === 'own' ? '' : e.name : r.kind === 'own' || m.writer === me.account.name ? t('Me') : r.kind === 'group' ? m.writer || me.account.first : r.kind === 'guest' && m.writer !== r.name ? m.writer || me.account.first : '';
      return h('a' + (r.id === open.id ? '.on' : '') + (fresh ? '.fresh' : ''), { href: roomOf(e, r), ariaCurrent: r.id === open.id ? 'true' : null },
        h('b', { dir: side(called(r)) }, called(r)), m && h('time', {}, lately(m.created)), h('p', {}, by && h('span', {}, h('bdi', {}, by), ':'), h('span', { dir: side(text || t('Nothing here yet.')) }, text || t('Nothing here yet.'))), fresh && h('i', { role: 'img', ariaLabel: t('New') }));
    }));
    list.children[held]?.focus();
  };
  draw(e.rooms); requestAnimationFrame(() => { list.scrollTop = listAt; });
  every(5000, async () => draw(await api(`employees/${e.id}/rooms`)));
  return list;
}
async function chat(e, paper, picked = '') {
  const found = e.rooms.find(r => r.kind === 'own' ? picked === 'me' : r.id === decodeURIComponent(picked)), room = found || e.rooms[0], own = room.kind === 'own', at = after => `employees/${e.id}/messages?after=${after}&room=${encodeURIComponent(room.id)}`;
  if (e.rooms.length > 1) {                      // the list with a conversation beside it; on a phone one of the two, as the address says
    const thread = h('.thread', {}, h('.over', {}, h('a.back', { href: `#/e/${e.id}/chat`, ariaLabel: t('Chats') }, lang === 'he' ? '→' : '←'), h('b', { dir: 'auto' }, called(room), phoneOf(room)), face(e.face)));
    paper.classList.add('two'); if (found) { paper.classList.add('picked'); paper.parentNode.classList.add('reading'); }
    paper.append(thread); thread.before(chatList(e, room, () => thread.offsetParent)); paper = thread;
  }
  let from = 'web', writer = me.account.name; const talk = h('.talk', { role: 'log' }), waits = h('.waits'), body = h('.scroll', {}, talk, waits), starts = h('.starts');
  const box = h('textarea', { id: 'say', rows: 1, dir: 'auto', placeholder: t('Write to {name}', e), ariaLabel: t('Write to {name}', e), maxLength: 8000 });
  if (own && draft) { box.value = draft; setTimeout(() => box.focus()); }
  draft = '';
  const send = h('button.go', {}, t('Send')), added = h('.added'); let names = [];
  const showAdded = () => added.replaceChildren(...names.map(n => h('button', { type: 'button', title: t('Remove'), dir: 'auto', onclick: () => { names = names.filter(x => x !== n); showAdded(); } }, `${inside(n)} ×`)));
  const pick = picker(got => { names.push(...got); showAdded(); box.focus(); }, e.id);
  const form = h('form.write', {}, me.computer && h('button.plus', { type: 'button', ariaLabel: t('Add files'), title: t('Add files'), onclick: () => pick.click() }, '+'), pick, box, send);
  if (own) paper.append(body, added, form); else paper.append(body, h('p.elsewhere', {}, t(room.kind === 'group' ? 'This group is on WhatsApp. You write there.' : room.kind === 'guest' ? 'Someone from outside, on WhatsApp. To answer, tell {name} in your own chat.' : 'This is {who}’s chat. You can only read it.', { ...e, who: called(room) })));
  if (own && room.others) paper.append(h('p.readers', {}, t(room.private ? 'Only you can read this chat.' : 'Other admins can read this chat.'), ' ', h('button.link', { type: 'button', onclick: act(async () => {
    if (await sure(t(room.private ? 'Open this chat to the other admins? They will see only what is written from now on.' : 'Make this chat private? The other admins will no longer see it.'), t(room.private ? 'Open it' : 'Make it private'))) { await api(`employees/${e.id}/private`, { on: !room.private }); await start(); }
  }) }, t(room.private ? 'Open it' : 'Make it private'))));
  let last = 0, day = '', busy = false, posting = false;      // busy: this page hears the answer as it is written; posting: not yet known where a message went
  const down = () => { body.scrollTop = body.scrollHeight; };
  const fill = (b, m) => {
    b.classList.toggle('failed', m.status === 'failed'); if (m.text) b.dir = side(m.text);
    if (m.status === 'typing') b.replaceChildren(dots());
    else if (m.status === 'mark') b.classList.add('none');       // the emoji on their message is the whole answer
    else if (m.status === 'failed' || !m.text) b.replaceChildren(t(m.text) || t('This answer was lost. Please ask again.'));
    else if (m.who === 'person') b.replaceChildren(...typed(m.text));
    else { const x = rich(m.text); b.replaceChildren(...x, ...(m.files || []).map(f => shown(f)), ...(x.some(y => y.className === 'draft') || m.text.length < 160 || m.status === 'coming' ? [] : [copy(() => x.map(words).join('\n\n'))])); }
    return b;
  };
  const bubble = m => {
    const d = new Date(m.created * 1000).toDateString();
    if (d !== day) { day = d; talk.append(h('.day', {}, d === new Date().toDateString() ? t('Today') : new Date(d).toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long' }))); }
    const b = fill(h('.msg.' + m.who, { dir: 'auto' }), m);
    if (m.who === 'person') starts.remove();
    const by = { mail: 'New email', reminder: 'Reminder', job: 'As planned', aside: 'Written to you from a group', sent: 'Written here because a manager asked' }[m.channel]; if (by) talk.append(h('.day', {}, t(by)));
    if (m.who === 'person') { const now = m.channel || 'web'; if (own && now !== from) talk.append(h('.day', {}, t(now === 'whatsapp' ? 'WhatsApp' : now.startsWith('group:') ? 'WhatsApp group' : 'Chat'))); from = now;
      if (writer !== (m.writer || '')) { writer = m.writer || ''; talk.append(h('.day', { dir: 'auto' }, writer === me.account.name ? t('You') : writer || me.account.first)); } }
    if (m.id) drawn[m.id] = b;
    mark(m, b); talk.append(b); (m.asks || []).forEach(a => asking(a, b)); return b;
  };
  const drawn = {}, mark = (m, b) => { if (b && (b.dataset.mark || '') !== (m.mark || '')) { b.dataset.mark = m.mark || ''; b.querySelector(':scope > .mark')?.remove(); if (m.mark) b.append(h('span.mark', {}, m.mark)); } };
  const cards = {};                              // an open question stands under the answer it stops, a closed one above it
  const asking = (a, b) => {
    const was = cards[a.id];
    if (was && was.status === a.status) return;
    const card = askCard(e, a, now => asking(now, b), room.kind === 'user' ? called(room) : ''); was?.card.remove(); cards[a.id] = { card, status: a.status };
    if (a.status === 'open') b.after(card); else b.before(card);
  };
  const load = async () => {
    const all = await api(at(last) + (document.hidden || !body.offsetParent ? '' : '&seen=1') + '&marks=1'), queue = all.filter(m => m.status === 'waiting');
    if (posting) return all;
    const fresh = all.filter(m => m.status !== 'waiting' && m.id > last), more = queue.length > waits.children.length;
    for (const m of fresh) { const b = bubble(m); if (m.status === 'typing') waitFor(m, b); last = m.id; }
    all.filter(m => m.status !== 'waiting').forEach(m => mark(m, drawn[m.id]));
    waits.replaceChildren(...queue.map(m => h('.wait', {}, h('.msg.person', { dir: side(m.text) }, typed(m.text)), h('small', {}, t('Waiting'), ' · ',
      own && h('button.link', { ariaLabel: `${t('Delete')}: ${m.text}`, onclick: act(async () => { await api(`employees/${e.id}/waiting`, { id: m.id }); await load(); }) }, t('Delete'))))));
    if (fresh.length || more) down();
    return all;
  };
  const waitFor = (m, b) => every(1000, async () => {      // an answer this page doesn't hear: it was reloaded, or the message had waited
    const x = (await api(at(m.id - 1)))[0];
    x.asks.forEach(a => asking(a, b));
    const stay = body.scrollHeight - body.scrollTop - body.clientHeight < 80;
    if (x.status !== 'typing') { fill(b, x); if (stay) down(); load(); return false; }
    if (x.text) { fill(b, { ...x, status: 'coming' }); if (stay) down(); }
  });
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const wrote = box.value.trim(), with_ = names, text = [wrote, ...names.map(n => t('File: {file}', { file: inside(n) }))].filter(Boolean).join('\n');
    if (!text || posting) return;
    posting = send.disabled = true; let mine, b, heard = false; box.value = ''; names = []; showAdded(); fit();
    const now = Date.now() / 1000, on = () => { posting = send.disabled = false; };
    const open = () => { mine = bubble({ who: 'person', text, created: now, writer: me.account.name }); b = bubble({ who: 'employee', status: 'typing', created: now }); down(); };
    if (!busy && !talk.querySelector('.dots') && !waits.children.length) open();
    let got = '', id = 0;
    try {
      const r = await fetch(`/api/employees/${e.id}/chat`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
      if (!r.ok) throw Error(t((await r.json()).error));
      if (r.headers.get('content-type').includes('json')) { await r.json(); mine?.remove(); b?.remove(); on(); await load(); box.focus(); return; }     // they are busy: it waits
      if (!mine) open();
      busy = heard = true;
      const rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
      for (let buf = ''; ;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += value;
        const parts = buf.split('\n\n'); buf = parts.pop();
        const stay = body.scrollHeight - body.scrollTop - body.clientHeight < 80;
        for (const p of parts) {
          if (!p.startsWith('data: ')) continue;
          const d = JSON.parse(p.slice(6));
          if (d.id) { last = id = d.id; drawn[d.on] = mine; drawn[d.id] = b; on(); }
          if (d.text) fill(b, { who: 'employee', status: 'coming', text: got += d.text });
          if (d.doing && got) got += '\n';
          if (d.ask) asking(d.ask, b);
          if (d.done) fill(b, { who: 'employee', ...d.done });
        }
        if (stay) down();
      }
    } catch (x) {
      if (id) { fill(b, { status: 'typing' }); waitFor({ id }, b); }        // they are still answering
      else { mine?.remove(); b?.remove(); box.value = box.value || wrote; names = with_; showAdded(); fit(); toast(x.message || t('No connection. Try again.')); }
    }
    on(); if (heard) busy = false;
    await load(); box.focus();
  });
  const fit = () => { box.style.height = 'auto'; box.style.height = box.scrollHeight + 2 + 'px'; };
  box.addEventListener('input', fit);
  box.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } });
  const all = await load();
  if (own && !admin()) talk.prepend(h('.day', {}, t('Admins at {company} can read this chat.', { company: me.account.company })));
  if (!own && !all.length) talk.append(h('.day', {}, t('Nothing here yet.')));
  if (own && !all.some(m => m.who === 'person')) {
    starts.append(...STARTS.map(s => h('button', { onclick: () => { box.value = t(s, e); form.requestSubmit(); } }, t(s, e))));
    talk.append(starts); down();
  }
  every(5000, async () => { if (busy) return; await load(); if (!talk.querySelector('.dots')) renew(); });
  if (own) box.focus();
}

// ---- for us, once: the product's own Google app ----
async function googleApp(word) {
  const { back } = await api('google/app', { word });
  const id = h('input', { id: 'gid', autocomplete: 'off', dir: 'ltr', required: true }), secret = h('input', { id: 'gsecret', type: 'password', autocomplete: 'off', dir: 'ltr', required: true });
  const box = h('.sheet.alone', {}, h('h1', {}, t('Our Google app')),
    h('p', {}, t('Once, for the whole product. Customers never see this page: they only press Connect Google.')),
    h('form.setup', { onsubmit: act(async () => {
      await api('google/app', { word, id: id.value, secret: secret.value });
      history.replaceState(null, '', '/');
      box.replaceChildren(h('h1', {}, t('Saved')), h('p', {}, t('Connect Google is now open in Tools. This link no longer works.')), h('.row', {}, h('button.go', { onclick: act(route) }, t('Go on'))));
    }) },
      h('label', {}, t('The address Google asks for (redirect URI)'), h('code', { dir: 'ltr' }, back)),
      h('label', {}, t('Client ID'), id), h('label', {}, t('Client secret'), secret), h('.row', {}, h('button.go', {}, t('Save')))));
  show(h('.top', {}, h('span.end'), other()), box);
}

// ---- for us, once for every new WhatsApp number: its secrets ----
async function whatsAppSetup(word) {
  const { number, hook } = await api('whatsapp/setup', { word });
  const f = {}, field = k => h('label', {}, k, f[k] = h('input', { id: k, type: 'password', autocomplete: 'off', dir: 'ltr', required: true }));
  const shown = h('p', {}, h('bdi', { dir: 'ltr' }, '+' + number));
  const box = h('.sheet.alone', {}, h('h1', {}, t('A new WhatsApp number')), shown, h('p', {}, t('For one employee. Customers never see this page: they only press Connect WhatsApp.')),
    h('form.setup', { onsubmit: act(async () => {
      await api('whatsapp/setup', { word, key: f.AGENT_API_KEY.value, secret: f.WEBHOOK_SECRET.value });
      history.replaceState(null, '', '/');
      box.replaceChildren(h('h1', {}, t('Saved')), h('p', {}, t('Last thing: this address goes to whoever runs the WhatsApp service, as WEBHOOK_URL.')),
        h('.setup', {}, h('code', { dir: 'ltr' }, hook)), h('.row', {}, copy(() => hook), h('button.link', { onclick: act(route) }, t('Go on'))));
    }) },
      field('AGENT_API_KEY'), field('WEBHOOK_SECRET'), h('.row', {}, h('button.go', {}, t('Save')))));
  show(h('.top', {}, h('span.end'), other()), box);
}

// ---- which screen ----
async function route() {
  renew();
  leave.forEach(f => f()); leave = []; $('toast').classList.remove('on');
  if (location.hash.startsWith('#/google-app/')) { try { return await googleApp(location.hash.split('/')[2]); } catch (x) { history.replaceState(null, '', '/'); toast(x.message); } }
  if (location.hash.startsWith('#/whatsapp-setup/')) { try { return await whatsAppSetup(location.hash.split('/')[2]); } catch (x) { history.replaceState(null, '', '/'); toast(x.message); } }
  if (location.hash.startsWith('#/join/')) { try { return await joinIn(location.hash.split('/')[2]); } catch (x) { history.replaceState(null, '', '/'); toast(x.message); } }
  if (location.hash.split('/')[1] === 'manage') { try { return await management(...location.hash.split('/').slice(2)); } catch (x) { return toast(x.message); } }
  if (!me.account) return door(kept('known') ? 'login' : 'signup');
  const [a, id, tab, room] = location.hash.slice(2).split('/');
  try {
    if (!admin() && a !== 'e') await team(); else if (admin() && !me.account.about.business) await joining(); else if (a in TELL) await settings(a, id); else if (a === 'hire') await hiring(); else if (a === 'e' && id) await employee(id, tab, room); else await team();
    renew();                                     // what it just heard from the server may be that this page is out of date
  } catch (x) { toast(x.message); if (me.account && a) go('/'); }
}
async function start() { me = await api('me'); if (me.account) kept('known', '1'); await route(); }
document.addEventListener('visibilitychange', async () => { if (!document.hidden) try { await api('me'); renew(); } catch { /* the next press tells */ } });       // a tab that was left open
addEventListener('hashchange', () => {             // the employee you press walks from the team page to their own
  const id = location.hash.split('/')[2], tile = id && $('e' + id), leaving = !id && page.querySelector('.side.moving');
  if (tile) { page.querySelector('.moving')?.classList.remove('moving'); tile.classList.add('moving'); }
  if ((tile || leaving) && document.startViewTransition && !matchMedia('(prefers-reduced-motion:reduce)').matches) document.startViewTransition(route); else route();
});
speak(lang);
start().catch(x => toast(x.message));
