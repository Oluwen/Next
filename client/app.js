'use strict';

// --- Config ---
const CONFIG_KEY = 'mt5claude_config';

function loadConfig() {
  try {
    return JSON.parse(localStorage.getItem(CONFIG_KEY) || '{}');
  } catch { return {}; }
}

function saveConfig(cfg) {
  localStorage.setItem(CONFIG_KEY, JSON.stringify(cfg));
}

function getApiBase() {
  const cfg = loadConfig();
  return cfg.serverUrl || `http://${location.hostname}:8000`;
}

// --- API ---
async function api(method, path, body) {
  const base = getApiBase();
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json' },
  };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const res = await fetch(base + path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

// --- State ---
let state = {
  sessionId: null,
  account: null,
  positions: [],
  tradeType: 'BUY',
  currentSymbol: '',
};

// --- DOM helpers ---
const $ = (id) => document.getElementById(id);
const show = (id) => $(id)?.classList.add('active');
const hide = (id) => $(id)?.classList.remove('active');

function toast(msg, isError = false) {
  const el = $('toast');
  el.textContent = msg;
  el.className = 'toast' + (isError ? ' error' : '');
  el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 2800);
}

function setLoading(btnId, loading) {
  const btn = $(btnId);
  if (!btn) return;
  btn.disabled = loading;
  if (loading) {
    btn._orig = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span>';
  } else {
    btn.innerHTML = btn._orig || btn.innerHTML;
  }
}

// --- Navigation ---
let activePage = 'account';

function navigate(page) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
  document.getElementById(page + '-page')?.classList.add('active');
  document.querySelector(`nav button[data-page="${page}"]`)?.classList.add('active');
  activePage = page;

  if (page === 'account') refreshAccount();
  if (page === 'positions') refreshPositions();
}

document.querySelectorAll('nav button').forEach(btn => {
  btn.addEventListener('click', () => navigate(btn.dataset.page));
});

// --- Account page ---
async function refreshAccount() {
  try {
    const data = await api('GET', '/api/account');
    state.account = data;
    renderAccount(data);
    setConnected(true);
  } catch (e) {
    renderAccountError(e.message);
    setConnected(false);
  }
}

function setConnected(ok) {
  const dot = $('status-dot');
  if (ok) dot.classList.add('connected');
  else dot.classList.remove('connected');
}

function renderAccount(a) {
  const profit = a.profit;
  $('account-content').innerHTML = `
    <div class="card-title">Счёт #${a.login} · ${a.server}</div>
    <div class="account-grid">
      <div class="stat">
        <span class="label">Баланс</span>
        <span class="value">${fmt(a.balance)} ${a.currency}</span>
      </div>
      <div class="stat">
        <span class="label">Эквити</span>
        <span class="value">${fmt(a.equity)} ${a.currency}</span>
      </div>
      <div class="stat">
        <span class="label">Маржа</span>
        <span class="value">${fmt(a.margin)} ${a.currency}</span>
      </div>
      <div class="stat">
        <span class="label">Свободная маржа</span>
        <span class="value">${fmt(a.free_margin)} ${a.currency}</span>
      </div>
      <div class="stat">
        <span class="label">Кредитное плечо</span>
        <span class="value">1:${a.leverage}</span>
      </div>
      <div class="stat">
        <span class="label">Прибыль</span>
        <span class="value ${profit >= 0 ? 'profit' : 'loss'}">${profit >= 0 ? '+' : ''}${fmt(profit)} ${a.currency}</span>
      </div>
    </div>
  `;
}

function renderAccountError(msg) {
  $('account-content').innerHTML = `<div class="empty">⚠️ Нет подключения к MT5<br><small>${msg}</small></div>`;
}

function fmt(n) { return Number(n).toFixed(2); }

// Analyze account with Claude
$('analyze-account-btn').addEventListener('click', async () => {
  navigate('chat');
  const msg = 'Проанализируй мой счёт MT5 и открытые позиции. Оцени текущий риск.';
  await sendChat(msg);
});

// --- Positions page ---
async function refreshPositions() {
  $('positions-content').innerHTML = '<div class="empty"><span class="spinner"></span></div>';
  try {
    const data = await api('GET', '/api/positions');
    state.positions = data;
    renderPositions(data);
  } catch (e) {
    $('positions-content').innerHTML = `<div class="empty">Ошибка: ${e.message}</div>`;
  }
}

function renderPositions(positions) {
  if (!positions.length) {
    $('positions-content').innerHTML = '<div class="empty">Нет открытых позиций</div>';
    return;
  }
  $('positions-content').innerHTML = positions.map(p => {
    const profitClass = p.profit >= 0 ? 'profit' : 'loss';
    const sign = p.profit >= 0 ? '+' : '';
    return `
      <div class="position-card">
        <div class="position-header">
          <span class="position-symbol">${p.symbol}</span>
          <span class="badge ${p.type.toLowerCase()}">${p.type}</span>
        </div>
        <div class="position-details">
          <div class="detail"><span>Объём</span><span>${p.volume}</span></div>
          <div class="detail"><span>Открыто</span><span>${p.open_price}</span></div>
          <div class="detail"><span>Текущая</span><span>${p.current_price}</span></div>
          <div class="detail"><span>SL / TP</span><span>${p.sl || '—'} / ${p.tp || '—'}</span></div>
        </div>
        <div class="position-profit ${profitClass}">${sign}${fmt(p.profit)} USD</div>
        <button class="close-btn" onclick="closePosition(${p.ticket})">Закрыть позицию #${p.ticket}</button>
      </div>
    `;
  }).join('');
}

