// ---------------------------------------------------------------------
// PDF report (client-side, jsPDF)
//
// Builds a printable summary of whatever is on screen for the current
// place: seasonal model risk, present-rainfall advisory and the 7-day
// river-flow outlook. Nothing is sent to a server.
//
// buildReportPdf(state, JsPDF) takes the jsPDF class as an argument so it
// can be exercised in Node as well as in the browser.
//
// state = { generatedAt: Date, location: {label, subdivision, lat, lon},
//           pred, rainMeta, now, river }   (now / river may be null)
// ---------------------------------------------------------------------

// jsPDF's built-in fonts only cover Latin-1, so swap symbols for plain text
function pdfSafe(str){
  return String(str)
    .replace(/[\u2014\u2013]/g, '-')
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/\u2026/g, '...')
    .replace(/\u00D7/g, 'x')
    .replace(/\u00B3/g, '3')
    .replace(/\u25B2/g, '+').replace(/\u25BC/g, '-')
    .replace(/[\u2713\u2715\u26A0\u2197\u2198\u2192]/g, '')
    .replace(/[^\x09\x0A\x20-\x7E\u00A0-\u00FF]/g, '')
    .replace(/^\s+/, '');
}

const RPT_COLORS = {
  navy:  [13, 33, 64],
  amber: [234, 181, 78],
  ink:   [28, 38, 54],
  dim:   [96, 110, 128],
  line:  [216, 223, 232],
  tint:  [243, 246, 250],
  low:   [46, 158, 91],
  med:   [201, 138, 21],
  orange:[224, 125, 45],
  high:  [200, 70, 70],
};
const RPT_RISK_COLOR = { Low: RPT_COLORS.low, Medium: RPT_COLORS.med, High: RPT_COLORS.high };
const RPT_ALERT_COLOR = { green: RPT_COLORS.low, yellow: RPT_COLORS.med, orange: RPT_COLORS.orange, red: RPT_COLORS.high };
const RPT_RISK_EXPLAIN = {
  Low: "Rainfall is at or below this region's long-term average, so rainfall-driven flood risk is low.",
  Medium: "Rainfall is above this region's long-term average, so rainfall-driven flood risk is moderate.",
  High: "Rainfall is well above this region's long-term average, so rainfall-driven flood risk is high.",
};

function rptVsNormal(value, normal){
  if (!(normal > 0)) return '-';
  const pct = Math.round((value / normal - 1) * 100);
  if (Math.abs(pct) < 10) return 'near normal';
  return pct > 0 ? `+${pct}% above` : `${pct}% below`;
}

function rptTitleCase(str){
  return String(str).toLowerCase().replace(/(^|[\s&-])([a-z])/g, (m, sep, ch) => sep + ch.toUpperCase());
}

