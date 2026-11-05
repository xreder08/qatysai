// Isolated browser checks: synthetic DOM only, no server, cameras or student data.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require('@playwright/test');

(async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 375, height: 812}, hasTouch: true});
    await page.setContent(`<!doctype html><html lang="ru"><body>
      <button id="admin-menu-toggle">Меню</button>
      <section id="workspace"><aside class="sidebar"><nav>
        <button data-tab="observe" class="active"><span aria-hidden="true">◉</span>Наблюдение</button>
        <button data-tab="people"><span aria-hidden="true">♙</span>Люди</button>
        <button data-tab="groups"><span aria-hidden="true">▤</span>Группы</button>
        <button data-tab="events"><span aria-hidden="true">◷</span>События</button>
        <button data-tab="cameras"><span aria-hidden="true">⊞</span>Камеры</button>
        <button data-tab="reports"><span aria-hidden="true">▤</span>Отчёты</button>
        <button data-tab="schedule"><span aria-hidden="true">▦</span>Расписание</button>
        <button data-tab="accounts"><span aria-hidden="true">◇</span>Кураторы</button>
        <button data-tab="register"><span aria-hidden="true">＋</span>Регистрация</button>
      </nav></aside><div class="page-heading">Заголовок</div><div class="table-scroll"><table><tbody><tr><td>Данные</td></tr></tbody></table></div></section>
      <section id="registration-scan" hidden></section><video id="register-video"></video>
      <button id="action">Действие</button>
    </body></html>`);
    const kkSource=fs.readFileSync(path.join(__dirname,'../web/locales/kk.js'),'utf8');
    const kkUrl='data:text/javascript;base64,'+Buffer.from(kkSource).toString('base64');
    const languageSource=fs.readFileSync(path.join(__dirname,'../web/i18n.js'),'utf8').replace("'./locales/kk.js'",JSON.stringify(kkUrl));
    const languageUrl='data:text/javascript;base64,'+Buffer.from(languageSource).toString('base64');
    const source = fs.readFileSync(path.join(__dirname, '../web/admin-ui.js'), 'utf8').replace("'./i18n.js'",JSON.stringify(languageUrl));
    await page.evaluate(async source => {
      window.adminUI = await import('data:text/javascript;base64,' + btoa(unescape(encodeURIComponent(source))));
      window.destinations = [];
      document.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => {
        destinations.push(button.dataset.tab);
        document.querySelectorAll('[data-tab]').forEach(other => other.classList.toggle('active', other === button));
      }));
      adminUI.initAdminUI();
      adminUI.setAdminRole('admin');
    }, source);
    assert.equal(await page.locator('.sidebar svg.admin-ui-icon').count(), 9);
    assert.equal(await page.locator('[data-tab="overview"],[data-tab="maintenance"]').count(), 0);
    assert.deepEqual(await page.locator('#admin-mobile-nav [data-destination]').evaluateAll(nodes=>nodes.map(n=>n.dataset.destination)), ['observe','people','events','menu']);
    assert.equal(await page.locator('.sidebar button[data-tab="people"]').getAttribute('aria-current'), null);
    assert.equal(await page.locator('.sidebar svg').first().getAttribute('width'), '18');
    assert.equal(await page.locator('.sidebar').evaluate(sidebar => sidebar.inert), true);
    await page.locator('#admin-mobile-nav [data-destination="people"]').click();
    assert.deepEqual(await page.evaluate(() => destinations), ['people']);
    assert.equal(await page.locator('.sidebar [data-tab="people"]').getAttribute('aria-current'), 'page');

    await page.locator('#admin-menu-toggle').click();
    assert.equal(await page.locator('body').evaluate(body => body.classList.contains('admin-menu-open')), true);
    assert.equal(await page.locator('#admin-menu-toggle').getAttribute('aria-expanded'), 'true');
    assert.equal(await page.locator('.sidebar').evaluate(sidebar => sidebar.inert), false);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('body').evaluate(body => body.classList.contains('admin-menu-open')), false);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'admin-menu-toggle');
    assert.equal(await page.locator('.sidebar').evaluate(sidebar => sidebar.inert), true);

    await page.evaluate(() => {
      window.swipe = (selector, dx, dy = 0) => {
        const target = document.querySelector(selector);
        const first = new Touch({identifier: 1, target, clientX: 200, clientY: 100});
        const last = new Touch({identifier: 1, target, clientX: 200 + dx, clientY: 100 + dy});
        target.dispatchEvent(new TouchEvent('touchstart', {bubbles: true, touches: [first]}));
        target.dispatchEvent(new TouchEvent('touchend', {bubbles: true, changedTouches: [last]}));
      };
      swipe('table td', -120); // A table drag must never navigate.
      swipe('.page-heading', -120, 90); // A vertical scroll must never navigate.
    });
    assert.deepEqual(await page.evaluate(() => destinations), ['people']);
    await page.evaluate(() => swipe('.page-heading', -120));
    assert.deepEqual(await page.evaluate(() => destinations), ['people', 'groups']);
    await page.evaluate(() => {document.getElementById('registration-scan').hidden = false; swipe('.page-heading', 120);});
    assert.deepEqual(await page.evaluate(() => destinations), ['people', 'groups']);
    await page.locator('#admin-mobile-nav [data-destination="observe"]').click();
    assert.deepEqual(await page.evaluate(() => destinations), ['people', 'groups']);
    await page.evaluate(() => {document.getElementById('registration-scan').hidden = true;});

    await page.locator('#action').focus();
    await page.evaluate(() => {window.confirmed = undefined; adminUI.confirmAction('Удалить участника?').then(value => {window.confirmed = value;});});
    await page.locator('.admin-confirm-dialog').waitFor({state: 'visible'});
    assert.equal(await page.locator('.admin-confirm-message').textContent(), 'Удалить участника?');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => window.confirmed === false);
    assert.equal(await page.evaluate(() => document.activeElement.id), 'action');

    await page.evaluate(() => {window.confirmed = undefined; adminUI.confirmAction('Отозвать доступ?', {danger: true, title: 'Отозвать камеру', confirmLabel: 'Отозвать'}).then(value => {window.confirmed = value;});});
    await page.getByRole('button', {name: 'Отозвать', exact: true}).click();
    await page.waitForFunction(() => window.confirmed === true);

    await page.evaluate(() => {window.confirmed = undefined; adminUI.confirmAction('<img src=x onerror=alert(1)>', {danger: false}).then(value => {window.confirmed = value;});});
    assert.equal(await page.locator('.admin-confirm-dialog img').count(), 0);
    await page.evaluate(() => adminUI.setAdminRole('teacher'));
    await page.waitForFunction(() => window.confirmed === false);
    assert.equal(await page.locator('#admin-mobile-nav').isHidden(), true);
    assert.equal(await page.locator('#admin-menu-toggle').isHidden(), true);

    const result = await page.evaluate(async () => {
      const button = document.getElementById('action');
      let release;
      let calls = 0;
      const first = adminUI.withButton(button, () => {calls++; return new Promise(resolve => {release = resolve;});});
      const busy = button.disabled && button.getAttribute('aria-busy') === 'true';
      await adminUI.withButton(button, () => {calls++;});
      release();
      await first;
      let rejected = false;
      try {await adminUI.withButton(button, () => Promise.reject(new Error('synthetic failure')));} catch {rejected = true;}
      return {busy, calls, rejected, disabled: button.disabled, aria: button.hasAttribute('aria-busy')};
    });
    assert.deepEqual(result, {busy: true, calls: 1, rejected: true, disabled: false, aria: false});
    await page.setViewportSize({width: 1366, height: 768});
    await page.waitForFunction(() => !document.querySelector('.sidebar').inert);
    console.log('Admin UI passed: compact icons, mobile navigation, Escape/focus, safe swipe areas, scan guard, scoped roles, accessible confirmations and single-flight buttons.');
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
