import { api } from "./api.js";
import { escapeHtml, formatTime, toast } from "./ui.js";
import { t } from "./i18n.js";

export function ledgerListHtml(ledgers, { recent = false } = {}) {
  if (ledgers.length === 0) return `<p class="muted">${t("ledgers.none")}</p>`;
  return `<ul class="admin-ledgers">${ledgers
    .map((ledger) => {
      const people = ledger.people?.length
        ? ledger.people
            .map((name) => `<span class="badge">${escapeHtml(name)}</span>`)
            .join(" ")
        : ledger.people
          ? `<span class="muted small">${t("ledgers.noPeople")}</span>`
          : "";
      const currencies = ledger.currencies?.length
        ? ledger.currencies.join(", ")
        : ledger.currencies
          ? t("common.allCurrencies")
          : null;
      const meta = [`id: <code>${escapeHtml(ledger.id)}</code>`];
      if (ledger.created_at) {
        meta.push(`${t("ledgers.created")} ${escapeHtml(formatTime(ledger.created_at))}`);
      }
      if (currencies) meta.push(`${t("ledgers.currencies")}: ${escapeHtml(currencies)}`);
      const actions = recent
        ? `<button class="btn small recent-remove" type="button" data-remove-recent="${escapeHtml(ledger.id)}" title="${t("landing.removeRecent")}" aria-label="${t("landing.removeRecent")}">×</button>`
        : `<button class="btn small" type="button" data-clear-password="${escapeHtml(ledger.id)}" ${ledger.locked ? "" : "disabled"}>${t("ledgers.clearPassword")}</button>
           <button class="btn small danger" type="button" data-delete-ledger="${escapeHtml(ledger.id)}">${t("ledgers.delete")}</button>`;
      return `<li class="admin-ledger ledger-row${recent ? " recent-row" : ""}">
        <div class="ledger-main">
          <div class="tx-head">
            <a class="admin-ledger-link" href="/#/l/${encodeURIComponent(ledger.id)}">
              <strong>${escapeHtml(ledger.name || t("ledgers.unnamed"))}</strong>
            </a>
            ${ledger.locked ? `<span class="small muted">${t("ledgers.passwordProtected")}</span>` : ""}
          </div>
          <div class="small muted">${meta.join(" · ")}</div>
          ${people ? `<div class="admin-people"><span class="muted small">${t("ledger.people")}</span> ${people}</div>` : ""}
        </div>
        <div class="ledger-actions">${actions}</div>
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
      if (!ledger || !confirm(t("ledgers.confirmClear", { name: ledger.name }))) return;
      await runAction(button, state, async () => {
        await api.clearLedgerPassword(ledger.id);
        toast(t("ledgers.passwordCleared"));
        await onChanged();
      });
    });
  });

  root.querySelectorAll("[data-delete-ledger]").forEach((button) => {
    button.addEventListener("click", async () => {
      const ledger = byId.get(button.dataset.deleteLedger);
      if (!ledger || !confirm(t("ledgers.confirmDelete", { name: ledger.name }))) return;
      await runAction(button, state, async () => {
        await api.deleteLedger(ledger.id);
        toast(t("ledgers.deleted"));
        await onChanged();
      });
    });
  });
}

export async function renderLedgers(root, state) {
  root.innerHTML = `<div class="loading">${t("common.loadingLedgers")}</div>`;

  let ledgers;
  try {
    ledgers = await api.ledgers();
  } catch (err) {
    if (err.status === 401) return state.handleUnauthorized?.();
    root.innerHTML = `
      <section class="centered-card paper-card">
        <p><a class="back" href="#/">← ${t("common.home")}</a></p>
        <h1 class="hand-title">${t("ledgers.title")}</h1>
        <div class="error-box">${escapeHtml(err.message)}</div>
      </section>`;
    return;
  }

  const countText = t(
    ledgers.length === 1 ? "ledgers.countByYouOne" : "ledgers.countByYouMany",
    { count: ledgers.length }
  );

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← ${t("common.home")}</a>
          <div class="header-actions">
            <button class="btn small" id="ledgers-refresh" type="button">${t("common.refresh")}</button>
          </div>
        </div>
        <h1 class="hand-title">${t("ledgers.title")}</h1>
        <p class="muted">${countText}</p>
      </header>
      <section class="sheet-section">${ledgerListHtml(ledgers)}</section>
    </div>`;

  const refresh = () => renderLedgers(root, state);
  root.querySelector("#ledgers-refresh").addEventListener("click", refresh);
  wireLedgerListActions(root, ledgers, refresh, state);
}
