'use strict';
// For us, who run this business, with a login of our own: the customers, their employees and our WhatsApp numbers. Numbers and states, never what was said.
const TROUBLES = { hire: 'Getting ready didn’t work', answers: 'Answers that failed since yesterday: {n}', google_ended: 'Google has to be connected again', google: 'Google doesn’t work', books_ended: 'iFreelance has to be connected again', line: 'The WhatsApp number is disconnected',
  phone: 'WhatsApp messages don’t reach someone', night: 'Last night’s learning failed' };
const LINES = { on: 'Connected', off: 'Disconnected', waiting: 'Waiting for its keys' };
const DID = { password: 'Made a new password link for {whom}', paused: 'Was put on hold', resumed: 'Was turned back on' };
const trouble = w => { const [k, n] = w.split(':'); return t(TROUBLES[k], { n }); };
const dollars = n => '$' + (n < 10 ? n.toFixed(2) : Math.round(n)), ago = s => s ? lately(s) : t('Not yet');
const managing = on => h('nav.rooms', { ariaLabel: t('Customers') }, [['', 'Customers'], ['/numbers', 'WhatsApp numbers'], ['/us', 'Who gets in']].map(([to, name]) =>
  h('button' + (to === on ? '.on' : ''), { ariaCurrent: to === on ? 'page' : null, onclick: () => go('/manage' + to) }, t(name))));
const manage = (on, ...x) => show(h('.house', {}, h('.top', {}, h('b', {}, t('Management')), h('span.end'), other(), h('button', { onclick: act(async () => { await api('house/logout', {}); managers('login'); }) }, t('Log out'))), managing(on), h('section.users', {}, x.flat(2))));
const fact = (n, name) => h('div', {}, h('b', {}, h('bdi', {}, n)), h('span', {}, name));

async function customers() {
  const all = await api('house'), made = h('div'), f = {}, box = (id, name, a = {}) => f[id] = h('input', { id, required: true, dir: 'auto', placeholder: t(name), ariaLabel: t(name), ...a });
  const real = all.customers.filter(c => !c.test), tests = all.customers.filter(c => c.test), wrong = all.customers.flatMap(c => c.wrong.map(w => ({ ...w, c })));
  const row = c => h('button.customer', { onclick: () => go('/manage/' + c.id) }, h('b', {}, auto(c.company)),
    h('small', {}, !c.employees ? t('Nobody hired yet') : [c.paused && t('On hold'), t('Employees: {n}', { n: c.employees }), t('Messages this week: {n}', { n: c.week }), t('This month: {cost}', { cost: dollars(c.cost) })].filter(Boolean).join(' · ')),
    h('time', {}, c.last ? lately(c.last) : ''), c.wrong.length > 0 && h('i', { role: 'img', ariaLabel: t('Needs attention') }));
  const open = async (company, name, email) => {
    const link = `${location.origin}/#/join/${(await api('house', { action: 'open', company, name, email })).word}`;
    made.replaceChildren(sendLink(name, link, t('Hi {name}, this is your link to {company}’s AI team. It works once, for two weeks:', { name, company }) + '\n' + link)); await draw(); made.scrollIntoView({ block: 'nearest' });
  };
  const waits = h('div'), draw = async (now) => waits.replaceChildren(...(now || (await api('house')).waiting).map(w => h('.learned', {}, h('.line', {}, auto(w.company), h('small', {}, auto(w.name), ' · ', h('bdi', {}, w.email), ' · ', t('Hasn’t opened the link yet'))),
    h('button.link', { onclick: act(() => open(w.company, w.name, w.email)) }, t('New link')), h('button.link', { onclick: act(async () => { if (await sure(t('End the link of {company}?', w), t('End it'))) { await api('house', { action: 'close', id: w.id }); made.replaceChildren(); await draw(); } }) }, t('End it')))));
  draw(all.waiting);
  manage('', h('h1', {}, t('Customers')), all.missing && h('p', {}, t(all.missing)),
    h('.facts', {}, fact(real.length, t('customers')), fact(real.reduce((n, c) => n + c.week, 0), t('messages this week')), fact(dollars(real.reduce((n, c) => n + c.cost, 0)), t('model cost this month, about'))),
    wrong.length > 0 && [h('h2', {}, t('Needs attention')), wrong.map(w => h('.learned', {}, h('.line', {}, trouble(w.what), h('small', {}, auto(w.employee), ' · ', auto(w.c.company))), h('button.link', { onclick: () => go('/manage/' + w.c.id) }, t('Open'))))],
    h('.customers', {}, real.map(row)), waits,
    h('form.invite', { onsubmit: act(async () => { await open(f.company.value.trim(), f.who.value.trim(), f.mail.value.trim()); Object.values(f).forEach(x => { x.value = ''; }); }) }, h('h2', {}, t('A new customer')),
      box('company', 'Company name', { maxLength: 120 }), box('who', 'Who opens it', { maxLength: 60 }), box('mail', 'Email', { type: 'email', maxLength: 200 }), h('.row', {}, h('button.go', {}, t('Create a link')))), made,
    tests.length > 0 && h('details.tests', {}, h('summary', {}, t('Test companies: {n}', { n: tests.length })), h('.customers', {}, tests.map(row))));
}

