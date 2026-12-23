import { api } from "./api.js";
import { toast } from "./ui.js";
import { t } from "./i18n.js";
import { ledgerListHtml } from "./ledgers.js";
import { getRecentLedgers, forgetLedger } from "./recent.js";

export function renderLanding(root, state) {
  const createCard = state.user
    ? `<form id="new-ledger-form" class="paper-card" autocomplete="off">
        <h2>${t("landing.newLedger")}</h2>
        <label>${t("landing.ledgerName")}
          <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="${t("landing.ledgerNamePlaceholder")}">
        </label>
        <label>${t("landing.passwordOptional")}
          <input type="text" class="secret-input" name="ledger_secret" minlength="4" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" placeholder="${t("landing.passwordPlaceholder")}">
        </label>
        <p class="muted small">${t("landing.currencyNote")}</p>
        <button class="btn primary" type="submit">${t("landing.create")}</button>
      </form>`
    : `<div class="paper-card login-cta">
        <h2>${t("landing.newLedger")}</h2>
        <p class="muted">${t("landing.loginToCreate")}</p>
        <a class="btn primary" href="#/login">${t("nav.login")}</a>
      </div>`;

  const recent = getRecentLedgers();
  const recentHtml = recent.length
    ? `<section class="paper-card landing-recent">
        <h2>${t("landing.recent")}</h2>
        ${ledgerListHtml(recent, { recent: true })}
      </section>`
    : "";

  root.innerHTML = `
    <section class="landing">
      <div class="landing-title">
        <h1 class="hand-title">Treewise</h1>
        <p>${t(state.user ? "landing.openOrCreate" : "landing.openOnly")}</p>
      </div>

      <div class="landing-grid">
        ${createCard}

        <form id="open-ledger-form" class="paper-card" autocomplete="off">
          <h2>${t("landing.openLedger")}</h2>
          <p class="muted">${t("landing.openHint")}</p>
          <label>${t("landing.ledgerId")}
            <input type="text" name="ledger_id" required autocomplete="off" data-lpignore="true" data-1p-ignore="true" spellcheck="false" placeholder="apple-river-cloud-stone-tree">
          </label>
          <button class="btn" type="submit">${t("landing.openLedger")}</button>
        </form>
      </div>
      ${recentHtml}
    </section>
  `;

  const createForm = root.querySelector("#new-ledger-form");
  if (createForm) {
    createForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const button = form.querySelector("button[type=submit]");
      const password = form.elements["ledger_secret"].value;
      const body = { name: form.elements["name"].value };
      if (password) body.password = password;

      button.disabled = true;
      try {
        const ledger = await api.createLedger(body);
        location.hash = `#/l/${encodeURIComponent(ledger.id)}`;
      } catch (err) {
        if (err.status === 401) {
          state.handleUnauthorized?.();
          return;
        }
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  }

  root.querySelectorAll("[data-remove-recent]").forEach((button) => {
    button.addEventListener("click", () => {
      forgetLedger(button.dataset.removeRecent);
      renderLanding(root, state);
    });
  });

  root.querySelector("#open-ledger-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const id = event.currentTarget.elements["ledger_id"].value.trim().toLowerCase();
    if (!id) {
      toast(t("landing.enterId"), "error");
      return;
    }
    location.hash = `#/l/${encodeURIComponent(id)}`;
  });
}
