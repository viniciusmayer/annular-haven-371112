/**
 * Mensal → Analítico
 * Análises detalhadas dos lançamentos mensais:
 *   - Evolução Patrimonial Mensal (6M/1A/2A/Tudo, Total vs Sem Imóveis) + Delta Mensal
 *   - Composição Atual (Donut + Categoria / Instituição)
 *   - Estatísticas & Metas (com explicação clara dos Marcos Patrimoniais)
 *   - Desempenho por Conta (Sparklines) & Matriz Mensal Histórica
 */

import { api } from '../api.js';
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
  sparklineSvg,
} from '../charts.js';
import { renderMilestonesBlockHtml } from './home.js';

export async function renderMonthlyAnalyticsView(container, ctx) {
  const { bundle, accountsData, navigate } = ctx;
  const ov = bundle.overview || {};
  const monthly = (bundle.monthly_series && bundle.monthly_series.items) || [];
  const alloc = bundle.allocation || {};
  const stats = ov.stats || {};
  const acctStats = (bundle.account_stats && bundle.account_stats.items) || [];

  let timeframe = 'ALL';
  let metric = 'total';
  let allocMode = 'by_category';
  let detailMode = 'accounts'; // 'accounts' | 'matrix'
  let showInactive = false;
  let searchAcct = '';
  let snapshotsCache = null;
  let matrixYear = String(ov.latest_month || '2026').slice(0, 4);

  const chipClass = (val) => (val === null || val === undefined ? 'neutral' : val >= 0 ? 'up' : 'down');

  container.innerHTML = `
    <div class="section-subnav" role="tablist" aria-label="Seção Mensal">
      <button type="button" class="section-subnav-btn" data-sub-route="monthly-entries">Lançamentos</button>
      <button type="button" class="section-subnav-btn active" data-sub-route="monthly-analytics">Analítico</button>
    </div>

    <div class="page-header">
      <div>
        <h1 class="page-title">Mensal — Analítico</h1>
        <p class="page-subtitle">Evolução mensal detalhada, alocação atual, estatísticas, metas patrimoniais e matriz por conta.</p>
      </div>
      <div class="header-actions">
        <button type="button" class="btn btn-primary" id="btn-ma-new">+ Novo Lançamento Mensal</button>
      </div>
    </div>

    <section class="hero-card">
      <div class="hero-top">
        <div>
          <p class="hero-eyebrow">
            Patrimônio Líquido Mensal
            <span class="month-tag">${ov.latest_month ? formatMonth(ov.latest_month) : '—'}</span>
          </p>
          <div class="hero-amount tabular">${formatBRL(ov.current_net_worth)}</div>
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

    <section class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Evolução Patrimonial Mensal</h2>
          <p class="card-subtitle">Série histórica mensal (${ov.total_months ?? 0} meses) com média móvel de 6 meses e variação mensal</p>
        </div>
        <div class="header-actions">
          <div class="segmented" id="evo-metric-toggle">
            <button type="button" class="seg-btn active" data-metric="total">Total</button>
            <button type="button" class="seg-btn" data-metric="financial_net_worth">Sem Imóveis</button>
          </div>
          <div class="segmented" id="evo-range-toggle">
            <button type="button" class="seg-btn" data-range="6M">6M</button>
            <button type="button" class="seg-btn" data-range="1A">1A</button>
            <button type="button" class="seg-btn" data-range="2A">2A</button>
            <button type="button" class="seg-btn active" data-range="ALL">Tudo</button>
          </div>
        </div>
      </div>
      <div class="chart-wrap" id="evo-chart-container"></div>
      <div class="chart-wrap" id="delta-chart-container" style="margin-top:6px;"></div>
      <div class="chart-legend">
        <span class="legend-item"><span class="legend-swatch" style="background:#0f5132"></span>Patrimônio consolidado</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#b45309"></span>Média móvel 6 meses</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#15803d"></span>Mês positivo</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#b42318"></span>Mês negativo</span>
      </div>
    </section>

    <div class="grid-asymmetric">
      <section class="card">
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

      <section class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Estatísticas &amp; Metas</h2>
            <p class="card-subtitle">Indicadores estatísticos mensais recalculados após cada alteração</p>
          </div>
        </div>

        <div class="stats-grid">
          <div class="stat-cell">
            <div class="stat-cell-label">CAGR Mensal (${ov.first_month ? formatMonth(ov.first_month) : ''}–${ov.latest_month ? formatMonth(ov.latest_month) : ''})</div>
            <div class="stat-cell-value tabular positive">${formatPct(stats.cagr_monthly_pct, { signed: false })} a.a.</div>
            <div class="stat-cell-sub">Volatilidade mensal: ${formatPct(stats.monthly_volatility_pct, { signed: false })}</div>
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

        ${renderMilestonesBlockHtml(ov, stats)}
      </section>
    </div>

    <section class="card" style="margin-top:22px;">
      <div class="card-header">
        <div>
          <h2 class="card-title">Desempenho por Conta &amp; Matriz Histórica</h2>
          <p class="card-subtitle">Acompanhe a evolução individual de cada conta ou navegue pela matriz mensal estilo planilha</p>
        </div>
        <div class="segmented" id="ma-detail-toggle">
          <button type="button" class="seg-btn active" data-detail="accounts">Desempenho por Conta</button>
          <button type="button" class="seg-btn" data-detail="matrix">Matriz Mensal (Planilha)</button>
        </div>
      </div>
      <div id="ma-detail-body"></div>
    </section>
  `;

  container.querySelectorAll('[data-sub-route]').forEach((btn) => {
    btn.addEventListener('click', () => navigate(btn.dataset.subRoute));
  });
  container.querySelector('#btn-ma-new').addEventListener('click', () =>
    navigate('monthly-entries', { editor: true, newMonth: true })
  );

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
    renderDonutChart(container.querySelector('#alloc-donut-slot'), groups, 'Ativos Brutos', alloc.total_assets || 0);
    const listEl = container.querySelector('#alloc-list-slot');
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
                ${escapeHtml(g.name)} <small class="muted">(${g.account_count})</small>
              </span>
              <span class="tabular">
                <strong class="${g.is_liability ? 'negative' : ''}">${formatBRL(g.value)}</strong>
                ${!g.is_liability ? `<small class="muted"> (${formatPct(g.share_pct, { signed: false, decimals: 1 })})</small>` : ''}
                ${g.mom_diff && Math.abs(g.mom_diff) > 0.01 ? `<small class="${diffCls}"> ${formatBRL(g.mom_diff, { signed: true, compact: true })}</small>` : ''}
              </span>
            </div>
            ${!g.is_liability ? `<div class="alloc-bar-track"><div class="alloc-bar-fill" style="width:${pctBar.toFixed(1)}%; background:${color}"></div></div>` : ''}
          </div>
        `;
      })
      .join('');
  }

  async function renderDetail() {
    const body = container.querySelector('#ma-detail-body');
    if (detailMode === 'accounts') {
      const q = searchAcct.trim().toLowerCase();
      const filtered = acctStats.filter((item) => {
        if (!showInactive && !item.is_active) return false;
        if (q && !`${item.label} ${item.category} ${item.institution}`.toLowerCase().includes(q)) return false;
        return true;
      });
      body.innerHTML = `
        <div class="entry-toolbar">
          <div class="entry-filters">
            <input type="search" id="ma-acct-search" value="${escapeHtml(searchAcct)}" placeholder="Buscar conta ou instituição..." style="min-width:250px;" />
            <label class="checkbox-row">
              <input type="checkbox" id="ma-acct-inactive" ${showInactive ? 'checked' : ''} />
              Mostrar inativas (${acctStats.filter((i) => !i.is_active).length})
            </label>
          </div>
          <span class="muted" style="font-size:12.5px;">Exibindo <strong>${filtered.length}</strong> de ${acctStats.length} contas</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Conta</th>
                <th>Categoria</th>
                <th class="num">Saldo Atual</th>
                <th class="num">Δ Mês</th>
                <th class="num">Δ 12M</th>
                <th class="num">Máxima</th>
                <th>Tendência (18M)</th>
              </tr>
            </thead>
            <tbody>
              ${filtered
                .map((item) => {
                  const dCls = (item.mom_diff || 0) > 0 ? 'positive' : (item.mom_diff || 0) < 0 ? 'negative' : 'muted';
                  const d12Cls = (item.diff_12m || 0) > 0 ? 'positive' : (item.diff_12m || 0) < 0 ? 'negative' : 'muted';
                  return `
                    <tr>
                      <td><strong>${escapeHtml(item.label)}</strong></td>
                      <td><span class="badge">${escapeHtml(item.category)}</span></td>
                      <td class="num ${item.current_balance < 0 ? 'negative' : ''}"><strong>${formatBRL(item.current_balance)}</strong></td>
                      <td class="num ${dCls}">${item.mom_diff !== null && Math.abs(item.mom_diff) >= 0.01 ? formatBRL(item.mom_diff, { signed: true }) : '—'}</td>
                      <td class="num ${d12Cls}">${item.diff_12m !== null ? formatBRL(item.diff_12m, { signed: true, compact: true }) : '—'}</td>
                      <td class="num muted">${item.peak_balance !== null ? formatBRL(item.peak_balance, { compact: true }) : '—'}</td>
                      <td>${sparklineSvg(item.sparkline, item.is_liability)}</td>
                    </tr>
                  `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      `;
      body.querySelector('#ma-acct-search').addEventListener('input', (e) => {
        searchAcct = e.target.value;
        renderDetail();
        const inp = body.querySelector('#ma-acct-search');
        if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
      });
      body.querySelector('#ma-acct-inactive').addEventListener('change', (e) => {
        showInactive = e.target.checked;
        renderDetail();
      });
    } else {
      body.innerHTML = '<div class="loading-state"><div class="spinner"></div><p>Carregando matriz mensal...</p></div>';
      if (!snapshotsCache) {
        const res = await api.listSnapshots();
        snapshotsCache = (res.items || []).sort((a, b) => a.month.localeCompare(b.month));
      }
      const years = Array.from(new Set(snapshotsCache.map((s) => s.month.slice(0, 4)))).sort().reverse();
      if (!years.includes(matrixYear) && years.length > 0) matrixYear = years[0];
      const yearSnaps = snapshotsCache.filter((s) => s.month.startsWith(matrixYear));
      const acctList = (accountsData.items || []).filter((a) =>
        yearSnaps.some((s) => s.entries && s.entries[a.id] !== undefined && Math.abs(s.entries[a.id]) > 0.001)
      );
      body.innerHTML = `
        <div class="entry-toolbar">
          <div class="segmented" id="matrix-year-tabs">
            ${years.map((y) => `<button type="button" class="seg-btn ${y === matrixYear ? 'active' : ''}" data-yr="${y}">${y}</button>`).join('')}
          </div>
          <span class="muted" style="font-size:12px;">Clique em qualquer mês para editar os saldos em Lançamentos</span>
        </div>
        <div class="table-scroll">
          <table class="data-table matrix-table">
            <thead>
              <tr>
                <th class="sticky-col">Conta</th>
                ${yearSnaps.map((s) => `<th class="num"><button type="button" class="btn btn-ghost btn-sm" data-open-month="${s.month}" style="padding:2px 6px;">${formatMonth(s.month)}</button></th>`).join('')}
              </tr>
            </thead>
            <tbody>
              <tr class="row-highlight">
                <td class="sticky-col">TOTAL PATRIMÔNIO</td>
                ${yearSnaps.map((s) => `<td class="num">${formatBRL(s.total)}</td>`).join('')}
              </tr>
              ${acctList
                .map(
                  (a) => `
                  <tr>
                    <td class="sticky-col"><strong>${escapeHtml(a.label)}</strong></td>
                    ${yearSnaps
                      .map((s) => {
                        const v = s.entries ? s.entries[a.id] : undefined;
                        if (v === undefined || v === null) return '<td class="num muted">—</td>';
                        return `<td class="num ${v < 0 ? 'negative' : ''}">${formatBRL(v)}</td>`;
                      })
                      .join('')}
                  </tr>
                `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      `;
      body.querySelectorAll('#matrix-year-tabs .seg-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          matrixYear = btn.dataset.yr;
          renderDetail();
        });
      });
      body.querySelectorAll('[data-open-month]').forEach((btn) => {
        btn.addEventListener('click', () => navigate('monthly-entries', { editor: true, month: btn.dataset.openMonth }));
      });
    }
  }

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
  container.querySelectorAll('#ma-detail-toggle .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      container.querySelectorAll('#ma-detail-toggle .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      detailMode = btn.dataset.detail;
      renderDetail();
    });
  });

  updateCharts();
  updateAllocation();
  await renderDetail();
}
