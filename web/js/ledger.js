import { api } from "./api.js";
import { t } from "./i18n.js";
import { rememberLedger } from "./recent.js";
import {
  escapeHtml,
  formatMoney,
  formatTime,
  renderCurrencyOptions,
  selectedCurrencies,
  toast,
  wireCurrencyFilter,
} from "./ui.js";

const TABS = [
  { key: "settlements", labelKey: "ledger.tabSettlements" },
  { key: "expenses", labelKey: "ledger.tabExpenses" },
  { key: "people", labelKey: "ledger.tabPeople" },
  { key: "convert", labelKey: "ledger.tabConvert" },
  { key: "settings", labelKey: "ledger.tabSettings" },
];

export async function renderLedger(root, ledgerId, activeTab = "settlements") {
  if (!TABS.some((tab) => tab.key === activeTab)) activeTab = "settlements";
  root.innerHTML = `<div class="loading">${t("ledger.opening")}</div>`;

  let data;
  try {
    data = await api.getLedger(ledgerId);
  } catch (err) {
    renderError(root, err.message);
    return;
  }

  rememberLedger(data);
  if (data.locked) {
    renderUnlock(root, data);
    return;
  }

  let currencyList = [];
  try {
    currencyList = await api.currencies();
  } catch {
    // Settings still works with the ledger's current currencies.
  }
  renderLedgerView(root, data, currencyList, activeTab);
}

