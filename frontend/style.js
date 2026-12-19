// Live date + time, updates every second
(function updateDateTag(){
  const el = document.getElementById('dateTag');
  function render(){
    const now = new Date();
    const date = now.toLocaleDateString('en-IN', { day:'numeric', month:'short', year:'numeric' });
    const time = now.toLocaleTimeString('en-IN', { hour:'2-digit', minute:'2-digit', second:'2-digit' });
    el.innerHTML = date + '<span class="tag-sep">·</span><span class="time-part">' + time + '</span>';
  }
  render();
  setInterval(render, 1000);
})();

// Light rain — straight-falling drops, randomized position/speed for a natural look
(function createRain(){
  const container = document.getElementById('rain');
  const dropCount = 55;
  for (let i = 0; i < dropCount; i++){
    const drop = document.createElement('div');
    drop.className = 'raindrop';
    drop.style.left = (Math.random() * 100) + '%';
    drop.style.opacity = (0.15 + Math.random() * 0.35).toFixed(2);
    drop.style.animationDuration = (0.7 + Math.random() * 0.9) + 's';
    drop.style.animationDelay = (Math.random() * 2) + 's';
    container.appendChild(drop);
  }
})();


// ---------------------------------------------------------------------
// AquaShield backend
// Served from the same Flask app as this page now, so relative paths
// work - no separate frontend server, no CORS needed.
// ---------------------------------------------------------------------
const BACKEND_URL = '';

// ---------------------------------------------------------------------
// Location -> IMD meteorological subdivision lookup
//
// The model was trained on 36 IMD subdivisions, which don't line up 1:1
// with Indian states - some states are split into 2-3 subdivisions
// (Rajasthan, UP, MP, Maharashtra, Gujarat, Karnataka, Andhra Pradesh,
// West Bengal). For those we match on district name; anything we don't
// recognise falls back to that state's most common/default subdivision.
//
// This is a best-effort approximation, not an official IMD boundary
// lookup - good enough to get a reasonable prediction, not survey-grade.
// ---------------------------------------------------------------------

const STATE_TO_SUBDIVISION = {
  'arunachal pradesh': 'ARUNACHAL PRADESH',
  'assam': 'ASSAM & MEGHALAYA',
  'meghalaya': 'ASSAM & MEGHALAYA',
  'bihar': 'BIHAR',
  'chhattisgarh': 'CHHATTISGARH',
  'haryana': 'HARYANA DELHI & CHANDIGARH',
  'delhi': 'HARYANA DELHI & CHANDIGARH',
  'nct of delhi': 'HARYANA DELHI & CHANDIGARH',
  'chandigarh': 'HARYANA DELHI & CHANDIGARH',
  'himachal pradesh': 'HIMACHAL PRADESH',
  'jammu and kashmir': 'JAMMU & KASHMIR',
  'ladakh': 'JAMMU & KASHMIR',
  'jharkhand': 'JHARKHAND',
  'kerala': 'KERALA',
  'lakshadweep': 'LAKSHADWEEP',
  'nagaland': 'NAGA MANI MIZO TRIPURA',
  'manipur': 'NAGA MANI MIZO TRIPURA',
  'mizoram': 'NAGA MANI MIZO TRIPURA',
  'tripura': 'NAGA MANI MIZO TRIPURA',
  'odisha': 'ORISSA',
  'orissa': 'ORISSA',
  'punjab': 'PUNJAB',
  'sikkim': 'SUB HIMALAYAN WEST BENGAL & SIKKIM',
  'tamil nadu': 'TAMIL NADU',
  'puducherry': 'TAMIL NADU',
  'telangana': 'TELANGANA',
  'uttarakhand': 'UTTARAKHAND',
  'andaman and nicobar islands': 'ANDAMAN & NICOBAR ISLANDS',
  'goa': 'KONKAN & GOA',
  'dadra and nagar haveli and daman and diu': 'GUJARAT REGION',
};

