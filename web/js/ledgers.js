import { api } from "./api.js";
import { escapeHtml, formatTime, toast } from "./ui.js";

export function ledgerListHtml(ledgers) {
  if (ledgers.length === 0) return `<p class="muted">No ledgers yet.</p>`;
  return `<ul class="admin-ledgers">${ledgers
    .map((ledger) => {
      const people = ledger.people.length
        ? ledger.people
            .map((name) => `<span class="badge">${escapeHtml(name)}</span>`)
            .join(" ")
        : `<span class="muted small">No people added yet</span>`;
      const currencies = ledger.currencies.length
        ? ledger.currencies.join(", ")
        : "all currencies";
      return `<li class="admin-ledger ledger-row">
        <div class="ledger-main">
          <div class="tx-head">
            <a class="admin-ledger-link" href="/#/l/${encodeURIComponent(ledger.id)}">
              <strong>${escapeHtml(ledger.name || "(unnamed ledger)")}</strong>
            </a>
            <span class="small muted">${ledger.locked ? "🔒 password protected" : "open"}</span>
          </div>
          <div class="small muted">
            id: <code>${escapeHtml(ledger.id)}</code> ·
            created ${escapeHtml(formatTime(ledger.created_at))} ·
            currencies: ${escapeHtml(currencies)}
          </div>
          <div class="admin-people">
            <span class="muted small">People:</span> ${people}
          </div>
        </div>
        <div class="ledger-actions">
          <button class="btn small" type="button" data-clear-password="${escapeHtml(ledger.id)}" ${ledger.locked ? "" : "disabled"}>Clear password</button>
          <button class="btn small danger" type="button" data-delete-ledger="${escapeHtml(ledger.id)}">Delete</button>
        </div>
      </li>`;
    })
    .join("")}</ul>`;
}

async function runAction(button, state, action) {
  button.disabled = true;
  try {
    await action();
  } catch (err) {
    if (err.status === 401) return state.handleUnauthorized?.();
    toast(err.message, "error");
    button.disabled = false;
  }
}

export function wireLedgerListActions(root, ledgers, onChanged, state) {
  const byId = new Map(ledgers.map((ledger) => [ledger.id, ledger]));

  root.querySelectorAll("[data-clear-password]").forEach((button) => {
    button.addEventListener("click", async () => {
      const ledger = byId.get(button.dataset.clearPassword);
      if (!ledger || !confirm(`Clear password protection on "${ledger.name}"?`)) return;
      await runAction(button, state, async () => {
        await api.clearLedgerPassword(ledger.id);
        toast("Password cleared");
        await onChanged();
      });
    });
  });

  root.querySelectorAll("[data-delete-ledger]").forEach((button) => {
    button.addEventListener("click", async () => {
      const ledger = byId.get(button.dataset.deleteLedger);
      if (
        !ledger ||
        !confirm(
          `Delete "${ledger.name}" and all of its transactions? This cannot be undone.`
        )
      ) {
        return;
      }
      await runAction(button, state, async () => {
        await api.deleteLedger(ledger.id);
        toast("Ledger deleted");
        await onChanged();
      });
    });
  });
}

export async function renderLedgers(root, state) {
  root.innerHTML = `<div class="loading">Loading ledgers…</div>`;

  let ledgers;
  try {
    ledgers = await api.ledgers();
  } catch (err) {
    if (err.status === 401) return state.handleUnauthorized?.();
    root.innerHTML = `
      <section class="centered-card paper-card">
        <p><a class="back" href="#/">← Home</a></p>
        <h1 class="hand-title">My ledgers</h1>
        <div class="error-box">${escapeHtml(err.message)}</div>
      </section>`;
    return;
  }

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← Home</a>
          <div class="header-actions">
            <button class="btn small" id="ledgers-refresh" type="button">Refresh</button>
          </div>
        </div>
        <h1 class="hand-title">My ledgers</h1>
        <p class="muted">${ledgers.length} ledger${ledgers.length === 1 ? "" : "s"} created by you</p>
      </header>
      <section class="sheet-section">${ledgerListHtml(ledgers)}</section>
    </div>`;

  const refresh = () => renderLedgers(root, state);
  root.querySelector("#ledgers-refresh").addEventListener("click", refresh);
  wireLedgerListActions(root, ledgers, refresh, state);
}
