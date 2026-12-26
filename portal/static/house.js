'use strict';
// For us, who run this business, with a login of our own: what needs one of us now, the customers, and what each of them costs. Numbers and states, never what was said.
const AREAS = { '': 'Today', '/customers': 'Customers', '/costs': 'Costs', '/numbers': 'WhatsApp numbers', '/us': 'Who gets in' };
// What can be wrong: how it is said, what to do about it, and the page where that is done (the customer's, when there is none here).
const TROUBLES = { hire: ['Getting ready didn’t work', 'Ask them to try again on the employee’s page.'], answers: ['Answers that failed since yesterday: {n}', 'Usually passes by itself. If it goes on, it has to be looked at.'],
  google_ended: ['Google has to be connected again', 'Ask them to press Connect on the Tools page.'], google: ['Google doesn’t work', 'Usually passes by itself. If it goes on, they should connect again.'],
  books_ended: ['iFreelance has to be connected again', 'Ask them to enter the key again on the Tools page.'], line: ['The WhatsApp number is disconnected', 'The phone of this number has to be linked again.', '/numbers'],
  phone: ['WhatsApp messages don’t reach someone', 'Ask them to check the phone on the Users page.'], night: ['Last night’s learning failed', 'It is tried again tonight. Nothing was lost.'],
  unstarted: ['Has no working employee yet', 'Help them finish the first hire.'], quiet: ['Nobody has written for {n} days', 'Worth a call, before they give up on it.'],
  over: ['Heading for ${n} this month, more than they pay', 'See where the cost comes from.', '/costs/'], jump: ['Far more expensive today than usual: ${n}', 'See where the cost comes from.', '/costs/'] };
const LINES = { on: 'Connected', off: 'Disconnected', waiting: 'Waiting for its keys' }, KINDS_OF = { customer: '', ours: 'Ours', test: 'Test' };
const DID = { password: 'Made a new password link for {whom}', paused: 'Was put on hold', resumed: 'Was turned back on' };
const SPENT = { work: 'Conversations and work', learning: 'Learning', server: 'Server and infrastructure' };
const wrongs = w => { const [k, n] = w.split(':'), [what, todo, to] = TROUBLES[k]; return { what: t(what, { n }), todo: t(todo), to }; };
const dollars = n => '$' + n.toLocaleString('en-US', n < 100 ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 });
const cash = n => h('bdi', { dir: 'ltr' }, dollars(n)), ago = s => s ? lately(s) : t('Not yet'), plus = n => (/^\d{8,15}$/.test(n) ? '+' : '') + n;
const wrote = n => t(n === 1 ? 'one message this week' : '{n} messages this week', { n });
const people_of = n => t(n === 1 ? 'one employee' : '{n} employees', { n });
const post = (body, to = '') => api('house' + to, body);
const manage = (on, ...x) => show(h('.desk.set.ours', {}, h('.side', {}, h('.name', {}, t('Management')),
  h('nav', { ariaLabel: t('Management') }, Object.entries(AREAS).map(([to, name]) => h('button' + (to === on ? '.on' : ''), { ariaCurrent: to === on ? 'page' : null, onclick: () => go('/manage' + to) }, t(name)))),
  h('.foot', {}, other(), h('button', { onclick: act(async () => { await post({}, '/logout'); managers('login'); }) }, t('Log out')))), h('.paper', {}, h('.sheet', {}, x))));
const figures = all => h('.facts', {}, all.map(([n, name]) => h('div', {}, h('b', {}, h('bdi', { dir: 'ltr' }, n)), h('span', {}, name))));
const mark = c => h('span.icon.round' + (c.faces?.length ? '.c' + c.faces[0] : ''), { ariaHidden: 'true' }, [...c.company][0]);
const group = (name, ...all) => all.flat().length > 0 && h('section.kit', {}, name && h('h2', {}, t(name)), h('ul', {}, all));
const upTo = (to, name) => h('a.up', { href: '#/manage' + to }, lang === 'he' ? '→ ' : '← ', t(name));