// For states split across multiple subdivisions: match district (lowercased)
// against these lists; unmatched districts use `default`.
const SPLIT_STATES = {
  'andhra pradesh': {
    default: 'COASTAL ANDHRA PRADESH',
    rules: [
      { subdivision: 'RAYALSEEMA', districts: ['anantapur', 'kurnool', 'kadapa', 'ysr', 'chittoor', 'sri sathya sai'] },
    ],
  },
  'karnataka': {
    default: 'SOUTH INTERIOR KARNATAKA',
    rules: [
      { subdivision: 'COASTAL KARNATAKA', districts: ['dakshina kannada', 'udupi', 'uttara kannada'] },
      { subdivision: 'NORTH INTERIOR KARNATAKA', districts: ['belagavi', 'belgaum', 'bagalkot', 'vijayapura', 'bijapur', 'dharwad', 'gadag', 'haveri', 'kalaburagi', 'gulbarga', 'bidar', 'raichur', 'koppal', 'yadgir', 'ballari', 'bellary'] },
    ],
  },
  'madhya pradesh': {
    default: 'WEST MADHYA PRADESH',
    rules: [
      { subdivision: 'EAST MADHYA PRADESH', districts: ['jabalpur', 'chhindwara', 'seoni', 'balaghat', 'mandla', 'dindori', 'sagar', 'damoh', 'panna', 'chhatarpur', 'tikamgarh', 'satna', 'rewa', 'sidhi', 'singrauli', 'shahdol', 'umaria', 'anuppur', 'katni', 'narsinghpur', 'betul'] },
    ],
  },
  'maharashtra': {
    default: 'MADHYA MAHARASHTRA',
    rules: [
      { subdivision: 'KONKAN & GOA', districts: ['mumbai', 'mumbai suburban', 'thane', 'palghar', 'raigad', 'ratnagiri', 'sindhudurg'] },
      { subdivision: 'MATATHWADA', districts: ['aurangabad', 'chhatrapati sambhajinagar', 'jalna', 'beed', 'bid', 'latur', 'osmanabad', 'dharashiv', 'nanded', 'parbhani', 'hingoli'] },
      { subdivision: 'VIDARBHA', districts: ['nagpur', 'amravati', 'akola', 'yavatmal', 'wardha', 'buldhana', 'washim', 'bhandara', 'gondia', 'chandrapur', 'gadchiroli'] },
    ],
  },
  'rajasthan': {
    default: 'EAST RAJASTHAN',
    rules: [
      { subdivision: 'WEST RAJASTHAN', districts: ['jodhpur', 'jaisalmer', 'barmer', 'bikaner', 'sri ganganagar', 'ganganagar', 'hanumangarh', 'churu', 'nagaur', 'jalore', 'pali', 'sirohi'] },
    ],
  },
  'uttar pradesh': {
    default: 'EAST UTTAR PRADESH',
    rules: [
      { subdivision: 'WEST UTTAR PRADESH', districts: ['meerut', 'agra', 'aligarh', 'bareilly', 'moradabad', 'saharanpur', 'muzaffarnagar', 'ghaziabad', 'gautam buddha nagar', 'noida', 'bulandshahr', 'mathura', 'etah', 'mainpuri', 'firozabad', 'shamli', 'bijnor', 'rampur'] },
    ],
  },
  'west bengal': {
    default: 'GANGETIC WEST BENGAL',
    rules: [
      { subdivision: 'SUB HIMALAYAN WEST BENGAL & SIKKIM', districts: ['darjeeling', 'jalpaiguri', 'alipurduar', 'cooch behar', 'koch bihar', 'kalimpong'] },
    ],
  },
  'gujarat': {
    default: 'GUJARAT REGION',
    rules: [
      { subdivision: 'SAURASHTRA & KUTCH', districts: ['kutch', 'kachchh', 'rajkot', 'jamnagar', 'junagadh', 'porbandar', 'bhavnagar', 'surendranagar', 'amreli', 'morbi', 'gir somnath', 'devbhoomi dwarka', 'botad'] },
    ],
  },
};

/**
 * Resolve a Nominatim address object to one of the 36 IMD subdivisions.
 * Returns null if we can't confidently map it.
 */