async function customer(id) {
  const c = await api('house/customer/' + id), made = h('div');
  const STATUS = { writing: t('Getting ready'), review: t('Waiting to start'), failed: t('Getting ready didn’t work'), paused: t('On hold'), working: '' };
  const reset = p => act(async () => {
    if (!await sure(t('A new password for {name}? The link works once, for two days. When it is used, they are logged out everywhere else.', { name: p.name || p.email }), t('Create a link'))) return;
    const link = `${location.origin}/#/join/${(await api('house', { action: 'password', id: p.id })).word}`;
    made.replaceChildren(sendLink(p.name || p.email, link, t('This is your link for a new password. It works once, for two days:') + '\n' + link)); made.scrollIntoView({ block: 'nearest' });
  });
  const hold = act(async () => {
    if (!await sure(t(c.paused ? 'Turn {company} back on? The employees go back to work right away.' : 'Put {company} on hold? Its employees stop answering and working. Nothing is deleted.', c), t(c.paused ? 'Turn back on' : 'Put on hold'))) return;
    await api('house', { action: 'pause', id, on: !c.paused }); await customer(id);
  });
  manage(null, h('h1', {}, auto(c.company)), h('p', {}, c.test && t('A test company') + ' · ', c.paused ? t('On hold') : t('Here since {day}', { day: new Date(c.created * 1000).toLocaleDateString(lang, { day: 'numeric', month: 'long' }) })),
    h('h2', {}, t('Employees')), !c.employees.length && h('p', {}, t('Nobody hired yet')),
    c.employees.map(e => h('.worker', {}, h('.pic.c' + e.face, {}, face(e.face)), h('div', {}, h('b', {}, auto(e.name)), h('small', {}, [STATUS[e.status], t('Messages this week: {n}', { n: e.week }), t('This month: {cost}', { cost: dollars(e.cost) }), t('Last message: {when}', { when: ago(e.last) })].filter(Boolean).join(' · ')),
      h('small', {}, 'Google: ', t(e.google === 'on' ? 'connected' : e.google === 'ended' ? 'disconnected' : 'not connected'), ' · WhatsApp: ', e.number ? h('bdi', { dir: 'ltr' }, (/^\d{8,15}$/.test(e.number) ? '+' : '') + e.number) : t('not connected')), e.wrong.map(w => h('small.wrong', {}, trouble(w)))))),
    h('h2', {}, t('People')), c.people.map(p => h('.learned', {}, h('.line', {}, auto(p.name || p.email), h('small', {}, p.name && [h('bdi', {}, p.email), ' · '], t(p.first ? 'Opened the company' : p.role === 'admin' ? 'Admin' : 'User'), ' · ', p.joined ? t('Last here: {when}', { when: ago(p.seen) }) : t('Invitation open'))),
      p.joined && h('button.link', { onclick: reset(p) }, t('New password')))), made,
    c.did.length > 0 && [h('h2', {}, t('What we did here')), c.did.map(d => h('.learned', {}, h('.line', {}, t(DID[d.act], d), h('small', {}, auto(d.who), ' · ', lately(d.at)))))],
    h('.row.hold', {}, h('button.link', { onclick: hold }, t(c.paused ? 'Turn back on' : 'Put on hold')),
      h('button.link', { onclick: act(async () => { await api('house', { action: 'test', id, on: !c.test }); await customer(id); }) }, t(c.test ? 'This is a customer' : 'This is a test company'))));
}

async function numbers() {
  const { lines } = await api('house'), made = h('div'), f = {}, box = (id, name, a) => f[id] = h('input', { id, required: true, dir: 'ltr', placeholder: t(name), ariaLabel: t(name), ...a });
  manage('/numbers', h('h1', {}, t('WhatsApp numbers')), h('p', {}, t('Every employee has a number of their own. Whoever connects WhatsApp gets the next free one.')),
    h('.facts', {}, fact(lines.filter(x => !x.eid && !x.kept && x.state !== 'waiting').length, t('free')), fact(lines.filter(x => x.eid).length, t('in use'))),
    lines.map(x => h('.learned', {}, h('.line', {}, h('bdi', { dir: 'ltr' }, (/^\d{8,15}$/.test(x.number) ? '+' : '') + x.number), h('small' + (x.state === 'off' ? '.wrong' : ''), {}, t(LINES[x.state]), x.eid ? [' · ', auto(x.employee), ' · ', auto(x.company)] : x.state !== 'waiting' && [' · ', x.kept ? t('Kept for {company}', { company: x.kept }) : t('Free')])),
      x.state === 'waiting' && h('button.link', { onclick: act(async () => { if (await sure(t('Remove this number?'), t('Remove'))) { await api('house', { action: 'unline', id: x.id }); await numbers(); } }) }, t('Remove')))),
    h('form.invite', { onsubmit: act(async () => {
      const link = `${location.origin}/#/whatsapp-setup/${(await api('house', { action: 'line', number: f.number.value, url: f.url.value })).word}`;
      await numbers(); document.querySelector('.users').append(h('.made', {}, h('h2', {}, t('One more step: its keys')), h('p', {}, t('Open this page to enter the two keys of the number. It works once, for a week.')), h('.row', {}, h('a.go', { href: link }, t('Enter the keys')), copy(() => link))));
      document.querySelector('.made').scrollIntoView({ block: 'nearest' });
    }) }, h('h2', {}, t('A new number')), box('number', 'Number, with the country code', { type: 'tel' }), box('url', 'Address of the WhatsApp service (https)', { type: 'url' }), h('.row', {}, h('button.go', {}, t('Add')))), made);
}