// ---- today: only what one of us has to do something about ----
async function today() {
  const all = await api('house'), some = all.customers.filter(c => c.kind !== 'test'), sum = f => some.reduce((n, c) => n + c[f], 0);
  const week = new Date(Date.now() - 13 * 864e5), days = await api('house/costs?from=' + iso(week));
  const row = (c, w) => { const { what, todo, to } = wrongs(w.what); return h('li', {}, h('a.needs', { href: '#/manage' + (to === '/costs/' ? to + c.id : to || '/' + c.id) }, mark(c),
    h('span.what', {}, h('b', {}, what), h('small', {}, auto(c.company), w.employee && [' · ', auto(w.employee)], ' · ', todo)), h('span.word', {}, t('Take care of it')))); };
  const wrong = some.flatMap(c => c.wrong.map(w => row(c, w))), late = all.waiting.filter(w => w.expires - Date.now() / 1000 < 12 * 86400);
  manage('', h('h1', {}, t('Today')), all.missing && h('p.wrong', {}, t(all.missing)),
    figures([[some.filter(c => !c.paused).length, t('active companies')], [sum('week'), t('messages this week')], [dollars(sum('today')), t('cost today')], [dollars(sum('cost')), t('cost this month')]]),
    group('Needs attention', wrong, late.map(w => h('li', {}, h('a.needs', { href: '#/manage/customers' }, mark(w), h('span.what', {}, h('b', {}, t('Hasn’t opened the link yet')), h('small', {}, auto(w.company), ' · ', auto(w.name), ' · ', t('Remind them, or send a new link.'))), h('span.word', {}, t('Take care of it')))))),
    !wrong.length && !late.length && h('.site.fine', {}, h('b', {}, t('Everything works')), h('p', {}, t('Nothing is waiting for you.'))),
    h('section', {}, h('.titled', {}, h('h2', {}, t('Cost in the last two weeks')), h('button.link', { onclick: () => go('/manage/costs') }, t('All the costs'))), legend(), chart(days)));
}

// ---- customers ----
async function customers() {
  const all = await api('house'), made = h('div');
  const state = c => c.wrong.length ? 'needs' : c.paused || !c.employees ? 'off' : 'on';
  const row = c => h('li', { }, h('a.' + state(c), { href: '#/manage/' + c.id }, mark(c),
    h('span.what', {}, h('b', {}, auto(c.company), KINDS_OF[c.kind] && h('small.you', {}, t(KINDS_OF[c.kind]))), h('small', {}, c.wrong.length ? wrongs(c.wrong[0].what).what : c.paused ? t('On hold') : !c.employees ? t('Nobody hired yet') :
      [people_of(c.employees), wrote(c.week), c.last && t('Last message: {when}', { when: ago(c.last) })].filter(Boolean).join(' · '))),
    h('span.word', {}, cash(c.cost), h('small', {}, t('this month')))));
  const real = all.customers.filter(c => c.kind !== 'test'), tests = all.customers.filter(c => c.kind === 'test'), list = h('div'), of = s => real.filter(c => state(c) === s);
  const draw = (word = '') => { const see = s => of(s).filter(c => c.company.toLowerCase().includes(word.toLowerCase())).map(row); list.replaceChildren(...[group('Needs attention', see('needs')), group('Up and running', see('on')), group('Not working right now', see('off'))].filter(Boolean)); };
  draw();
  const again = w => act(async () => { made.replaceChildren(await opened(w.company, w.name, w.email)); made.scrollIntoView({ block: 'nearest' }); });
  manage('/customers', h('.titled', {}, h('h1', {}, t('Customers')), h('button.go', { onclick: () => go('/manage/new') }, t('A new customer'))),
    real.length > 8 && h('input.find', { type: 'search', dir: 'auto', placeholder: t('Find a company'), ariaLabel: t('Find a company'), oninput: ev => draw(ev.target.value.trim()) }), list,
    all.waiting.length > 0 && h('section.part', {}, h('h2', {}, t('Hasn’t opened the link yet')), all.waiting.map(w => h('.learned', {}, h('.line', {}, auto(w.company), h('small', {}, auto(w.name), ' · ', h('bdi', {}, w.email))),
      h('button.link', { onclick: again(w) }, t('New link')), h('button.link', { onclick: act(async () => { if (await sure(t('End the link of {company}?', w), t('End it'))) { await post({ action: 'close', id: w.id }); await route(); } }) }, t('End it'))))), made,
    tests.length > 0 && h('details.tests', {}, h('summary', {}, t('Test companies: {n}', { n: tests.length })), group('', tests.map(row))));
}
const opened = async (company, name, email) => { const link = `${location.origin}/#/join/${(await post({ action: 'open', company, name, email })).word}`;
  return sendLink(name, link, t('Hi {name}, this is your link to {company}’s AI team. It works once, for two weeks:', { name, company }) + '\n' + link); };