function renderError(root, message) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← ${t("common.ledgersBack")}</a></p>
      <h1 class="hand-title">${t("ledger.notFound")}</h1>
      <div class="error-box">${escapeHtml(message)}</div>
    </section>`;
}

function renderUnlock(root, data) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← ${t("common.ledgersBack")}</a></p>
      <h1 class="hand-title">${escapeHtml(data.name)}</h1>
      <p class="muted">${t("ledger.protected", { id: `<code>${escapeHtml(data.id)}</code>` })}</p>
      <form id="unlock-form" autocomplete="off">
        <label>${t("auth.password")}
          <input type="text" class="secret-input" name="ledger_secret" required autofocus autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other">
        </label>
        <button class="btn primary" type="submit">${t("ledger.unlock")}</button>
      </form>
    </section>`;

  document.getElementById("unlock-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.unlockLedger(data.id, form.elements["ledger_secret"].value);
      await renderLedger(root, data.id);
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

function personLabel(person) {
  return person.kind === "joint" ? `${person.name} (${t("ledger.joint")})` : person.name;
}

function peopleSectionHtml(data, peopleById, individuals) {
  const peopleHtml =
    data.people.length === 0
      ? `<li class="muted">${t("ledger.peopleEmpty")}</li>`
      : data.people
          .map((person) => {
            let extra = "";
            if (person.kind === "joint") {
              const split = (person.members || [])
                .map((member) => {
                  const name = peopleById.get(member.person_id)?.name || "?";
                  return `${escapeHtml(name)} ${escapeHtml(member.weight)}`;
                })
                .join(" : ");
              extra = `<span class="badge">${t("ledger.joint")}</span> <span class="muted">${split}</span>`;
            }
            return `<li>
              <strong>${escapeHtml(person.name)}</strong>
              ${extra}
              <span class="person-actions">
                ${
                  person.kind === "joint"
                    ? `<button class="btn small" type="button" data-edit-joint="${escapeHtml(person.id)}">${t("ledger.edit")}</button>`
                    : ""
                }
                <button class="btn small danger" data-delete-person="${escapeHtml(person.id)}" data-person-name="${escapeHtml(person.name)}">${t("ledger.remove")}</button>
              </span>
            </li>`;
          })
          .join("");

  const jointRows =
    individuals.length >= 2
      ? individuals
          .map(
            (person) => `<label class="joint-row">
              <input type="checkbox" value="${escapeHtml(person.id)}">
              <span>${escapeHtml(person.name)}</span>
              <input type="number" class="weight-input" value="1" min="0.0001" step="any" aria-label="${escapeHtml(t("ledger.weightFor", { name: person.name }))}">
            </label>`
          )
          .join("")
      : `<p class="muted">${t("ledger.jointNeedTwo")}</p>`;

  return `
    <section class="sheet-section">
      <h2>${t("ledger.tabPeople")}</h2>
      <p class="muted">${t("ledger.peopleExplain")}</p>
      <ul class="people-list">${peopleHtml}</ul>
      <div class="two-col">
        <form id="add-person-form" class="note-box" autocomplete="off">
          <h3>${t("ledger.addPerson")}</h3>
          <label>${t("ledger.name")}
            <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("ledger.personPlaceholder")}">
          </label>
          <button class="btn primary" type="submit">${t("ledger.addPerson")}</button>
        </form>

        <form id="add-joint-form" class="note-box" autocomplete="off">
          <h3>${t("ledger.addJoint")}</h3>
          <label>${t("ledger.name")}
            <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("ledger.jointPlaceholder")}">
          </label>
          <p class="muted small">${t("ledger.jointHint")}</p>
          <div class="joint-members">${jointRows}</div>
          <button class="btn" type="submit" ${individuals.length < 2 ? "disabled" : ""}>${t("ledger.addJoint")}</button>
        </form>
      </div>
    </section>`;
}

function expenseFormHtml(data, effectiveCurrencies, tx = null) {
  const currencyCodes = [...effectiveCurrencies];
  if (tx && !currencyCodes.includes(tx.currency)) currencyCodes.unshift(tx.currency);
  const currencyOptions = currencyCodes
    .map(
      (code) =>
        `<option value="${escapeHtml(code)}" ${code === tx?.currency ? "selected" : ""}>${escapeHtml(code)}</option>`
    )
    .join("");
  const paidByOptions = data.people
    .map(
      (person) =>
        `<option value="${escapeHtml(person.id)}" ${person.id === tx?.paid_by ? "selected" : ""}>${escapeHtml(personLabel(person))}</option>`
    )
    .join("");
  const shareRows = data.people
    .map((person) => {
      const share = tx?.shares?.find((item) => item.person_id === person.id);
      return `<div class="share-row">
        <input type="checkbox" id="split-${escapeHtml(person.id)}" value="${escapeHtml(person.id)}" ${share ? "checked" : ""}>
        <label for="split-${escapeHtml(person.id)}" style="margin:0;color:var(--ink)">${escapeHtml(personLabel(person))}</label>
        <input type="number" class="share-input" value="${share ? escapeHtml(share.weight) : 1}" min="0.0001" step="any" aria-label="${escapeHtml(t("ledger.shareWeightFor", { name: personLabel(person) }))}">
      </div>`;
    })
    .join("");

  return `
    <form id="expense-form" autocomplete="off">
      <div class="grid">
        <label>${t("ledger.description")}
          <input type="text" name="description" required maxlength="200" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("ledger.descriptionPlaceholder")}" value="${escapeHtml(tx?.description || "")}">
        </label>
        <label>${t("ledger.amount")}
          <input type="number" name="amount" required min="0.0001" step="any" autocomplete="off" placeholder="0.00" value="${escapeHtml(tx?.amount ?? "")}">
        </label>
        <label>${t("ledger.currency")}
          <select name="currency">${currencyOptions}</select>
        </label>
        <label>${t("ledger.paidBy")}
          <select name="paid_by">${paidByOptions}</select>
        </label>
        <label>${t("ledger.dateOptional")}
          <input type="date" name="date" value="${escapeHtml(tx?.date || "")}">
        </label>
        <label>${t("ledger.notesOptional")}
          <textarea name="notes" rows="2" maxlength="1000" placeholder="${t("ledger.notesOptional")}">${escapeHtml(tx?.notes || "")}</textarea>
        </label>
      </div>
      <fieldset>
        <legend>${t("ledger.splitBetween")} <span class="muted">${t("ledger.optionalWeights")}</span></legend>
        <div class="shares-grid">${shareRows}</div>
      </fieldset>
      <div class="modal-actions">
        ${
          tx
            ? `<button class="btn danger" id="delete-expense" type="button">${t("ledgers.delete")}</button>`
            : ""
        }
        <button class="btn primary" type="submit">${t(tx ? "ledger.saveChanges" : "ledger.addExpense")}</button>
      </div>
    </form>`;
}

function settlementSectionHtml(data) {
  const activeCurrencies = data.settlement.currencies.filter(
    (entry) =>
      entry.transfers.length > 0 ||
      entry.balances.some((balance) => Math.abs(balance.amount) >= 0.005)
  );

  if (activeCurrencies.length === 0) {
    return `<section class="sheet-section">
      <h2>${t("ledger.settlement")}</h2>
      <p class="muted">${t("ledger.allSettled")}</p>
    </section>`;
  }

  const blocks = activeCurrencies
    .map((entry) => {
      const balances = entry.balances
        .filter((balance) => Math.abs(balance.amount) >= 0.005)
        .map(
          (balance) => `<li>
            <span>${escapeHtml(balance.name)}</span>
            <span class="amount ${balance.amount > 0 ? "pos" : "neg"}">
              ${balance.amount > 0 ? "+" : ""}${escapeHtml(formatMoney(balance.amount, entry.currency))}
            </span>
          </li>`
        )
        .join("");
      const transfers = entry.transfers
        .map(
          (transfer) => `<li>
            ${escapeHtml(transfer.from_name)} ${t("ledger.pays")} ${escapeHtml(transfer.to_name)}
            <strong>${escapeHtml(formatMoney(transfer.amount, entry.currency))}</strong>
          </li>`
        )
        .join("");

      return `<div class="balance-currency">
        <h3>${escapeHtml(entry.currency)}</h3>
        <ul class="balance-list">${balances}</ul>
        ${
          transfers
            ? `<p class="small"><strong>${t("ledger.suggested")}</strong></p><ul class="transfer-list">${transfers}</ul>`
            : ""
        }
      </div>`;
    })
    .join("");

  return `
    <section class="sheet-section">
      <h2>${t("ledger.settlement")}</h2>
      <p class="muted">${t("ledger.netBalances")}</p>
      ${blocks}
    </section>`;
}

function transactionHtml(tx, nameOf) {
  if (tx.type === "expense") {
    const shares = (tx.shares || [])
      .map((share) => `${escapeHtml(nameOf(share.person_id))} ×${escapeHtml(share.weight)}`)
      .join(", ");
    return `<li class="tx tx-editable" data-edit-expense="${escapeHtml(tx.id)}" tabindex="0" role="button" title="${t("ledger.clickToEdit")}" aria-label="${escapeHtml(t("ledger.editExpenseAria", { description: tx.description }))}">
      <div class="tx-head">
        <strong>${escapeHtml(tx.description)}</strong>
        <span>${escapeHtml(formatMoney(tx.amount, tx.currency))}</span>
      </div>
      <div class="muted small">
        ${escapeHtml(tx.date || formatTime(tx.created_at))} ·
        ${t("ledger.paidBy")} ${escapeHtml(nameOf(tx.paid_by))} ·
        ${t("ledger.for")} ${shares}
      </div>
      ${tx.notes ? `<div class="muted small tx-notes">${escapeHtml(tx.notes)}</div>` : ""}
    </li>`;
  }

  if (tx.type === "conversion") {
    const rates = Object.entries(tx.rates)
      .map(
        ([code, rate]) =>
          `1 ${escapeHtml(code)} = ${escapeHtml(rate)} ${escapeHtml(tx.to_currency)}`
      )
      .join(", ");
    return `<li class="tx conversion">
      <div class="tx-head">
        <strong>${escapeHtml(tx.description || t("ledger.currencyConversion"))}</strong>
        <span class="badge">${t("ledger.conversion")}</span>
      </div>
      <div class="muted small">
        ${escapeHtml(tx.date || formatTime(tx.created_at))} ·
        ${escapeHtml(t("ledger.convertedTo", { currency: tx.to_currency }))} ·
        ${rates}
      </div>
      ${tx.people.length ? `<div class="muted small">${t("ledger.tabPeople")}: ${tx.people.map((personId) => escapeHtml(nameOf(personId))).join(", ")}</div>` : ""}
      ${tx.notes ? `<div class="muted small tx-notes">${escapeHtml(tx.notes)}</div>` : ""}
    </li>`;
  }

  return `<li class="tx"><span class="muted small">${escapeHtml(JSON.stringify(tx))}</span></li>`;
}

function transactionsSectionHtml(data, nameOf) {
  const transactions = data.transactions;
  if (transactions.length === 0) {
    return `<section class="sheet-section">
      <h2>${t("ledger.expenses")}</h2>
      <p class="muted">${t("ledger.noExpenses")}</p>
    </section>`;
  }
  const items = [...transactions].reverse().map((tx) => transactionHtml(tx, nameOf)).join("");
  return `<section class="sheet-section">
    <h2>${t("ledger.expenses")}</h2>
    <ul class="tx-list">${items}</ul>
  </section>`;
}

function conversionSectionHtml(data, effectiveCurrencies) {
  const options = effectiveCurrencies
    .map((code) => `<option value="${escapeHtml(code)}">${escapeHtml(code)}</option>`)
    .join("");
  const seenCurrencies = [];
  for (const tx of data.transactions) {
    const code = tx.type === "expense" ? tx.currency : tx.type === "conversion" ? tx.to_currency : null;
    if (code && !seenCurrencies.includes(code)) seenCurrencies.push(code);
  }
  const people = data.people.filter((person) => person.kind === "person");
  const peopleOptions = (attr) =>
    people
      .map(
        (person) => `<label class="check-row">
          <input type="checkbox" ${attr} value="${escapeHtml(person.id)}">
          <span>${escapeHtml(person.name)}</span>
        </label>`
      )
      .join("");
  const currencyOptions = seenCurrencies
    .map(
      (code) => `<label class="check-row">
        <input type="checkbox" data-source-currency value="${escapeHtml(code)}">
        <span class="code">${escapeHtml(code)}</span>
      </label>`
    )
    .join("");

  return `<section class="sheet-section">
    <h2>${t("ledger.convertBalances")}</h2>
    <p class="muted">${t("ledger.convertDescription")}</p>
    <form id="convert-form" class="note-box" autocomplete="off">
      <div class="grid">
        <label>${t("ledger.newCurrency")}
          <select name="to_currency">${options}</select>
        </label>
        <label>${t("ledger.descriptionOptional")}
          <input type="text" name="description" maxlength="200" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("ledger.settlePlaceholder")}">
        </label>
        <label>${t("ledger.dateOptional")}
          <input type="date" name="date">
        </label>
        <label>${t("ledger.notesOptional")}
          <textarea name="notes" rows="2" maxlength="1000" placeholder="${t("ledger.notesOptional")}"></textarea>
        </label>
      </div>
      <details class="advanced-box">
        <summary>${t("ledger.advanced")}</summary>
        <div class="advanced-grid">
          <fieldset>
            <legend>${t("ledger.sourceCurrencies")}</legend>
            <p class="muted small">${t("ledger.sourceCurrenciesHint")}</p>
            <div class="check-list compact">${currencyOptions}</div>
          </fieldset>
          <fieldset>
            <legend>${t("ledger.fromPeople")}</legend>
            <div class="check-list compact">${peopleOptions("data-convert-person")}</div>
          </fieldset>
          <fieldset>
            <legend>${t("ledger.toPeople")}</legend>
            <div class="check-list compact">${peopleOptions("data-convert-person")}</div>
          </fieldset>
        </div>
        <p class="muted small">${t("ledger.peopleScopeHint")}</p>
      </details>
      <button class="btn" type="submit">${t("ledger.convertBalances")}</button>
    </form>
  </section>`;
}

function settingsSectionHtml(data) {
  const currencyCount = data.currencies.length
    ? t("ledger.selectedCount", { count: data.currencies.length })
    : t("common.allCurrencies");
  return `<section class="sheet-section">
    <h2>${t("ledger.tabSettings")}</h2>
    <form id="config-form" class="note-box" autocomplete="off">
      <label>${t("ledger.ledgerName")}
        <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" value="${escapeHtml(data.name)}">
      </label>
      <fieldset>
        <legend>${t("ledger.allowedCurrencies")} <span class="muted">(${currencyCount})</span></legend>
        <p class="muted small">${t("ledger.uncheckAll")}</p>
        <input type="search" id="settings-currency-filter" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("ledger.filterCurrencies")}" aria-label="${t("ledger.filterCurrenciesAria")}">
        <div id="settings-currencies" class="check-list"></div>
      </fieldset>
      <fieldset>
        <legend>${t("ledger.passwordProtection")} <span class="muted">(${t(data.has_password ? "ledger.on" : "ledger.off")})</span></legend>
        <label>${t("ledger.setPassword")}
          <input type="text" class="secret-input" name="ledger_secret_new" minlength="4" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" placeholder="${t("ledger.leaveBlankKeep")}">
        </label>
        <label style="display:flex;align-items:center;gap:.5rem;color:var(--ink)">
          <input type="checkbox" name="remove_password" ${data.has_password ? "" : "disabled"}>
          ${t("ledger.removePassword")}
        </label>
      </fieldset>
      <button class="btn primary" type="submit">${t("ledger.saveSettings")}</button>
    </form>
    <div class="note-box danger-zone">
      <h3>${t("ledger.deleteLedger")}</h3>
      <p class="muted small">${t("ledger.deleteWarning")}</p>
      <button class="btn danger" id="delete-ledger" type="button">${t("ledger.deleteLedger")}</button>
    </div>
  </section>`;
}

function tabContentHtml(tab, data, peopleById, individuals, nameOf, effectiveCurrencies) {
  if (tab === "expenses") {
    return transactionsSectionHtml(data, nameOf);
  }
  if (tab === "people") {
    return peopleSectionHtml(data, peopleById, individuals);
  }
  if (tab === "convert") {
    return conversionSectionHtml(data, effectiveCurrencies);
  }
  if (tab === "settings") {
    return settingsSectionHtml(data);
  }
  return settlementSectionHtml(data);
}

function renderLedgerView(root, data, currencyList, activeTab) {
  const peopleById = new Map(data.people.map((person) => [person.id, person]));
  const individuals = data.people.filter((person) => person.kind === "person");
  const nameOf = (id) => peopleById.get(id)?.name || "Unknown";

  const allCurrencies = [...currencyList];
  for (const code of data.currencies) {
    if (!allCurrencies.includes(code)) allCurrencies.push(code);
  }
  const effectiveCurrencies = data.currencies.length ? data.currencies : allCurrencies;

  const tabsHtml = TABS.map(
    (tab) =>
      `<button class="tab ${tab.key === activeTab ? "active" : ""}" type="button" data-tab="${tab.key}">${t(tab.labelKey)}</button>`
  ).join("");

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← ${t("common.ledgersBack")}</a>
          <div class="header-actions">
            <button class="btn small primary" id="share-ledger" type="button" title="${t("ledger.share")}" aria-label="${t("ledger.share")}"><svg class="share-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.6" y1="13.5" x2="15.4" y2="17.5"/><line x1="15.4" y1="6.5" x2="8.6" y2="10.5"/></svg><span class="btn-label">${t("ledger.share")}</span></button>
            ${data.has_password ? `<button class="btn small" id="lock-ledger" type="button" title="${t("ledger.lock")}" aria-label="${t("ledger.lock")}"><span aria-hidden="true">🔒</span><span class="btn-label">${t("ledger.lock")}</span></button>` : ""}
          </div>
        </div>
        <h1 class="hand-title">${escapeHtml(data.name)}</h1>
        <div class="ledger-id">
          ${t("ledger.ledgerId")} <code>${escapeHtml(data.id)}</code>
          <button class="link-btn" id="copy-id" type="button">${t("ledger.copy")}</button>
        </div>
        <nav class="tabs" aria-label="Ledger sections">${tabsHtml}</nav>
      </header>
      <div class="notebook-body">
        ${tabContentHtml(activeTab, data, peopleById, individuals, nameOf, effectiveCurrencies)}
      </div>
    </div>
    <button class="fab" id="add-expense-fab" type="button" aria-label="${t("ledger.addExpense")}" title="${t("ledger.addExpense")}"><svg class="fab-plus" viewBox="0 0 24 24" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg></button>
  `;

  let settingsCurrencyContainer = null;
  if (activeTab === "settings") {
    settingsCurrencyContainer = document.getElementById("settings-currencies");
    renderCurrencyOptions(settingsCurrencyContainer, allCurrencies, data.currencies);
    wireCurrencyFilter(
      document.getElementById("settings-currency-filter"),
      settingsCurrencyContainer
    );
  }

  bindLedgerEvents(root, data, activeTab, settingsCurrencyContainer, effectiveCurrencies);
}

function bindLedgerEvents(root, data, activeTab, settingsCurrencyContainer, effectiveCurrencies) {
  const id = data.id;
  const refresh = (tab = activeTab) => renderLedger(root, id, tab);

  root.querySelectorAll(".tab").forEach((tabButton) => {
    tabButton.addEventListener("click", () => {
      refresh(tabButton.dataset.tab);
    });
  });

  document.getElementById("copy-id").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(data.id);
      toast(t("ledger.copied"));
    } catch {
      toast(t("ledger.copyFailed"), "error");
    }
  });

  document.getElementById("share-ledger").addEventListener("click", () => shareLedger(data));

  const lockButton = document.getElementById("lock-ledger");
  if (lockButton) {
    lockButton.addEventListener("click", async () => {
      lockButton.disabled = true;
      try {
        await api.lockLedger(id);
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        lockButton.disabled = false;
      }
    });
  }

  document.getElementById("add-expense-fab").addEventListener("click", () => {
    if (data.people.length === 0) {
      toast(t("ledger.addPeopleFirst"), "error");
      return;
    }
    openExpenseModal(data, effectiveCurrencies, async () => {
      toast(t("ledger.expenseAdded"));
      await refresh();
    });
  });

  root.querySelectorAll("[data-edit-expense]").forEach((row) => {
    const open = () => {
      const tx = data.transactions.find(
        (item) => item.id === row.dataset.editExpense
      );
      if (!tx) return;
      openExpenseModal(
        data,
        effectiveCurrencies,
        async (deleted = false) => {
          toast(t(deleted ? "ledger.expenseDeleted" : "ledger.expenseUpdated"));
          await refresh();
        },
        tx
      );
    };
    row.addEventListener("click", open);
    row.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      open();
    });
  });

  root.querySelectorAll("[data-edit-joint]").forEach((button) => {
    button.addEventListener("click", () => {
      const person = data.people.find((item) => item.id === button.dataset.editJoint);
      if (person) openJointModal(data, person, refresh);
    });
  });

  root.querySelectorAll("[data-delete-person]").forEach((button) => {
    button.addEventListener("click", async () => {
      const personId = button.dataset.deletePerson;
      const name = button.dataset.personName;
      if (!confirm(t("ledger.confirmRemovePerson", { name }))) return;
      button.disabled = true;
      try {
        await api.deletePerson(id, personId);
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  });

  const addPersonForm = document.getElementById("add-person-form");
  if (addPersonForm) {
    addPersonForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = addPersonForm.querySelector("button[type=submit]");
      button.disabled = true;
      try {
        await api.addPerson(id, {
          name: addPersonForm.elements["name"].value,
          kind: "person",
        });
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  }

  const addJointForm = document.getElementById("add-joint-form");
  if (addJointForm) {
    addJointForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const members = [];
      addJointForm.querySelectorAll(".joint-row").forEach((row) => {
        const checkbox = row.querySelector('input[type="checkbox"]');
        if (!checkbox.checked) return;
        const weightInput = row.querySelector('input[type="number"]');
        members.push({
          person_id: checkbox.value,
          weight: weightInput.value || "1",
        });
      });
      if (members.length < 2) {
        toast(t("ledger.jointMin"), "error");
        return;
      }
      const button = addJointForm.querySelector("button[type=submit]");
      button.disabled = true;
      try {
        await api.addPerson(id, {
          name: addJointForm.elements["name"].value,
          kind: "joint",
          members,
        });
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  }

  const convertForm = document.getElementById("convert-form");
  if (convertForm) {
    convertForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = convertForm.querySelector("button[type=submit]");
      const originalText = button.textContent;
      button.disabled = true;
      button.textContent = t("ledger.fetchingRates");
      try {
        const fromCurrencies = [
          ...convertForm.querySelectorAll("[data-source-currency]:checked"),
        ].map((checkbox) => checkbox.value);
        const people = [
          ...new Set(
            [...convertForm.querySelectorAll("[data-convert-person]:checked")].map(
              (checkbox) => checkbox.value
            )
          ),
        ];
        await api.addConversion(id, {
          to_currency: convertForm.elements["to_currency"].value,
          description: convertForm.elements["description"].value,
          date: convertForm.elements["date"].value,
          notes: convertForm.elements["notes"].value,
          from_currencies: fromCurrencies,
          people,
        });
        toast(t("ledger.balancesConverted"));
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        button.disabled = false;
        button.textContent = originalText;
      }
    });
  }

  const configForm = document.getElementById("config-form");
  if (configForm) {
    configForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const currencies = selectedCurrencies(settingsCurrencyContainer);
      const newPassword = configForm.elements["ledger_secret_new"].value;
      const removePassword = configForm.elements["remove_password"].checked;
      if (newPassword && removePassword) {
        toast(t("ledger.passwordOrRemove"), "error");
        return;
      }
      const body = {
        name: configForm.elements["name"].value,
        currencies,
      };
      if (newPassword) body.password = newPassword;
      if (removePassword) body.remove_password = true;

      const button = configForm.querySelector("button[type=submit]");
      button.disabled = true;
      try {
        await api.updateConfig(id, body);
        toast(t(currencies.length ? "ledger.settingsSaved" : "ledger.settingsSavedAll"));
        await refresh();
      } catch (err) {
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  }

  const deleteLedgerButton = document.getElementById("delete-ledger");
  if (deleteLedgerButton) {
    deleteLedgerButton.addEventListener("click", async () => {
      if (!confirm(t("ledger.confirmDelete", { name: data.name }))) {
        return;
      }
      deleteLedgerButton.disabled = true;
      try {
        await api.deleteLedger(id);
        toast(t("ledger.deleted"));
        location.hash = "#/";
      } catch (err) {
        toast(err.message, "error");
        deleteLedgerButton.disabled = false;
      }
    });
  }
}

async function shareLedger(data) {
  const url = `${location.origin}${location.pathname}#/l/${encodeURIComponent(data.id)}`;
  const shareData = {
    title: t("ledger.sharedTitle", { name: data.name }),
    text: t("ledger.shareText", { name: data.name }),
    url,
  };

  if (navigator.share) {
    try {
      await navigator.share(shareData);
      return;
    } catch (err) {
      if (err && err.name === "AbortError") return;
    }
  }

  try {
    await navigator.clipboard.writeText(url);
    toast(t("ledger.linkCopied"));
  } catch {
    window.prompt(t("ledger.copyPrompt"), url);
  }
}

function openJointModal(data, person, onSaved) {
  const peopleById = new Map(data.people.map((item) => [item.id, item]));
  const rows = (person.members || [])
    .map((member) => {
      const name = peopleById.get(member.person_id)?.name || "?";
      return `<div class="joint-row">
        <span>${escapeHtml(name)}</span>
        <input type="number" class="weight-input" data-member-id="${escapeHtml(member.person_id)}" value="${escapeHtml(member.weight)}" min="0.0001" step="any" aria-label="${escapeHtml(t("ledger.weightFor", { name }))}">
      </div>`;
    })
    .join("");

  const modalRoot = document.getElementById("modal-root");
  modalRoot.innerHTML = `
    <div class="modal-overlay" id="joint-modal-overlay">
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="joint-modal-title">
        <div class="modal-header">
          <h2 id="joint-modal-title">${t("ledger.editJoint")}</h2>
          <button class="modal-close" id="joint-modal-close" type="button" aria-label="${t("common.close")}">×</button>
        </div>
        <form id="edit-joint-form" autocomplete="off">
          <label>${t("ledger.name")}
            <input type="text" name="name" required maxlength="80" autocomplete="off" value="${escapeHtml(person.name)}">
          </label>
          <fieldset>
            <legend>${t("ledger.percentages")}</legend>
            <p class="muted small">${t("ledger.percentagesHint")}</p>
            <div class="joint-members">${rows}</div>
          </fieldset>
          <button class="btn primary" type="submit">${t("ledger.saveChanges")}</button>
        </form>
      </div>
    </div>`;

  document.body.classList.add("modal-open");
  const overlay = document.getElementById("joint-modal-overlay");
  const close = () => {
    modalRoot.innerHTML = "";
    document.body.classList.remove("modal-open");
    document.removeEventListener("keydown", onKeyDown);
  };
  const onKeyDown = (event) => {
    if (event.key === "Escape") close();
  };
  document.addEventListener("keydown", onKeyDown);
  document.getElementById("joint-modal-close").addEventListener("click", close);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });

  const form = document.getElementById("edit-joint-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const members = [...form.querySelectorAll("[data-member-id]")].map((input) => ({
      person_id: input.dataset.memberId,
      weight: input.value || "1",
    }));
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.updatePerson(data.id, person.id, {
        name: form.elements["name"].value,
        members,
      });
      toast(t("ledger.jointUpdated"));
      close();
      await onSaved();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

