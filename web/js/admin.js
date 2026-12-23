import { api } from "./api.js";
import { escapeHtml, formatTime, toast } from "./ui.js";
import { registerServiceWorker } from "./pwa.js";

const root = document.getElementById("view");

async function init() {
  root.innerHTML = `<div class="loading">Opening admin page…</div>`;

  let status;
  try {
    status = await api.adminStatus();
  } catch (err) {
    renderError(err.message);
    return;
  }

  if (status.setup_required) {
    renderSetup();
    return;
  }
  if (!status.authenticated) {
    renderLogin();
    return;
  }
  await renderDashboard(status.username);
}

function renderError(message) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="/">← Main app</a></p>
      <h1 class="hand-title">Something went wrong</h1>
      <div class="error-box">${escapeHtml(message)}</div>
    </section>`;
}

function renderSetup() {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="/">← Main app</a></p>
      <h1 class="hand-title">Set up admin</h1>
      <p class="muted">Create the admin account for this Treewise instance. This is only available once.</p>
      <form id="admin-setup-form">
        <label>Admin username
          <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="username" autofocus>
        </label>
        <label>Password
          <input type="password" name="password" required minlength="6" autocomplete="new-password">
        </label>
        <label>Confirm password
          <input type="password" name="confirm" required minlength="6" autocomplete="new-password">
        </label>
        <button class="btn primary" type="submit">Create admin account</button>
      </form>
    </section>`;

  const form = document.getElementById("admin-setup-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = form.elements["username"].value.trim();
    const password = form.elements["password"].value;
    const confirm = form.elements["confirm"].value;

    if (!username) {
      toast("Choose an admin username", "error");
      return;
    }
    if (password.length < 6) {
      toast("Password must be at least 6 characters", "error");
      return;
    }
    if (password !== confirm) {
      toast("Passwords do not match", "error");
      return;
    }

    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.adminSetup({ username, password });
      toast("Admin account created");
      await init();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

function renderLogin() {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="/">← Main app</a></p>
      <h1 class="hand-title">Admin login</h1>
      <form id="admin-login-form">
        <label>Username
          <input type="text" name="username" required autocomplete="username" autofocus>
        </label>
        <label>Password
          <input type="password" name="password" required autocomplete="current-password">
        </label>
        <button class="btn primary" type="submit">Log in</button>
      </form>
    </section>`;

  const form = document.getElementById("admin-login-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.adminLogin({
        username: form.elements["username"].value.trim(),
        password: form.elements["password"].value,
      });
      await init();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

async function renderDashboard(username) {
  root.innerHTML = `<div class="loading">Loading ledgers…</div>`;

  let ledgers;
  try {
    ledgers = await api.adminLedgers();
  } catch (err) {
    if (err.status === 401) {
      await init();
      return;
    }
    renderError(err.message);
    return;
  }

  const ledgersHtml =
    ledgers.length === 0
      ? `<p class="muted">No ledgers yet.</p>`
      : `<ul class="admin-ledgers">${ledgers
          .map((ledger) => {
            const people =
              ledger.people && ledger.people.length
                ? ledger.people
                    .map((name) => `<span class="badge">${escapeHtml(name)}</span>`)
                    .join(" ")
                : `<span class="muted small">No people added yet</span>`;
            const currencies =
              ledger.currencies && ledger.currencies.length
                ? ledger.currencies.join(", ")
                : "all currencies";
            return `<li class="admin-ledger">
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
            </li>`;
          })
          .join("")}</ul>`;

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="/">← Main app</a>
          <div class="header-actions">
            <button class="btn small" id="admin-refresh" type="button">Refresh</button>
            <button class="btn small" id="admin-logout" type="button">Log out</button>
          </div>
        </div>
        <h1 class="hand-title">Admin</h1>
        <p class="muted">Signed in as <strong>${escapeHtml(username)}</strong> · ${ledgers.length} ledger${ledgers.length === 1 ? "" : "s"}</p>
      </header>
      <section class="sheet-section">
        <h2>Ledgers</h2>
        ${ledgersHtml}
      </section>
    </div>`;

  document.getElementById("admin-refresh").addEventListener("click", () => renderDashboard(username));
  document.getElementById("admin-logout").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api.adminLogout();
      await init();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

registerServiceWorker();
init();