function opening() {
  const box = (id, name, a) => h('input', { id, required: true, dir: 'auto', ...a }), f = [box('company', '', { maxLength: 120 }), box('who', '', { maxLength: 60 }), box('mail', '', { type: 'email', maxLength: 200 })], names = ['Company name', 'Who opens it', 'Email'];
  const form = h('form.invite', { onsubmit: act(async () => { form.replaceWith(await opened(...f.map(x => x.value.trim()))); }) }, f.map((x, n) => h('label', {}, t(names[n]), x)), h('.row', {}, h('button.go', {}, t('Create a link'))));
  manage('/customers', upTo('/customers', 'Customers'), h('h1', {}, t('A new customer')), h('p.soft', {}, t('You get a link to send them. They choose a password, and hire their first employee.')), form); f[0].focus();
}

async function customer(id) {
  const c = await api('house/customer/' + id), made = h('div'), now = await api('house/costs?customer=' + id + '&from=' + iso(new Date()).slice(0, 8) + '01');
  const STATUS = { writing: t('Getting ready'), review: t('Waiting to start'), failed: t('Getting ready didn’t work'), paused: t('On hold'), working: '' };
  const reset = p => act(async () => {
    if (!await sure(t('A new password for {name}? The link works once, for two days. When it is used, they are logged out everywhere else.', { name: p.name || p.email }), t('Create a link'))) return;
    const link = `${location.origin}/#/join/${(await post({ action: 'password', id: p.id })).word}`;
    made.replaceChildren(sendLink(p.name || p.email, link, t('This is your link for a new password. It works once, for two days:') + '\n' + link)); made.scrollIntoView({ block: 'nearest' });
  });
  const hold = act(async () => {
    if (!await sure(t(c.paused ? 'Turn {company} back on? The employees go back to work right away.' : 'Put {company} on hold? Its employees stop answering and working. Nothing is deleted.', c), t(c.paused ? 'Turn back on' : 'Put on hold'))) return;
    await post({ action: 'pause', id, on: !c.paused }); await route();
  });
  const wrong = [...c.notes.map(w => [w]), ...c.employees.flatMap(e => e.wrong.map(w => [w, e.name]))], price = +c.price, left = price - c.ahead;
  const box = h('input', { dir: 'auto', required: true, autocomplete: 'off', placeholder: c.company, ariaLabel: t('Company name') });
  const end = h('form.end-it', { hidden: true, onsubmit: act(async () => { await post({ action: 'delete', id, name: box.value }); toast(t('{company} was deleted.', c)); go('/manage/customers'); }) },
    h('p', {}, t('Everything goes: the employees, the conversations, the files, what they learned and every connection. There is no way back. Only what it cost stays in Costs.')), h('label', {}, t('To delete, write the name of the company: {company}', c), box),
    h('.row', {}, h('button.go', {}, t('Delete for good')), h('button.link', { type: 'button', onclick: () => { end.hidden = true; } }, t('Cancel'))));
  manage('/customers', upTo('/customers', 'Customers'), h('h1', {}, auto(c.company)), h('p.soft', {}, [KINDS_OF[c.kind] && t(KINDS_OF[c.kind]), c.paused && t('On hold'), t('Here since {day}', { day: new Date(c.created * 1000).toLocaleDateString(lang, { day: 'numeric', month: 'long' }) }), c.last && t('Last message: {when}', { when: ago(c.last) })].filter(Boolean).join(' · ')),
    wrong.length > 0 && h('.site.todo', {}, h('b', {}, t('Needs attention')), wrong.map(([w, name]) => { const x = wrongs(w); return h('p', {}, h('span', {}, x.what, name && [' · ', auto(name)]), h('small', {}, x.todo)); })),
    h('section.part', {}, h('.titled', {}, h('h2', {}, t('What it costs us')), h('button.link', { onclick: () => go('/manage/costs/' + id) }, t('Every day and month'))),
      figures([[dollars(c.cost), t('this month so far')], [dollars(c.ahead), t('by the end of the month, about')], ...price ? [[(left < 0 ? '−' : '') + dollars(Math.abs(left)), t(left < 0 ? 'loss this month, about' : 'left over this month, about')]] : []]),
      whom(now), thing(t('What they pay a month'), price ? dollars(price) : '', x => post({ action: 'price', id, price: x }), [{ value: c.price, dir: 'ltr', inputMode: 'decimal', maxLength: 12, placeholder: '$' }], t('Without VAT, in dollars'))),
    h('section.part', {}, h('h2', {}, t('Employees')), !c.employees.length && h('p.soft', {}, t('Nobody hired yet')),
      c.employees.map(e => h('.worker', {}, h('.pic.c' + e.face, {}, face(e.face)), h('div', {}, h('b', {}, auto(e.name)), h('small', {}, [STATUS[e.status], wrote(e.week), t('Last message: {when}', { when: ago(e.last) })].filter(Boolean).join(' · ')),
        h('small', {}, 'Google: ', t(e.google === 'on' ? 'connected' : e.google === 'ended' ? 'disconnected' : 'not connected'), ' · WhatsApp: ', e.number ? h('bdi', { dir: 'ltr' }, plus(e.number)) : t('not connected')))))),
    h('section.part', {}, h('h2', {}, t('People')), c.people.map(p => h('.learned', {}, h('.line', {}, auto(p.name || p.email), h('small', {}, p.name && [h('bdi', {}, p.email), ' · '], t(p.first ? 'Opened the company' : p.role === 'admin' ? 'Admin' : 'User'), ' · ', p.joined ? t('Last here: {when}', { when: ago(p.seen) }) : t('Invitation open'))),
      p.joined && h('button.link', { onclick: reset(p) }, t('New password')))), made),
    c.did.length > 0 && h('section.part', {}, h('h2', {}, t('What we did here')), c.did.map(d => h('.learned', {}, h('.line', {}, t(DID[d.act], d), h('small', {}, auto(d.who), ' · ', lately(d.at)))))),
    h('section.part', {}, h('h2', {}, t('Manage')), c.kind !== 'test' && choice(t('This company is'), 'kind', { customer: t('A customer'), ours: t('Ours') }, c.kind, act(async to => { await post({ action: 'ours', id, on: to === 'ours' }); await route(); })),
      h('.thing', {}, h('span.label', {}, t(c.paused ? 'On hold' : 'Hold')), h('span.value.soft', {}, t(c.paused ? 'Nobody answers there now.' : 'Nobody answers, and nothing is deleted.')), h('button.link', { onclick: hold }, t(c.paused ? 'Turn back on' : 'Put on hold'))),
      h('.thing', {}, h('span.label', {}, t('Deleting')), h('span.value.soft', {}, t('The whole company, for good.')), h('button.link', { onclick: () => { end.hidden = false; box.focus(); end.scrollIntoView({ block: 'nearest' }); } }, t('Delete the company'))), end));
}

