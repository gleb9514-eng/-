const root = document.querySelector('#root'), modal = document.querySelector('dialog'), toast = document.querySelector('#toast')
const paths = {
  home: 'M3 10L12 3 21 10V21H15V14H9V21H3Z', logo: 'M2 11L12 3 22 11M5 10V21H19V10M9 14L11 16 15 12',
  orders: 'M5 5H19V22H5ZM9 3H15V7H9ZM9 12H15M9 16H13',
  plus: 'M12 4V20M4 12H20', out: 'M11 4H4V20H11M9 12H22M17 7L22 12 17 17',
  help: 'M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M9 9C9 5 16 5 15 9C15 11 12 11 12 14M12 17V17.2',
  next: 'M9 6L15 12 9 18', 1: 'M12 2C10 6 4 11 5 15A7 7 0 0 0 19 15C20 11 14 6 12 2ZM9 15Q9 17 11 18',
  2: 'M14 2L4 14H11L10 22 20 9H13Z', 3: 'M21 5L17 9 14 6 18 2Q10 1 10 10L3 17Q1 23 7 21L14 14Q23 14 21 5Z',
  4: 'M2 4H5L8 16H19L22 8H7M10 20H10.2M18 20H18.2', shield: 'M12 2L21 6Q21 19 12 22Q3 19 3 6ZM8 12L11 15 16 10',
  people: 'M16 7A4 4 0 1 1 8 7A4 4 0 1 1 16 7M4 21C4 11 20 11 20 21', close: 'M5 5L19 19M19 5L5 19'
}
const icon = k => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`
const mark = k => `<span class="mark m${k}">${icon(k)}</span>`
const logo = `<div class="logo">${icon('logo')}БытСервис</div>`
const roles = { client: 'Клиент', master: 'Мастер', relative: 'Родственник', admin: 'Администратор' }
const cats = ['Все услуги', 'Сантехника', 'Электрика', 'Помощь по дому', 'Доставка']
const statuses = { new: 'Ищем мастера', accepted: 'В работе', invoiced: 'Счёт выставлен', paid: 'Оплачено', pending: 'На согласовании', approved: 'Согласовано', rejected: 'Отклонено' }
const h = x => String(x ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
const money = x => Number(x).toLocaleString('ru-RU') + ' ₽'
const date = x => new Date(x.replace(' ', 'T')).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const btn = (name, action, cls = 'btn') => `<button type="button" class="${cls}" onclick="${action}">${name}</button>`
const line = (name, extra = '') => `<div class="line"><h2>${name}</h2>${extra}</div>`
const input = (label, name, val = '', type = 'text', opts = '') => `<label>${label}<input required maxlength="500" name="${name}" type="${type}" value="${h(val)}" ${opts}></label>`
// Закрытый доступ к sessionStorage не должен блокировать загрузку интерфейса.
function readKey() { try { return sessionStorage.getItem('keyBS') || '' } catch { return '' } }
function saveKey(value) {
  try { if (value) sessionStorage.setItem('keyBS', value); else sessionStorage.removeItem('keyBS') } catch { }
}
let data, page = 'home', key = readKey(), timer, query = '', filter = '', pending = false
function flash(msg) { clearTimeout(timer); toast.textContent = msg; timer = setTimeout(() => toast.textContent = '', 3200) }
function show(title, html) {
  modal.innerHTML = line(title, btn(icon('close') + ' Закрыть', 'modal.close()', 'link')) + html + '<p role="alert"></p>'
  if (!modal.open) modal.showModal()
  modal.scrollTop = 0
}
async function api(action, p = {}) {
  if (pending) return
  pending = true
  const abort = new AbortController()
  const timeout = setTimeout(() => abort.abort(), 12000)
  try {
    const res = await fetch('/' + action, { signal: abort.signal, method: 'POST', headers: { 'X-Session': key, 'Content-Type': 'application/json' }, body: JSON.stringify(p) })
    if (action === 'backup' && res.ok) return download(await res.blob(), 'backup.db')
    const r = await res.json()
    if (!res.ok) throw Error(r.error)
    if (action === 'login') { key = r.key; saveKey(key); page = 'home' }
    if (action === 'logout') { key = ''; saveKey(''); page = 'home'; query = filter = '' }
    data = r; modal.close(); render()
    if (action === 'case') flash('Обращение сохранено. Ответ появится в разделе «Обращения».')
    else if (!['state', 'login', 'logout'].includes(action)) flash(action === 'pay' ? 'Учебная оплата выполнена' : 'Сохранено')
  } catch (e) {
    const message = e.name === 'AbortError' || e.message === 'Failed to fetch'
      ? 'Сервер не отвечает. Откройте адрес из окна БытСервиса и проверьте последние изменения.'
      : e.message
    if (modal.open) { const el = modal.querySelector('[role=alert]'); el.className = 'warn'; el.textContent = message; el.scrollIntoView() }
    else { if (action === 'state') { saveKey(''); key = ''; render() } flash(message) }
  } finally { clearTimeout(timeout); pending = false }
}
function download(blob, name) {
  const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 3000)
}
function form(action, fields, label, extra = {}) {
  return `<form onsubmit="event.preventDefault();api('${action}',{...${h(JSON.stringify(extra))},...Object.fromEntries(new FormData(this))})">${fields}<button class="btn">${label}</button></form>`
}
function login() {
  root.innerHTML = `<section class="login">${logo}<section class="hero"><div><h1>Помощь по дому<br>для всей семьи</h1><p>Закажите услугу, выберите время визита и согласуйте смету вместе с близкими.</p>${btn('Войти по телефону', "manual()")}</div></section>
 ${line('Выберите роль', '<small>Полная версия · SQLite</small>')}
 <div class="grid">${['client', 'relative', 'master', 'admin'].map((role, i) => btn(mark(['home', 'shield', 3, 'people'][i]) + roles[role] + '<small>' + ['Заказать услугу', 'Проверить счёт', 'Принять заказ', 'Управлять сервисом'][i] + '</small>', `demo(${[2, 3, 4, 1][i]})`, 'tile')).join('')}</div></section>`
}
function manual() { show('Вход', form('login', input('Телефон', 'phone', '', 'tel') + input('Пароль', 'password', '', 'password'), 'Войти')) }
function demo(i) { api('login', { phone: '+7000000000' + i, password: '1234' }) }
function go(k) { page = k; query = filter = ''; render(); window.scrollTo(0, 0) }
function render() {
  if (!key) return login()
  const { name, role, orders } = data
  const tabs = { home: ['home', 'Главная'], orders: ['orders', role === 'client' ? 'Мои заказы' : 'Заказы'] }
  if (role === 'client') tabs.create = ['plus', 'Новый заказ']
  if (role === 'relative') tabs.limits = ['shield', 'Лимиты']
  if (role === 'admin') tabs.masters = ['people', 'Мастера']
  if (data.cases) tabs.cases = ['help', 'Обращения']
  root.innerHTML = `<aside>${logo}${Object.entries(tabs).map(([k, [i, t]]) => btn(icon(i) + t, k === 'create' ? 'create()' : `go('${k}')`, 'row ' + (page === k ? 'on' : ''))).join('')}
 <div class="push"></div>${btn(icon('help') + 'Справка', 'help()', 'row')}${btn(icon('out') + 'Сменить роль', "api('logout')", 'row')}<small>Полная версия · SQLite</small></aside>
 <main><header><strong>${tabs[page][1]}</strong><nav>${btn('А− / А+', 'zoom()', 'link')}${btn('Обновить', "api('state')", 'link')}<div class="row"><span class="avatar">${h(name[0])}</span><div class="name">${h(name.split(' ')[0])}<br><small>${roles[role]}</small></div></div></nav></header>
 ${page === 'home' ? home() : page === 'orders' ? search() : settings()}</main>`
  if (page === 'orders') refresh()
}
function zoom() { document.documentElement.style.fontSize = document.documentElement.style.fontSize ? '' : '20px' }
function home() {
  const { orders, role, services, name } = data
  const count = s => orders.filter(o => o.status === s).length
  const tasks = orders.filter(o => role === 'relative' ? ['pending', 'approved'].includes(o.bill) : role === 'master' ? ['new', 'accepted'].includes(o.status) : true)
  const client = role === 'client'
  let head = client ? `<section class="hero"><div><h1>Здравствуйте, ${h(name.split(' ')[0])}!</h1><p>Какая помощь вам нужна сегодня?</p>${btn(icon('plus') + 'Создать заказ', 'create()')}</div></section>
 ${line('Услуги для дома', btn('Все услуги  →', 'create()', 'link'))}
 <div class="grid">${cats.slice(1).map((t, j) => btn(mark(j + 1) + t + '<small>от ' + money(Math.min(...services.filter(s => s.category_id === j + 1).map(s => s.base_price))) + '</small>', `create(${j + 1})`, 'tile')).join('')}</div>` :
    `${line(({ admin: 'Обзор сервиса', relative: 'Семейный контроль', master: 'Рабочая сводка' })[role], role === 'admin' ? btn('Копия базы', "api('backup')") : role === 'relative' ? btn('Настроить лимиты', "go('limits')") : '')}
 <div class="grid">${[['Все заказы', orders.length], ['В работе', count('accepted')], ['На согласовании', orders.filter(o => o.bill === 'pending').length], ['Оплачено', count('paid')]].map(([t, n]) => `<div class="tile"><small>${t}</small><b class="metric">${n}</b></div>`).join('')}</div>`
  if (role === 'admin') head += line('Спрос по категориям') + '<div class="box">' + cats.slice(1).map((t, j) => { let n = orders.filter(o => o.category_id === j + 1).length; return `<div class="line">${t}<b>${n}</b></div><div class="bar" style="width:${100 * n / Math.max(1, orders.length)}%"></div>` }).join('') + '</div>'
  return head + line(({ relative: 'Счета к проверке', master: 'Доступные и принятые заказы' })[role] || 'Последние заказы', btn('Все заказы  →', "go('orders')", 'link')) + list(tasks.slice(0, 5))
}
const stage = o => o.status === 'invoiced' ? o.bill : o.status
function list(arr) {
  return arr.length ? '<div class="list">' + arr.map(o => btn(`${mark(o.category_id)}<span class="grow">${h(o.service)}<small>№ ${o.order_id} · ${date(o.scheduled_at)}</small></span><span>${o.bill && o.bill !== 'rejected' ? '' : 'от '}${money(o.bill === 'rejected' ? o.base_price : o.total_amount ?? o.base_price)}</span><span class="badge ${stage(o)}">${statuses[stage(o)]}</span>${icon('next')}`, `details(${o.order_id})`, 'order')).join('') + '</div>' : '<p class="box">Здесь пока нет заказов.</p>'
}
function search() { return `<div class="row wrap"><input class="grow" style="min-width:180px" aria-label="Поиск" placeholder="Номер, услуга, клиент или мастер" value="${h(query)}" oninput="query=this.value;refresh()"><select aria-label="Статус" style="width:auto" onchange="filter=this.value;refresh()"><option value="">Все статусы</option>${['new', 'accepted', 'pending', 'approved', 'paid', 'rejected'].map(s => `<option value="${s}" ${filter === s ? 'selected' : ''}>${statuses[s]}</option>`).join('')}</select>${btn('Скачать CSV', 'csv()', 'btn soft')}</div><div id="results"></div>` }
function filtered() { return data.orders.filter(o => (!filter || stage(o) === filter || o.bill === filter) && [o.order_id, o.service, o.client, o.master].join(' ').toLowerCase().includes(query.trim().toLowerCase())) }
function refresh() { const l = filtered(); document.querySelector('#results').innerHTML = line('Найдено заказов — ' + l.length) + list(l) }
function csv() {
  const rows = [['Номер', 'Услуга', 'Клиент', 'Мастер', 'Визит', 'Статус', 'Последний счёт', 'Сумма'], ...filtered().map(o => [o.order_id, o.service, o.client, o.master, o.scheduled_at, statuses[stage(o)], statuses[o.bill], o.total_amount])]
  download(new Blob(['\ufeff' + rows.map(r => r.map(v => '"' + String(v ?? '').replace(/^[=+@-]/, "'$&").replaceAll('"', '""') + '"').join(';')).join('\r\n')], { type: 'text/csv' }), 'orders.csv')
}
function create(cat = 0) {
  const t = new Date(); t.setDate(t.getDate() + 1); t.setHours(10, 0, 0, 0)
  const val = new Date(t - t.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
  const services = data.services.filter(s => !cat || s.category_id === cat)
  show('Новый заказ', form('create', `<label>Услуга<select name="id">${services.map(s => `<option value="${s.service_id}">${h(s.name)} · от ${money(s.base_price)}</option>`).join('')}</select></label>` + input('Когда прийти', 'time', val, 'datetime-local') + input('Адрес', 'address', data.address) + input('Что нужно сделать?', 'note') + '<p>Итоговую стоимость мастер укажет в смете.</p><br>', 'Подтвердить заказ'))
}
function details(id) {
  const o = data.orders.find(x => x.order_id === id), r = data.role
  let html = `<b>${h(o.service)}</b> · ${statuses[stage(o)]}<div class="box"><p>Визит · ${h(o.scheduled_at)}</p><p>${h(o.address)}</p><p>${h(o.raw_request)}</p><p>Клиент · ${h(o.client)}</p><p>Мастер · ${h(o.master || 'Пока не назначен')}</p>Базовая цена · ${money(o.base_price)}</div>`
  if (o.bill) {
    html += line('Смета № ' + o.invoice_id, statuses[o.bill]) + o.items.map(i => `<p>${h(i.title)} · ${i.quantity} × ${money(i.unit_price)}</p>`).join('') + line('Итого', money(o.total_amount))
    if (o.total_amount > o.base_price * 1.5) html += '<p class="warn">Сумма выше базовой цены более чем на 50%. Проверьте дополнительные работы.</p>'
    html += btn('Скачать смету', `receipt(${id})`, 'link')
  }
  if (r === 'relative') {
    const act = a => `api('${a}',{id:${id},bill:${o.invoice_id}})`
    if (o.bill === 'pending') html += '<div class="row wrap">' + btn('Согласовать', act('yes')) + btn('Отклонить', act('no'), 'btn soft') + '</div>'
    if (o.bill === 'approved') html += btn('Учебная оплата · ' + money(o.total_amount), act('pay'))
  }
  if (r === 'master' && o.status === 'new') html += btn('Принять заказ', `api('take',{id:${id}})`)
  if (r === 'master' && o.status === 'accepted') html += `<form onsubmit="event.preventDefault();sendBill(${id})"><div id="parts"></div>${btn('+ Добавить позицию', 'part()', 'link')}<p id="sum"></p><button class="btn">Отправить смету</button></form>`
  if (r === 'client') {
    const opened = data.cases.find(c => c.order_id === id && c.status === 'open')
    html += opened ? '<p class="box">Обращение уже сохранено. Ответ появится в разделе «Обращения».</p>' :
      form('case', input('Если возникла проблема, опишите её', 'reason'), 'Отправить обращение', { id })
  }
  show('Заказ № ' + id, html)
  if (modal.querySelector('#parts')) part(o.service, o.base_price)
}
function receipt(id) {
  const o = data.orders.find(x => x.order_id === id)
  download(new Blob(['БытСервис · Учебная смета № ' + o.invoice_id + ' · заказ № ' + id + '\n' + statuses[o.bill] + '\n' + o.items.map(i => i.title + ' · ' + i.quantity + ' × ' + money(i.unit_price)).join('\n') + '\nИтого ' + money(o.total_amount)]), 'estimate-' + id + '.txt')
}
function part(name = '', price = '') {
  const e = document.createElement('section')
  e.innerHTML = input('Позиция', 'name', name) + '<div class="row">' + input('Кол-во', 'qty', 1, 'number', 'min="1" max="100"') + input('Цена, ₽', 'price', price, 'number', 'min="0.01" step="0.01"') + (name ? '' : btn('Убрать', 'this.closest(\'section\').remove();sum()', 'link')) + '</div>'
  e.oninput = sum; modal.querySelector('#parts').append(e); sum()
}
function items() { return [...modal.querySelectorAll('#parts section')].map(e => Object.fromEntries([...e.querySelectorAll('input')].map(i => [i.name, i.value]))) }
function sum() { modal.querySelector('#sum').textContent = 'Итого ' + money(items().reduce((a, i) => a + i.qty * i.price, 0)) }
function sendBill(id) { api('invoice', { id, items: items() }) }
function settings() {
  if (page === 'limits') return data.limits.map(l => '<div class="box"><b>' + h(l.full_name) + '</b><p>Согласование включено. Лимиты указаны в рублях.</p>' + form('limits', input('За один счёт', 'single', l.single_limit, 'number', 'min="0" step="0.01"') + input('За день', 'daily', l.daily_limit, 'number', 'min="0" step="0.01"'), 'Сохранить лимиты', { id: l.guardianship_id }) + '</div>').join('')
  if (page === 'masters') return data.masters.map(m => `<div class="box"><b>${h(m.full_name)}</b><p>${h(m.specialization)} · ${m.is_verified ? 'Проверен' : 'Ожидает проверки'}</p>${btn(m.is_verified ? 'Снять подтверждение' : 'Подтвердить', `api('verify',{id:${m.user_id},enable:${!m.is_verified}})`, 'btn soft')}</div>`).join('')
  return data.cases.map(c => `<div class="box"><b>Заказ № ${c.order_id}</b><p>${h(c.reason)}</p>${c.status === 'resolved' ? 'Ответ · ' + h(c.resolution) : data.role === 'admin' ? form('resolve', input('Решение', 'answer'), 'Закрыть обращение', { id: c.dispute_id }) : 'Ожидает ответа'}</div>`).join('') || '<p class="box">Обращений пока нет.</p>'
}
function help() { show('Как пользоваться сервисом', '<div class="box"><p>Клиент выбирает услугу, адрес и время визита. Мастер принимает заказ и составляет смету.</p><p>Родственник проверяет сумму и позиции, затем согласует или отклоняет счёт. Оплата учебная, деньги не списываются.</p><p>Администратор проверяет мастеров и отвечает на обращения.</p><p>Откройте заказ, чтобы увидеть доступные действия. Для увеличения текста нажмите А− / А+.</p></div>') }
if (key) api('state'); else login()