function resolveSubdivision(address){
  if (!address) return null;
  const state = (address.state || '').toLowerCase().trim();
  const district = (address.state_district || address.county || address.city_district || address.city || '').toLowerCase().trim();

  if (SPLIT_STATES[state]){
    const cfg = SPLIT_STATES[state];
    for (const rule of cfg.rules){
      if (rule.districts.some(d => district.includes(d))){
        return rule.subdivision;
      }
    }
    return cfg.default;
  }

  if (STATE_TO_SUBDIVISION[state]) return STATE_TO_SUBDIVISION[state];

  return null;
}

// ---------------------------------------------------------------------

const INDIA_CENTER = [22.9734, 78.6569];
const map = L.map('map', { scrollWheelZoom:true }).setView(INDIA_CENTER, 5);

// Standard Leaflet setup: OpenStreetMap tiles (free, no API key).
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  maxZoom: 19
}).addTo(map);
L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map);

let marker = null;
let ring = null;
let currentLocation = null; // { lat, lon, label, subdivision }

function zoomForType(type, placeClass){
  if (type === 'state') return 7;
  if (type === 'city' || type === 'administrative') return 10;
  if (type === 'county' || placeClass === 'boundary') return 9;
  if (type === 'village' || type === 'town' || type === 'suburb') return 13;
  return 11;
}