// ---- costs: from a day until today, by day, month or year, for everyone or for one customer ----
const iso = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const asked = { from: '', by: 'day' };
const named = (at, long) => { const [y, m, d] = at.split('-').map(Number); return at.length === 4 ? at : new Date(y, m - 1, d || 1).toLocaleDateString(lang, d ? long ? { weekday: 'long', day: 'numeric', month: 'long' } : { day: 'numeric', month: 'numeric' } : long ? { month: 'long', year: 'numeric' } : { month: 'short' }); };
const legend = sums => h('.legend', {}, Object.entries(SPENT).map(([k, name]) => h('div', {}, h('i.s-' + k), h('span', {}, t(name)), sums && h('b', {}, cash(sums[k])))));
function chart({ times }) {                      // time always runs from left to right; the numbers are also in the table under it
  const top = Math.max(...times.map(x => x.total), .01), step = [1, 2, 2.5, 5, 10].map(x => x * 10 ** Math.floor(Math.log10(top / 2))).find(x => top / x <= 3) || top, high = Math.ceil(top / step) * step;
  const tip = h('.tip', { hidden: true }), cols = h('.cols', { tabIndex: 0, role: 'img', ariaLabel: t('Cost over time. All the numbers are in the table below.') }); let at = -1;
  const see = n => { at = n; [...cols.children].forEach((c, i) => c.classList.toggle('on', i === n)); tip.hidden = n < 0; if (n < 0) return; const x = times[n], c = cols.children[n];
    tip.replaceChildren(h('b', {}, cash(x.total)), h('span', {}, named(x.at, true)), ...Object.entries(SPENT).map(([k, name]) => h('div', {}, h('i.s-' + k), h('b', {}, cash(x[k])), h('span', {}, t(name))))); tip.dir = lang === 'he' ? 'rtl' : 'ltr';
    const place = c.getBoundingClientRect(), box = plot.getBoundingClientRect(); tip.style.left = Math.max(0, Math.min(place.x - box.x + place.width / 2 - tip.offsetWidth / 2, box.width - tip.offsetWidth)) + 'px'; };
  cols.append(...times.map((x, n) => h('.col', { onpointerenter: () => see(n), onclick: () => see(n) }, h('div', { style: `height:${x.total / high * 100}%` }, ['server', 'learning', 'work'].filter(k => x[k] > 0).map(k => h('i.s-' + k, { style: `flex-grow:${x[k]}` }))))));
  cols.addEventListener('pointerleave', () => see(-1)); cols.addEventListener('blur', () => see(-1)); cols.addEventListener('focus', () => { if (at < 0) see(times.length - 1); });
  cols.addEventListener('keydown', ev => { const by = { ArrowLeft: -1, ArrowRight: 1 }[ev.key]; if (by) { ev.preventDefault(); see(Math.max(0, Math.min(times.length - 1, at + by))); } });
  const every = Math.ceil(times.length / (innerWidth < 700 ? 5 : 8)), lines = Array.from({ length: Math.round(high / step) + 1 }, (_, i) => i * step);
  const plot = h('.plot', { dir: 'ltr' }, h('.lines', { ariaHidden: 'true' }, lines.map(v => h('div', { style: `bottom:${v / high * 100}%` }, h('span', {}, '$' + (step < 1 ? v.toFixed(step < .1 ? 2 : 1) : v.toLocaleString('en-US')))))), cols, tip);
  return h('.chart', {}, plot, h('.under', { dir: 'ltr', ariaHidden: 'true' }, times.map((x, n) => h('span', {}, (times.length - 1 - n) % every === 0 && h('bdi', {}, named(x.at))))));
}
const cells = p => [...Object.keys(SPENT).map(k => h('td', {}, cash(p[k]))), h('td.sum', {}, cash(p.total))], heads = first => h('thead', {}, h('tr', {}, [first, 'Work', 'Learning', 'Server', 'Total'].map(x => h('th', { scope: 'col' }, t(x)))));
const nameless = e => e.name || t(e.id ? 'An employee' : 'The company itself');
// Each company, and under it who works there.
function whom(r, link) {
  const tests = r.companies.filter(c => c.kind === 'test'), some = r.companies.filter(c => c.kind !== 'test'), many = Object.fromEntries([...Object.keys(SPENT), 'total'].map(k => [k, tests.reduce((n, c) => n + c[k], 0)]));
  const staff = c => c.employees.map(e => h('tr.of', {}, h('th', { scope: 'row' }, auto(nameless(e)), e.gone && c.gone !== true && h('small', {}, t('Let go'))), cells(e)));
  return r.companies.length > 0 && h('.wide', {}, h('table.sums', {}, heads(link ? 'Customer' : 'Employee'), h('tbody', {},
    some.map(c => [link && h('tr', {}, h('th', { scope: 'row' }, c.gone || !c.id ? auto(c.name || t('Nobody was employed')) : h('a', { href: '#/manage/costs/' + c.id }, auto(c.name)), c.gone && h('small', {}, t('Deleted')), !c.gone && KINDS_OF[c.kind] && h('small', {}, t(KINDS_OF[c.kind]))), cells(c)), c.id && staff(c)]),
    link && tests.length > 0 && h('tr', {}, h('th', { scope: 'row' }, t('Our tests')), cells(many)),
    !link && h('tr.all', {}, h('th', { scope: 'row' }, t('Total')), cells(r.total))), link && h('tfoot', {}, h('tr', {}, h('th', { scope: 'row' }, t('Total')), cells(r.total)))));
}
async function costs(id = '') {
  const r = await api(`house/costs?from=${asked.from}&by=${asked.by}&customer=${id}`), all = (await api('house')).customers.filter(c => c.kind !== 'test'), who = all.find(c => c.id === id);
  const set = x => { Object.assign(asked, x); costs(id).catch(e => toast(e.message)); }, now = new Date(), day = iso(now), since = { 'Last 7 days': iso(new Date(now - 6 * 864e5)), 'This month': day.slice(0, 8) + '01', 'This year': day.slice(0, 5) + '01-01', 'From the beginning': r.first };
  const from = h('input', { type: 'date', min: r.first, max: day, value: r.from, ariaLabel: t('From the day'), onchange: () => { if (from.value) set({ from: from.value }); } });
  manage('/costs', h('h1', {}, t('Costs')),
    h('.asks', {}, h('label', {}, t('From the day'), h('span', {}, from, h('b', {}, t('until today')))),
      h('label', {}, t('Whose'), h('select', { onchange: ev => go('/manage/costs' + (ev.target.value && '/' + ev.target.value)) }, h('option', { value: '' }, t('All the customers')), all.map(c => h('option', { value: c.id, selected: c.id === id }, c.company)))),
      h('.pair', { role: 'radiogroup', ariaLabel: t('Show by') }, Object.entries({ day: 'By day', month: 'By month', year: 'By year' }).map(([k, x]) => h('label', {}, h('input', { type: 'radio', name: 'by', checked: k === asked.by, onchange: () => set({ by: k }) }), h('span', {}, t(x)))))),
    h('.quick', {}, Object.entries(since).map(([name, d]) => h('button' + (d === r.from || d < r.first && r.from === r.first && name === 'From the beginning' ? '.on' : ''), { onclick: () => set({ from: d }) }, t(name)))),
    h('.big', {}, cash(r.total.total), h('small', {}, who ? auto(who.company) : t('All the customers'), ' · ', t('from {day} until today', { day: named(r.from, true) }))), legend(r.total), chart(r),
    h('section.part', {}, h('h2', {}, t(id ? 'By employee' : 'By customer and employee')), whom(r, !id)),
    h('details.how.explain', {}, h('summary.line', {}, t({ day: 'Every day in a table', month: 'Every month in a table', year: 'Every year in a table' }[asked.by])), h('.wide', {}, h('table.sums', {}, heads('When'), h('tbody', {}, [...r.times].reverse().map(x => h('tr', {}, h('th', { scope: 'row' }, named(x.at, true)), cells(x))))))),
    !id && paying(r), h('details.how.explain', {}, h('summary.line', {}, t('How is it counted?')), h('ul', {}, ['Conversations and work: every answer, email, task and voice message, by what the model really used.', 'Learning: the nights, writing skills, hiring, and reading the website.',
      'Server and infrastructure: shared equally by all the employees who worked on that day. Test companies don’t pay for it.', 'All at Amazon’s list prices, before credits and discounts. What was spent on a company that was deleted stays here.', 'Searching the internet is not here: Amazon gives 5,000 free searches a month.'].map(x => h('li', {}, t(x))))));
}
function paying(r) {                             // what the infrastructure is made of. Something that others run for us is added by hand
  const f = [h('input', { required: true, dir: 'auto', maxLength: 60, placeholder: t('For example, the WhatsApp service') }), h('input', { required: true, dir: 'ltr', inputMode: 'decimal', maxLength: 12, placeholder: '$' }), h('input', { required: true, type: 'date', min: r.first, max: iso(new Date()), value: iso(new Date()) })];
  const form = h('form.invite', { hidden: true, onsubmit: act(async () => { await post({ action: 'bill', name: f[0].value, monthly: f[1].value, since: f[2].value }); await costs(); toast(t('Saved')); }) }, ['What is it?', 'Dollars a month', 'Since'].map((x, n) => h('label', {}, t(x), f[n])), h('.row', {}, h('button.go.small', {}, t('Save'))));
  return h('section.part', {}, h('.titled', {}, h('h2', {}, t('What the infrastructure is made of')), h('button.link', { onclick: () => { form.hidden = !form.hidden; if (!form.hidden) f[0].focus(); } }, t('Add a cost'))), form,
    r.bills.map(b => h('.thing', {}, h('span.label', {}, auto(t(b.name))), h('span.value', {}, cash(b.monthly), ' ', t('a month'), h('small', {}, ' · ', t(b.until ? '{from} to {to}' : 'since {from}', { from: named(b.since), to: b.until && named(b.until) }))),
      !b.until && h('button.link', { onclick: act(async () => { if (await sure(t('Stop counting {name} from today? What was counted until now stays.', { name: t(b.name) }), t('Stop'))) { await post({ action: 'unbill', id: b.id }); await costs(); } }) }, t('Stop')))));
}

