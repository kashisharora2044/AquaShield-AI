// ---------------------------------------------------------------------
// AquaShield AI assistant (chat window)
//
// The window is a thin client. Each message is sent to POST /chat together
// with everything the page currently knows about the selected place:
//   - the place and its IMD region          (currentLocation, style.js)
//   - this season's rainfall                (reportState.rainMeta)
//   - the river-flow outlook                (reportState.river)
//   - a 7-day rainfall forecast             (fetched here from Open-Meteo)
// The backend recomputes the model's verdict and explanation from that, so the
// answers always match what the risk panel shows.
//
// Reads two globals from style.js (currentLocation, reportState) and listens
// for the 'aquashield:location' / 'aquashield:result' events it dispatches.
// ---------------------------------------------------------------------
(function(){
  const fab = document.getElementById('aiFab');
  const panel = document.getElementById('aiChat');
  if (!fab || !panel) return;

  const logEl = document.getElementById('aiLog');
  const quickEl = document.getElementById('aiQuick');
  const ctxEl = document.getElementById('aiContext');
  const form = document.getElementById('aiForm');
  const input = document.getElementById('aiInput');
  const sendBtn = document.getElementById('aiSend');
  const dot = document.getElementById('aiFabDot');

  let opened = false;        // welcome message shown?
  let busy = false;
  let lastIntent = null;
  let shownLocation = null;  // label last announced in the chat
  let shownResultFor = null; // location label whose check result was announced
  let pendingIntro = false;  // a new place was picked while the window was closed
  let forecast = { key: null, days: null, promise: null };

  // The assistant only appears once the person has entered a location
  function updateFabVisibility(){
    const has = !!loc();
    fab.hidden = !has;
    if (!has && !panel.hidden) closeChat();
  }

  // ---------- page state (safe reads of style.js globals) ----------
  function loc(){
    try { return typeof currentLocation !== 'undefined' ? currentLocation : null; } catch(e){ return null; }
  }
  function rs(){
    try { return typeof reportState !== 'undefined' ? reportState : null; } catch(e){ return null; }
  }

  // ---------- 7-day rainfall forecast (Open-Meteo) ----------
  function loadForecast(){
    const l = loc();
    if (!l) { forecast = { key: null, days: null, promise: null }; return Promise.resolve(null); }
    const key = l.lat + ',' + l.lon;
    if (forecast.key === key && forecast.promise) return forecast.promise;
    const url = 'https://api.open-meteo.com/v1/forecast?latitude=' + l.lat + '&longitude=' + l.lon +
      '&daily=precipitation_sum,precipitation_probability_max,wind_gusts_10m_max&forecast_days=7&timezone=auto';
    const entry = { key, days: null, promise: null };
    entry.promise = fetch(url)
      .then(r => { if (!r.ok) throw new Error('forecast'); return r.json(); })
      .then(data => {
        const d = data.daily || {};
        const t = d.time || [];
        entry.days = t.map((date, i) => ({
          date,
          mm: d.precipitation_sum ? d.precipitation_sum[i] : null,
          prob: d.precipitation_probability_max ? d.precipitation_probability_max[i] : null,
          gust: d.wind_gusts_10m_max ? d.wind_gusts_10m_max[i] : null,
        })).filter(x => x.mm !== null && x.mm !== undefined);
        return entry.days;
      })
      .catch(() => { entry.days = null; if (forecast === entry) forecast = { key: null, days: null, promise: null }; return null; });
    forecast = entry;
    return entry.promise;
  }

  async function buildContext(){
    const l = loc();
    const ctx = {};
    if (l) {
      ctx.location = { label: l.label, subdivision: l.subdivision || null };
      const days = await loadForecast();
      if (days && days.length) ctx.forecast = days;
    }
    const st = rs();
    if (l && st && st.pred && st.rainMeta) {
      ctx.rainfall_used = st.rainMeta.rainfall_used;
      const monthly = st.rainMeta.live.monthly;
      ctx.season = { year: st.rainMeta.live.year, partial: Object.values(monthly).some(m => m.partial) };
    }
    if (l && st && st.river && st.river.available) ctx.river = st.river;
    return ctx;
  }

  // ---------- header context line ----------
  function renderContext(){
    const l = loc();
    const st = rs();
    let text, cls = '';
    if (!l) {
      text = 'No place selected';
    } else if (st && st.pred) {
      text = esc(l.label) + ' · <strong>' + esc(st.pred.risk) + ' risk</strong>';
      cls = 'risk-' + st.pred.risk.toLowerCase();
    } else if (!l.subdivision) {
      text = esc(l.label) + ' · region not matched';
    } else {
      text = esc(l.label) + ' · risk not checked yet';
    }
    ctxEl.className = 'ai-context ' + cls;
    ctxEl.innerHTML = '<span class="ai-ctx-dot" aria-hidden="true"></span><span>' + text + '</span>';
  }

  // ---------- tiny, safe markdown ----------
  function inline(s){
    return s
      .replace(/\{tel:(\d+)\}/g, '<a href="tel:$1">$1</a>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])_([^_]+?)_(?=[\s.,;:!?)]|$)/g, '$1<em>$2</em>');
  }
  function renderMarkdown(text){
    const safe = esc(text);   // esc() from style.js escapes & < > " '
    return safe.split(/\n\n---\n\n/).map(section => {
      const out = [];
      let list = null, para = [];
      const flushPara = () => { if (para.length) { out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; } };
      const flushList = () => { if (list) { out.push('<' + list.tag + '>' + list.items.map(i => '<li>' + inline(i) + '</li>').join('') + '</' + list.tag + '>'); list = null; } };
      for (const raw of section.split('\n')) {
        const line = raw.trimEnd();
        let m;
        if (!line.trim()) { flushPara(); flushList(); continue; }
        if ((m = line.match(/^- (.*)$/))) { flushPara(); if (!list || list.tag !== 'ul') { flushList(); list = { tag: 'ul', items: [] }; } list.items.push(m[1]); continue; }
        if ((m = line.match(/^\d+\. (.*)$/))) { flushPara(); if (!list || list.tag !== 'ol') { flushList(); list = { tag: 'ol', items: [] }; } list.items.push(m[1]); continue; }
        flushList(); para.push(line);
      }
      flushPara(); flushList();
      return out.join('');
    }).join('<hr>');
  }

  // ---------- message rendering ----------
  function scrollDown(){ logEl.scrollTop = logEl.scrollHeight; }

  function addUser(text){
    const el = document.createElement('div');
    el.className = 'ai-msg user';
    el.textContent = text;
    logEl.appendChild(el);
    scrollDown();
  }
  function addBot(res){
    const el = document.createElement('div');
    el.className = 'ai-msg bot' + (res.severity === 'urgent' ? ' urgent' : '');
    el.innerHTML = renderMarkdown(res.reply);
    if (res.actions && res.actions.length) {
      const row = document.createElement('div');
      row.className = 'ai-actions';
      res.actions.forEach(a => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'ai-action';
        b.textContent = a.label;
        b.addEventListener('click', () => { b.disabled = true; runAction(a); });
        row.appendChild(b);
      });
      el.appendChild(row);
    }
    logEl.appendChild(el);
    setQuick(res.suggestions || []);
    // Long answers open at their first line (not the end), so nothing is read out of order
    if (el.offsetHeight > logEl.clientHeight * 0.6) logEl.scrollTop = Math.max(0, el.offsetTop - logEl.offsetTop - 10);
    else scrollDown();
    return el;
  }
  function addNotice(text){
    const el = document.createElement('div');
    el.className = 'ai-notice';
    el.textContent = text;
    logEl.appendChild(el);
    scrollDown();
  }
  function setQuick(list){
    quickEl.innerHTML = '';
    list.forEach(q => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'ai-chip';
      b.textContent = q;
      b.addEventListener('click', () => ask(q));
      quickEl.appendChild(b);
    });
  }
  function showTyping(){
    const el = document.createElement('div');
    el.className = 'ai-msg bot typing';
    el.setAttribute('aria-label', 'Assistant is typing');
    el.innerHTML = '<span></span><span></span><span></span>';
    logEl.appendChild(el);
    scrollDown();
    return el;
  }

  // ---------- talking to the backend ----------
  async function fetchReply(message){
    const body = { message, context: await buildContext(), last_intent: lastIntent };
    const res = await fetch((typeof BACKEND_URL !== 'undefined' ? BACKEND_URL : '') + '/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || 'request failed');
    if (data.intents && data.intents.length) lastIntent = data.intents[0];
    return data;
  }

  async function bot(message, { showUser = true } = {}){
    if (busy) return;
    busy = true; sendBtn.disabled = true;
    if (showUser) addUser(message);
    setQuick([]);
    const typing = showTyping();
    try {
      const res = await fetchReply(message);
      typing.remove();
      addBot(res);
    } catch (err) {
      typing.remove();
      addBot({ severity: 'info', suggestions: [], actions: [], reply:
        "I couldn't reach the AquaShield server just now, so I can't give a tailored answer. " +
        "Make sure the backend is running (`python app.py`) and you're online.\n\n" +
        "If this is an emergency, call {tel:112} now: move to higher ground, stay out of floodwater and away from electricity." });
    } finally {
      busy = false; sendBtn.disabled = false;
      renderContext();
      if (!panel.hidden) input.focus({ preventScroll: true });
    }
  }
  function ask(text){ const t = text.trim(); if (t) bot(t); }

  // The "Run flood-risk check" button inside a bot message
  async function runAction(a){
    if (a.id !== 'run_check') return;
    const l = loc();
    if (!l || !l.subdivision || typeof checkFloodRisk !== 'function') return;
    addUser(a.label);
    busy = true; sendBtn.disabled = true; setQuick([]);
    const typing = showTyping();
    shownResultFor = l.label;   // the summary below replaces the generic 'result is in' notice
    try {
      await checkFloodRisk();
      typing.remove();
      busy = false; sendBtn.disabled = false;
      const st = rs();
      if (st && st.pred) {
        shownResultFor = l.label;
        await bot('What is the flood risk and why?', { showUser: false });
      } else {
        addBot({ severity: 'info', suggestions: [], actions: [], reply:
          "The check didn't complete — rainfall data may be unavailable right now. Check the message on the page and try again in a moment." });
      }
    } catch (e) {
      typing.remove(); busy = false; sendBtn.disabled = false;
      addBot({ severity: 'info', suggestions: [], actions: [], reply: "Something went wrong running the check. Please try again." });
    }
  }

  // ---------- open / close ----------
  async function openChat(){
    panel.hidden = false;
    fab.setAttribute('aria-expanded', 'true');
    document.body.classList.add('ai-open');
    dot.hidden = true;
    renderContext();
    if (!opened) {
      opened = true;
      shownLocation = loc() ? loc().label : null;
      const st = rs();
      shownResultFor = st && st.pred && loc() ? loc().label : null;
      await bot('hi', { showUser: false });
    } else {
      const intro = pendingIntro;
      pendingIntro = false;
      syncWithPage();
      const st = rs();
      if (intro && loc() && !(st && st.pred)) bot('What can I ask about this place?', { showUser: false });
    }
    input.focus({ preventScroll: true });
  }
  function closeChat(){
    panel.hidden = true;
    fab.setAttribute('aria-expanded', 'false');
    document.body.classList.remove('ai-open');
    fab.focus({ preventScroll: true });
  }
  function resetChat(){
    logEl.innerHTML = '';
    quickEl.innerHTML = '';
    lastIntent = null;
    opened = false;
    openChat();
  }

  // Keep the chat in step with what's happening on the page
  function syncWithPage(){
    renderContext();
    const l = loc();
    const st = rs();
    if (l && shownLocation !== l.label) {
      shownLocation = l.label;
      shownResultFor = null;
      lastIntent = null;
      addNotice(l.label);
      if (panel.hidden) { dot.hidden = false; pendingIntro = true; }
      loadForecast();
      if (!panel.hidden && !(st && st.pred)) {
        bot('What can I ask about this place?', { showUser: false });
      }
    }
    if (l && st && st.pred && shownResultFor !== l.label) {
      shownResultFor = l.label;
      addNotice('Result ready: ' + st.pred.risk + ' risk');
      if (panel.hidden) dot.hidden = false;
      else setQuick(['Why is it ' + st.pred.risk + ' risk?', 'What precautions should I take?', 'Can I travel tomorrow?']);
    }
  }

  window.addEventListener('aquashield:location', () => { updateFabVisibility(); loadForecast(); if (opened) syncWithPage(); });
  window.addEventListener('aquashield:result', () => { if (opened) syncWithPage(); else if (panel.hidden) dot.hidden = false; });

  updateFabVisibility();
  fab.addEventListener('click', () => { panel.hidden ? openChat() : closeChat(); });
  document.getElementById('aiClose').addEventListener('click', closeChat);
  document.getElementById('aiClear').addEventListener('click', resetChat);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) closeChat(); });
  form.addEventListener('submit', e => {
    e.preventDefault();
    const t = input.value;
    input.value = '';
    ask(t);
  });
})();
