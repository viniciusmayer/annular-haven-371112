/**
 * Evolução Anual & Projeções — Replaces `capital-yearly` (2010–2026 + forecast).
 */

import { renderYearlyChart } from '../charts.js';
import { escapeHtml, formatBRL, formatMonth, formatPct } from '../format.js';

export function renderYearlyView(container, ctx) {
  const { bundle } = ctx;
  const items = (bundle.yearly_series && bundle.yearly_series.items) || [];
  const ov = bundle.overview || {};
  const stats = ov.stats || {};

  const realYears = items.filter((i) => !i.is_projection);
  const firstYear = realYears[0];
  const latestYear = realYears[realYears.length - 1];
  const nextProj = items.find((i) => i.is_projection);

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">Evolução Anual &amp; Projeções</h1>
        <p class="page-subtitle">Histórico consolidado desde ${firstYear ? firstYear.year : 2010} (aba <code>capital-yearly</code> integrada aos saldos mensais atuais).</p>
      </div>
    </div>

    <div class="hero-card" style="padding:20px 24px;">
      <div class="hero-metrics" style="padding-top:0; grid-template-columns: repeat(4, minmax(0, 1fr));">
        <div class="metric-item">
          <span class="metric-label">Patrimônio em ${firstYear ? firstYear.year : '—'}</span>
          <span class="metric-value tabular">${firstYear ? formatBRL(firstYear.capital) : '—'}</span>
          <span class="metric-sub">Idade: ${firstYear ? firstYear.age : '—'} anos</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Patrimônio Atual (${latestYear ? latestYear.year : '—'})</span>
          <span class="metric-value tabular">${latestYear ? formatBRL(latestYear.capital) : '—'}</span>
          <span class="metric-sub">${latestYear && latestYear.last_month ? `Ref: ${formatMonth(latestYear.last_month)}` : '—'}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">CAGR Anual (${firstYear ? firstYear.year : 2010}–${latestYear ? latestYear.year : 2026})</span>
          <span class="metric-value tabular positive">${formatPct(stats.cagr_all_time_pct, { signed: false })} a.a.</span>
          <span class="metric-sub">Multiplicação: ${firstYear && latestYear && firstYear.capital ? (latestYear.capital / firstYear.capital).toFixed(1).replace('.', ',') + 'x' : '—'}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Previsão ${nextProj ? nextProj.year : ''}</span>
          <span class="metric-value tabular" style="color:var(--warning);">${nextProj ? formatBRL(nextProj.forecast) : '—'}</span>
          <span class="metric-sub">Com base na média acumulada (${nextProj ? formatPct(nextProj.pct_acc, { signed: false }) : '—'})</span>
        </div>
      </div>
    </div>

    <section class="card" style="margin-bottom:22px;">
      <div class="card-header">
        <div>
          <h2 class="card-title">Patrimônio Anual vs Previsão Histórica</h2>
          <p class="card-subtitle">Barras verdes representam o patrimônio consolidado; linha tracejada âmbar representa a previsão anual</p>
        </div>
      </div>
      <div class="chart-wrap" id="yearly-chart-slot"></div>
      <div class="chart-legend">
        <span class="legend-item"><span class="legend-swatch" style="background:#0f5132"></span>Patrimônio Realizado</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#d97706"></span>Projeção Próximo Ano</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#b45309"></span>Curva de Previsão (Média Acum.)</span>
      </div>
    </section>

    <section class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Série Anual Completa</h2>
          <p class="card-subtitle">Substitui a aba <code>capital-yearly</code> com recálculo automático sempre que novos meses são lançados</p>
        </div>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Idade</th>
              <th>Ano</th>
              <th class="num">Patrimônio</th>
              <th class="num">Diferença</th>
              <th class="num">Média Acum.</th>
              <th class="num">% Anual</th>
              <th class="num">% Acum.</th>
              <th class="num">Previsão</th>
              <th class="num">% Previsão</th>
              <th>Origem</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((row) => {
                const diffCls = (row.diff || 0) > 0 ? 'positive' : (row.diff || 0) < 0 ? 'negative' : 'muted';
                const pctFCls = row.pct_forecast >= 1 ? 'positive' : row.pct_forecast ? 'negative' : 'muted';
                const origin = row.is_projection
                  ? '<span class="badge">Projeção</span>'
                  : row.last_month
                  ? `<span class="badge badge-active">Mensal (${formatMonth(row.last_month)})</span>`
                  : '<span class="badge">Histórico Planilha</span>';
                return `
                  <tr class="${row.is_projection ? 'row-projection' : ''}">
                    <td class="tabular">${row.age}</td>
                    <td class="tabular"><strong>${row.year}</strong></td>
                    <td class="num"><strong>${row.capital !== null ? formatBRL(row.capital) : '—'}</strong></td>
                    <td class="num ${diffCls}">
                      ${row.diff !== null ? formatBRL(row.diff, { signed: true }) : '—'}
                      ${row.adjustment ? `<div class="muted" style="font-size:10.5px;">(ajuste ${formatBRL(-row.adjustment, { compact: true })})</div>` : ''}
                    </td>
                    <td class="num">${row.avg_acc !== null ? formatBRL(row.avg_acc, { compact: true }) : '—'}</td>
                    <td class="num ${diffCls}">${formatPct(row.pct)}</td>
                    <td class="num">${formatPct(row.pct_acc, { signed: false })}</td>
                    <td class="num">${row.forecast !== null ? formatBRL(row.forecast, { compact: true }) : '—'}</td>
                    <td class="num ${pctFCls}">${row.pct_forecast !== null ? formatPct(row.pct_forecast, { signed: false, decimals: 1 }) : '—'}</td>
                    <td>${origin}</td>
                  </tr>
                `;
              })
              .join('')}
          </tbody>
        </table>
      </div>
    </section>
  `;

  renderYearlyChart(container.querySelector('#yearly-chart-slot'), items);
}
