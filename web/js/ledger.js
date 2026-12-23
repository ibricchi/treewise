import { api } from "./api.js";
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
  { key: "ledger", label: "Ledger" },
  { key: "people", label: "People" },
  { key: "convert", label: "Convert" },
  { key: "settings", label: "Settings" },
];

export async function renderLedger(root, ledgerId, activeTab = "ledger") {
  if (!TABS.some((tab) => tab.key === activeTab)) activeTab = "ledger";
  root.innerHTML = `<div class="loading">Opening ledger…</div>`;

  let data;
  try {
    data = await api.getLedger(ledgerId);
  } catch (err) {
    renderError(root, err.message);
    return;
  }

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
      <p><a class="back" href="#/">← All ledgers</a></p>
      <h1 class="hand-title">Not found</h1>
      <div class="error-box">${escapeHtml(message)}</div>
    </section>`;
}

function renderUnlock(root, data) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← All ledgers</a></p>
      <h1 class="hand-title">${escapeHtml(data.name)}</h1>
      <p class="muted">Ledger <code>${escapeHtml(data.id)}</code> is password protected.</p>
      <form id="unlock-form" autocomplete="off">
        <label>Password
          <input type="text" class="secret-input" name="ledger_secret" required autofocus autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other">
        </label>
        <button class="btn primary" type="submit">Unlock ledger</button>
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
  return person.kind === "joint" ? `${person.name} (joint)` : person.name;
}

function peopleSectionHtml(data, peopleById, individuals) {
  const peopleHtml =
    data.people.length === 0
      ? `<li class="muted">No people yet. Add someone below.</li>`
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
              extra = `<span class="badge">joint</span> <span class="muted">${split}</span>`;
            }
            return `<li>
              <strong>${escapeHtml(person.name)}</strong>
              ${extra}
              <span class="person-actions">
                <button class="btn small danger" data-delete-person="${escapeHtml(person.id)}" data-person-name="${escapeHtml(person.name)}">Remove</button>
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
              <input type="number" class="weight-input" value="1" min="0.0001" step="any" aria-label="Weight for ${escapeHtml(person.name)}">
            </label>`
          )
          .join("")
      : `<p class="muted">Add at least two individual people to create a joint user.</p>`;

  return `
    <section class="sheet-section">
      <h2>People</h2>
      <p class="muted">Joint users act like one participant in expenses, but their share is split across their members for settlement.</p>
      <ul class="people-list">${peopleHtml}</ul>
      <div class="two-col">
        <form id="add-person-form" class="note-box" autocomplete="off">
          <h3>Add person</h3>
          <label>Name
            <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="e.g. Alice">
          </label>
          <button class="btn primary" type="submit">Add person</button>
        </form>

        <form id="add-joint-form" class="note-box" autocomplete="off">
          <h3>Add joint user</h3>
          <label>Name
            <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="e.g. Household">
          </label>
          <p class="muted small">Pick the people and their share weights, e.g. 3 and 7.</p>
          <div class="joint-members">${jointRows}</div>
          <button class="btn" type="submit" ${individuals.length < 2 ? "disabled" : ""}>Add joint user</button>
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
        <input type="number" class="share-input" value="${share ? escapeHtml(share.weight) : 1}" min="0.0001" step="any" aria-label="Share weight for ${escapeHtml(personLabel(person))}">
      </div>`;
    })
    .join("");

  return `
    <form id="expense-form" autocomplete="off">
      <div class="grid">
        <label>Description
          <input type="text" name="description" required maxlength="200" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="e.g. Dinner" value="${escapeHtml(tx?.description || "")}">
        </label>
        <label>Amount
          <input type="number" name="amount" required min="0.0001" step="any" autocomplete="off" placeholder="0.00" value="${escapeHtml(tx?.amount ?? "")}">
        </label>
        <label>Currency
          <select name="currency">${currencyOptions}</select>
        </label>
        <label>Paid by
          <select name="paid_by">${paidByOptions}</select>
        </label>
      </div>
      <fieldset>
        <legend>Split between <span class="muted">(optional custom weights)</span></legend>
        <div class="shares-grid">${shareRows}</div>
      </fieldset>
      <button class="btn primary" type="submit">${tx ? "Save changes" : "Add expense"}</button>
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
      <h2>Settlement</h2>
      <p class="muted">All settled up.</p>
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
            ${escapeHtml(transfer.from_name)} pays ${escapeHtml(transfer.to_name)}
            <strong>${escapeHtml(formatMoney(transfer.amount, entry.currency))}</strong>
          </li>`
        )
        .join("");

      return `<div class="balance-currency">
        <h3>${escapeHtml(entry.currency)}</h3>
        <ul class="balance-list">${balances}</ul>
        ${
          transfers
            ? `<p class="small"><strong>Suggested settlements</strong></p><ul class="transfer-list">${transfers}</ul>`
            : ""
        }
      </div>`;
    })
    .join("");

  return `
    <section class="sheet-section">
      <h2>Settlement</h2>
      <p class="muted">Net balances per individual. Positive means they are owed; negative means they owe.</p>
      ${blocks}
    </section>`;
}

function transactionHtml(tx, nameOf) {
  if (tx.type === "expense") {
    const shares = (tx.shares || [])
      .map((share) => `${escapeHtml(nameOf(share.person_id))} ×${escapeHtml(share.weight)}`)
      .join(", ");
    return `<li class="tx tx-editable" data-edit-expense="${escapeHtml(tx.id)}" tabindex="0" role="button" title="Click to edit" aria-label="Edit expense ${escapeHtml(tx.description)}">
      <div class="tx-head">
        <strong>${escapeHtml(tx.description)}</strong>
        <span>${escapeHtml(formatMoney(tx.amount, tx.currency))}</span>
      </div>
      <div class="muted small">
        ${escapeHtml(formatTime(tx.created_at))} ·
        Paid by ${escapeHtml(nameOf(tx.paid_by))} ·
        For ${shares}
      </div>
    </li>`;
  }

  if (tx.type === "conversion") {
    const rates = Object.entries(tx.rates || {})
      .map(
        ([code, rate]) =>
          `1 ${escapeHtml(code)} = ${escapeHtml(rate)} ${escapeHtml(tx.to_currency)}`
      )
      .join(", ");
    return `<li class="tx conversion">
      <div class="tx-head">
        <strong>${escapeHtml(tx.description || "Currency conversion")}</strong>
        <span class="badge">conversion</span>
      </div>
      <div class="muted small">
        ${escapeHtml(formatTime(tx.created_at))} ·
        Converted balances to ${escapeHtml(tx.to_currency)} ·
        ${rates}
      </div>
    </li>`;
  }

  return `<li class="tx"><span class="muted small">${escapeHtml(JSON.stringify(tx))}</span></li>`;
}

function transactionsSectionHtml(data, nameOf) {
  const transactions = data.transactions || [];
  if (transactions.length === 0) {
    return `<section class="sheet-section">
      <h2>Expenses</h2>
      <p class="muted">Nothing written down yet. Tap the <strong>+</strong> to add an expense.</p>
    </section>`;
  }
  const items = [...transactions].reverse().map((tx) => transactionHtml(tx, nameOf)).join("");
  return `<section class="sheet-section">
    <h2>Expenses</h2>
    <ul class="tx-list">${items}</ul>
  </section>`;
}

function conversionSectionHtml(data, effectiveCurrencies) {
  const options = effectiveCurrencies
    .map((code) => `<option value="${escapeHtml(code)}">${escapeHtml(code)}</option>`)
    .join("");
  return `<section class="sheet-section">
    <h2>Convert balances</h2>
    <p class="muted">Fetches live exchange rates and converts balances in the currencies present at this point into one target currency. Other currencies are left alone.</p>
    <form id="convert-form" class="note-box" autocomplete="off">
      <div class="grid">
        <label>New currency
          <select name="to_currency">${options}</select>
        </label>
        <label>Description (optional)
          <input type="text" name="description" maxlength="200" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="e.g. Settle in EUR">
        </label>
      </div>
      <button class="btn" type="submit">Convert balances</button>
    </form>
  </section>`;
}

function settingsSectionHtml(data) {
  return `<section class="sheet-section">
    <h2>Settings</h2>
    <form id="config-form" class="note-box" autocomplete="off">
      <label>Ledger name
        <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" value="${escapeHtml(data.name)}">
      </label>
      <fieldset>
        <legend>Allowed currencies <span class="muted">(${data.currencies.length ? `${data.currencies.length} selected` : "all currencies"})</span></legend>
        <p class="muted small">Leave every box unchecked to allow all currencies.</p>
        <input type="search" id="settings-currency-filter" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="Filter currencies…" aria-label="Filter currencies">
        <div id="settings-currencies" class="check-list"></div>
      </fieldset>
      <fieldset>
        <legend>Password protection <span class="muted">(${data.has_password ? "on" : "off"})</span></legend>
        <label>Set or change password
          <input type="text" class="secret-input" name="ledger_secret_new" minlength="4" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" placeholder="Leave blank to keep current">
        </label>
        <label style="display:flex;align-items:center;gap:.5rem;color:var(--ink)">
          <input type="checkbox" name="remove_password" ${data.has_password ? "" : "disabled"}>
          Remove password protection
        </label>
      </fieldset>
      <button class="btn primary" type="submit">Save settings</button>
    </form>
    <div class="note-box danger-zone">
      <h3>Delete ledger</h3>
      <p class="muted small">Permanently delete this ledger, its people, and all transactions. This cannot be undone.</p>
      <button class="btn danger" id="delete-ledger" type="button">Delete ledger</button>
    </div>
  </section>`;
}

function tabContentHtml(tab, data, peopleById, individuals, nameOf, effectiveCurrencies) {
  if (tab === "people") {
    return peopleSectionHtml(data, peopleById, individuals);
  }
  if (tab === "convert") {
    return conversionSectionHtml(data, effectiveCurrencies);
  }
  if (tab === "settings") {
    return settingsSectionHtml(data);
  }
  return settlementSectionHtml(data) + transactionsSectionHtml(data, nameOf);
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
      `<button class="tab ${tab.key === activeTab ? "active" : ""}" type="button" data-tab="${tab.key}">${tab.label}</button>`
  ).join("");

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← All ledgers</a>
          <div class="header-actions">
            <button class="btn small primary" id="share-ledger" type="button">Share link</button>
            ${data.has_password ? `<button class="btn small" id="lock-ledger" type="button">Lock</button>` : ""}
          </div>
        </div>
        <h1 class="hand-title">${escapeHtml(data.name)}</h1>
        <div class="ledger-id">
          Ledger id: <code>${escapeHtml(data.id)}</code>
          <button class="link-btn" id="copy-id" type="button">copy</button>
        </div>
        <nav class="tabs" aria-label="Ledger sections">${tabsHtml}</nav>
      </header>
      <div class="notebook-body">
        ${tabContentHtml(activeTab, data, peopleById, individuals, nameOf, effectiveCurrencies)}
      </div>
    </div>
    <button class="fab" id="add-expense-fab" type="button" aria-label="Add expense" title="Add expense">+</button>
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
      toast("Ledger id copied");
    } catch {
      toast("Could not copy — select the id manually", "error");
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
      toast("Add someone on the People tab first", "error");
      return;
    }
    openExpenseModal(data, effectiveCurrencies, async () => {
      toast("Expense added");
      await refresh();
    });
  });

  root.querySelectorAll("[data-edit-expense]").forEach((row) => {
    const open = () => {
      const tx = (data.transactions || []).find(
        (item) => item.id === row.dataset.editExpense
      );
      if (!tx) return;
      openExpenseModal(
        data,
        effectiveCurrencies,
        async () => {
          toast("Expense updated");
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

  root.querySelectorAll("[data-delete-person]").forEach((button) => {
    button.addEventListener("click", async () => {
      const personId = button.dataset.deletePerson;
      const name = button.dataset.personName;
      if (!confirm(`Remove ${name}?`)) return;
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
        toast("Select at least two people for a joint user", "error");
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
      button.textContent = "Fetching rates…";
      try {
        await api.addConversion(id, {
          to_currency: convertForm.elements["to_currency"].value,
          description: convertForm.elements["description"].value,
        });
        toast("Balances converted");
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
        toast("Choose either a new password or remove protection, not both", "error");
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
        toast(currencies.length ? "Settings saved" : "Settings saved — all currencies allowed");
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
      if (!confirm(`Delete "${data.name}" and all of its transactions? This cannot be undone.`)) {
        return;
      }
      deleteLedgerButton.disabled = true;
      try {
        await api.deleteLedger(id);
        toast("Ledger deleted");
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
    title: `Treewise — ${data.name}`,
    text: `Open my Treewise ledger "${data.name}"`,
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
    toast("Ledger link copied");
  } catch {
    window.prompt("Copy this ledger link:", url);
  }
}

function openExpenseModal(data, effectiveCurrencies, onSaved, tx = null) {
  const modalRoot = document.getElementById("modal-root");
  modalRoot.innerHTML = `
    <div class="modal-overlay" id="expense-modal-overlay">
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="expense-modal-title">
        <div class="modal-header">
          <h2 id="expense-modal-title">${tx ? "Edit expense" : "Add expense"}</h2>
          <button class="modal-close" id="expense-modal-close" type="button" aria-label="Close">×</button>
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
  wireExpenseForm(form, data.id, tx, async () => {
    close();
    await onSaved();
  });
}

function wireExpenseForm(form, ledgerId, tx, onSaved) {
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
      toast("Select at least one person to split between", "error");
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
    };
    try {
      if (tx) await api.updateExpense(ledgerId, tx.id, payload);
      else await api.addExpense(ledgerId, payload);
      await onSaved();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}
