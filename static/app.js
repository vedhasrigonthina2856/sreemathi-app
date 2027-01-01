'use strict';
const app = document.getElementById('app');

// ---------- helpers ----------
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};
let token = store.get('token', null);
let user = store.get('user', null);
let cart = store.get('cart', []);   // [{id, qty}]

// Builds DOM nodes. Text is always added as text, so user input cannot inject HTML.
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...children.flat().filter(c => c != null && c !== false));
  return el;
}
const rupees = p => '₹' + (p / 100).toLocaleString('en-IN');
function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.textContent = ''; }, 3500);
}
async function api(path, body) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET', headers, body: body && JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    if (res.status === 401 && path !== 'login') { signOut(); location.hash = '#/login'; }
    throw new Error(data.error);
  }
  return data;
}
function setSession(data) {
  token = data.token; user = data.user;
  store.set('token', token); store.set('user', user);
}
function signOut() { setSession({ token: null, user: null }); }
const run = fn => async e => {
  e?.preventDefault();
  try { await fn(e); } catch (err) { toast(err.message); }
};

const field = (label, name, attrs = {}) => h('label', {}, label, h('input', { name, required: true, ...attrs }));
const values = form => Object.fromEntries(new FormData(form));
const thumb = (p, big) => p.photo
  ? h('img', { class: 'thumb' + (big ? ' big' : ''), src: p.photo, alt: p.name })
  : h('div', { class: 'thumb' + (big ? ' big' : ''), 'aria-hidden': 'true' }, p.name.slice(0, 1).toUpperCase());

function header(title, sub, back = '#/shop') {
  return h('header', {}, h('a', { href: back, 'aria-label': 'Back' }, '‹'),
    h('h1', {}, title, h('small', {}, sub)));
}
function nav(active) {
  const items = [['shop', 'Shop'], ['cart', `Cart (${cart.reduce((n, l) => n + l.qty, 0)})`],
    ['orders', 'My orders'], ['sell', 'Sell']];
  return h('nav', {}, items.map(([r, label]) => h('a', { href: '#/' + r, class: r === active && 'on' }, label)));
}
const page = (...kids) => h('div', { class: 'page' }, ...kids);

// ---------- screens ----------
function welcome() {
  return [h('section', { class: 'welcome' },
    h('h1', {}, 'Sreemathi Subhikshaa'),
    h('img', { src: '/logo.png', alt: 'Sreemathi Subhikshaa logo' }),
    h('div', { class: 'caption', lang: 'te' }, 'పొరుగింటి పుల్లకూర'),
    h('div', { class: 'actions' },
      h('a', { class: 'btn gold', href: '#/shop' }, 'Start shopping'),
      h('a', { class: 'btn outline', href: '#/sell' }, 'I want to sell my products'),
      user
        ? h('a', { class: 'link', href: '#/welcome', onclick: () => { signOut(); setTimeout(render); } }, `Sign out (${user.name})`)
        : h('a', { class: 'link', href: '#/login' }, 'Sign in')))];
}

function login() {
  const signIn = h('form', { onsubmit: run(async e => {
    setSession(await api('login', values(e.target)));
    location.hash = user.role === 'owner' ? '#/owner' : '#/shop';
  }) },
    h('h2', {}, 'Sign in'),
    field('Mobile number', 'mobile', { inputmode: 'numeric', maxlength: 10 }),
    field('Password', 'password', { type: 'password' }),
    h('button', { class: 'btn' }, 'Sign in'));
  const register = h('form', { onsubmit: run(async e => {
    setSession(await api('register', values(e.target)));
    location.hash = '#/shop';
  }) },
    h('h2', {}, 'New here? Create an account'),
    field('Your name', 'name'),
    field('Mobile number', 'mobile', { inputmode: 'numeric', maxlength: 10 }),
    field('Password (8 or more characters)', 'password', { type: 'password', minlength: 8 }),
    h('button', { class: 'btn gold' }, 'Create account'));
  return [header('Sign in', 'Buy and sell', '#/welcome'), page(signIn, register)];
}

