/**
 * Visão Geral (Overview) — Hero Net Worth, Interactive Evolution Chart,
 * Allocation Breakdown, Statistical Indicators, and Milestones.
 */

import {
  colorForGroup,
  escapeHtml,
  formatBRL,
  formatMonth,
  formatPct,
  formatShortBRL,
} from '../format.js';
import {
  renderDeltaBarsChart,
  renderDonutChart,
  renderEvolutionChart,
} from '../charts.js';

export function renderOverviewView(container, ctx) {
  const { bundle, navigate } = ctx;
  const ov = bundle.overview || {};
  const monthly = (bundle.monthly_series && bundle.monthly_series.items) || [];
  const alloc = bundle.allocation || {};
  const stats = ov.stats || {};

  let timeframe = 'ALL'; // '6M' | '1A' | '2A' | 'ALL'
  let metric = 'total'; // 'total' | 'financial_net_worth'
  let allocMode = 'by_category'; // 'by_category' | 'by_institution'

  const chipClass = (val) => {
    if (val === null || val === undefined) return 'neutral';
    return val >= 0 ? 'up' : 'down';
  };

  container.innerHTML = `
    <section class="hero-card" aria-label="Resumo do patrimônio">
      <div class="hero-top">
        <div>
          <p class="hero-eyebrow">
            Patrimônio Líquido Consolidado
            <span class="month-tag">${ov.latest_month ? formatMonth(ov.latest_month) : 'Sem dados'}</span>
          </p>
          <h1 class="hero-amount tabular" id="hero-net-worth">${formatBRL(ov.current_net_worth)}</h1>
          <div class="hero-deltas">
            <span class="delta-chip ${chipClass(ov.mom_diff)} tabular">
              ${formatBRL(ov.mom_diff, { signed: true })} (${formatPct(ov.mom_pct)})
              <small>vs ${ov.previous_month ? formatMonth(ov.previous_month) : 'mês ant.'}</small>
            </span>
            <span class="delta-chip ${chipClass(ov.ytd_diff)} tabular">
              ${formatBRL(ov.ytd_diff, { signed: true })} (${formatPct(ov.ytd_pct)})
              <small>no ano</small>
            </span>
            <span class="delta-chip ${chipClass(ov.all_time_monthly_diff)} tabular">
              ${formatBRL(ov.all_time_monthly_diff, { signed: true })} (${formatPct(ov.all_time_monthly_pct)})
              <small>desde ${ov.first_month ? formatMonth(ov.first_month) : 'início'}</small>
            </span>
          </div>
        </div>

        <div class="header-actions">
          <button type="button" class="btn btn-primary" id="btn-hero-new-entry">
            + Lançar Saldos do Mês
          </button>
          <button type="button" class="btn btn-secondary" id="btn-hero-accounts">
            Ver Contas (${ov.active_accounts ?? 0} ativas)
          </button>
        </div>
      </div>

      <div class="hero-metrics">
        <div class="metric-item">
          <span class="metric-label">Patrimônio Financeiro</span>
          <span class="metric-value tabular">${formatBRL(ov.financial_net_worth)}</span>
          <span class="metric-sub">Excluindo imóveis (${formatPct(ov.current_net_worth ? ov.financial_net_worth / ov.current_net_worth : 0, { signed: false, decimals: 1 })})</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Imóveis</span>
          <span class="metric-value tabular">${formatBRL(ov.real_estate_total)}</span>
          <span class="metric-sub">Casa + Terreno</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Liquidez Imediata</span>
          <span class="metric-value tabular">${formatBRL(ov.cash_liquidity)}</span>
          <span class="metric-sub">Contas, caixinhas e benefícios</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Passivos / Dívidas</span>
          <span class="metric-value tabular ${ov.total_liabilities < 0 ? 'negative' : ''}">${formatBRL(ov.total_liabilities)}</span>
          <span class="metric-sub">Ativos brutos: ${formatShortBRL(ov.total_assets)}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Máxima Histórica</span>
          <span class="metric-value tabular">${formatBRL(ov.peak_value)}</span>
          <span class="metric-sub">${ov.peak_month ? formatMonth(ov.peak_month) : '—'} • Drawdown ${formatPct(ov.drawdown_pct)}</span>
        </div>
      </div>
    </section>

    <section class="card" aria-label="Evolução patrimonial mensal">
      <div class="card-header">
        <div>
          <h2 class="card-title">Evolução Patrimonial</h2>
          <p class="card-subtitle">Série histórica mensal (${ov.total_months ?? 0} meses) com média móvel de 6 meses e variação mensal</p>
        </div>
        <div class="header-actions">
          <div class="segmented" id="evo-metric-toggle" role="group" aria-label="Tipo de série">
            <button type="button" class="seg-btn active" data-metric="total">Total</button>
            <button type="button" class="seg-btn" data-metric="financial_net_worth">Sem Imóveis</button>
          </div>
          <div class="segmented" id="evo-range-toggle" role="group" aria-label="Período">
            <button type="button" class="seg-btn" data-range="6M">6M</button>
            <button type="button" class="seg-btn" data-range="1A">1A</button>
            <button type="button" class="seg-btn" data-range="2A">2A</button>
            <button type="button" class="seg-btn active" data-range="ALL">Tudo</button>
          </div>
        </div>
      </div>

      <div class="chart-wrap" id="evo-chart-container"></div>
      <div class="chart-wrap" id="delta-chart-container" style="margin-top: 6px;"></div>

      <div class="chart-legend">
        <span class="legend-item"><span class="legend-swatch" style="background:#0f5132"></span>Patrimônio consolidado</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#b45309"></span>Média móvel 6 meses</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#15803d"></span>Mês positivo</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#b42318"></span>Mês negativo</span>
      </div>
    </section>

    <div class="grid-asymmetric">
      <section class="card" aria-label="Composição patrimonial">
        <div class="card-header">
          <div>
            <h2 class="card-title">Composição Atual</h2>
            <p class="card-subtitle">Referência ${alloc.month ? formatMonth(alloc.month) : '—'} • variação vs mês anterior</p>
          </div>
          <div class="segmented" id="alloc-mode-toggle">
            <button type="button" class="seg-btn active" data-mode="by_category">Categoria</button>
            <button type="button" class="seg-btn" data-mode="by_institution">Instituição</button>
          </div>
        </div>
        <div class="allocation-layout">
          <div id="alloc-donut-slot"></div>
          <div id="alloc-list-slot" class="allocation-list"></div>
        </div>
      </section>

      <section class="card" aria-label="Estatísticas e metas">
        <div class="card-header">
          <div>
            <h2 class="card-title">Estatísticas &amp; Projeções</h2>
            <p class="card-subtitle">Calculadas automaticamente após cada alteração</p>
          </div>
        </div>

        <div class="stats-grid">
          <div class="stat-cell">
            <div class="stat-cell-label">CAGR Histórico (${stats.first_yearly_year || 2010}–${(ov.latest_month || '2026').slice(0, 4)})</div>
            <div class="stat-cell-value tabular positive">${formatPct(stats.cagr_all_time_pct, { signed: false })} a.a.</div>
            <div class="stat-cell-sub">Base inicial: ${formatShortBRL(stats.first_yearly_capital)}</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Taxa de Meses Positivos</div>
            <div class="stat-cell-value tabular">${formatPct(stats.positive_ratio_pct, { signed: false, decimals: 1 })}</div>
            <div class="stat-cell-sub">${stats.positive_months ?? 0} positivos • ${stats.negative_months ?? 0} negativos</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Média / Mediana Mensal</div>
            <div class="stat-cell-value tabular">${formatBRL(stats.avg_monthly_diff, { signed: true, compact: true })}</div>
            <div class="stat-cell-sub">Mediana: ${formatBRL(stats.median_monthly_diff, { signed: true, compact: true })} (${formatPct(stats.median_monthly_pct)})</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Projeção em 12 Meses</div>
            <div class="stat-cell-value tabular">${formatBRL(stats.forecast_12m, { compact: true })}</div>
            <div class="stat-cell-sub">Tendência 24m: ${formatBRL(stats.trend_monthly_slope_24m, { signed: true, compact: true })}/mês</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Melhor Mês</div>
            <div class="stat-cell-value tabular positive">${stats.best_month ? formatBRL(stats.best_month.diff, { signed: true, compact: true }) : '—'}</div>
            <div class="stat-cell-sub">${stats.best_month ? `${formatMonth(stats.best_month.month)} (${formatPct(stats.best_month.pct)})` : '—'}</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Pior Mês</div>
            <div class="stat-cell-value tabular negative">${stats.worst_month ? formatBRL(stats.worst_month.diff, { signed: true, compact: true }) : '—'}</div>
            <div class="stat-cell-sub">${stats.worst_month ? `${formatMonth(stats.worst_month.month)} (${formatPct(stats.worst_month.pct)})` : '—'}</div>
          </div>
        </div>

        <div class="milestone-list">
          <div class="card-title" style="font-size:13.5px;">Marcos Patrimoniais</div>
          ${(ov.milestones || [])
            .map(
              (m) => `
              <div class="milestone-row">
                <div class="milestone-head">
                  <strong>${formatBRL(m.target, { compact: true })} ${m.reached && !m.currently_above ? '<span class="badge">Atingido em ' + formatMonth(ov.peak_month) + '</span>' : m.currently_above ? '<span class="badge badge-active">Superado</span>' : ''}</strong>
                  <span class="tabular muted">
                    ${formatPct(m.progress_pct, { signed: false, decimals: 1 })}
                    ${!m.currently_above && m.est_months ? ` • ~${m.est_months} meses` : ''}
                  </span>
                </div>
                <div class="alloc-bar-track">
                  <div class="alloc-bar-fill" style="width:${Math.min(100, (m.progress_pct || 0) * 100).toFixed(1)}%; background:${m.currently_above ? '#137333' : '#0f5132'}"></div>
                </div>
              </div>
            `
            )
            .join('')}
        </div>
      </section>
    </div>
  `;

  function filterSeries() {
    if (timeframe === '6M') return monthly.slice(-6);
    if (timeframe === '1A') return monthly.slice(-12);
    if (timeframe === '2A') return monthly.slice(-24);
    return monthly;
  }

  function updateCharts() {
    const sliced = filterSeries();
    renderEvolutionChart(container.querySelector('#evo-chart-container'), sliced, {
      metric,
      showMovingAvg: metric === 'total',
    });
    renderDeltaBarsChart(container.querySelector('#delta-chart-container'), sliced);
  }

  function updateAllocation() {
    const groups = alloc[allocMode] || [];
    renderDonutChart(
      container.querySelector('#alloc-donut-slot'),
      groups,
      'Ativos Brutos',
      alloc.total_assets || 0
    );

    const listEl = container.querySelector('#alloc-list-slot');
    if (groups.length === 0) {
      listEl.innerHTML = '<p class="muted">Sem saldos registrados.</p>';
      return;
    }

    listEl.innerHTML = groups
      .map((g, idx) => {
        const color = colorForGroup(g.name, idx, g.is_liability);
        const pctBar = g.is_liability ? 0 : Math.min(100, (g.share_pct || 0) * 100);
        const diffCls = (g.mom_diff || 0) > 0 ? 'positive' : (g.mom_diff || 0) < 0 ? 'negative' : 'muted';
        return `
          <div class="alloc-row">
            <div class="alloc-row-top">
              <span class="alloc-name">
                <span class="alloc-dot" style="background:${color}"></span>
                ${escapeHtml(g.name)}
                <small class="muted">(${g.account_count})</small>
              </span>
              <span class="tabular">
                <strong class="${g.is_liability ? 'negative' : ''}">${formatBRL(g.value)}</strong>
                ${!g.is_liability ? `<small class="muted"> (${formatPct(g.share_pct, { signed: false, decimals: 1 })})</small>` : ''}
                ${
                  g.mom_diff && Math.abs(g.mom_diff) > 0.01
                    ? `<small class="${diffCls}"> ${formatBRL(g.mom_diff, { signed: true, compact: true })}</small>`
                    : ''
                }
              </span>
            </div>
            ${
              !g.is_liability
                ? `<div class="alloc-bar-track"><div class="alloc-bar-fill" style="width:${pctBar.toFixed(1)}%; background:${color}"></div></div>`
                : ''
            }
          </div>
        `;
      })
      .join('');
  }

  // Event bindings
  container.querySelector('#btn-hero-new-entry').addEventListener('click', () => navigate('entry', { newMonth: true }));
  container.querySelector('#btn-hero-accounts').addEventListener('click', () => navigate('accounts'));

  container.querySelectorAll('#evo-range-toggle .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      container.querySelectorAll('#evo-range-toggle .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      timeframe = btn.dataset.range;
      updateCharts();
    });
  });

  container.querySelectorAll('#evo-metric-toggle .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      container.querySelectorAll('#evo-metric-toggle .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      metric = btn.dataset.metric;
      updateCharts();
    });
  });

  container.querySelectorAll('#alloc-mode-toggle .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      container.querySelectorAll('#alloc-mode-toggle .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      allocMode = btn.dataset.mode;
      updateAllocation();
    });
  });

  updateCharts();
  updateAllocation();
}