async function numbers() {
  const { lines } = await api('house'), made = h('div'), f = {}, box = (id, name, a) => f[id] = h('input', { id, required: true, dir: 'ltr', placeholder: t(name), ariaLabel: t(name), ...a });
  manage('/numbers', h('h1', {}, t('WhatsApp numbers')), h('p.soft', {}, t('Every employee has a number of their own. Whoever connects WhatsApp gets the next free one.')),
    figures([[lines.filter(x => x.eid).length, t('in use')], [lines.filter(x => !x.eid && !x.kept && x.state !== 'waiting').length, t('free')]]),
    h('section.part', {}, lines.map(x => h('.learned', {}, h('.line', {}, h('bdi', { dir: 'ltr' }, plus(x.number)), h('small' + (x.state === 'off' ? '.wrong' : ''), {}, t(LINES[x.state]), x.eid ? [' · ', auto(x.employee), ' · ', auto(x.company)] : x.state !== 'waiting' && [' · ', x.kept ? t('Kept for {company}', { company: x.kept }) : t('Free')])),
      x.state === 'waiting' && h('button.link', { onclick: act(async () => { if (await sure(t('Remove this number?'), t('Remove'))) { await api('house', { action: 'unline', id: x.id }); await numbers(); } }) }, t('Remove'))))),
    h('form.invite', { onsubmit: act(async () => {
      const link = `${location.origin}/#/whatsapp-setup/${(await api('house', { action: 'line', number: f.number.value, url: f.url.value })).word}`;
      await numbers(); document.querySelector('.sheet').append(h('.made', {}, h('h2', {}, t('One more step: its keys')), h('p', {}, t('Open this page to enter the two keys of the number. It works once, for a week.')), h('.row', {}, h('a.go', { href: link }, t('Enter the keys')), copy(() => link))));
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
  manage('/us', h('h1', {}, t('Who gets in')), h('p.soft', {}, t('Only us. Logins to companies on the site don’t work here.')), h('section.part', {}, list),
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
const HOUSE = { customers, costs, numbers, us, new: opening };
async function management(a, b) {
  if (a !== 'join') return a ? Object.hasOwn(HOUSE, a) ? HOUSE[a](b) : customer(a) : today();
  try { managers('join', await api('house/join', { word: b }), b); } catch (x) { history.replaceState(null, '', '/#/manage'); managers('login'); throw x; }
}