let filter = { category: '', q: '' };
async function shop() {
  const list = h('div', { class: 'page' });
  const chips = h('div', { class: 'chips' });
  async function load() {
    const data = await api('products?' + new URLSearchParams(filter));
    chips.replaceChildren(...['', ...data.categories].map(c => h('button', {
      type: 'button', 'aria-pressed': String(filter.category === c),
      onclick: run(async () => { filter.category = c; await load(); }),
    }, c || 'All')));
    list.replaceChildren(...data.products.map(p => h('a', { class: 'card product', href: '#/product/' + p.id },
      thumb(p),
      h('div', {}, h('h3', {}, p.name), h('div', { class: 'muted' }, `${p.shop} · ${p.pack}`),
        h('div', { class: 'price' }, rupees(p.price))))));
    if (!data.products.length) list.append(h('p', {}, 'No products yet.'));
  }
  await load();
  let timer;
  const search = h('input', { 'aria-label': 'Search products or sellers', placeholder: 'Search millets, pickles, sellers', value: filter.q,
    oninput: e => { clearTimeout(timer); timer = setTimeout(run(async () => { filter.q = e.target.value; await load(); }), 300); } });
  return [h('header', {}, h('a', { class: 'logo', href: '#/welcome', 'aria-label': 'Home' }, h('img', { src: '/logo.png', alt: '' })),
    h('h1', {}, 'Sreemathi Subhikshaa', h('small', { lang: 'te' }, 'పొరుగింటి పుల్లకూర')),
    user?.role === 'owner' ? h('a', { href: '#/owner' }, 'Owner') : null),
  h('div', { class: 'page top' }, search, chips), list, nav('shop')];
}

async function productPage(id) {
  const p = await api('products/' + Number(id));
  const facts = [['Ingredients', p.ingredients], ['Made on', p.made_on], ['Best before', p.best_before], ['FSSAI no.', p.fssai]];
  return [header(p.name, p.category), page(thumb(p, true),
    h('div', { class: 'row' }, h('h2', {}, `${p.name}, ${p.pack}`), h('strong', { class: 'price' }, rupees(p.price))),
    h('div', { class: 'card' }, h('h3', {}, p.shop),
      h('div', { class: 'muted' }, p.seller_role === 'owner' ? 'Owner' : 'Approved by owner')),
    facts.filter(f => f[1]).map(([k, v]) => h('div', {}, h('strong', {}, k + ': '), v)),
    h('button', { class: 'btn', onclick: () => {
      const line = cart.find(l => l.id === p.id);
      if (line) line.qty = Math.min(50, line.qty + 1); else cart.push({ id: p.id, qty: 1 });
      store.set('cart', cart); location.hash = '#/cart';
    } }, 'Add to cart'))];
}

async function cartPage() {
  const data = await api('products?');
  const lines = cart.map(l => ({ ...l, p: data.products.find(p => p.id === l.id) })).filter(l => l.p);
  cart = lines.map(({ id, qty }) => ({ id, qty })); store.set('cart', cart);
  if (!lines.length) return [header('Your cart', 'Empty'), page(h('a', { class: 'btn', href: '#/shop' }, 'Go to shop')), nav('cart')];
  const change = (id, d) => () => {
    const line = cart.find(l => l.id === id);
    line.qty = Math.min(50, line.qty + d);
    cart = cart.filter(l => l.qty > 0); store.set('cart', cart); render();
  };
  const shops = [...new Set(lines.map(l => l.p.shop))];
  const items = lines.reduce((s, l) => s + l.p.price * l.qty, 0);
  const form = h('form', { onsubmit: run(async e => {
    if (!user) { location.hash = '#/login'; return; }
    const res = await api('orders', { ...values(e.target), items: cart });
    cart = []; store.set('cart', cart);
    location.hash = '#/orders';
    toast(`Order #${res.order} placed`);
  }) },
    h('label', {}, 'Delivery address', h('textarea', { name: 'address', required: true, maxlength: 300 })),
    h('input', { type: 'hidden', name: 'payment', value: 'cod' }),
    h('p', {}, h('strong', {}, 'Payment: Cash on delivery')),
    h('div', { class: 'row' }, h('span', {}, 'Items'), h('span', {}, rupees(items))),
    h('div', { class: 'row' }, h('span', {}, 'Delivery'), h('span', {}, rupees(data.delivery))),
    h('div', { class: 'row' }, h('h2', {}, 'Total'), h('h2', {}, rupees(items + data.delivery))),
    h('button', { class: 'btn' }, user ? 'Place order' : 'Sign in to order'));
  return [header('Your cart', `Products: ${lines.length} · Sellers: ${shops.length}`), page(
    shops.map(s => h('div', { class: 'card' }, h('h3', {}, s), lines.filter(l => l.p.shop === s).map(l =>
      h('div', { class: 'row' }, h('div', {}, l.p.name, h('div', { class: 'muted' }, `${l.p.pack} · ${rupees(l.p.price)}`)),
        h('div', { class: 'chips' }, h('button', { type: 'button', 'aria-label': 'Remove one', onclick: change(l.id, -1) }, '−'),
          h('strong', {}, String(l.qty)), h('button', { type: 'button', 'aria-label': 'Add one', onclick: change(l.id, 1) }, '+')))))),
    form), nav('cart')];
}