function openExpenseModal(data, effectiveCurrencies, onSaved, tx = null) {
  const modalRoot = document.getElementById("modal-root");
  modalRoot.innerHTML = `
    <div class="modal-overlay" id="expense-modal-overlay">
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="expense-modal-title">
        <div class="modal-header">
          <h2 id="expense-modal-title">${t(tx ? "ledger.editExpense" : "ledger.addExpense")}</h2>
          <button class="modal-close" id="expense-modal-close" type="button" aria-label="${t("common.close")}">×</button>
        </div>
        ${expenseFormHtml(data, effectiveCurrencies, tx)}
      </div>
    </div>`;

  document.body.classList.add("modal-open");
  const overlay = document.getElementById("expense-modal-overlay");
  const close = () => {
    modalRoot.innerHTML = "";
    document.body.classList.remove("modal-open");
    document.removeEventListener("keydown", onKeyDown);
  };
  const onKeyDown = (event) => {
    if (event.key === "Escape") close();
  };

  document.addEventListener("keydown", onKeyDown);
  document.getElementById("expense-modal-close").addEventListener("click", close);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });

  const form = document.getElementById("expense-form");
  form.querySelector('input[name="description"]').focus();
  wireExpenseForm(form, data.id, tx, async (deleted = false) => {
    close();
    await onSaved(deleted);
  });
}

