/**
 * Início (Home) — Apresenta de forma clara e separada os dois conceitos:
 *   1. Destaques dos Lançamentos Mensais (acompanhamento detalhado por conta)
 *   2. Destaques dos Lançamentos Anuais (fechamento histórico consolidado por ano)
 *   3. Bloco de Estatísticas & Metas com explicação clara dos marcos patrimoniais
 */

import {
  escapeHtml,
  formatBRL,
  formatMonth,
  formatPct,
  formatShortBRL,
} from '../format.js';
import { renderEvolutionChart, renderYearlyChart } from '../charts.js';

export function renderMilestonesBlockHtml(ov, stats) {
  const slope = stats.trend_monthly_slope_24m;
  const milestones = ov.milestones || [];

  return `
    <div class="milestone-list">
      <div class="card-title" style="font-size:13.5px;">Metas de Patrimônio (Marcos)</div>
      <div class="milestone-explainer">
        <strong>O que são estas barras?</strong> Cada linha mostra o quanto o seu patrimônio mensal atual
        (<strong>${formatBRL(ov.current_net_worth)}</strong>) já percorreu em direção aos próximos marcos financeiros.
        O prazo estimado (<code>~X meses</code>) projeta quantos meses faltam dividindo o valor restante pelo ritmo médio
        dos últimos 24 meses (<strong>${slope ? formatBRL(slope, { signed: true, compact: true }) + '/mês' : '—'}</strong>).
      </div>
      ${milestones
        .map((m) => {
          const badgeHtml = m.currently_above
            ? '<span class="badge badge-active">Superado</span>'
            : m.reached
            ? `<span class="badge">Já atingido em ${formatMonth(ov.peak_month)}</span>`
            : '<span class="badge">Em andamento</span>';

          const rightMeta = m.currently_above
            ? '100% atingido'
            : `Faltam <strong>${formatBRL(m.remaining, { compact: true })}</strong>${
                m.est_months ? ` • estimativa ~${m.est_months} meses` : ''
              }`;

          return `
            <div class="milestone-row">
              <div class="milestone-head">
                <span style="display:inline-flex; align-items:center; gap:6px; flex-wrap:wrap;">
                  <strong>Meta ${formatBRL(m.target, { compact: true })}</strong>
                  ${badgeHtml}
                </span>
                <span class="tabular muted" style="font-size:12px;">
                  ${formatPct(m.progress_pct, { signed: false, decimals: 1 })} concluído • ${rightMeta}
                </span>
              </div>
              <div class="alloc-bar-track">
                <div class="alloc-bar-fill" style="width:${Math.min(100, (m.progress_pct || 0) * 100).toFixed(1)}%; background:${m.currently_above ? '#137333' : '#0f5132'}"></div>
              </div>
            </div>
          `;
        })
        .join('')}
    </div>
  `;
}

