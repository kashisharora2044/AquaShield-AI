// ---------------------------------------------------------------------
// River-flow outlook (7 days) - flood-specific signal
//
// Rainfall tells you how much water FELL. River discharge tells you how
// much water is actually flowing down the nearest river, which is much
// closer to what causes a flood. Data: Open-Meteo Flood API, which serves
// the Copernicus GloFAS hydrological model (~5 km grid, m3/s, daily).
//
// Important: the API returns flow for the largest river within ~5 km of the
// point, and there are no official flood-stage thresholds for it. So we
// judge the forecast RELATIVE to that river's own recent flow (median of the
// last 60 days) and say so in the UI. It is a trend signal, not a gauge.
//
// analyzeRiver() is pure (no DOM, no network) so it can be tested alone.
// ---------------------------------------------------------------------

const RIVER_PAST_DAYS = 60;      // history used for the "recent normal" baseline
const RIVER_FORECAST_DAYS = 7;   // today + next 6 days
const RIVER_CHART_PAST = 7;      // past days shown in the chart

const RIVER_LEVELS = {
  red:    { key: 'red',    label: 'Sharp rise expected',        note: 'A sharp rise in river flow is forecast. Low-lying areas near the river may be at risk - follow local flood warnings.' },
  orange: { key: 'orange', label: 'Significant rise expected',  note: 'River flow is forecast to rise well above recent levels. Stay alert near rivers and in low-lying areas.' },
  yellow: { key: 'yellow', label: 'Rising above recent levels', note: 'River flow is forecast to run above recent levels. Keep an eye on local updates if you are near a river.' },
  green:  { key: 'green',  label: 'No significant rise',        note: 'No significant rise in river flow is forecast over the next 7 days.' },
};