async function orders() {
  if (!user) return login();
  const { orders: list } = await api('orders');
  return [header('My orders', user.name), page(
    list.length ? list.map(o => h('div', { class: 'card' },
      h('h3', {}, `Order #${o.id} · ${rupees(o.total)}`),
      h('div', { class: 'muted' }, 'Cash on delivery'),
      o.items.map(i => h('div', {}, `${i.qty} × ${i.name} (${i.pack}) - ${i.status}`)))) : h('p', {}, 'No orders yet.'),
    h('a', { href: '#/account' }, 'My account')),
  nav('orders')];
}

async function sell() {
  if (!user) return login();
  const info = await api('me');
  user = info.user; store.set('user', user);
  if (user.role !== 'buyer') return sellerShop();
  if (info.request === 'pending') return [header('Sell on Subhikshaa', 'Request sent'), page(h('div', { class: 'card' }, 'Waiting for the owner to approve.')), nav('sell')];
  const form = h('form', { onsubmit: run(async e => {
    await api('seller-requests', { ...values(e.target), confirm: e.target.confirm.checked });
    toast('Request sent to the owner'); await render();
  }) },
    info.request === 'declined' && h('p', {}, 'Your last request was declined. You can ask again.'),
    field('Shop or kitchen name', 'shop', { maxlength: 60 }),
    field('Village or town, PIN code', 'place', { maxlength: 100 }),
    field('What will you sell?', 'selling', { maxlength: 200 }),
    field('FSSAI registration number (14 digits)', 'fssai', { inputmode: 'numeric', pattern: '\\d{14}', maxlength: 14 }),
    h('p', { class: 'muted' }, 'Needed for home food also. Apply at ',
      h('a', { href: 'https://foscos.fssai.gov.in', target: '_blank', rel: 'noopener' }, 'foscos.fssai.gov.in')),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'confirm', required: true }),
      'My food is clean, correctly labelled and made by me or my supplier.'),
    h('button', { class: 'btn' }, 'Send request to owner'));
  return [header('Sell on Subhikshaa', 'Ask the owner for access'), page(form), nav('sell')];
}

const readPhoto = file => new Promise((resolve, reject) => {
  if (!file || !file.size) return resolve('');
  if (file.size > 2 * 1024 * 1024) return reject(new Error('Photo must be smaller than 2 MB'));
  const r = new FileReader();
  r.onload = () => resolve(r.result);
  r.onerror = () => reject(new Error('Photo could not be read'));
  r.readAsDataURL(file);
});

async function sellerShop() {
  const [{ products: mine }, { items }, all] = await Promise.all([api('seller/products'), api('seller/orders'), api('products?')]);
  const form = h('form', { class: 'card', onsubmit: run(async e => {
    const v = values(e.target);
    v.photo = await readPhoto(v.photo);
    await api('seller/products', v);
    toast(user.role === 'owner' ? 'Product is now in the shop' : 'Sent to the owner to set the shop price'); await render();
  }) },
    h('h2', {}, 'Add a product'),
    h('label', {}, 'Product photo', h('input', { type: 'file', name: 'photo', accept: 'image/png,image/jpeg' })),
    field('Product name', 'name', { maxlength: 80 }),
    h('label', {}, 'Category', h('select', { name: 'category' }, all.categories.map(c => h('option', {}, c)))),
    field(user.role === 'owner' ? 'Price in rupees' : 'Your price in rupees (owner adds commission)', 'price', { type: 'number', min: 1, step: '0.01' }),
    field('Pack size (for example 500 g)', 'pack', { maxlength: 30 }),
    field('Ingredients', 'ingredients', { required: false, maxlength: 300 }),
    field('Made on', 'made_on', { type: 'date', required: false }),
    field('Best before', 'best_before', { type: 'date', required: false }),
    h('button', { class: 'btn' }, 'Publish product'));
  const setStatus = (id, status) => run(async () => { await api('seller/items/' + id, { status }); await render(); });
  return [header(user.shop, user.role === 'owner' ? 'Owner' : 'Approved seller'), page(
    h('h2', {}, 'Orders'),
    items.length ? items.map(i => h('div', { class: 'card' },
      h('h3', {}, `#${i.order_id}: ${i.qty} × ${i.name} (${i.pack})`),
      h('div', {}, `${i.buyer}, ${i.buyer_mobile}`), h('div', { class: 'muted' }, i.address),
      h('div', {}, `Cash from buyer: ${rupees(i.price * i.qty)} · ${i.status}`),
      user.role !== 'owner' && h('div', {}, h('strong', {}, `Your amount: ${rupees(i.seller_price * i.qty)}`)),
      i.status === 'placed' && h('div', { class: 'row' },
        h('button', { class: 'btn', onclick: setStatus(i.id, 'delivered') }, 'Delivered'),
        h('button', { class: 'btn danger', onclick: setStatus(i.id, 'cancelled') }, 'Cancel')))) : h('p', {}, 'No orders yet.'),
    form,
    h('h2', {}, `My products (${mine.length})`),
    mine.map(p => h('div', { class: 'card' }, h('div', { class: 'row' }, h('div', {}, p.name, h('div', { class: 'muted' }, user.role === 'owner' ? `${p.pack} · ${rupees(p.price)}`
        : `${p.pack} · Your price ${rupees(p.price)} · ${p.sale_price ? 'Shop price ' + rupees(p.sale_price) : 'Waiting for owner'}`)),
      h('button', { class: 'btn danger', onclick: run(async () => { await api(`seller/products/${p.id}/delete`, {}); await render(); }) }, 'Remove'))))),
  nav('sell')];
}