function buildReportPdf(state, JsPDF){
  const C = RPT_COLORS;
  const doc = new JsPDF({ unit: 'mm', format: 'a4' });
  const W = 210, H = 297, M = 16, CW = W - 2 * M;
  const BOTTOM = H - 16;
  let y = 0;

  const color = (kind, c) => doc[kind === 'fill' ? 'setFillColor' : kind === 'draw' ? 'setDrawColor' : 'setTextColor'](c[0], c[1], c[2]);
  const font = (size, style = 'normal', c = C.ink) => { doc.setFont('helvetica', style); doc.setFontSize(size); color('text', c); };
  const put = (str, x, yy, opts) => doc.text(pdfSafe(str), x, yy, opts);
  const ensure = (h) => { if (y + h > BOTTOM){ doc.addPage(); y = M; } };

  // Wrapped paragraph; returns nothing, advances y
  const para = (str, size = 10, c = C.ink, lineH = 4.8, style = 'normal') => {
    font(size, style, c);
    const lines = doc.splitTextToSize(pdfSafe(str), CW);
    for (const ln of lines){ ensure(lineH); put(ln, M, y); y += lineH; }
  };

  // `need` = space the whole section should have, so a heading is never stranded at a page bottom
  const section = (title, need = 16) => {
    ensure(need);
    y += 5;
    font(12.5, 'bold', C.navy);
    put(title, M, y);
    y += 2;
    color('draw', C.amber); doc.setLineWidth(0.6); doc.line(M, y, M + 18, y);
    color('draw', C.line); doc.setLineWidth(0.2); doc.line(M + 18, y, W - M, y);
    y += 6;
  };

  const badge = (text, fill, x, yy) => {
    font(10.5, 'bold', [255, 255, 255]);
    const t = pdfSafe(text);
    const w = doc.getTextWidth(t) + 9;
    color('fill', fill);
    doc.roundedRect(x, yy - 5.2, w, 7.6, 3.8, 3.8, 'F');
    put(t, x + 4.5, yy);
    return w;
  };

  const tableRow = (cells, widths, { header = false, shade = false } = {}) => {
    const rh = 7;
    ensure(rh);
    if (header){ color('fill', C.tint); doc.rect(M, y - 5, CW, rh, 'F'); }
    else if (shade){ color('fill', [250, 251, 253]); doc.rect(M, y - 5, CW, rh, 'F'); }
    let x = M;
    cells.forEach((cell, i) => {
      font(header ? 8.5 : 9.5, header ? 'bold' : 'normal', header ? C.dim : C.ink);
      put(String(cell), x + 2, y);
      x += widths[i];
    });
    color('draw', C.line); doc.setLineWidth(0.2); doc.line(M, y + 2, W - M, y + 2);
    y += rh;
  };

  const generatedAt = state.generatedAt || new Date();
  const loc = state.location || {};
  const pred = state.pred;
  const rainMeta = state.rainMeta;

  // ---------- header band ----------
  color('fill', C.navy); doc.rect(0, 0, W, 34, 'F');
  color('fill', C.amber); doc.rect(0, 34, W, 1.2, 'F');
  font(22, 'bold', [255, 255, 255]); put('AquaShield AI', M, 17);
  font(11, 'normal', C.amber); put('Flood Risk Report', M, 25);
  font(9, 'normal', [190, 205, 222]);
  put(generatedAt.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' }), W - M, 16, { align: 'right' });
  put(generatedAt.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }), W - M, 22, { align: 'right' });
  y = 46;

  // ---------- location ----------
  font(17, 'bold', C.navy); put(loc.label || 'Selected location', M, y); y += 7;
  font(10, 'normal', C.dim);
  const regionTxt = loc.subdivision ? `IMD region: ${rptTitleCase(loc.subdivision)}` : 'IMD region: not matched';
  const coordTxt = (typeof loc.lat === 'number' && typeof loc.lon === 'number') ? `   |   Coordinates: ${loc.lat.toFixed(3)}, ${loc.lon.toFixed(3)}` : '';
  put(regionTxt + coordTxt, M, y); y += 4;

  // ---------- 1. seasonal risk ----------
  section('1. Monsoon season rainfall risk');
  const bw = badge(`${pred.risk.toUpperCase()} RISK`, RPT_RISK_COLOR[pred.risk] || C.dim, M, y);
  font(9, 'normal', C.dim);
  put(`Based on the ${rainMeta.live.year} monsoon (Jun-Sep) rainfall`, M + bw + 4, y);
  y += 8;
  para(RPT_RISK_EXPLAIN[pred.risk] || '', 10);
  y += 2;

  if (pred.basis !== 'observed'){ font(8.5, 'bold', C.dim); put('MODEL CONFIDENCE', M, y); y += 5; }
  (pred.basis === 'observed' ? [] : ['Low', 'Medium', 'High']).forEach(k => {
    ensure(7);
    const p = Math.round(((pred.probabilities || {})[k] || 0) * 100);
    font(9.5, k === pred.risk ? 'bold' : 'normal', C.ink); put(k, M, y);
    const tx = M + 22, tw = CW - 22 - 14;
    color('fill', C.line); doc.roundedRect(tx, y - 3.4, tw, 3.6, 1.8, 1.8, 'F');
    if (p > 0){ color('fill', RPT_RISK_COLOR[k]); doc.roundedRect(tx, y - 3.4, Math.max(2, tw * p / 100), 3.6, 1.8, 1.8, 'F'); }
    font(9.5, k === pred.risk ? 'bold' : 'normal', C.ink); put(`${p}%`, W - M, y, { align: 'right' });
    y += 6.5;
  });
  y += 3;

  font(8.5, 'bold', C.dim); put('MONTHLY RAINFALL VS. NORMAL', M, y); y += 5.5;
  const widths = [24, 36, 36, 44, CW - 140];
  tableRow(['Month', 'Rainfall (mm)', 'Normal (mm)', 'Compared with normal', 'Basis'], widths, { header: true });
  const normals = pred.normal_rainfall || null;
  const months = ['JUN', 'JUL', 'AUG', 'SEP'];
  months.forEach((m, i) => {
    const v = rainMeta.rainfall_used[m];
    const info = rainMeta.live.monthly[m];
    tableRow([
      m,
      String(Math.round(v)),
      normals ? String(Math.round(normals[m])) : '-',
      normals ? rptVsNormal(v, normals[m]) : '-',
      info && info.partial ? 'Projected' : 'Actual',
    ], widths, { shade: i % 2 === 1 });
  });
  const total = months.reduce((s, m) => s + rainMeta.rainfall_used[m], 0);
  const normalTotal = normals ? months.reduce((s, m) => s + normals[m], 0) : null;
  y += 3;
  font(10, 'bold', C.ink);
  put(`Season total: ${Math.round(total)} mm` + (normalTotal ? `   |   Normal: ${Math.round(normalTotal)} mm   |   ${rptVsNormal(total, normalTotal)}` : ''), M, y);
  y += 5;
  const anyPartial = months.some(m => rainMeta.live.monthly[m] && rainMeta.live.monthly[m].partial);
  para(
    (anyPartial
      ? `Rainfall is actual data up to ${rainMeta.live.asOfDate}; months marked Projected are still in progress and scaled up from days elapsed.`
      : `Complete ${rainMeta.live.year} monsoon season (Jun-Sep).`) +
    (normals ? ' "Normal" is the region\'s 1901-2015 average.' : ''),
    8.5, C.dim, 4
  );

  // ---------- 2. present rainfall ----------
  section('2. Present rainfall advisory');
  const now = state.now;
  if (now && now.tier){
    const aw = badge(now.tier.label, RPT_ALERT_COLOR[now.tier.key] || C.dim, M, y);
    font(10.5, 'bold', RPT_ALERT_COLOR[now.tier.key] || C.dim);
    put(pdfSafe(now.tier.travelLabel), M + aw + 5, y);
    y += 8;
    para(
      now.tier.key === 'green'
        ? `Highest daily rainfall over the past 3 days and today was ${now.worstRecent} mm, below IMD's heavy-rain level of 64.5 mm.`
        : `Highest daily rainfall over the past 3 days and today was ${now.worstRecent} mm. ${now.tier.note}`,
      10
    );
    y += 2;
    const w2 = [50, 40, CW - 90];
    tableRow(['Date', 'Rainfall (mm)', 'Type'], w2, { header: true });
    now.days.forEach((d, i) => {
      const lbl = new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
      tableRow([lbl, String(d.mm), d.isForecast ? 'Forecast' : 'Observed'], w2, { shade: i % 2 === 1 });
    });
    y += 1;
    para('Rainfall-only guide using IMD 24-hour alert thresholds. It does not include road closures, drainage or river levels.', 8.5, C.dim, 4);
  } else {
    para('Not available when this report was created.', 10, C.dim);
  }

  // ---------- 3. river flow ----------
  const river = state.river;
  section('3. River-flow outlook (next 7 days)', river && river.available ? 100 : 30);
  if (river && river.available){
    const rw = badge(river.level.label, RPT_ALERT_COLOR[river.level.key] || C.dim, M, y);
    font(10, 'bold', C.dim);
    put({ rising: 'Trend: rising', falling: 'Trend: falling', steady: 'Trend: steady' }[river.trend], M + rw + 5, y);
    y += 8;
    para(`${river.summary} ${river.level.note}`, 10);
    y += 3;

    // bar chart
    const chartH = 34, labelH = 10;
    ensure(chartH + labelH + 8);
    const days = river.chartDays;
    const maxV = Math.max(...days.map(d => d.flow), 0.0001);
    const gap = 2, bw2 = (CW - gap * (days.length - 1)) / days.length;
    const baseY = y + chartH;
    days.forEach((d, i) => {
      const h = Math.max(1, (d.flow / maxV) * (chartH - 6));
      const x = M + i * (bw2 + gap);
      const col = d.isPeak ? (RPT_ALERT_COLOR[river.level.key] || C.dim) : (d.isOutlook ? [111, 163, 205] : [176, 188, 202]);
      color('fill', col); doc.rect(x, baseY - h, bw2, h, 'F');
      font(6.5, d.isPeak ? 'bold' : 'normal', C.ink);
      put(fmtFlow(d.flow), x + bw2 / 2, baseY - h - 1.2, { align: 'center' });
      font(6.5, 'normal', C.dim);
      put(d.label, x + bw2 / 2, baseY + 3.6, { align: 'center' });
    });
    color('draw', C.line); doc.setLineWidth(0.2); doc.line(M, baseY, W - M, baseY);
    y = baseY + labelH;
    font(8, 'normal', C.dim);
    put('Grey = recent modelled flow, blue = forecast. Values in m3/s.', M, y);
    y += 5;

    const bits = [`Forecast peak: ${fmtFlow(river.peak)} m3/s (${river.peakLabel})`];
    if (river.baseline !== null) bits.push(`Usual (${river.baselineDays}-day median): ${fmtFlow(river.baseline)} m3/s`);
    if (river.worstCase !== null) bits.push(`Worst-case peak: ${fmtFlow(river.worstCase)} m3/s`);
    para(bits.join('   |   '), 9.5, C.ink, 4.6, 'bold');
    para("Flow is for the largest river within about 5 km of this point (GloFAS model via Open-Meteo), judged against that river's own recent flow - not official flood-stage levels.", 8.5, C.dim, 4);
  } else {
    para('River-flow data was not available for this point when the report was created (there may be no modelled river nearby, or the service was unavailable).', 10, C.dim);
  }

  // ---------- notes & sources ----------
  section('About this report');
  [
    'Not an official warning. For flood alerts and evacuation advice follow IMD, CWC, NDMA and your state / district disaster management authority.',
    'The seasonal risk comes from a Logistic Regression model trained on IMD rainfall data (1901-2015). Its Low / Medium / High labels are rainfall-based, not confirmed flood events, and it knows nothing about terrain, drainage or infrastructure.',
    "Live rainfall and river flow are model-based estimates for a single point (Open-Meteo reanalysis / forecast and Copernicus GloFAS), not rain-gauge or river-gauge readings.",
    'Place search: OpenStreetMap Nominatim. IMD region matching is a best-effort approximation, not an official boundary lookup.',
  ].forEach(t => { para('- ' + t, 8.8, C.dim, 4.3); y += 1; });

  // ---------- footer on every page ----------
  const pages = doc.getNumberOfPages();
  for (let p = 1; p <= pages; p++){
    doc.setPage(p);
    color('draw', C.line); doc.setLineWidth(0.2); doc.line(M, H - 12, W - M, H - 12);
    font(8, 'normal', C.dim);
    put('AquaShield AI - flood risk report', M, H - 7.5);
    put(`Page ${p} of ${pages}`, W - M, H - 7.5, { align: 'right' });
  }
  return doc;
}

function reportFileName(state){
  const place = String((state.location && state.location.label) || 'location')
    .normalize('NFKD').replace(/[^\w]+/g, '_').replace(/^_+|_+$/g, '') || 'location';
  const d = state.generatedAt || new Date();
  const pad = n => String(n).padStart(2, '0');
  return `AquaShield_${place}_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}.pdf`;
}

function downloadReport(state){
  if (!window.jspdf || !window.jspdf.jsPDF){
    throw new Error('the PDF library did not load - check your internet connection');
  }
  const doc = buildReportPdf(state, window.jspdf.jsPDF);
  doc.save(reportFileName(state));
}

if (typeof module !== 'undefined' && module.exports){
  global.fmtFlow = require('./river.js').fmtFlow;   // report uses river.js's formatter
  module.exports = { buildReportPdf, reportFileName, pdfSafe };
}
