/**
 * Anual → Analítico
 * Análises detalhadas dos lançamentos anuais (`yearly_history`, 2010–2025+):
 *   - KPIs anuais (CAGR, multiplicador, média anual, anos positivos, melhor/pior ano, previsão)
 *   - Gráfico SVG Patrimônio Anual vs Previsão Histórica
 *   - Tabela analítica completa com explicação das colunas de previsão
 */

import { renderYearlyChart } from '../charts.js';
import { escapeHtml, formatBRL, formatPct } from '../format.js';

export function renderAnnualAnalyticsView(container, ctx) {
  const { bundle, navigate } = ctx;
  const yearlyDoc = bundle.yearly_series || {};
  const items = yearlyDoc.items || [];
  const summary = yearlyDoc.summary || (bundle.overview && bundle.overview.yearly_summary) || {};

  container.innerHTML = `
    <div class="section-subnav" role="tablist" aria-label="Seção Anual">
      <button type="button" class="section-subnav-btn" data-sub-route="annual-entries">Lançamentos</button>
      <button type="button" class="section-subnav-btn active" data-sub-route="annual-analytics">Analítico</button>
    </div>

    <div class="page-header">
      <div>
        <h1 class="page-title">Anual — Analítico</h1>
        <p class="page-subtitle">Análise histórica dos lançamentos anuais (${summary.first_year || 2010}–${summary.latest_year || 2025}), taxa composta (CAGR) e previsões de longo prazo.</p>
      </div>
      <div class="header-actions">
        <button type="button" class="btn btn-primary" id="btn-aa-new">+ Novo Lançamento Anual</button>
      </div>
    </div>

    <section class="hero-card" style="background: linear-gradient(135deg, #ffffff 0%, #faf9f5 65%, #fef7ec 100%);">
      <div class="hero-metrics" style="padding-top:0; grid-template-columns: repeat(5, minmax(0, 1fr));">
        <div class="metric-item">
          <span class="metric-label">Patrimônio Inicial (${summary.first_year || '—'})</span>
          <span class="metric-value tabular">${formatBRL(summary.first_capital)}</span>
          <span class="metric-sub">Idade: ${summary.first_age || '—'} anos</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Último Fechamento (${summary.latest_year || '—'})</span>
          <span class="metric-value tabular">${formatBRL(summary.latest_capital)}</span>
          <span class="metric-sub">${summary.yoy_diff !== null ? `${formatBRL(summary.yoy_diff, { signed: true, compact: true })} (${formatPct(summary.yoy_pct)}) vs ${summary.previous_year}` : '—'}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">CAGR Histórico</span>
          <span class="metric-value tabular positive">${formatPct(summary.cagr_pct, { signed: false })} a.a.</span>
          <span class="metric-sub">Multiplicação: ${summary.multiplier ? summary.multiplier.toFixed(2).replace('.', ',') + 'x' : '—'}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Anos Positivos</span>
          <span class="metric-value tabular">${formatPct(summary.positive_ratio_pct, { signed: false, decimals: 1 })}</span>
          <span class="metric-sub">${summary.positive_years ?? 0} positivos • ${summary.negative_years ?? 0} negativos</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Previsão ${summary.next_forecast_year || ''}</span>
          <span class="metric-value tabular" style="color:var(--warning);">${formatBRL(summary.next_forecast_capital, { compact: true })}</span>
          <span class="metric-sub">Taxa média acum.: ${formatPct(summary.next_forecast_rate_pct, { signed: false })}</span>
        </div>
      </div>
    </section>

    <div class="grid-2" style="margin-top:0; margin-bottom:22px;">
      <section class="card" style="grid-column: 1 / -1;">
        <div class="card-header">
          <div>
            <h2 class="card-title">Patrimônio Anual Realizado vs Previsão Histórica</h2>
            <p class="card-subtitle">Barras verdes mostram os fechamentos anuais; a linha tracejada âmbar projeta cada ano com base na taxa média acumulada até o ano anterior</p>
          </div>
        </div>
        <div class="chart-wrap" id="yearly-chart-slot"></div>
        <div class="chart-legend">
          <span class="legend-item"><span class="legend-swatch" style="background:#0f5132"></span>Patrimônio Realizado</span>
          <span class="legend-item"><span class="legend-swatch" style="background:#d97706"></span>Projeção Próximo Ano</span>
          <span class="legend-item"><span class="legend-swatch" style="background:#b45309"></span>Curva de Previsão (Média Acum.)</span>
        </div>
      </section>
    </div>

    <div class="stats-grid" style="grid-template-columns: repeat(4, minmax(0, 1fr)); margin-bottom:22px;">
      <div class="stat-cell">
        <div class="stat-cell-label">Média de Evolução Anual</div>
        <div class="stat-cell-value tabular positive">${formatBRL(summary.avg_annual_diff, { signed: true, compact: true })}</div>
        <div class="stat-cell-sub">Crescimento médio: ${formatPct(summary.avg_annual_pct, { signed: false })} a.a.</div>
      </div>
      <div class="stat-cell">
        <div class="stat-cell-label">Melhor Ano</div>
        <div class="stat-cell-value tabular positive">${summary.best_year ? formatBRL(summary.best_year.diff, { signed: true, compact: true }) : '—'}</div>
        <div class="stat-cell-sub">${summary.best_year ? `${summary.best_year.year} (${formatPct(summary.best_year.pct)})` : '—'}</div>
      </div>
      <div class="stat-cell">
        <div class="stat-cell-label">Pior Ano</div>
        <div class="stat-cell-value tabular negative">${summary.worst_year ? formatBRL(summary.worst_year.diff, { signed: true, compact: true }) : '—'}</div>
        <div class="stat-cell-sub">${summary.worst_year ? `${summary.worst_year.year} (${formatPct(summary.worst_year.pct)})` : '—'}</div>
      </div>
      <div class="stat-cell">
        <div class="stat-cell-label">Volatilidade Anual</div>
        <div class="stat-cell-value tabular">${formatPct(summary.annual_volatility_pct, { signed: false })}</div>
        <div class="stat-cell-sub">Desvio padrão das taxas anuais</div>
      </div>
    </div>

    <section class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Série Analítica Anual Completa</h2>
          <p class="card-subtitle"><strong>Como ler a Previsão:</strong> cada ano projeta <code>Patrimônio Anterior × (1 + % Acum. Anterior)</code>; a coluna <code>% Previsão</code> indica o quanto do valor projetado foi alcançado (acima de 100% superou a meta).</p>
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
              <th>Observações</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((row) => {
                const diffCls = (row.diff || 0) > 0 ? 'positive' : (row.diff || 0) < 0 ? 'negative' : 'muted';
                const pctFCls = row.pct_forecast >= 1 ? 'positive' : row.pct_forecast ? 'negative' : 'muted';
                return `
                  <tr class="${row.is_projection ? 'row-projection' : ''}">
                    <td class="tabular">${row.age ?? '—'}</td>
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
                    <td class="muted">${row.is_projection ? '<span class="badge">Projeção</span>' : escapeHtml(row.notes || '—')}</td>
                  </tr>
                `;
              })
              .join('')}
          </tbody>
        </table>
      </div>
    </section>
  `;

  container.querySelectorAll('[data-sub-route]').forEach((btn) => {
    btn.addEventListener('click', () => navigate(btn.dataset.subRoute));
  });
  container.querySelector('#btn-aa-new').addEventListener('click', () =>
    navigate('annual-entries', { openNew: true })
  );

  renderYearlyChart(container.querySelector('#yearly-chart-slot'), items);
}