async function owner() {
  if (user?.role !== 'owner') return login();
  const [{ requests }, { sellers }, { products: priced }, commission] = await Promise.all([
    api('owner/requests'), api('owner/sellers'), api('owner/products'), api('owner/commission')]);
  const act = path => run(async () => { await api(path, {}); await render(); });
  return [header('Owner dashboard', 'Seller requests'), page(
    h('strong', {}, `${requests.filter(r => r.status === 'pending').length} waiting for your decision`),
    requests.map(r => h('div', { class: 'card' },
      h('h3', {}, r.shop), h('div', {}, `${r.name}, ${r.mobile}`), h('div', { class: 'muted' }, `${r.selling} · ${r.place}`),
      h('div', { class: 'muted' }, 'FSSAI: ' + r.fssai),
      r.status === 'pending' ? h('div', { class: 'row' },
        h('button', { class: 'btn', onclick: act(`owner/requests/${r.id}/approve`) }, 'Approve'),
        h('button', { class: 'btn danger', onclick: act(`owner/requests/${r.id}/decline`) }, 'Decline'))
        : h('strong', {}, r.status))),
    h('h2', {}, 'Shop prices'),
    priced.length ? priced.map(p => h('form', { class: 'card', onsubmit: run(async e => {
      await api(`owner/products/${p.id}/price`, values(e.target));
      toast('Shop price saved'); await render();
    }) },
      h('h3', {}, `${p.name}, ${p.pack}`),
      h('div', { class: 'muted' }, `${p.shop} · Seller price ${rupees(p.price)}`),
      h('div', {}, p.sale_price ? `Commission ${rupees(p.sale_price - p.price)}` : 'Not in the shop yet'),
      h('label', {}, 'Shop price in rupees', h('input', { name: 'price', type: 'number', step: '0.01', required: true,
        min: p.price / 100, value: p.sale_price ? p.sale_price / 100 : '' })),
      h('button', { class: 'btn' }, 'Save price'))) : h('p', {}, 'No seller products yet.'),
    h('h2', {}, 'Commission from delivered orders (all time)'),
    commission.sellers.length ? commission.sellers.map(c => h('div', { class: 'card' },
      h('h3', {}, `${c.shop} (${c.mobile})`),
      h('div', {}, `Sales ${rupees(c.sales)} · Seller amount ${rupees(c.seller_share)}`),
      h('strong', {}, `Commission ${rupees(c.sales - c.seller_share)}`))) : h('p', {}, 'Nothing yet.'),
    h('h2', {}, 'Sellers'),
    sellers.map(s => h('div', { class: 'card' }, h('div', { class: 'row' }, h('div', {}, s.shop, h('div', { class: 'muted' }, `${s.name}, ${s.mobile}`)),
      h('button', { class: 'btn danger', onclick: () => { if (confirm(`Remove ${s.shop}?`)) act(`owner/sellers/${s.id}/remove`)(); } }, 'Remove')))),
    h('a', { class: 'btn', href: '#/sell' }, 'My own products')),
  nav('')];
}

async function account() {
  if (!user) return login();
  const form = h('form', { class: 'card', onsubmit: run(async e => {
    if (!confirm('Delete your account for ever?')) return;
    await api('account/delete', values(e.target));
    signOut(); cart = []; store.set('cart', cart);
    toast('Account deleted'); location.hash = '#/welcome';
  }) },
    h('h2', {}, 'Delete my account'),
    h('p', {}, 'Your name, mobile number, addresses and product photos are removed.'),
    field('Password', 'password', { type: 'password' }),
    h('button', { class: 'btn danger' }, 'Delete account'));
  return [header('My account', user.name, '#/orders'), page(
    h('a', { href: '/privacy.html' }, 'Privacy policy'), user.role !== 'owner' && form)];
}

// ---------- router ----------
const routes = { welcome, login, shop, product: productPage, cart: cartPage, orders, sell, owner, account };
let renderCount = 0;
async function render() {
  const [, name = 'welcome', arg] = location.hash.split('/');
  const mine = ++renderCount;
  try {
    const nodes = await (routes[name] || welcome)(arg);
    if (mine === renderCount) app.replaceChildren(...nodes);
  } catch (err) { toast(err.message); }
}
window.addEventListener('hashchange', render);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
render();