export function renderHomeView(container, ctx) {
  const { bundle, navigate, workspace, openAccountModal, openWorkspaceSettingsModal, refreshAll } = ctx;
  const ov = bundle.overview || {};
  const yrSum = ov.yearly_summary || (bundle.yearly_series && bundle.yearly_series.summary) || {};
  const monthlySeries = (bundle.monthly_series && bundle.monthly_series.items) || [];
  const yearlyItems = (bundle.yearly_series && bundle.yearly_series.items) || [];
  const stats = ov.stats || {};
  const recentMonths = ov.recent_months || [];
  const recentYears = yrSum.recent_years || [];
  const isEmptyPortfolio = monthlySeries.length === 0 && yearlyItems.length === 0;

  const chipClass = (val) => {
    if (val === null || val === undefined) return 'neutral';
    return val >= 0 ? 'up' : 'down';
  };

  const onboardingHtml = isEmptyPortfolio
    ? `
      <section class="card" style="margin-bottom:22px; border-left:4px solid var(--accent, #0f5132);">
        <div class="card-header" style="margin-bottom:10px;">
          <div>
            <h2 class="card-title">Bem-vindo ao ${escapeHtml((workspace && workspace.name) || 'Capital')}!</h2>
            <p class="card-subtitle">Seu portfólio pessoal está pronto e 100% isolado na sua conta Google. Comece por um destes passos:</p>
          </div>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:10px;">
          <button type="button" class="btn btn-primary btn-sm" id="onb-new-account">1. Cadastrar primeira conta</button>
          <button type="button" class="btn btn-secondary btn-sm" id="onb-first-month">2. Lançar primeiro mês</button>
          <button type="button" class="btn btn-secondary btn-sm" id="onb-import-xlsx">3. Importar planilha (.xlsx)</button>
          <button type="button" class="btn btn-ghost btn-sm" id="onb-settings">Personalizar nome e ano de nascimento</button>
        </div>
      </section>
    `
    : '';

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">Início</h1>
        <p class="page-subtitle">Resumo executivo separado entre <strong>Lançamentos Mensais</strong> (saldos por conta) e <strong>Lançamentos Anuais</strong>${yrSum.first_year ? ` (fechamento histórico desde ${yrSum.first_year})` : ' (fechamento histórico anual)'}.</p>
      </div>
    </div>

    ${onboardingHtml}

    <!-- BLOCO 1: LANÇAMENTOS MENSAIS -->
    <section class="hero-card" aria-label="Resumo dos lançamentos mensais">
      <div class="hero-top">
        <div>
          <p class="hero-eyebrow">
            <span class="domain-pill domain-pill-monthly">Mensal</span>
            Último Lançamento Mensal
            <span class="month-tag">${ov.latest_month ? formatMonth(ov.latest_month) : 'Sem dados'}</span>
          </p>
          <h2 class="hero-amount tabular" id="hero-net-worth">${formatBRL(ov.current_net_worth)}</h2>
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
          <button type="button" class="btn btn-primary" id="btn-home-monthly-new">+ Lançar Mês</button>
          <button type="button" class="btn btn-secondary" id="btn-home-monthly-entries">Lançamentos Mensais</button>
          <button type="button" class="btn btn-secondary" id="btn-home-monthly-analytics">Analítico Mensal</button>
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
          <span class="metric-sub">${ov.active_accounts ?? 0} contas ativas</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Passivos / Dívidas</span>
          <span class="metric-value tabular ${ov.total_liabilities < 0 ? 'negative' : ''}">${formatBRL(ov.total_liabilities)}</span>
          <span class="metric-sub">Ativos brutos: ${formatShortBRL(ov.total_assets)}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Máxima Mensal</span>
          <span class="metric-value tabular">${formatBRL(ov.peak_value)}</span>
          <span class="metric-sub">${ov.peak_month ? formatMonth(ov.peak_month) : '—'} • Drawdown ${formatPct(ov.drawdown_pct)}</span>
        </div>
      </div>
    </section>

    <div class="grid-2" style="margin-top:0; margin-bottom:22px;">
      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Tendência Mensal (Últimos 12 Meses)</h3>
            <p class="card-subtitle">Evolução recente consolidada das contas mensais</p>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-home-evo-more">Ver gráfico completo →</button>
        </div>
        <div class="chart-wrap" id="home-monthly-chart"></div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Últimos Lançamentos Mensais</h3>
            <p class="card-subtitle">Total de ${ov.total_months ?? 0} meses registrados</p>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-home-months-all">Gerir todos →</button>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Mês</th>
                <th class="num">Patrimônio</th>
                <th class="num">Variação</th>
                <th class="num">Contas</th>
                <th class="num">Ação</th>
              </tr>
            </thead>
            <tbody>
              ${recentMonths
                .map((m) => {
                  const cls = (m.mom_diff || 0) >= 0 ? 'positive' : 'negative';
                  return `
                    <tr>
                      <td><strong>${formatMonth(m.month)}</strong></td>
                      <td class="num"><strong>${formatBRL(m.total)}</strong></td>
                      <td class="num ${cls}">
                        ${m.mom_diff !== null ? `${formatBRL(m.mom_diff, { signed: true, compact: true })} (${formatPct(m.mom_pct)})` : '—'}
                      </td>
                      <td class="num muted">${m.account_count}</td>
                      <td class="num">
                        <button type="button" class="btn btn-ghost btn-sm" data-edit-month="${m.month}">Editar</button>
                      </td>
                    </tr>
                  `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <!-- BLOCO 2: LANÇAMENTOS ANUAIS -->
    <section class="hero-card" aria-label="Resumo dos lançamentos anuais" style="background: linear-gradient(135deg, #ffffff 0%, #faf9f5 65%, #fef7ec 100%);">
      <div class="hero-top">
        <div>
          <p class="hero-eyebrow">
            <span class="domain-pill domain-pill-annual">Anual</span>
            Último Fechamento Anual
            <span class="month-tag">${yrSum.latest_year || 'Sem dados'} ${yrSum.latest_age ? `• ${yrSum.latest_age} anos` : ''}</span>
          </p>
          <h2 class="hero-amount tabular" id="hero-annual-worth">${formatBRL(yrSum.latest_capital)}</h2>
          <div class="hero-deltas">
            <span class="delta-chip ${chipClass(yrSum.yoy_diff)} tabular">
              ${formatBRL(yrSum.yoy_diff, { signed: true })} (${formatPct(yrSum.yoy_pct)})
              <small>vs ${yrSum.previous_year || 'ano ant.'}</small>
            </span>
            <span class="delta-chip up tabular">
              ${yrSum.multiplier ? `${yrSum.multiplier.toFixed(1).replace('.', ',')}x` : '—'} • CAGR ${formatPct(yrSum.cagr_pct, { signed: false })} a.a.
              <small>desde ${yrSum.first_year || 2010}</small>
            </span>
          </div>
        </div>

        <div class="header-actions">
          <button type="button" class="btn btn-primary" id="btn-home-annual-new">+ Lançar Ano</button>
          <button type="button" class="btn btn-secondary" id="btn-home-annual-entries">Lançamentos Anuais</button>
          <button type="button" class="btn btn-secondary" id="btn-home-annual-analytics">Analítico Anual</button>
        </div>
      </div>

      <div class="hero-metrics">
        <div class="metric-item">
          <span class="metric-label">Patrimônio Inicial (${yrSum.first_year || 2010})</span>
          <span class="metric-value tabular">${formatBRL(yrSum.first_capital)}</span>
          <span class="metric-sub">Idade: ${yrSum.first_age || '—'} anos</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Média de Evolução Anual</span>
          <span class="metric-value tabular positive">${formatBRL(yrSum.avg_annual_diff, { signed: true, compact: true })}</span>
          <span class="metric-sub">Taxa média: ${formatPct(yrSum.avg_annual_pct, { signed: false })} a.a.</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Anos Positivos</span>
          <span class="metric-value tabular">${formatPct(yrSum.positive_ratio_pct, { signed: false, decimals: 1 })}</span>
          <span class="metric-sub">${yrSum.positive_years ?? 0} positivos • ${yrSum.negative_years ?? 0} negativos</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Melhor Ano</span>
          <span class="metric-value tabular positive">${yrSum.best_year ? formatBRL(yrSum.best_year.diff, { signed: true, compact: true }) : '—'}</span>
          <span class="metric-sub">${yrSum.best_year ? `${yrSum.best_year.year} (${formatPct(yrSum.best_year.pct)})` : '—'}</span>
        </div>
        <div class="metric-item">
          <span class="metric-label">Previsão ${yrSum.next_forecast_year || ''}</span>
          <span class="metric-value tabular" style="color:var(--warning);">${formatBRL(yrSum.next_forecast_capital, { compact: true })}</span>
          <span class="metric-sub">Pela taxa acumulada (${formatPct(yrSum.next_forecast_rate_pct, { signed: false })})</span>
        </div>
      </div>
    </section>

    <div class="grid-2" style="margin-top:0;">
      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Evolução Anual vs Previsão (${yrSum.first_year || 2010}–${yrSum.next_forecast_year || 2026})</h3>
            <p class="card-subtitle">Série histórica independente dos lançamentos anuais</p>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-home-annual-more">Ver analítico anual →</button>
        </div>
        <div class="chart-wrap" id="home-yearly-chart"></div>
      </section>

      <section class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Estatísticas &amp; Metas</h3>
            <p class="card-subtitle">Indicadores mensais e progresso para os próximos marcos</p>
          </div>
        </div>
        <div class="stats-grid">
          <div class="stat-cell">
            <div class="stat-cell-label">Média / Mediana Mensal</div>
            <div class="stat-cell-value tabular">${formatBRL(stats.avg_monthly_diff, { signed: true, compact: true })}</div>
            <div class="stat-cell-sub">Mediana: ${formatBRL(stats.median_monthly_diff, { signed: true, compact: true })} (${formatPct(stats.median_monthly_pct)})</div>
          </div>
          <div class="stat-cell">
            <div class="stat-cell-label">Projeção Mensal em 12M</div>
            <div class="stat-cell-value tabular">${formatBRL(stats.forecast_12m, { compact: true })}</div>
            <div class="stat-cell-sub">Ritmo 24m: ${formatBRL(stats.trend_monthly_slope_24m, { signed: true, compact: true })}/mês</div>
          </div>
        </div>
        ${renderMilestonesBlockHtml(ov, stats)}
      </section>
    </div>

    ${
      recentYears.length > 0
        ? `
      <section class="card" style="margin-top:22px;">
        <div class="card-header">
          <div>
            <h3 class="card-title">Últimos Lançamentos Anuais</h3>
            <p class="card-subtitle">Total de ${yrSum.total_years ?? 0} anos lançados</p>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-home-years-all">Gerir lançamentos anuais →</button>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>Ano</th>
                <th>Idade</th>
                <th class="num">Patrimônio</th>
                <th class="num">Diferença Anual</th>
                <th class="num">% Anual</th>
                <th class="num">Previsão</th>
                <th class="num">% Previsão</th>
              </tr>
            </thead>
            <tbody>
              ${recentYears
                .map((y) => {
                  const cls = (y.diff || 0) >= 0 ? 'positive' : 'negative';
                  return `
                    <tr>
                      <td><strong>${y.year}</strong></td>
                      <td class="tabular muted">${y.age ?? '—'}</td>
                      <td class="num"><strong>${formatBRL(y.capital)}</strong></td>
                      <td class="num ${cls}">${y.diff !== null ? formatBRL(y.diff, { signed: true }) : '—'}</td>
                      <td class="num ${cls}">${formatPct(y.pct)}</td>
                      <td class="num muted">${y.forecast !== null ? formatBRL(y.forecast, { compact: true }) : '—'}</td>
                      <td class="num">${y.pct_forecast !== null ? formatPct(y.pct_forecast, { signed: false, decimals: 1 }) : '—'}</td>
                    </tr>
                  `;
                })
                .join('')}
            </tbody>
          </table>
        </div>
      </section>
    `
        : ''
    }
  `;

  renderEvolutionChart(container.querySelector('#home-monthly-chart'), monthlySeries.slice(-12), {
    metric: 'total',
    showMovingAvg: true,
  });
  renderYearlyChart(container.querySelector('#home-yearly-chart'), yearlyItems);

  // Navigation buttons
  container.querySelector('#btn-home-monthly-new').addEventListener('click', () =>
    navigate('monthly-entries', { editor: true, newMonth: true })
  );
  container.querySelector('#btn-home-monthly-entries').addEventListener('click', () =>
    navigate('monthly-entries')
  );
  container.querySelector('#btn-home-monthly-analytics').addEventListener('click', () =>
    navigate('monthly-analytics')
  );
  container.querySelector('#btn-home-evo-more').addEventListener('click', () =>
    navigate('monthly-analytics')
  );
  container.querySelector('#btn-home-months-all').addEventListener('click', () =>
    navigate('monthly-entries')
  );

  container.querySelector('#btn-home-annual-new').addEventListener('click', () =>
    navigate('annual-entries', { openNew: true })
  );
  container.querySelector('#btn-home-annual-entries').addEventListener('click', () =>
    navigate('annual-entries')
  );
  container.querySelector('#btn-home-annual-analytics').addEventListener('click', () =>
    navigate('annual-analytics')
  );
  container.querySelector('#btn-home-annual-more').addEventListener('click', () =>
    navigate('annual-analytics')
  );
  const yrAllBtn = container.querySelector('#btn-home-years-all');
  if (yrAllBtn) {
    yrAllBtn.addEventListener('click', () => navigate('annual-entries'));
  }

  container.querySelectorAll('[data-edit-month]').forEach((btn) => {
    btn.addEventListener('click', () =>
      navigate('monthly-entries', { editor: true, month: btn.dataset.editMonth })
    );
  });

  if (isEmptyPortfolio) {
    const btnNewAcct = container.querySelector('#onb-new-account');
    if (btnNewAcct && openAccountModal) {
      btnNewAcct.addEventListener('click', () =>
        openAccountModal(null, async () => {
          await refreshAll();
          navigate('monthly-entries', { editor: true, newMonth: true });
        })
      );
    }
    const btnFirstMonth = container.querySelector('#onb-first-month');
    if (btnFirstMonth) {
      btnFirstMonth.addEventListener('click', () =>
        navigate('monthly-entries', { editor: true, newMonth: true })
      );
    }
    const btnImport = container.querySelector('#onb-import-xlsx');
    if (btnImport) {
      btnImport.addEventListener('click', () => navigate('system'));
    }
    const btnSettings = container.querySelector('#onb-settings');
    if (btnSettings && openWorkspaceSettingsModal) {
      btnSettings.addEventListener('click', () => openWorkspaceSettingsModal());
    }
  }
}
