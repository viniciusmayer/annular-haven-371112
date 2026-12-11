/**
 * Lançamento Mensal (Monthly Balance Entry) — Direct replacement for spreadsheet editing.
 * Features:
 *  - Month picker + "+ Novo Mês" with automatic carry-forward from previous month
 *  - Inline math expression evaluation (e.g. "=1500+320,50")
 *  - Live total, live delta vs previous month, per-account diff
 *  - Save triggers backend AnalyticsEngine automatically
 */

import { api } from '../api.js';
import {
  escapeHtml,
  formatBRL,
  formatMonth,
  formatPct,
  nextMonth,
  parseMoneyExpression,
} from '../format.js';

export async function renderEntryView(container, ctx) {
  const { bundle, accountsData, refreshAll, toast, openAccountModal, params = {} } = ctx;
  const accounts = accountsData.items || [];
  const categories = accountsData.categories || [];
  const monthlySeries = (bundle.monthly_series && bundle.monthly_series.items) || [];
  const existingMonths = monthlySeries.map((m) => m.month).reverse();
  const latestMonth = existingMonths[0] || '';

  let selectedMonth = params.month || (params.newMonth ? nextMonth(latestMonth) : latestMonth || nextMonth(''));
  let showInactive = false;
  let searchQuery = '';
  let filterCategory = 'ALL';

  let snapshotExists = false;
  let currentEntries = {};
  let prevEntries = {};
  let prevMonthLabel = null;
  let monthNotes = '';

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">Lançamento Mensal</h1>
        <p class="page-subtitle">Atualize os saldos das contas. Aceita expressões como <code>1500+320,50</code> — ao salvar, todas as análises são recalculadas automaticamente.</p>
      </div>
      <div class="header-actions">
        <input type="month" id="entry-month-picker" value="${escapeHtml(selectedMonth)}" aria-label="Selecionar mês" />
        <button type="button" class="btn btn-secondary" id="btn-entry-next-month">+ Próximo Mês</button>
        <button type="button" class="btn btn-secondary" id="btn-entry-copy-prev" title="Copiar todos os saldos do mês anterior">Copiar Mês Anterior</button>
        <button type="button" class="btn btn-secondary" id="btn-entry-add-account">+ Nova Conta</button>
      </div>
    </div>

    <div class="entry-summary-bar" id="entry-summary-bar">
      <div class="entry-kpis">
        <div class="entry-kpi">
          <small id="entry-status-badge">Mês selecionado</small>
          <strong class="tabular" id="entry-total-live">R$ 0,00</strong>
        </div>
        <div class="entry-kpi">
          <small id="entry-prev-label">vs Mês Anterior</small>
          <strong class="tabular" id="entry-delta-live">—</strong>
        </div>
        <div class="entry-kpi">
          <small>Contas lançadas</small>
          <strong class="tabular" id="entry-count-live">0</strong>
        </div>
      </div>

      <div class="header-actions">
        <button type="button" class="btn btn-danger btn-sm hidden" id="btn-entry-delete">Excluir Mês</button>
        <button type="button" class="btn btn-primary" id="btn-entry-save">
          Salvar Mês e Recalcular Análises
        </button>
      </div>
    </div>

    <section class="card">
      <div class="entry-toolbar">
        <div class="entry-filters">
          <input type="search" id="entry-search" placeholder="Filtrar conta ou instituição..." style="min-width:230px;" />
          <select id="entry-category-filter" aria-label="Filtrar categoria">
            <option value="ALL">Todas as categorias</option>
            ${categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('')}
          </select>
          <label class="checkbox-row">
            <input type="checkbox" id="entry-show-inactive" />
            Mostrar contas inativas
          </label>
        </div>
        <div class="muted" style="font-size:12px;">
          Histórico rápido:
          <select id="entry-quick-jump" aria-label="Ir para mês já lançado" style="margin-left:6px; padding:5px 8px;">
            <option value="">Selecionar mês lançado...</option>
            ${existingMonths
              .map((m) => `<option value="${m}" ${m === selectedMonth ? 'selected' : ''}>${formatMonth(m)}</option>`)
              .join('')}
          </select>
        </div>
      </div>

      <div id="entry-rows-container">
        <div class="loading-state"><div class="spinner"></div><p>Carregando saldos...</p></div>
      </div>

      <div style="margin-top:20px; padding-top:16px; border-top:1px solid var(--border-subtle);">
        <label class="field-label" for="entry-notes">Observações do Mês (opcional)</label>
        <input type="text" id="entry-notes" style="width:100%;" placeholder="Ex: Resgate parcial de previdência, pagamento de parcela, etc." />
      </div>
    </section>
  `;

  async function loadMonth(month) {
    selectedMonth = month;
    container.querySelector('#entry-month-picker').value = month;
    const quickJump = container.querySelector('#entry-quick-jump');
    if (quickJump) quickJump.value = existingMonths.includes(month) ? month : '';

    try {
      const res = await api.getSnapshot(month);
      snapshotExists = Boolean(res.exists);
      prevMonthLabel = res.previous_snapshot ? res.previous_snapshot.month : null;
      prevEntries = (res.previous_snapshot && res.previous_snapshot.entries) || {};

      if (snapshotExists && res.snapshot) {
        currentEntries = { ...(res.snapshot.entries || {}) };
        monthNotes = res.snapshot.notes || '';
      } else {
        // Smart carry-forward: pre-fill active accounts from previous month!
        currentEntries = {};
        for (const acct of accounts) {
          if (acct.is_active && prevEntries[acct.id] !== undefined) {
            currentEntries[acct.id] = prevEntries[acct.id];
          }
        }
        monthNotes = '';
      }

      container.querySelector('#entry-notes').value = monthNotes;
      container.querySelector('#btn-entry-delete').classList.toggle('hidden', !snapshotExists);
      container.querySelector('#entry-status-badge').textContent = snapshotExists
        ? `Editando ${formatMonth(month)}`
        : `Novo lançamento • ${formatMonth(month)} (pré-preenchido)`;
      container.querySelector('#entry-prev-label').textContent = prevMonthLabel
        ? `vs ${formatMonth(prevMonthLabel)}`
        : 'Sem mês anterior';

      renderRows();
      updateSummaryBar();
    } catch (err) {
      toast(err.message || 'Erro ao carregar mês', 'error');
    }
  }

  function updateSummaryBar() {
    let total = 0;
    let prevTotal = 0;
    let count = 0;
    for (const v of Object.values(currentEntries)) {
      if (v !== null && v !== undefined && !Number.isNaN(Number(v))) {
        total += Number(v);
        count += 1;
      }
    }
    for (const v of Object.values(prevEntries)) {
      if (v !== null && v !== undefined && !Number.isNaN(Number(v))) {
        prevTotal += Number(v);
      }
    }

    container.querySelector('#entry-total-live').textContent = formatBRL(total);
    container.querySelector('#entry-count-live').textContent = String(count);

    const deltaEl = container.querySelector('#entry-delta-live');
    if (prevMonthLabel) {
      const diff = total - prevTotal;
      const pct = Math.abs(prevTotal) > 1e-6 ? diff / Math.abs(prevTotal) : null;
      deltaEl.textContent = `${formatBRL(diff, { signed: true })} (${formatPct(pct)})`;
      deltaEl.className = `tabular ${diff >= 0 ? 'positive' : 'negative'}`;
    } else {
      deltaEl.textContent = '—';
      deltaEl.className = 'tabular muted';
    }
  }

  function renderRows() {
    const q = searchQuery.trim().toLowerCase();
    const visible = accounts.filter((a) => {
      const hasVal = currentEntries[a.id] !== undefined && currentEntries[a.id] !== null;
      if (!showInactive && !a.is_active && !hasVal) return false;
      if (filterCategory !== 'ALL' && a.category !== filterCategory) return false;
      if (q && !`${a.institution} ${a.account_type} ${a.category}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const grouped = new Map();
    for (const acct of visible) {
      const cat = acct.category || 'Outros';
      if (!grouped.has(cat)) grouped.set(cat, []);
      grouped.get(cat).push(acct);
    }

    const rowsEl = container.querySelector('#entry-rows-container');
    if (visible.length === 0) {
      rowsEl.innerHTML = '<p class="muted" style="padding:20px; text-align:center;">Nenhuma conta corresponde ao filtro atual.</p>';
      return;
    }

    let html = '';
    for (const [cat, list] of grouped.entries()) {
      const catSum = list.reduce((acc, a) => acc + Number(currentEntries[a.id] ?? 0), 0);
      html += `
        <div class="category-group" data-category="${escapeHtml(cat)}">
          <div class="category-group-header">
            <span>${escapeHtml(cat)} (${list.length})</span>
            <span class="tabular" data-cat-sum="${escapeHtml(cat)}">${formatBRL(catSum)}</span>
          </div>
          ${list
            .map((a) => {
              const val = currentEntries[a.id];
              const prev = prevEntries[a.id];
              const displayVal = val !== undefined && val !== null ? Number(val).toFixed(2).replace('.', ',') : '';
              const diff = val !== undefined && val !== null && prev !== undefined ? Number(val) - Number(prev) : null;
              const diffHtml =
                diff === null || Math.abs(diff) < 0.01
                  ? '<span class="muted">—</span>'
                  : `<span class="${diff >= 0 ? 'positive' : 'negative'}">${formatBRL(diff, { signed: true })}</span>`;
              const isNeg = val !== undefined && val !== null && Number(val) < 0;
              const isChanged = val !== undefined && prev !== undefined && Math.abs(Number(val) - Number(prev)) > 0.009;
              return `
                <div class="entry-row" data-acct-row="${escapeHtml(a.id)}">
                  <div>
                    <div class="entry-account-name">${escapeHtml(a.label)} ${!a.is_active ? '<span class="badge badge-inactive">Inativa</span>' : ''}</div>
                    <div class="entry-account-meta">${escapeHtml(a.institution)}${a.account_type ? ` • ${escapeHtml(a.account_type)}` : ''}</div>
                  </div>
                  <div class="tabular muted" style="text-align:right; font-size:12.5px;">
                    ${prev !== undefined ? `Ant: ${formatBRL(prev)}` : 'Ant: —'}
                  </div>
                  <div>
                    <input type="text"
                      class="entry-input ${isChanged ? 'changed' : ''} ${isNeg ? 'is-negative' : ''}"
                      data-acct-id="${escapeHtml(a.id)}"
                      data-category="${escapeHtml(cat)}"
                      value="${displayVal}"
                      placeholder="0,00"
                      aria-label="Saldo de ${escapeHtml(a.label)}" />
                  </div>
                  <div class="tabular" style="text-align:right; font-size:12.5px;" data-diff-for="${escapeHtml(a.id)}">
                    ${diffHtml}
                  </div>
                </div>
              `;
            })
            .join('')}
        </div>
      `;
    }

    rowsEl.innerHTML = html;

    rowsEl.querySelectorAll('.entry-input').forEach((input) => {
      const acctId = input.dataset.acctId;
      const cat = input.dataset.category;

      const applyValue = (formatBack = false) => {
        const raw = input.value.trim();
        if (!raw) {
          delete currentEntries[acctId];
          input.classList.remove('changed', 'is-negative');
        } else {
          const parsed = parseMoneyExpression(raw);
          if (Number.isNaN(parsed)) {
            input.style.borderColor = '#b42318';
            return;
          }
          input.style.borderColor = '';
          currentEntries[acctId] = parsed;
          if (formatBack) {
            input.value = parsed.toFixed(2).replace('.', ',');
          }
          input.classList.toggle('is-negative', parsed < 0);
          const prev = prevEntries[acctId];
          input.classList.toggle('changed', prev !== undefined && Math.abs(parsed - Number(prev)) > 0.009);
        }

        // Update row diff
        const diffSlot = rowsEl.querySelector(`[data-diff-for="${acctId}"]`);
        const val = currentEntries[acctId];
        const prev = prevEntries[acctId];
        if (diffSlot) {
          if (val !== undefined && prev !== undefined && Math.abs(val - prev) >= 0.01) {
            const d = val - prev;
            diffSlot.innerHTML = `<span class="${d >= 0 ? 'positive' : 'negative'}">${formatBRL(d, { signed: true })}</span>`;
          } else {
            diffSlot.innerHTML = '<span class="muted">—</span>';
          }
        }

        // Update category subtotal
        const catSumEl = rowsEl.querySelector(`[data-cat-sum="${CSS.escape(cat)}"]`);
        if (catSumEl) {
          const sum = accounts
            .filter((a) => (a.category || 'Outros') === cat)
            .reduce((acc, a) => acc + Number(currentEntries[a.id] ?? 0), 0);
          catSumEl.textContent = formatBRL(sum);
        }
        updateSummaryBar();
      };

      input.addEventListener('input', () => applyValue(false));
      input.addEventListener('blur', () => applyValue(true));
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          applyValue(true);
          const allInputs = Array.from(rowsEl.querySelectorAll('.entry-input'));
          const idx = allInputs.indexOf(input);
          if (idx >= 0 && idx + 1 < allInputs.length) {
            allInputs[idx + 1].focus();
            allInputs[idx + 1].select();
          }
        }
      });
    });
  }

  // Event listeners
  container.querySelector('#entry-month-picker').addEventListener('change', (e) => {
    if (e.target.value) loadMonth(e.target.value);
  });

  container.querySelector('#entry-quick-jump').addEventListener('change', (e) => {
    if (e.target.value) loadMonth(e.target.value);
  });

  container.querySelector('#btn-entry-next-month').addEventListener('click', () => {
    loadMonth(nextMonth(latestMonth || selectedMonth));
  });

  container.querySelector('#btn-entry-copy-prev').addEventListener('click', () => {
    if (!prevMonthLabel) {
      toast('Não há mês anterior para copiar.', 'error');
      return;
    }
    currentEntries = { ...prevEntries };
    renderRows();
    updateSummaryBar();
    toast(`Saldos copiados de ${formatMonth(prevMonthLabel)}.`, 'success');
  });

  container.querySelector('#btn-entry-add-account').addEventListener('click', () => {
    openAccountModal(null, async () => {
      await refreshAll();
      renderEntryView(container, { ...ctx, params: { month: selectedMonth } });
    });
  });

  container.querySelector('#entry-search').addEventListener('input', (e) => {
    searchQuery = e.target.value;
    renderRows();
  });

  container.querySelector('#entry-category-filter').addEventListener('change', (e) => {
    filterCategory = e.target.value;
    renderRows();
  });

  container.querySelector('#entry-show-inactive').addEventListener('change', (e) => {
    showInactive = e.target.checked;
    renderRows();
  });

  container.querySelector('#btn-entry-save').addEventListener('click', async () => {
    const btn = container.querySelector('#btn-entry-save');
    btn.disabled = true;
    btn.textContent = 'Salvando e recalculando...';
    try {
      const notes = container.querySelector('#entry-notes').value.trim();
      const res = await api.upsertSnapshot(selectedMonth, {
        month: selectedMonth,
        reference_date: `${selectedMonth}-01`,
        entries: currentEntries,
        notes,
        source: 'manual',
      });
      const ms = res.analytics_run ? res.analytics_run.duration_ms : '—';
      toast(`Saldos de ${formatMonth(selectedMonth)} salvos! Rotina analítica executada em ${ms} ms.`, 'success');
      await refreshAll();
      await loadMonth(selectedMonth);
    } catch (err) {
      toast(err.message || 'Erro ao salvar saldos.', 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Salvar Mês e Recalcular Análises';
    }
  });

  container.querySelector('#btn-entry-delete').addEventListener('click', async () => {
    if (!confirm(`Excluir todos os lançamentos do mês ${formatMonth(selectedMonth)}?`)) return;
    try {
      await api.deleteSnapshot(selectedMonth);
      toast(`Mês ${formatMonth(selectedMonth)} excluído e análises recalculadas.`, 'success');
      await refreshAll();
      await loadMonth(latestMonth);
    } catch (err) {
      toast(err.message || 'Erro ao excluir mês.', 'error');
    }
  });

  await loadMonth(selectedMonth);
}