// Escape text from the geocoder before putting it into HTML
function esc(str){
  return String(str).replace(/[&<>"']/g, c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c]));
}

function hideResults(){
  const box = document.getElementById('searchResults');
  box.hidden = true;
  box.innerHTML = '';
}

/**
 * Drop the marker + ring on a chosen place, fly there, and open the risk card.
 */
function selectPlace(place){
  const statusEl = document.getElementById('statusMsg');
  const lat = parseFloat(place.lat);
  const lon = parseFloat(place.lon);
  const zoom = zoomForType(place.type, place.class);

  hideResults();
  map.flyTo([lat, lon], zoom, { duration: 1.4 });

  if (marker) map.removeLayer(marker);
  if (ring) map.removeLayer(ring);

  marker = L.marker([lat, lon]).addTo(map)
    .bindPopup(`<strong>${esc(place.display_name.split(',')[0])}</strong><br>${esc(place.display_name)}`)
    .openPopup();

  ring = L.circle([lat, lon], {
    radius: 9000,
    color: '#eab54e',
    weight: 1.5,
    fillColor: '#eab54e',
    fillOpacity: 0.08
  }).addTo(map);

  statusEl.textContent = `Showing: ${place.display_name}`;
  statusEl.className = 'status-msg ok';

  currentLocation = {
    lat, lon,
    label: place.display_name.split(',')[0],
    subdivision: resolveSubdivision(place.address),
  };
  showRiskCard(currentLocation);
}

/**
 * Show up to 5 matches so the person can pick the right one
 * (e.g. several places called "Aurangabad").
 */
function renderResults(places){
  const box = document.getElementById('searchResults');
  const items = places.map((pl, i) => {
    const parts = pl.display_name.split(',');
    const name = parts[0];
    const meta = parts.slice(1).join(',').trim();
    return `<button type="button" class="result-item" data-i="${i}">
      <span class="ri-name">${esc(name)}</span><span class="ri-meta">${esc(meta)}</span>
    </button>`;
  }).join('');
  box.innerHTML = `<div class="results-head">Did you mean…</div>${items}`;
  box.hidden = false;
  box.querySelectorAll('.result-item').forEach(btn => {
    btn.addEventListener('click', () => selectPlace(places[Number(btn.dataset.i)]));
  });
}

async function searchLocation(query){
  const statusEl = document.getElementById('statusMsg');
  const btn = document.getElementById('searchBtn');
  hideResults();
  if (!query || !query.trim()){
    statusEl.textContent = 'Type a place name first.';
    statusEl.className = 'status-msg err';
    return;
  }
  statusEl.textContent = 'Searching...';
  statusEl.className = 'status-msg';
  btn.disabled = true;

  try{
    // Triggered only by Enter / the Locate button (not on every keystroke),
    // which keeps us within Nominatim's usage policy.
    const url = `https://nominatim.openstreetmap.org/search?format=json&countrycodes=in&limit=5&addressdetails=1&q=${encodeURIComponent(query)}`;
    const res = await fetch(url, { headers: { 'Accept':'application/json' } });
    const data = await res.json();

    if (!data || data.length === 0){
      statusEl.textContent = `Couldn't find "${query}" in India — try another spelling.`;
      statusEl.className = 'status-msg err';
      return;
    }

    if (data.length === 1){
      selectPlace(data[0]);
    } else {
      statusEl.textContent = `${data.length} matches for "${query}" — pick one below.`;
      statusEl.className = 'status-msg';
      renderResults(data);
    }
  }catch(err){
    statusEl.textContent = 'Something went wrong reaching the map service. Try again.';
    statusEl.className = 'status-msg err';
  }finally{
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------------
// Live rainfall (Open-Meteo archive API — free, no key, CORS-enabled)
//
// Pulls this year's actual JUN-SEP daily rainfall for the searched
// location and sums it into monthly totals, so the model sees real
// current-season numbers instead of the 1901-2015 climatology average.
// The current month is usually incomplete, so we also project it to a
// full-month estimate (scaled by days elapsed) and clearly flag it as
// such in the UI - never silently pass off a partial month as final.
// ---------------------------------------------------------------------

const MONSOON_MONTHS = [
  { key: 'JUN', index: 5 }, // JS months are 0-based
  { key: 'JUL', index: 6 },
  { key: 'AUG', index: 7 },
  { key: 'SEP', index: 8 },
];

function fmtDate(d){
  // Local calendar date as YYYY-MM-DD (toISOString() would use UTC and can be a day off)
  const pad = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/**
 * Which monsoon season to assess. The model needs all four months (Jun-Sep),
 * so the current year is used only once September has about a week of data
 * (to project the rest of the month from). Before that - Jan to early Sep - the
 * most recent complete season is used, so the check works all year round
 * instead of returning "no data".
 */
const MIN_SEP_DAYS = 7;
function monsoonYearToUse(today = new Date()){
  const cutoff = new Date(today);
  cutoff.setDate(cutoff.getDate() - 2);       // archive data lags ~2 days
  const ready = new Date(today.getFullYear(), 8, MIN_SEP_DAYS);  // Sep 7
  return cutoff >= ready ? today.getFullYear() : today.getFullYear() - 1;
}

/**
 * Fetch daily precipitation for a lat/lon and bucket it into JUN-SEP
 * monthly totals for a given year. Returns:
 * {
 *   year, asOfDate,
 *   monthly: { JUN: {value, actualSoFar, partial, daysElapsed, daysInMonth}, ... }
 * }
 * Throws on network/API failure - caller decides the fallback.
 */
async function fetchLiveRainfall(lat, lon, year){
  const today = new Date();
  // Archive API typically lags a couple of days behind real-time; stay
  // just behind that edge so we don't request dates it can't serve yet.
  const cutoff = new Date(today);
  cutoff.setDate(cutoff.getDate() - 2);

  const seasonStart = new Date(year, 5, 1);   // Jun 1
  const seasonEnd = new Date(year, 8, 30);    // Sep 30
  const requestEnd = cutoff < seasonEnd ? cutoff : seasonEnd;

  if (requestEnd < seasonStart){
    // This year's monsoon hasn't started yet - nothing live to fetch.
    return null;
  }

  const url = `https://archive-api.open-meteo.com/v1/archive?latitude=${lat}&longitude=${lon}` +
    `&start_date=${fmtDate(seasonStart)}&end_date=${fmtDate(requestEnd)}` +
    `&daily=precipitation_sum&timezone=auto`;

  const res = await fetch(url);
  if (!res.ok) throw new Error('rainfall fetch failed');
  const data = await res.json();
  const dates = (data.daily && data.daily.time) || [];
  const values = (data.daily && data.daily.precipitation_sum) || [];

  const monthly = {};
  for (const { key, index } of MONSOON_MONTHS){
    const monthStart = new Date(year, index, 1);
    const monthEnd = new Date(year, index + 1, 0);
    const daysInMonthTotal = monthEnd.getDate();

    if (monthStart > requestEnd){
      // Month hasn't happened yet this year at all.
      monthly[key] = { value: null, partial: false, noData: true };
      continue;
    }

    const monthPrefix = `${year}-${String(index + 1).padStart(2, '0')}-`;
    let sum = 0, daysCounted = 0;
    for (let i = 0; i < dates.length; i++){
      // Compare on the YYYY-MM-DD string itself; new Date('YYYY-MM-DD') parses as UTC
      // and would shift days into the wrong month in timezones west of UTC.
      if (dates[i].startsWith(monthPrefix) && values[i] !== null && values[i] !== undefined){
        sum += values[i];
        daysCounted++;
      }
    }

    const isPartial = monthEnd > requestEnd;
    const projected = daysCounted > 0 && isPartial
      ? Math.round((sum * (daysInMonthTotal / daysCounted)) * 10) / 10
      : Math.round(sum * 10) / 10;

    monthly[key] = {
      value: isPartial ? projected : Math.round(sum * 10) / 10,
      actualSoFar: Math.round(sum * 10) / 10,
      partial: isPartial,
      daysElapsed: daysCounted,
      daysInMonth: daysInMonthTotal,
      noData: daysCounted === 0,
    };
  }

  return { year, asOfDate: fmtDate(requestEnd), monthly };
}

// ---------------------------------------------------------------------
// "Right now" conditions - for travel/road decisions
//
// The seasonal model above answers "is this an unusually wet monsoon
// overall" - it aggregates months, so a short, intense burst (exactly
// what causes flash floods and cuts off roads) can get diluted into
// invisibility. This panel instead looks at short-term rainfall and
// classifies it against IMD's own 24h rainfall alert thresholds - the
// same scale used in real flood/road advisories.
// ---------------------------------------------------------------------

const IMD_ALERT_TIERS = [
  { min: 204.5, key: 'red', travel: 'unsafe', travelLabel: '✕ Unsafe to travel', label: 'Red alert level', note: 'Extremely heavy rain (>204mm/24h) - roads and low-lying areas may be impassable.' },
  { min: 115.6, key: 'orange', travel: 'unsafe', travelLabel: '✕ Unsafe to travel', label: 'Orange alert level', note: 'Very heavy rain (115-204mm/24h) - expect waterlogging and possible road disruption.' },
  { min: 64.5, key: 'yellow', travel: 'caution', travelLabel: '⚠ Travel with caution', label: 'Yellow alert level', note: 'Heavy rain (64-115mm/24h) - travel with caution, some low-lying roads may flood.' },
  { min: 0, key: 'green', travel: 'safe', travelLabel: '✓ Safe to travel', label: 'No active alert', note: 'Rainfall is below IMD heavy-rain thresholds for the last few days.' },
];

function imdTierFor(mm){
  return IMD_ALERT_TIERS.find(t => mm >= t.min);
}

/**
 * Fetch the last few days of actual rainfall plus a short forecast for
 * a lat/lon, using Open-Meteo's forecast endpoint (less lag than the
 * archive endpoint, so it reflects rain from the last day or two).
 */
async function fetchRecentConditions(lat, lon){
  const url = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}` +
    `&daily=precipitation_sum&past_days=3&forecast_days=2&timezone=auto`;
  const res = await fetch(url);
  if (!res.ok) throw new Error('recent conditions fetch failed');
  const data = await res.json();
  const dates = (data.daily && data.daily.time) || [];
  const values = (data.daily && data.daily.precipitation_sum) || [];
  const todayStr = fmtDate(new Date());

  const days = dates.map((d, i) => ({
    date: d,
    mm: values[i] === null || values[i] === undefined ? null : Math.round(values[i] * 10) / 10,
    isForecast: d > todayStr,
  })).filter(d => d.mm !== null);

  const pastDays = days.filter(d => !d.isForecast);
  const worstRecent = pastDays.length ? Math.max(...pastDays.map(d => d.mm)) : 0;

  const forecastDays = days.filter(d => d.isForecast);
  const worstForecast = forecastDays.length ? Math.max(...forecastDays.map(d => d.mm)) : 0;

  return { days, worstRecent, worstForecast, tier: imdTierFor(worstRecent) };
}

function renderNowPanel(conditions){
  const panel = document.getElementById('nowPanel');
  const el = document.getElementById('nowResult');
  panel.style.display = 'block';

  const dayCells = conditions.days.map(d => {
    const label = new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' });
    return `
      <div class="now-day${d.isForecast ? ' forecast' : ''}">
        ${label}
        <span class="nd-val">${d.mm}mm</span>
      </div>`;
  }).join('');

  const t = conditions.tier;
  const peak = conditions.worstRecent;
  const forecastTier = imdTierFor(conditions.worstForecast);
  const forecastWarn = forecastTier.min >= 64.5
    ? ` Heads up: the forecast shows heavy rain (up to ${conditions.worstForecast}mm in a day) in the next 2 days.`
    : '';
  const summary = t.key === 'green'
    ? `Highest daily rainfall over the past 3 days and today was ${peak}mm, below IMD's heavy-rain level of 64.5mm.`
    : `Highest daily rainfall over the past 3 days and today was ${peak}mm. ${t.note}`;

  el.innerHTML = `
    <div class="now-head">
      <div class="alert-badge alert-${t.key}">${t.label}</div>
      <div class="travel-verdict travel-${t.travel}">${t.travelLabel}</div>
    </div>
    <div class="travel-note">${summary}${forecastWarn}</div>
    <div class="now-days">${dayCells}</div>
    <div class="risk-note">Dashed cells are forecasts, not observations. This is a rainfall-only guide: it doesn't include road closures, drainage or river levels, so check local advisories before travelling.</div>
  `;
}

// ---------------------------------------------------------------------
// Flood risk check
// ---------------------------------------------------------------------

function showRiskCard(loc){
  const card = document.getElementById('riskCard');
  const label = document.getElementById('riskLocationLabel');
  const resultEl = document.getElementById('riskResult');
  const btn = document.getElementById('checkRiskBtn');

  resultEl.innerHTML = '';
  document.getElementById('nowPanel').style.display = 'none';  // don't show the previous place's conditions
  resetRiverPanel();
  hideReportBar();
  reportState = null;
  card.style.display = 'block';
  btn.disabled = false;
  btn.textContent = 'Check Flood Risk';

  if (loc.subdivision){
    label.textContent = `For ${loc.label} (matched to IMD region: ${loc.subdivision})`;
  } else {
    label.textContent = `Couldn't confidently match "${loc.label}" to one of the 36 IMD regions this model knows — try a nearby major city or state name instead.`;
    btn.disabled = true;
  }
  window.dispatchEvent(new CustomEvent('aquashield:location'));

  // One step: as soon as a place is chosen, run the flood-risk check and bring the result into view
  if (loc.subdivision){
    checkFloodRisk();
    card.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

// Everything the PDF report needs for the place currently on screen.
// A fresh object is made for every check, so a slow response for a previous
// place can tell it is stale (state !== reportState) and is dropped.
let reportState = null;

function showReportBar(){
  document.getElementById('reportHint').textContent = '';
  document.getElementById('reportBar').style.display = 'flex';
}
function hideReportBar(){
  document.getElementById('reportBar').style.display = 'none';
  document.getElementById('reportHint').textContent = '';
}

async function checkFloodRisk(){
  if (!currentLocation || !currentLocation.subdivision) return;

  const btn = document.getElementById('checkRiskBtn');
  const resultEl = document.getElementById('riskResult');
  const nowPanel = document.getElementById('nowPanel');
  btn.disabled = true;
  btn.textContent = 'Fetching live rainfall...';
  resultEl.innerHTML = '';
  nowPanel.style.display = 'none';
  hideReportBar();

  const { lat, lon, subdivision } = currentLocation;
  const state = reportState = {
    generatedAt: null, location: { ...currentLocation },
    pred: null, rainMeta: null, now: null, river: null,
  };
  const year = monsoonYearToUse();

  // "Right now" conditions and the river-flow outlook run independently of the
  // seasonal model below - if either fails, the seasonal check still proceeds.
  fetchRecentConditions(lat, lon)
    .then(c => { if (state !== reportState) return; state.now = c; renderNowPanel(c); })
    .catch(() => { /* silently skip - seasonal panel is still useful on its own */ });

  showRiverLoading();
  fetchRiverOutlook(lat, lon)
    .then(r => { if (state !== reportState) return; state.river = r; renderRiverPanel(r); })
    .catch(() => { if (state !== reportState) return; state.river = null; renderRiverUnavailable(); });

  try{
    const live = await fetchLiveRainfall(lat, lon, year);
    if (state !== reportState) return;
    const monthsAllPresent = live && MONSOON_MONTHS.every(({ key }) => live.monthly[key].value !== null);

    if (!monthsAllPresent){
      resultEl.innerHTML = `<div class="status-msg err">
        No live monsoon rainfall data available for this location right now
        for the ${year} monsoon (Jun-Sep).
        This may be a temporary service issue - please try again shortly.
      </div>`;
      return;
    }

    btn.textContent = 'Checking...';
    const body = {
      subdivision,
      jun: live.monthly.JUN.value,
      jul: live.monthly.JUL.value,
      aug: live.monthly.AUG.value,
      sep: live.monthly.SEP.value,
    };
    const res = await fetch(`${BACKEND_URL}/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const pred = await res.json();
    if (!res.ok) throw new Error(pred.error || 'prediction failed');
    if (state !== reportState) return;
    pred.probabilities = pred.probabilities || {};
    const rainMeta = { live, rainfall_used: { JUN: body.jun, JUL: body.jul, AUG: body.aug, SEP: body.sep } };

    renderRiskResult(pred, rainMeta);
    state.pred = pred;
    state.rainMeta = rainMeta;
    state.generatedAt = new Date();
    showReportBar();
    window.dispatchEvent(new CustomEvent('aquashield:result'));
  }catch(err){
    if (state === reportState){
      resultEl.innerHTML = `<div class="status-msg err">Couldn't complete the check (${esc(err.message)}). Make sure the AquaShield backend is running (python app.py) and you're online.</div>`;
    }
  }finally{
    if (state === reportState){
      btn.disabled = false;
      btn.textContent = 'Check Again';
    }
  }
}

const RISK_EXPLAIN = {
  Low: "Rainfall is at or below this region's long-term average, so rainfall-driven flood risk is low.",
  Medium: "Rainfall is above this region's long-term average, so rainfall-driven flood risk is moderate.",
  High: "Rainfall is well above this region's long-term average, so rainfall-driven flood risk is high.",
};

function titleCase(str){
  return str.toLowerCase().replace(/(^|[\s&-])([a-z])/g, (m, sep, ch) => sep + ch.toUpperCase());
}

// "▲ 24% above normal" / "▼ 15% below normal" / "near normal"
function vsNormal(value, normal){
  if (!(normal > 0)) return null;
  const pct = Math.round((value / normal - 1) * 100);
  if (Math.abs(pct) < 10) return { cls: 'near', text: 'near normal' };
  return pct > 0
    ? { cls: 'above', text: `▲ ${pct}% above normal` }
    : { cls: 'below', text: `▼ ${-pct}% below normal` };
}

function renderRiskResult(pred, rainMeta){
  const resultEl = document.getElementById('riskResult');
  const riskClass = 'risk-' + pred.risk.toLowerCase();
  const region = currentLocation && currentLocation.subdivision ? titleCase(currentLocation.subdivision) : 'this region';
  const normals = pred.normal_rainfall || null;   // may be absent on an older backend

  const probOrder = ['Low', 'Medium', 'High'];
  const probRows = probOrder.map(k => {
    const pct = Math.round((pred.probabilities[k] || 0) * 100);
    return `
      <div class="prob-row${k === pred.risk ? ' is-pred' : ''}">
        <span class="prob-name">${k}</span>
        <span class="prob-track"><span class="prob-fill f-${k.toLowerCase()}" style="width:${pct}%"></span></span>
        <span class="prob-pct">${pct}%</span>
      </div>`;
  }).join('');

  const months = ['JUN', 'JUL', 'AUG', 'SEP'];
  const rain = rainMeta.rainfall_used;
  const rainCells = months.map(m => {
    const info = rainMeta.live.monthly[m];
    const tag = info.partial ? 'projected' : 'actual';
    const tagClass = info.partial ? 'estimated' : 'live';
    const cmp = normals ? vsNormal(rain[m], normals[m]) : null;
    return `
      <div class="rain-month">
        ${m}
        <span class="rm-val">${Math.round(rain[m])}mm</span>
        ${cmp ? `<span class="rm-vs ${cmp.cls}">${cmp.text}</span><span class="rm-normal">normal: ${Math.round(normals[m])}mm</span>` : ''}
        <span class="rm-tag ${tagClass}">${tag}</span>
      </div>`;
  }).join('');

  let totalLine = '';
  const total = months.reduce((sum, m) => sum + rain[m], 0);
  if (normals){
    const normalTotal = months.reduce((sum, m) => sum + normals[m], 0);
    const cmp = vsNormal(total, normalTotal);
    totalLine = `<div class="season-total">Season total: <strong>${Math.round(total)}mm</strong> · normal for ${esc(region)}: ${Math.round(normalTotal)}mm` +
      (cmp ? ` · <span class="st-vs ${cmp.cls}">${cmp.text}</span>` : '') + `</div>`;
  } else {
    totalLine = `<div class="season-total">Season total: <strong>${Math.round(total)}mm</strong></div>`;
  }

  const anyPartial = months.some(m => rainMeta.live.monthly[m].partial);
  const note = anyPartial
    ? `Based on this ${rainMeta.live.year} monsoon's actual rainfall so far (as of ${rainMeta.live.asOfDate}, via Open-Meteo). Months marked "projected" are still in progress and scaled up from days elapsed so far - treat that figure as a running estimate, not a final total.`
    : `Based on the complete ${rainMeta.live.year} monsoon season (Jun-Sep), via Open-Meteo.`;
  const currentYear = new Date().getFullYear();
  const seasonNote = rainMeta.live.year < currentYear
    ? ` This is the latest monsoon with all four months of data; the ${currentYear} season isn't far enough along yet.`
    : '';
  const normalsNote = (normals ? ` "Normal" is the region's 1901-2015 average.` : '') +
    ` Low/Medium/High describe how wet the season is versus normal; they are not recorded flood events.`;

  resultEl.innerHTML = `
    <div class="risk-badge ${riskClass}">${pred.risk} risk</div>
    <p class="season-explain">${RISK_EXPLAIN[pred.risk] || ''}</p>

    ${pred.basis === 'observed' ? '' : `<div class="sub-title">Model confidence</div>
         ${probRows}`}

    <div class="sub-title">Monthly rainfall vs. normal</div>
    <div class="rain-breakdown">${rainCells}</div>
    ${totalLine}

    <div class="risk-note">${note}${seasonNote}${normalsNote}</div>
  `;
}

document.getElementById('checkRiskBtn').addEventListener('click', checkFloodRisk);

document.getElementById('downloadReportBtn').addEventListener('click', () => {
  const hint = document.getElementById('reportHint');
  if (!reportState || !reportState.pred) return;
  try{
    downloadReport(reportState);
    hint.textContent = reportState.river || reportState.now
      ? 'Report saved to your downloads.'
      : 'Report saved. Some live panels were still loading, so they are marked unavailable in it - click again once they appear to include them.';
  }catch(err){
    hint.textContent = `Couldn't create the PDF: ${err.message}.`;
  }
});

document.getElementById('searchBtn').addEventListener('click', () => {
  searchLocation(document.getElementById('locationInput').value);
});

document.getElementById('locationInput').addEventListener('keydown', (e) => {
  if (e.key === 'Escape') hideResults();
  if (e.key === 'Enter'){
    searchLocation(document.getElementById('locationInput').value);
  }
});

document.querySelectorAll('.chip').forEach(chip => {
  chip.addEventListener('click', () => {
    const place = chip.dataset.place;
    document.getElementById('locationInput').value = place;
    searchLocation(place);
  });
});
