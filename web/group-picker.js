// Accessible multiple selection: ordinary buttons work with touch, mouse and keyboard.
const controls = new WeakMap();

function createControl(host, options = {}) {
  const config={label:'Группы',title:'Группы',help:false,hint:'Нажмите на нужные группы. Можно выбрать несколько.',empty:'Групп пока нет. Добавьте их в разделе «Группы».',required:'Выберите хотя бы одну группу.',emptyRequired:'Сначала добавьте группу в разделе «Группы».',countText:count=>'Выбрано: '+count,kind:'groups',translate:value=>value,...options};
  host.classList.add('group-picker');
  host.setAttribute('role', 'group');
  let items = [], selected = new Set(), signature = '';
  const header = document.createElement('div');
  header.className = 'group-picker-heading';
  const title = document.createElement('span');
  title.className = 'group-picker-label';
  const count = document.createElement('span');
  count.className = 'group-picker-count';
  count.setAttribute('aria-live', 'polite');
  header.append(title, count);
  const list = document.createElement('div');
  list.className = 'group-picker-options';
  const hint = document.createElement('p');
  hint.className = 'group-picker-hint';
  const error = document.createElement('p');
  error.className = 'group-picker-error';
  error.setAttribute('role', 'alert');
  error.hidden = true;
  host.replaceChildren(header, list, hint, error);

  function display(node,source){node.dataset.i18n=source;node.textContent=config.translate(source);}
  function paint() {
    display(count,config.countText(selected.size));
    for (const button of list.querySelectorAll('button[data-group-id]')) {
      const active = selected.has(button.dataset.groupId);
      button.setAttribute('aria-pressed', String(active));
      button.classList.toggle('is-selected', active);
    }
    if (selected.size) {error.hidden = true; display(error,''); host.removeAttribute('aria-invalid');}
  }
  function notify() {
    host.dispatchEvent(new Event('input', {bubbles: true}));
    host.dispatchEvent(new Event('change', {bubbles: true}));
  }
  return {
    configure(options) {
      Object.assign(config,options);
      host.dataset.i18nAriaLabel=config.label;host.setAttribute('aria-label',config.translate(config.label));
      host.dataset.kind=config.kind;
      display(title,config.title);
      display(hint,config.hint);
      hint.hidden=!config.help;
      const empty=list.querySelector('.group-picker-empty');if(empty)display(empty,config.empty);
      if(!error.hidden)display(error,items.length?config.required:config.emptyRequired);
    },
    update(nextItems, nextSelected) {
      const focused = list.contains(document.activeElement) ? document.activeElement.dataset.groupId : undefined;
      items = nextItems.map(item => ({id: String(item.id), name: String(item.name)}));
      const available = new Set(items.map(item => item.id));
      selected = new Set([...(nextSelected === undefined ? selected : nextSelected)].map(String).filter(id => available.has(id)));
      const nextSignature = JSON.stringify(items);
      if (signature !== nextSignature) {
        signature = nextSignature;
        list.replaceChildren();
        for (const item of items) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'group-picker-chip';
          button.dataset.groupId = item.id;
          button.dataset.itemId = item.id;
          const indicator = document.createElement('span');
          indicator.className = 'group-picker-indicator';
          indicator.setAttribute('aria-hidden', 'true');
          indicator.textContent = '✓';
          button.append(indicator, document.createTextNode(item.name));
          button.addEventListener('click', () => {
            selected.has(item.id) ? selected.delete(item.id) : selected.add(item.id);
            paint();
            notify();
          });
          list.append(button);
        }
        if (!items.length) {
          const empty = document.createElement('p');
          empty.className = 'group-picker-empty';
          display(empty,config.empty);
          list.append(empty);
        }
        if (focused) [...list.querySelectorAll('button')].find(button => button.dataset.groupId === focused)?.focus({preventScroll: true});
      }
      paint();
    },
    selectedIds() {return items.filter(item => selected.has(item.id)).map(item => Number(item.id));},
    setSelected(ids, {emit = false} = {}) {
      const available = new Set(items.map(item => item.id));
      selected = new Set(ids.map(String).filter(id => available.has(id)));
      paint();
      if (emit) notify();
    },
    requireSelection() {
      if (selected.size) return true;
      display(error,items.length ? config.required : config.emptyRequired);
      error.hidden = false;
      host.setAttribute('aria-invalid', 'true');
      if (!list.querySelector('button')) host.tabIndex = -1;
      (list.querySelector('button') || host).focus({preventScroll: true});
      return false;
    },
  };
}

export function mountGroupPicker(host, items, options = {}) {
  if (!host) throw new Error('Не найден блок выбора групп');
  let control = controls.get(host);
  if (!control) {control = createControl(host, options); controls.set(host, control);}
  control.configure(options);
  control.update(items, options.selected);
  return control;
}

export function selectedGroups(host) {
  return controls.get(host)?.selectedIds() || [];
}

export function clearGroups(host) {
  controls.get(host)?.setSelected([]);
}

export function requireGroups(host) {
  return controls.get(host)?.requireSelection() || false;
}