async function closePosition(ticket) {
  if (!confirm(`Закрыть позицию #${ticket}?`)) return;
  try {
    await api('POST', '/api/close', { ticket });
    toast('Позиция закрыта');
    refreshPositions();
  } catch (e) {
    toast('Ошибка: ' + e.message, true);
  }
}
window.closePosition = closePosition;

// --- Market page ---
const symbolInput = $('symbol-input');

$('load-market-btn').addEventListener('click', () => loadMarket());

symbolInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') loadMarket();
});

async function loadMarket() {
  const symbol = symbolInput.value.toUpperCase().trim();
  if (!symbol) return;
  state.currentSymbol = symbol;
  setLoading('load-market-btn', true);
  try {
    const data = await api('GET', `/api/market/${symbol}?timeframe=H1&bars=30`);
    renderMarket(data);
  } catch (e) {
    toast('Символ не найден: ' + e.message, true);
  } finally {
    setLoading('load-market-btn', false);
  }
}

function renderMarket(data) {
  const tick = data.tick;
  $('market-info').innerHTML = `
    <div class="card-title">${tick.symbol} — ${tick.description}</div>
    <div class="tick-display">
      <span class="price">${tick.bid}</span>
      <div class="bid-ask">
        <div>BID ${tick.bid}</div>
        <div>ASK ${tick.ask}</div>
        <div style="color:var(--text-muted);font-size:11px">Спред ${tick.spread}</div>
      </div>
    </div>
  `;
  $('market-section').style.display = 'block';
}

$('analyze-market-btn').addEventListener('click', async () => {
  const symbol = state.currentSymbol || symbolInput.value.toUpperCase().trim();
  if (!symbol) { toast('Введите символ'); return; }
  navigate('chat');
  await sendChat(`Проанализируй рынок ${symbol} на H1. Дай рекомендацию с точками входа, SL и TP.`);
});

// --- Trade form ---
$('buy-btn').addEventListener('click', () => setTradeType('BUY'));
$('sell-btn').addEventListener('click', () => setTradeType('SELL'));

function setTradeType(type) {
  state.tradeType = type;
  $('buy-btn').className = 'trade-type-btn buy' + (type === 'BUY' ? ' active' : '');
  $('sell-btn').className = 'trade-type-btn sell' + (type === 'SELL' ? ' active' : '');
}
setTradeType('BUY');

$('place-order-btn').addEventListener('click', async () => {
  const symbol = ($('trade-symbol').value || state.currentSymbol).toUpperCase().trim();
  const volume = parseFloat($('trade-volume').value);
  const sl = parseFloat($('trade-sl').value) || 0;
  const tp = parseFloat($('trade-tp').value) || 0;

  if (!symbol) { toast('Введите символ', true); return; }
  if (!volume || volume <= 0) { toast('Введите объём', true); return; }

  const confirm_msg = `${state.tradeType} ${volume} ${symbol}${sl ? ` SL:${sl}` : ''}${tp ? ` TP:${tp}` : ''}?`;
  if (!confirm(confirm_msg)) return;

  setLoading('place-order-btn', true);
  try {
    const result = await api('POST', '/api/trade', {
      symbol, type: state.tradeType, volume, sl, tp
    });
    toast(`Ордер #${result.ticket} открыт по ${result.price}`);
  } catch (e) {
    toast('Ошибка: ' + e.message, true);
  } finally {
    setLoading('place-order-btn', false);
  }
});

// --- Chat page ---
const chatMessages = $('chat-messages');
const chatInput = $('chat-input');

$('send-btn').addEventListener('click', () => handleChatSend());
chatInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    handleChatSend();
  }
});

// Quick prompts
document.querySelectorAll('.quick-prompt').forEach(btn => {
  btn.addEventListener('click', () => {
    chatInput.value = btn.dataset.prompt;
    chatInput.focus();
  });
});

function handleChatSend() {
  const text = chatInput.value.trim();
  if (!text) return;
  chatInput.value = '';
  sendChat(text);
}

async function sendChat(message) {
  appendMsg('user', message);
  const loadingEl = appendMsg('assistant', '<span class="spinner"></span>');

  try {
    const data = await api('POST', '/api/chat', {
      message,
      session_id: state.sessionId,
    });
    state.sessionId = data.session_id;
    loadingEl.innerHTML = data.reply;
  } catch (e) {
    loadingEl.innerHTML = '⚠️ Ошибка: ' + e.message;
    loadingEl.style.color = 'var(--loss)';
  }
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendMsg(role, html) {
  const el = document.createElement('div');
  el.className = `msg ${role}`;
  el.innerHTML = html;
  chatMessages.appendChild(el);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return el;
}

$('clear-chat-btn').addEventListener('click', async () => {
  if (state.sessionId) {
    await api('DELETE', `/api/chat/${state.sessionId}`).catch(() => {});
    state.sessionId = null;
  }
  chatMessages.innerHTML = `
    <div class="msg system">Новый чат начат</div>
  `;
});

// --- Settings page ---
(function loadSettings() {
  const cfg = loadConfig();
  $('server-url').value = cfg.serverUrl || '';
})();

$('save-settings-btn').addEventListener('click', () => {
  const cfg = {
    serverUrl: $('server-url').value.trim().replace(/\/$/, ''),
  };
  saveConfig(cfg);
  toast('Настройки сохранены');
  setTimeout(() => refreshAccount(), 500);
});

$('test-conn-btn').addEventListener('click', async () => {
  setLoading('test-conn-btn', true);
  try {
    const data = await api('GET', '/api/health');
    toast(`OK · MT5: ${data.mt5_connected ? 'подключён' : 'не подключён'}`);
    setConnected(data.mt5_connected);
  } catch (e) {
    toast('Нет соединения: ' + e.message, true);
  } finally {
    setLoading('test-conn-btn', false);
  }
});

// --- Init ---
refreshAccount();
navigate('account');
