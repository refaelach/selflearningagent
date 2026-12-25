'use strict';
// For us, who run this business: the customers, their employees and our WhatsApp numbers. Numbers and states, never what was said.
const TROUBLES = { hire: 'Getting ready didn’t work', answers: 'Answers that failed since yesterday: {n}', google_ended: 'Google has to be connected again', google: 'Google doesn’t work', line: 'The WhatsApp number is disconnected',
  phone: 'WhatsApp messages don’t reach someone', night: 'Last night’s learning failed' };
const LINES = { on: 'Connected', off: 'Disconnected', waiting: 'Waiting for its keys' };
const DID = { password: 'Made a new password link for {whom}', paused: 'Was put on hold', resumed: 'Was turned back on' };
const trouble = w => { const [k, n] = w.split(':'); return t(TROUBLES[k], { n }); };
const dollars = n => '$' + (n < 10 ? n.toFixed(2) : Math.round(n)), ago = s => s ? lately(s) : t('Not yet');
const managing = on => h('nav.rooms', { ariaLabel: t('Customers') }, [['', 'Customers'], ['/numbers', 'WhatsApp numbers']].map(([to, name]) =>
  h('button' + (to === on ? '.on' : ''), { ariaCurrent: to === on ? 'page' : null, onclick: () => go('/manage' + to) }, t(name))));
const manage = (on, ...x) => show(h('.house', {}, h('.top', {}, home(), h('span.end'), other(), out()), managing(on), h('section.users', {}, x.flat(2))));
const fact = (n, name) => h('div', {}, h('b', {}, h('bdi', {}, n)), h('span', {}, name));

async function customers() {
  const all = await api('house'), made = h('div'), f = {}, box = (id, name, a = {}) => f[id] = h('input', { id, required: true, dir: 'auto', placeholder: t(name), ariaLabel: t(name), ...a });
  const real = all.customers.filter(c => !c.test), tests = all.customers.filter(c => c.test), wrong = real.flatMap(c => c.wrong.map(w => ({ ...w, c })));
  const row = c => h('button.customer', { onclick: () => go('/manage/' + c.id) }, h('b', {}, auto(c.company), c.ours && h('small', {}, t('That’s us'))),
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
    h('.facts', {}, fact(real.filter(c => !c.ours).length, t('customers')), fact(real.reduce((n, c) => n + c.week, 0), t('messages this week')), fact(dollars(real.reduce((n, c) => n + c.cost, 0)), t('model cost this month, about'))),
    wrong.length > 0 && [h('h2', {}, t('Needs attention')), wrong.map(w => h('.learned', {}, h('.line', {}, trouble(w.what), h('small', {}, auto(w.employee), ' · ', auto(w.c.company))), h('button.link', { onclick: () => go('/manage/' + w.c.id) }, t('Open'))))],
    h('.customers', {}, real.map(row)), waits,
    h('form.invite', { onsubmit: act(async () => { await open(f.company.value.trim(), f.who.value.trim(), f.mail.value.trim()); Object.values(f).forEach(x => { x.value = ''; }); }) }, h('h2', {}, t('A new customer')),
      box('company', 'Company name', { maxLength: 120 }), box('who', 'Who opens it', { maxLength: 60 }), box('mail', 'Email', { type: 'email', maxLength: 200 }), h('.row', {}, h('button.go', {}, t('Create a link')))), made,
    tests.length > 0 && h('details.tests', {}, h('summary', {}, t('Test companies: {n}', { n: tests.length })), h('.customers', {}, tests.map(row))));
}

async function customer(id) {
  const c = await api('house/' + id), made = h('div');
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
  manage(null, h('h1', {}, auto(c.company)), h('p', {}, c.paused ? t('On hold') : t('Here since {day}', { day: new Date(c.created * 1000).toLocaleDateString(lang, { day: 'numeric', month: 'long' }) })),
    h('h2', {}, t('Employees')), !c.employees.length && h('p', {}, t('Nobody hired yet')),
    c.employees.map(e => h('.worker', {}, h('.pic.c' + e.face, {}, face(e.face)), h('div', {}, h('b', {}, auto(e.name)), h('small', {}, [STATUS[e.status], t('Messages this week: {n}', { n: e.week }), t('This month: {cost}', { cost: dollars(e.cost) }), t('Last message: {when}', { when: ago(e.last) })].filter(Boolean).join(' · ')),
      h('small', {}, 'Google: ', t(e.google === 'on' ? 'connected' : e.google === 'ended' ? 'disconnected' : 'not connected'), ' · WhatsApp: ', e.number ? h('bdi', { dir: 'ltr' }, '+' + e.number) : t('not connected')), e.wrong.map(w => h('small.wrong', {}, trouble(w)))))),
    h('h2', {}, t('People')), c.people.map(p => h('.learned', {}, h('.line', {}, auto(p.name || p.email), h('small', {}, p.name && [h('bdi', {}, p.email), ' · '], t(p.first ? 'Opened the company' : p.role === 'admin' ? 'Admin' : 'User'), ' · ', p.joined ? t('Last here: {when}', { when: ago(p.seen) }) : t('Invitation open'))),
      p.joined && !c.ours && h('button.link', { onclick: reset(p) }, t('New password')))), made,
    c.did.length > 0 && [h('h2', {}, t('What we did here')), c.did.map(d => h('.learned', {}, h('.line', {}, t(DID[d.act], d), h('small', {}, auto(d.who), ' · ', lately(d.at)))))],
    !c.ours && h('.row.hold', {}, h('button.link', { onclick: hold }, t(c.paused ? 'Turn back on' : 'Put on hold'))));
}

async function numbers() {
  const { lines } = await api('house'), made = h('div'), f = {}, box = (id, name, a) => f[id] = h('input', { id, required: true, dir: 'ltr', placeholder: t(name), ariaLabel: t(name), ...a });
  manage('/numbers', h('h1', {}, t('WhatsApp numbers')), h('p', {}, t('Every employee has a number of their own. Whoever connects WhatsApp gets the next free one.')),
    h('.facts', {}, fact(lines.filter(x => !x.eid && x.state !== 'waiting').length, t('free')), fact(lines.filter(x => x.eid).length, t('in use'))),
    lines.map(x => h('.learned', {}, h('.line', {}, h('bdi', { dir: 'ltr' }, '+' + x.number), h('small' + (x.state === 'off' ? '.wrong' : ''), {}, t(LINES[x.state]), x.eid ? [' · ', auto(x.employee), ' · ', auto(x.company)] : x.state !== 'waiting' && [' · ', t('Free')])),
      x.state === 'waiting' && h('button.link', { onclick: act(async () => { if (await sure(t('Remove this number?'), t('Remove'))) { await api('house', { action: 'unline', id: x.id }); await numbers(); } }) }, t('Remove')))),
    h('form.invite', { onsubmit: act(async () => {
      const link = `${location.origin}/#/whatsapp-setup/${(await api('house', { action: 'line', number: f.number.value, url: f.url.value })).word}`;
      await numbers(); document.querySelector('.users').append(h('.made', {}, h('h2', {}, t('One more step: its keys')), h('p', {}, t('Open this page to enter the two keys of the number. It works once, for a week.')), h('.row', {}, h('a.go', { href: link }, t('Enter the keys')), copy(() => link))));
      document.querySelector('.made').scrollIntoView({ block: 'nearest' });
    }) }, h('h2', {}, t('A new number')), box('number', 'Number, with the country code', { type: 'tel' }), box('url', 'Address of the WhatsApp service (https)', { type: 'url' }), h('.row', {}, h('button.go', {}, t('Add')))), made);
}
