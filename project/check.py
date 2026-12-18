import server as s,threading, tempfile, shutil, sys, sqlite3
from pathlib import Path
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory() as tmp,s.LocalServer(('127.0.0.1',0),s.Handler) as http,sync_playwright() as pw:
 s.db.DB_PATH=shutil.copy(s.db.DB_PATH,tmp)
 http.host='127.0.0.1:%s'%http.server_port
 threading.Thread(target=http.serve_forever,daemon=True).start()
 b=pw.chromium.launch()
 p=b.new_page(viewport=dict(width=1440,height=960))
 p.on('pageerror',lambda e:print(e))
 p.set_default_timeout(2500)
 p.goto('http://'+http.host)
 def click(t):
  p.get_by_text(t,exact=False).first.click()
  p.wait_for_timeout(120)
 def shot(n):
  if '--shots' in sys.argv:p.screenshot(path='../'+n+'.png',full_page=True)
 def fill(k,v):p.locator('[name='+k+']').first.fill(v)
 def switch(role):click('Сменить роль');click(role)
 shot('welcome')
 click('Клиент');shot('client')
 p.set_viewport_size(dict(width=390,height=844))
 assert p.evaluate('document.documentElement.scrollWidth')<=390
 p.set_viewport_size(dict(width=1440,height=960))
 click('Создать заказ');fill('note','Починить кран');click('Подтвердить заказ')
 click('Ремонт крана');fill('reason','Проверка');click('Отправить обращение')
 switch('Мастер');click('Ремонт крана');click('Принять заказ');click('Ремонт крана');click('+ Добавить позицию')
 p.locator('[name=name]').last.fill('Работа');p.locator('[name=price]').last.fill('900')
 click('Отправить смету');switch('Родственник');click('Ремонт крана');shot('invoice');click('Согласовать');click('Ремонт крана')
 p.locator('dialog button').last.click();p.wait_for_timeout(180)
 assert s.rows('select status from orders order by order_id desc')[0]['status']=='paid'
 switch('Администратор');shot('admin')
 with p.expect_download() as dl:click('Копия базы')
 assert sqlite3.connect(dl.value.path()).execute('pragma integrity_check').fetchone()[0]=='ok'
 click('Обращения');fill('answer','Ок');click('Закрыть обращение')
 p.locator("aside").get_by_text("Заказы",exact=True).click();p.locator('main input').fill('кран')
 with p.expect_download() as dl:click('Скачать CSV')
 assert len(dl.value.path().read_text().splitlines())==3
 b.close();http.shutdown();print('OK')