function wireExpenseForm(form, ledgerId, tx, onSaved) {
  const deleteButton = form.querySelector("#delete-expense");
  if (deleteButton) {
    deleteButton.addEventListener("click", async () => {
      if (!confirm(t("ledger.confirmDeleteExpense"))) return;
      deleteButton.disabled = true;
      try {
        await api.deleteExpense(ledgerId, tx.id);
        await onSaved(true);
      } catch (err) {
        toast(err.message, "error");
        deleteButton.disabled = false;
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const shares = [];
    form.querySelectorAll(".share-row").forEach((row) => {
      const checkbox = row.querySelector('input[type="checkbox"]');
      if (!checkbox.checked) return;
      const weightInput = row.querySelector(".share-input");
      shares.push({
        person_id: checkbox.value,
        weight: weightInput.value || "1",
      });
    });
    if (shares.length === 0) {
      toast(t("ledger.splitMin"), "error");
      return;
    }

    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    const payload = {
      description: form.elements["description"].value,
      amount: form.elements["amount"].value,
      currency: form.elements["currency"].value,
      paid_by: form.elements["paid_by"].value,
      shares,
      date: form.elements["date"].value,
      notes: form.elements["notes"].value,
    };
    try {
      if (tx) await api.updateExpense(ledgerId, tx.id, payload);
      else await api.addExpense(ledgerId, payload);
      await onSaved(false);
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}
