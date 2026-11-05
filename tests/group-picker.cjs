// Synthetic UI only: no application server, accounts, cameras or personal data.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require('@playwright/test');

(async () => {
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 375, height: 812}});
    const css = fs.readFileSync(path.join(__dirname, '../web/group-picker.css'), 'utf8');
    await page.setContent('<!doctype html><html lang="ru"><head><style>*{box-sizing:border-box}body{font-family:Arial;margin:16px;--admin-border:#d3dbe0;--admin-panel:#fff;--admin-panel-soft:#f8fafb;--admin-text:#152630;--admin-secondary:#5e6a72;--admin-accent:#107568;--admin-danger:#a53c3c}' + css + '</style></head><body data-role="admin"><div class="account-row"><div id="picker"></div></div><div id="empty"></div></body></html>');
    const source = fs.readFileSync(path.join(__dirname, '../web/group-picker.js'), 'utf8');
    await page.evaluate(async source => {
      window.pickerModule = await import('data:text/javascript;base64,' + btoa(unescape(encodeURIComponent(source))));
      window.host = document.getElementById('picker');
      window.items = [{id: 1, name: 'ИС-21'}, {id: 2, name: 'ИС-22'}, {id: 3, name: 'ИС-23'}];
      window.picker = pickerModule.mountGroupPicker(host, items, {help: true});
      document.addEventListener('change', event => {const row = event.target.closest('.account-row'); if (row) row.dataset.dirty = 'true';});
    }, source);
    const scope = page.getByRole('group', {name: 'Группы', exact: true});
    await scope.getByRole('button', {name: 'ИС-21', exact: true}).click();
    await scope.getByRole('button', {name: 'ИС-22', exact: true}).click();
    assert.deepEqual(await page.evaluate(() => pickerModule.selectedGroups(host)), [1, 2]);
    assert.equal(await scope.locator('.group-picker-count').textContent(), 'Выбрано: 2');
    assert.equal(await scope.getByRole('button', {name: 'ИС-21', exact: true}).getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('.account-row').getAttribute('data-dirty'), 'true');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.equal(await scope.getByRole('button', {name: 'ИС-21', exact: true}).evaluate(button => button.getBoundingClientRect().height >= 44), true);
    await scope.getByRole('button', {name: 'ИС-23', exact: true}).focus();
    await page.keyboard.press('Space');
    assert.deepEqual(await page.evaluate(() => picker.selectedIds()), [1, 2, 3]);
    assert.equal(await page.evaluate(() => {const before = host.querySelector('button'); pickerModule.mountGroupPicker(host, items); return before === host.querySelector('button');}), true);
    await page.evaluate(() => pickerModule.clearGroups(host));
    assert.equal(await page.evaluate(() => pickerModule.requireGroups(host)), false);
    assert.equal(await scope.locator('.group-picker-error').textContent(), 'Выберите хотя бы одну группу.');
    await scope.getByRole('button', {name: 'ИС-21', exact: true}).click();
    assert.equal(await scope.locator('.group-picker-error').isHidden(), true);
    await page.evaluate(() => picker.update([{id: 2, name: '<img src=x>'}, {id: 4, name: 'Новая группа'}]));
    assert.deepEqual(await page.evaluate(() => picker.selectedIds()), []);
    assert.equal(await scope.locator('img').count(), 0);
    await page.evaluate(() => pickerModule.mountGroupPicker(host, [{id:1,name:'Сын'},{id:2,name:'Дочь'}], {label:'Дети',title:'Дети',kind:'persons',selected:[1],required:'Выберите хотя бы одного ребёнка.',countText:count=>'Таңдалды: '+count}));
    const children = page.getByRole('group', {name:'Дети',exact:true});
    assert.equal(await children.locator('.group-picker-label').textContent(), 'Дети');
    assert.equal(await children.locator('.group-picker-count').textContent(), 'Таңдалды: 1');
    await children.getByRole('button', {name:'Сын',exact:true}).click();
    assert.equal(await page.evaluate(() => pickerModule.requireGroups(host)), false);
    assert.equal(await children.locator('.group-picker-error').textContent(), 'Выберите хотя бы одного ребёнка.');
    await children.getByRole('button', {name:'Дочь',exact:true}).click();
    assert.deepEqual(await page.evaluate(() => pickerModule.selectedGroups(host)), [2]);
    await page.evaluate(() => pickerModule.mountGroupPicker(document.getElementById('empty'), [], {label: 'Пустой выбор'}));
    assert.equal(await page.evaluate(() => pickerModule.requireGroups(document.getElementById('empty'))), false);
    assert.equal(await page.getByRole('group', {name: 'Пустой выбор'}).locator('.group-picker-error').textContent(), 'Сначала добавьте группу в разделе «Группы».');
    console.log('Group picker passed: multiple touch selections, keyboard, count, validation, dirty change events, stable DOM, removed-group cleanup and safe text.');
  } finally {await browser.close();}
})().catch(error => {console.error(error); process.exitCode = 1;});