function riverMedian(nums){
  if (!nums.length) return null;
  const s = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

// 0.42 / 8.7 / 126 / 1.2k  - compact flow figure in m3/s
function fmtFlow(v){
  if (v === null || v === undefined || !isFinite(v)) return '-';
  if (v >= 1000) return (v / 1000).toFixed(1) + 'k';
  if (v >= 100) return String(Math.round(v));
  if (v >= 10) return v.toFixed(1);
  return v.toFixed(2);
}

function riverDayLabel(dateStr, todayStr){
  if (dateStr === todayStr) return 'Today';
  return new Date(dateStr + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' });
}

/**
 * Turn the API's `daily` block into a verdict.
 * daily: { time[], river_discharge[], river_discharge_max[]? }
 * todayStr: 'YYYY-MM-DD' - days from today onward are the outlook.
 * Returns { available:false } when there is no usable river data.
 */
function analyzeRiver(daily, todayStr){
  const times = (daily && daily.time) || [];
  const flow = (daily && daily.river_discharge) || [];
  const maxF = (daily && daily.river_discharge_max) || [];
  const num = v => (typeof v === 'number' && isFinite(v) && v >= 0) ? v : null;

  const days = times.map((d, i) => ({
    date: d, flow: num(flow[i]), max: num(maxF[i]), isOutlook: d >= todayStr,
  })).filter(d => d.flow !== null);

  const past = days.filter(d => !d.isOutlook);
  const outlook = days.filter(d => d.isOutlook);
  if (outlook.length < 3) return { available: false };

  const baseline = past.length >= 10 ? riverMedian(past.map(d => d.flow)) : null;
  const latest = past.length ? past[past.length - 1].flow : outlook[0].flow;
  const peakDay = outlook.reduce((best, d) => (d.flow > best.flow ? d : best), outlook[0]);
  const peak = peakDay.flow;

  const maxes = outlook.map(d => d.max).filter(v => v !== null);
  const worstCase = maxes.length ? Math.max(...maxes, peak) : null;

  // Judge against the river's own recent normal; fall back to yesterday's flow.
  const reference = baseline !== null ? baseline : latest;
  const ratio = reference > 0 ? peak / reference : (peak >= 1 ? Infinity : 1);

  const first = outlook[0].flow;
  const last = outlook[outlook.length - 1].flow;
  let trend = 'steady';
  if (peak >= latest * 1.1 && peak > first * 1.05) trend = 'rising';
  else if (last <= first * 0.9 && peak < latest * 1.1) trend = 'falling';

  // Ratio AND an absolute floor, so a tiny stream doubling from 1 to 2 m3/s
  // does not light up a red badge.
  let level = RIVER_LEVELS.green;
  if (ratio >= 2.5 && peak >= 50) level = RIVER_LEVELS.red;
  else if (ratio >= 1.75 && peak >= 20) level = RIVER_LEVELS.orange;
  else if (ratio >= 1.25 && peak >= 5) level = RIVER_LEVELS.yellow;

  let label = level.label;
  let note = level.note;
  if (level.key === 'green'){
    if (peak < 1){
      label = 'Very low flow';
      note = 'River flow near this point is very small, so a river flood is unlikely - but local flash flooding from heavy rain is still possible.';
    } else if (trend === 'falling'){
      label = 'Flow falling';
    }
  }

  const peakLabel = riverDayLabel(peakDay.date, todayStr);
  let summary;
  if (baseline !== null && isFinite(ratio)){
    summary = `Flow is forecast to peak at ${fmtFlow(peak)} m³/s (${peakLabel}), about ${ratio.toFixed(1)}× the usual ${fmtFlow(baseline)} m³/s of the past ${RIVER_PAST_DAYS} days.`;
  } else {
    summary = `Flow is forecast to peak at ${fmtFlow(peak)} m³/s (${peakLabel}).`;
  }

  // Chart: last few observed days + the whole outlook
  const chartDays = [...past.slice(-RIVER_CHART_PAST), ...outlook].map(d => ({
    date: d.date, label: riverDayLabel(d.date, todayStr),
    flow: d.flow, max: d.max, isOutlook: d.isOutlook, isPeak: d.date === peakDay.date,
  }));

  return {
    available: true, level: { key: level.key, label, note }, trend, summary,
    baseline, latest, peak, peakDate: peakDay.date, peakLabel, worstCase, ratio: isFinite(ratio) ? ratio : null,
    chartDays, baselineDays: RIVER_PAST_DAYS,
  };
}

async function fetchRiverOutlook(lat, lon){
  const base = `https://flood-api.open-meteo.com/v1/flood?latitude=${lat}&longitude=${lon}` +
    `&past_days=${RIVER_PAST_DAYS}&forecast_days=${RIVER_FORECAST_DAYS}&timezone=auto`;
  // river_discharge_max (worst-case ensemble member) is a bonus - retry without it if rejected
  let res = await fetch(base + '&daily=river_discharge,river_discharge_max');
  if (!res.ok) res = await fetch(base + '&daily=river_discharge');
  if (!res.ok) throw new Error('river flow fetch failed');
  const data = await res.json();
  return analyzeRiver(data.daily, fmtDate(new Date()));
}

// ----- panel rendering (DOM) -----

function resetRiverPanel(){
  const panel = document.getElementById('riverPanel');
  if (panel) panel.style.display = 'none';
  const el = document.getElementById('riverResult');
  if (el) el.innerHTML = '';
}

function showRiverLoading(){
  document.getElementById('riverPanel').style.display = 'block';
  document.getElementById('riverResult').innerHTML = '<div class="river-loading">Checking river flow…</div>';
}

function renderRiverUnavailable(){
  document.getElementById('riverPanel').style.display = 'block';
  document.getElementById('riverResult').innerHTML =
    `<div class="travel-note">River-flow data isn't available for this point right now. ` +
    `There may be no modelled river near it, or the service may be temporarily unavailable.</div>`;
}

function renderRiverPanel(r){
  if (!r || !r.available){ renderRiverUnavailable(); return; }

  const el = document.getElementById('riverResult');
  document.getElementById('riverPanel').style.display = 'block';

  const scaleMax = Math.max(...r.chartDays.map(d => d.flow), 0.0001);
  const cols = r.chartDays.map(d => {
    const h = Math.max(4, Math.round((d.flow / scaleMax) * 100));
    const tip = `${d.label}: ${fmtFlow(d.flow)} m³/s${d.isOutlook ? ' (forecast)' : ' (modelled)'}` +
      (d.max !== null ? ` · worst-case ${fmtFlow(d.max)} m³/s` : '');
    return `
      <div class="river-col${d.isOutlook ? ' forecast' : ''}${d.isPeak ? ' peak lvl-' + r.level.key : ''}" title="${esc(tip)}">
        <span class="rc-val">${fmtFlow(d.flow)}</span>
        <span class="rc-bar-wrap"><span class="rc-bar" style="height:${h}%"></span></span>
        <span class="rc-day">${esc(d.label)}</span>
      </div>`;
  }).join('');

  const trendText = { rising: '↗ Rising', falling: '↘ Falling', steady: '→ Steady' }[r.trend];
  const stats = [
    ['Forecast peak', `${fmtFlow(r.peak)} m³/s`],
    r.baseline !== null ? [`Usual (${r.baselineDays}-day median)`, `${fmtFlow(r.baseline)} m³/s`] : null,
    r.worstCase !== null ? ['Worst-case peak', `${fmtFlow(r.worstCase)} m³/s`] : null,
  ].filter(Boolean).map(([k, v]) => `<div class="river-stat">${esc(k)}<span class="rs-val">${v}</span></div>`).join('');

  el.innerHTML = `
    <div class="now-head">
      <div class="alert-badge alert-${r.level.key}">${esc(r.level.label)}</div>
      <div class="river-trend">${trendText}</div>
    </div>
    <div class="river-chart">${cols}</div>
    <div class="river-stats">${stats}</div>
    <div class="risk-note">Dashed bars are forecasts. Flow is for the largest river within about 5 km of this point (GloFAS model via Open-Meteo, ~5 km resolution), judged against that river's own recent flow - not official flood-stage levels. For warnings, check CWC / IMD / your state disaster authority.</div>
  `;

  // On narrow screens the chart scrolls sideways; start at the forecast end, not the old days
  const chart = el.querySelector('.river-chart');
  if (chart) chart.scrollLeft = chart.scrollWidth;
}

if (typeof module !== 'undefined' && module.exports){
  module.exports = { analyzeRiver, fmtFlow, riverMedian };
}
