/**
 * Bespoke interactive SVG charts (zero external CDN dependencies).
 * - Evolution Area/Line chart with hover crosshair, secondary series & rolling average
 * - Monthly Delta Bar chart
 * - Donut Allocation chart
 * - Yearly Evolution + Forecast chart
 * - Inline Sparklines
 */

import { escapeHtml, formatBRL, formatMonth, formatPct, formatShortBRL, colorForGroup } from './format.js';

export function renderEvolutionChart(container, series, options = {}) {
  const {
    metric = 'total', // 'total' | 'financial_net_worth'
    showMovingAvg = true,
  } = options;

  container.innerHTML = '';
  if (!series || series.length === 0) {
    container.innerHTML = '<p class="muted">Sem dados mensais suficientes para exibir o gráfico.</p>';
    return;
  }

  const width = 920;
  const height = 310;
  const pad = { top: 20, right: 20, bottom: 38, left: 74 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const vals = series.map((d) => Number(d[metric] ?? 0));
  const maVals = showMovingAvg && metric === 'total'
    ? series.map((d) => Number(d.rolling_6m_avg ?? d.total ?? 0))
    : [];
  const allVals = vals.concat(maVals);
  let minV = Math.min(...allVals);
  let maxV = Math.max(...allVals);
  const spread = Math.max(maxV - minV, maxV * 0.08, 1000);
  minV = Math.max(0, minV - spread * 0.12);
  maxV = maxV + spread * 0.08;

  const xFor = (i) =>
    series.length === 1 ? pad.left + plotW / 2 : pad.left + (i / (series.length - 1)) * plotW;
  const yFor = (v) => pad.top + plotH - ((v - minV) / (maxV - minV)) * plotH;

  const points = series.map((d, i) => ({ x: xFor(i), y: yFor(Number(d[metric] ?? 0)), d, i }));
  const linePath = points.map((p, idx) => `${idx === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L${points[points.length - 1].x.toFixed(1)},${(pad.top + plotH).toFixed(1)} L${points[0].x.toFixed(1)},${(pad.top + plotH).toFixed(1)} Z`;

  let maPath = '';
  if (maVals.length === series.length) {
    maPath = maVals
      .map((v, i) => `${i === 0 ? 'M' : 'L'}${xFor(i).toFixed(1)},${yFor(v).toFixed(1)}`)
      .join(' ');
  }

  // Y-axis gridlines (5 ticks)
  const yTicks = [];
  for (let t = 0; t <= 4; t++) {
    const val = minV + ((maxV - minV) * t) / 4;
    yTicks.push({ val, y: yFor(val) });
  }

  // X-axis labels (up to 7 evenly spaced)
  const xStep = Math.max(1, Math.ceil(series.length / 7));
  const xTicks = [];
  for (let i = 0; i < series.length; i += xStep) {
    xTicks.push({ x: xFor(i), label: formatMonth(series[i].month) });
  }
  if (series.length > 1 && (series.length - 1) % xStep !== 0) {
    xTicks.push({ x: xFor(series.length - 1), label: formatMonth(series[series.length - 1].month) });
  }

  const strokeColor = metric === 'total' ? '#0f5132' : '#0f766e';
  const gradId = `evo-grad-${metric}-${Math.random().toString(36).slice(2, 7)}`;

  const svgHtml = `
    <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Evolução patrimonial mensal">
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${strokeColor}" stop-opacity="0.22" />
          <stop offset="100%" stop-color="${strokeColor}" stop-opacity="0.01" />
        </linearGradient>
      </defs>

      ${yTicks
        .map(
          (t) => `
          <line x1="${pad.left}" y1="${t.y.toFixed(1)}" x2="${width - pad.right}" y2="${t.y.toFixed(1)}"
                stroke="#e5e2d9" stroke-dasharray="3 3" stroke-width="1" />
          <text x="${pad.left - 10}" y="${(t.y + 4).toFixed(1)}" text-anchor="end"
                fill="#78827c" font-size="11" class="tabular">${formatShortBRL(t.val)}</text>
        `
        )
        .join('')}

      ${xTicks
        .map(
          (t) => `
          <text x="${t.x.toFixed(1)}" y="${height - 10}" text-anchor="middle"
                fill="#78827c" font-size="11">${t.label}</text>
        `
        )
        .join('')}

      <path d="${areaPath}" fill="url(#${gradId})" />
      ${maPath ? `<path d="${maPath}" fill="none" stroke="#b45309" stroke-width="1.6" stroke-dasharray="5 4" opacity="0.85" />` : ''}
      <path d="${linePath}" fill="none" stroke="${strokeColor}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />

      <line id="evo-crosshair" x1="0" y1="${pad.top}" x2="0" y2="${pad.top + plotH}"
            stroke="#94a3b8" stroke-width="1" stroke-dasharray="3 3" visibility="hidden" />
      <circle id="evo-dot" cx="0" cy="0" r="5" fill="${strokeColor}" stroke="#ffffff" stroke-width="2.2" visibility="hidden" />

      <rect id="evo-hit" x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}"
            fill="transparent" style="cursor: crosshair" />
    </svg>
    <div class="chart-tooltip hidden" id="evo-tooltip"></div>
  `;

  container.innerHTML = svgHtml;
  const svg = container.querySelector('svg');
  const hit = svg.querySelector('#evo-hit');
  const crosshair = svg.querySelector('#evo-crosshair');
  const dot = svg.querySelector('#evo-dot');
  const tooltip = container.querySelector('#evo-tooltip');

  function showAt(idx) {
    const pt = points[idx];
    if (!pt) return;
    crosshair.setAttribute('x1', pt.x.toFixed(1));
    crosshair.setAttribute('x2', pt.x.toFixed(1));
    crosshair.setAttribute('visibility', 'visible');
    dot.setAttribute('cx', pt.x.toFixed(1));
    dot.setAttribute('cy', pt.y.toFixed(1));
    dot.setAttribute('visibility', 'visible');

    const d = pt.d;
    const momColor = (d.mom_diff ?? 0) >= 0 ? '#4ade80' : '#f87171';
    tooltip.innerHTML = `
      <div class="tt-month">${formatMonth(d.month)}</div>
      <div class="tt-row"><span>Patrimônio Total</span><strong class="tabular">${formatBRL(d.total)}</strong></div>
      <div class="tt-row"><span>Sem Imóveis</span><span class="tabular">${formatBRL(d.financial_net_worth)}</span></div>
      <div class="tt-row"><span>Variação Mensal</span><span class="tabular" style="color:${momColor}">${formatBRL(d.mom_diff, { signed: true })} (${formatPct(d.mom_pct)})</span></div>
      <div class="tt-row"><span>Acum. no Ano</span><span class="tabular">${formatBRL(d.ytd_diff, { signed: true })} (${formatPct(d.ytd_pct)})</span></div>
    `;
    tooltip.classList.remove('hidden');

    const rect = container.getBoundingClientRect();
    const px = (pt.x / width) * rect.width;
    const py = (pt.y / height) * rect.height;
    const left = px > rect.width * 0.62 ? Math.max(8, px - 215) : Math.min(rect.width - 210, px + 14);
    const top = Math.max(6, Math.min(rect.height - 115, py - 24));
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  hit.addEventListener('mousemove', (e) => {
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * width;
    const ratio = Math.max(0, Math.min(1, (relX - pad.left) / plotW));
    const idx = Math.round(ratio * (series.length - 1));
    showAt(idx);
  });

  hit.addEventListener('mouseleave', () => {
    crosshair.setAttribute('visibility', 'hidden');
    dot.setAttribute('visibility', 'hidden');
    tooltip.classList.add('hidden');
  });
}

export function renderDeltaBarsChart(container, series) {
  container.innerHTML = '';
  const data = (series || []).filter((d) => d.mom_diff !== null && d.mom_diff !== undefined);
  if (data.length === 0) return;

  const width = 920;
  const height = 105;
  const pad = { top: 12, right: 20, bottom: 20, left: 74 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  // Clip extreme visual outliers softly while keeping exact values in tooltip
  const diffs = data.map((d) => Number(d.mom_diff));
  const sortedAbs = [...diffs].map(Math.abs).sort((a, b) => a - b);
  const p95 = sortedAbs[Math.floor(sortedAbs.length * 0.94)] || 1;
  const maxMag = Math.max(p95 * 1.15, 1000);
  const zeroY = pad.top + plotH / 2;
  const barW = Math.max(3, Math.min(18, (plotW / data.length) * 0.72));

  const bars = data
    .map((d, i) => {
      const val = Number(d.mom_diff);
      const clamped = Math.max(-maxMag, Math.min(maxMag, val));
      const h = (Math.abs(clamped) / maxMag) * (plotH / 2);
      const x = pad.left + ((i + 0.5) / data.length) * plotW - barW / 2;
      const y = val >= 0 ? zeroY - h : zeroY;
      const fill = val >= 0 ? '#15803d' : '#b42318';
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1.5, h).toFixed(1)}" rx="2" fill="${fill}" opacity="0.82">
        <title>${formatMonth(d.month)}: ${formatBRL(val, { signed: true })} (${formatPct(d.mom_pct)})</title>
      </rect>`;
    })
    .join('');

  container.innerHTML = `
    <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Variação mensal em reais">
      <line x1="${pad.left}" y1="${zeroY.toFixed(1)}" x2="${width - pad.right}" y2="${zeroY.toFixed(1)}" stroke="#d3cec2" stroke-width="1" />
      <text x="${pad.left - 10}" y="${zeroY + 4}" text-anchor="end" fill="#78827c" font-size="10.5">Δ Mês</text>
      ${bars}
    </svg>
  `;
}

export function renderDonutChart(container, groups, centerLabel, centerValue) {
  container.innerHTML = '';
  const positives = (groups || []).filter((g) => !g.is_liability && g.value > 0);
  const total = positives.reduce((acc, g) => acc + g.value, 0);

  const size = 190;
  const cx = size / 2;
  const cy = size / 2;
  const r = 72;
  const strokeW = 24;
  const circ = 2 * Math.PI * r;

  if (total <= 0) {
    container.innerHTML = '<p class="muted">Sem ativos positivos.</p>';
    return;
  }

  let offset = 0;
  const segments = positives
    .map((g, idx) => {
      const frac = g.value / total;
      const dash = frac * circ;
      const color = colorForGroup(g.name, idx, false);
      const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${color}"
        stroke-width="${strokeW}" stroke-dasharray="${dash.toFixed(2)} ${(circ - dash).toFixed(2)}"
        stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})">
        <title>${escapeHtml(g.name)}: ${formatBRL(g.value)} (${formatPct(frac, { signed: false, decimals: 1 })})</title>
      </circle>`;
      offset += dash;
      return seg;
    })
    .join('');

  container.innerHTML = `
    <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Distribuição do patrimônio">
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#efede6" stroke-width="${strokeW}" />
      ${segments}
      <text x="${cx}" y="${cy - 6}" text-anchor="middle" fill="#78827c" font-size="10.5" font-weight="600">${escapeHtml(centerLabel)}</text>
      <text x="${cx}" y="${cy + 14}" text-anchor="middle" fill="#141916" font-size="14" font-weight="700" class="tabular">${formatShortBRL(centerValue)}</text>
    </svg>
  `;
}

export function renderYearlyChart(container, yearlyItems) {
  container.innerHTML = '';
  if (!yearlyItems || yearlyItems.length === 0) {
    container.innerHTML = '<p class="muted">Sem dados anuais.</p>';
    return;
  }

  const width = 920;
  const height = 290;
  const pad = { top: 22, right: 20, bottom: 34, left: 74 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const vals = yearlyItems.flatMap((y) => [y.capital || 0, y.forecast || 0]);
  const maxV = Math.max(...vals, 10000) * 1.1;

  const yFor = (v) => pad.top + plotH - (v / maxV) * plotH;
  const slotW = plotW / yearlyItems.length;
  const barW = Math.max(12, Math.min(32, slotW * 0.62));

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => ({
    val: maxV * f,
    y: yFor(maxV * f),
  }));

  const forecastPts = [];
  const barsHtml = yearlyItems
    .map((item, i) => {
      const cx = pad.left + (i + 0.5) * slotW;
      const cap = item.is_projection ? item.forecast || 0 : item.capital || 0;
      const barH = (cap / maxV) * plotH;
      const y = pad.top + plotH - barH;
      if (item.forecast) {
        forecastPts.push({ x: cx, y: yFor(item.forecast), year: item.year, val: item.forecast });
      }
      const fill = item.is_projection ? '#d97706' : '#0f5132';
      const fillOp = item.is_projection ? '0.45' : '0.88';
      const stroke = item.is_projection ? 'stroke="#b45309" stroke-dasharray="4 3" stroke-width="1.5"' : '';
      return `
        <g>
          <rect x="${(cx - barW / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(2, barH).toFixed(1)}"
                rx="4" fill="${fill}" fill-opacity="${fillOp}" ${stroke}>
            <title>${escapeHtml(item.year)}${item.age !== null && item.age !== undefined ? ` (idade ${escapeHtml(item.age)})` : ''}: ${item.is_projection ? 'Projeção ' : ''}${formatBRL(cap)}</title>
          </rect>
          <text x="${cx.toFixed(1)}" y="${height - 10}" text-anchor="middle" fill="#78827c" font-size="11">${String(item.year).slice(2)}</text>
        </g>
      `;
    })
    .join('');

  const forecastLine = forecastPts
    .map((p, idx) => `${idx === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
    .join(' ');

  container.innerHTML = `
    <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Evolução patrimonial anual">
      ${yTicks
        .map(
          (t) => `
          <line x1="${pad.left}" y1="${t.y.toFixed(1)}" x2="${width - pad.right}" y2="${t.y.toFixed(1)}"
                stroke="#e5e2d9" stroke-dasharray="3 3" />
          <text x="${pad.left - 10}" y="${(t.y + 4).toFixed(1)}" text-anchor="end" fill="#78827c" font-size="11" class="tabular">${formatShortBRL(t.val)}</text>
        `
        )
        .join('')}
      ${barsHtml}
      ${
        forecastLine
          ? `<path d="${forecastLine}" fill="none" stroke="#b45309" stroke-width="2" stroke-dasharray="5 4" />
             ${forecastPts
               .map(
                 (p) =>
                   `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.2" fill="#b45309" stroke="#ffffff" stroke-width="1.2">
                      <title>Previsão ${p.year}: ${formatBRL(p.val)}</title>
                    </circle>`
               )
               .join('')}`
          : ''
      }
    </svg>
  `;
}

export function sparklineSvg(points, isLiability = false) {
  if (!points || points.length < 2) return '<span class="muted">—</span>';
  const w = 96;
  const h = 26;
  const vals = points.map((p) => Number(p.value ?? 0));
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const range = Math.max(maxV - minV, 1);
  const d = vals
    .map((v, i) => {
      const x = (i / (vals.length - 1)) * (w - 4) + 2;
      const y = h - 3 - ((v - minV) / range) * (h - 6);
      return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
  const delta = vals[vals.length - 1] - vals[0];
  const color = isLiability ? '#b42318' : delta >= 0 ? '#137333' : '#b42318';
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
    <path d="${d}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
  </svg>`;
}