// Who of us gets in here. No company on the site can.
async function us() {
  const made = h('div'), list = h('div'), name = h('input', { id: 'who', dir: 'auto', required: true, maxLength: 60, placeholder: t('Name'), ariaLabel: t('Name') }), mail = h('input', { id: 'mail', type: 'email', dir: 'auto', required: true, maxLength: 200, placeholder: t('Email'), ariaLabel: t('Email') });
  const invite = async (n, email) => {
    const link = `${location.origin}/#/manage/join/${(await api('house', { action: 'owner', name: n, email })).word}`;
    made.replaceChildren(sendLink(n, link, t('Hi {name}, this is your link to our management page. It works once, for a week:', { name: n }) + '\n' + link)); await draw(); made.scrollIntoView({ block: 'nearest' });
  };
  const draw = async () => {
    const all = await api('house/us'), mails = all.people.map(p => p.email);
    list.replaceChildren(...all.people.map(p => h('.learned', {}, h('.line', {}, auto(p.name), h('small', {}, h('bdi', {}, p.email), p.me && ' · ' + t('This is you'))), h('button.link', { onclick: act(() => invite(p.name, p.email)) }, t('New password')),
      !p.me && h('button.link', { onclick: act(async () => { if (await sure(t('Remove {name}? They will be logged out right away.', p), t('Remove'))) { await api('house', { action: 'part', id: p.id }); await draw(); } }) }, t('Remove')))),
      ...all.waiting.filter(w => !mails.includes(w.email)).map(w => h('.learned', {}, h('.line', {}, auto(w.name), h('small', {}, h('bdi', {}, w.email), ' · ', t('Hasn’t opened the link yet'))),
        h('button.link', { onclick: act(() => invite(w.name, w.email)) }, t('New link')), h('button.link', { onclick: act(async () => { await api('house', { action: 'close', id: w.id }); made.replaceChildren(); await draw(); }) }, t('End it')))));
  };
  await draw();
  manage('/us', h('h1', {}, t('Who gets in')), h('p', {}, t('Only us. Logins to companies on the site don’t work here.')), list,
    h('form.invite', { onsubmit: act(async () => { await invite(name.value.trim(), mail.value.trim()); name.value = mail.value = ''; }) }, h('h2', {}, t('One more of us')), name, mail, h('.row', {}, h('button.go', {}, t('Create a link')))), made);
}
// The door of this page: a login, or the link that makes one.
function managers(mode, i = {}, word) {
  const mail = h('input', { id: 'email', type: 'email', required: true, dir: 'auto', autocomplete: 'username', value: i.email || '', readOnly: mode === 'join' }),
    box = h('input', { id: 'password', type: 'password', required: true, minLength: mode === 'join' ? 10 : 0, dir: 'auto', autocomplete: mode === 'join' ? 'new-password' : 'current-password' });
  show(h('.house', {}, h('.top', {}, h('b', {}, t('Management')), h('span.end'), other()), h('section.users.door', {}, h('h1', {}, mode === 'join' ? t('Hi {name}', i) : t('Management')), h('p', {}, t(mode === 'join' ? 'Choose a password for the management page. At least 10 characters.' : 'Only for us. It is not the login of a company.')),
    h('form', { onsubmit: act(async () => { await api('house/' + mode, mode === 'join' ? { word, password: box.value } : { email: mail.value, password: box.value }); history.replaceState(null, '', '/#/manage' + (mode === 'join' ? '' : location.hash.slice(8))); await route(); }) },
      h('label', {}, t('Email'), mail), h('label', {}, t('Password'), box), h('.row', {}, h('button.go', {}, t(mode === 'join' ? 'Join' : 'Log in')))))));
}
async function management(a, b) {
  if (a !== 'join') return a === 'numbers' ? numbers() : a === 'us' ? us() : a ? customer(a) : customers();
  try { managers('join', await api('house/join', { word: b }), b); } catch (x) { history.replaceState(null, '', '/#/manage'); managers('login'); throw x; }
}
