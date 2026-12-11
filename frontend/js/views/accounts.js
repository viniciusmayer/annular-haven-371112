/**
 * Contas & Matriz Histórica — Account directory with sparklines +
 * spreadsheet-style year matrix for bird's-eye historical auditing.
 */

import { api } from '../api.js';
import { sparklineSvg } from '../charts.js';
import { escapeHtml, formatBRL, formatMonth, formatPct } from '../format.js';

export async function renderAccountsView(container, ctx) {
  const { bundle, accountsData, refreshAll, toast, openAccountModal, navigate } = ctx;
  const statsItems = (bundle.account_stats && bundle.account_stats.items) || [];
  const accountsMap = Object.fromEntries((accountsData.items || []).map((a) => [a.id, a]));

  let mode = 'accounts'; // 'accounts' | 'matrix'
  let showInactive = false;
  let search = '';
  let snapshotsCache = null;
  let matrixYear = String((bundle.overview && bundle.overview.latest_month) || '2026').slice(0, 4);

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">Contas &amp; Matriz Histórica</h1>
        <p class="page-subtitle">Gerencie instituições, categorias e acompanhe o histórico mensal por conta.</p>
      </div>
      <div class="header-actions">
        <div class="segmented" id="accounts-mode-toggle">
          <button type="button" class="seg-btn active" data-mode="accounts">Carteira de Contas</button>
          <button type="button" class="seg-btn" data-mode="matrix">Matriz Mensal (Planilha)</button>
        </div>
        <button type="button" class="btn btn-primary" id="btn-new-account-page">+ Nova Conta</button>
      </div>
    </div>

    <section class="card" id="accounts-body"></section>
  `;

  async function renderBody() {
    const body = container.querySelector('#accounts-body');
    if (mode === 'accounts') {
      renderAccountsTable(body);
    } else {
      await renderMatrixTable(body);
    }
  }

  function renderAccountsTable(body) {
    const q = search.trim().toLowerCase();
    const filtered = statsItems.filter((item) => {
      if (!showInactive && !item.is_active) return false;
      if (q && !`${item.label} ${item.category} ${item.institution}`.toLowerCase().includes(q)) return false;
      return true;
    });

    body.innerHTML = `
      <div class="entry-toolbar">
        <div class="entry-filters">
          <input type="search" id="acct-search" value="${escapeHtml(search)}" placeholder="Buscar conta ou instituição..." style="min-width:260px;" />
          <label class="checkbox-row">
            <input type="checkbox" id="acct-show-inactive" ${showInactive ? 'checked' : ''} />
            Mostrar inativas (${statsItems.filter((i) => !i.is_active).length})
          </label>
        </div>
        <span class="muted" style="font-size:12.5px;">Exibindo <strong>${filtered.length}</strong> de ${statsItems.length} contas</span>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Conta</th>
              <th>Categoria</th>
              <th>Status</th>
              <th class="num">Saldo Atual</th>
              <th class="num">Δ Mês</th>
              <th class="num">Δ 12M</th>
              <th class="num">Máxima</th>
              <th>Tendência (18M)</th>
              <th class="num">Ações</th>
            </tr>
          </thead>
          <tbody>
            ${filtered
              .map((item) => {
                const diffCls = (item.mom_diff || 0) > 0 ? 'positive' : (item.mom_diff || 0) < 0 ? 'negative' : 'muted';
                const d12Cls = (item.diff_12m || 0) > 0 ? 'positive' : (item.diff_12m || 0) < 0 ? 'negative' : 'muted';
                return `
                  <tr>
                    <td>
                      <strong>${escapeHtml(item.label)}</strong>
                      <div class="muted" style="font-size:11.5px;">${item.first_seen_month ? `Desde ${formatMonth(item.first_seen_month)}` : 'Sem lançamentos'}</div>
                    </td>
                    <td><span class="badge">${escapeHtml(item.category)}</span></td>
                    <td>
                      <span class="badge ${item.is_active ? 'badge-active' : 'badge-inactive'}">
                        ${item.is_active ? 'Ativa' : 'Inativa'}
                      </span>
                    </td>
                    <td class="num ${item.current_balance < 0 ? 'negative' : ''}"><strong>${formatBRL(item.current_balance)}</strong></td>
                    <td class="num ${diffCls}">
                      ${item.mom_diff !== null && Math.abs(item.mom_diff) >= 0.01 ? formatBRL(item.mom_diff, { signed: true }) : '—'}
                      ${item.mom_pct !== null && Math.abs(item.mom_diff || 0) >= 0.01 ? `<div style="font-size:11px;">${formatPct(item.mom_pct)}</div>` : ''}
                    </td>
                    <td class="num ${d12Cls}">${item.diff_12m !== null ? formatBRL(item.diff_12m, { signed: true, compact: true }) : '—'}</td>
                    <td class="num muted">
                      ${item.peak_balance !== null ? formatBRL(item.peak_balance, { compact: true }) : '—'}
                      ${item.peak_month ? `<div style="font-size:11px;">${formatMonth(item.peak_month)}</div>` : ''}
                    </td>
                    <td>${sparklineSvg(item.sparkline, item.is_liability)}</td>
                    <td class="num">
                      <button type="button" class="btn btn-ghost btn-sm" data-edit-acct="${escapeHtml(item.id)}">Editar</button>
                      <button type="button" class="btn btn-ghost btn-sm" data-toggle-acct="${escapeHtml(item.id)}">
                        ${item.is_active ? 'Arquivar' : 'Ativar'}
                      </button>
                    </td>
                  </tr>
                `;
              })
              .join('')}
          </tbody>
        </table>
      </div>
    `;

    body.querySelector('#acct-search').addEventListener('input', (e) => {
      search = e.target.value;
      renderAccountsTable(body);
    });
    body.querySelector('#acct-show-inactive').addEventListener('change', (e) => {
      showInactive = e.target.checked;
      renderAccountsTable(body);
    });
    body.querySelectorAll('[data-edit-acct]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const acct = accountsMap[btn.dataset.editAcct];
        openAccountModal(acct, async () => {
          await refreshAll();
          renderAccountsView(container, ctx);
        });
      });
    });
    body.querySelectorAll('[data-toggle-acct]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const id = btn.dataset.toggleAcct;
        const acct = accountsMap[id];
        if (!acct) return;
        try {
          await api.updateAccount(id, { is_active: !acct.is_active });
          toast(`Conta "${acct.label}" ${acct.is_active ? 'arquivada' : 'reativada'}.`, 'success');
          await refreshAll();
          renderAccountsView(container, ctx);
        } catch (err) {
          toast(err.message || 'Erro ao atualizar conta.', 'error');
        }
      });
    });
  }

  async function renderMatrixTable(body) {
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
          ${years
            .map((y) => `<button type="button" class="seg-btn ${y === matrixYear ? 'active' : ''}" data-yr="${y}">${y}</button>`)
            .join('')}
        </div>
        <span class="muted" style="font-size:12px;">Clique em qualquer mês no cabeçalho para editar os saldos daquele mês</span>
      </div>

      <div class="table-scroll">
        <table class="data-table matrix-table">
          <thead>
            <tr>
              <th class="sticky-col">Conta</th>
              ${yearSnaps
                .map(
                  (s) =>
                    `<th class="num"><button type="button" class="btn btn-ghost btn-sm" data-open-month="${s.month}" style="padding:2px 6px;">${formatMonth(s.month)}</button></th>`
                )
                .join('')}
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
        renderMatrixTable(body);
      });
    });
    body.querySelectorAll('[data-open-month]').forEach((btn) => {
      btn.addEventListener('click', () => navigate('entry', { month: btn.dataset.openMonth }));
    });
  }

  container.querySelectorAll('#accounts-mode-toggle .seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      container.querySelectorAll('#accounts-mode-toggle .seg-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      mode = btn.dataset.mode;
      renderBody();
    });
  });

  container.querySelector('#btn-new-account-page').addEventListener('click', () => {
    openAccountModal(null, async () => {
      await refreshAll();
      renderAccountsView(container, ctx);
    });
  });

  await renderBody();
}
