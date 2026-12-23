import { api } from "./api.js";
import { renderLanding } from "./landing.js";
import { renderLedger } from "./ledger.js";
import { renderLogin, renderSetup } from "./auth.js";
import { renderSettings } from "./settings.js";
import { renderLedgers } from "./ledgers.js";
import { renderAdmin } from "./admin.js";
import { escapeHtml } from "./ui.js";
import { registerServiceWorker } from "./pwa.js";

const root = document.getElementById("view");

export const state = {
  user: null,
  setupRequired: false,
};

function closeModal() {
  const modalRoot = document.getElementById("modal-root");
  if (modalRoot) modalRoot.innerHTML = "";
  document.body.classList.remove("modal-open");
}

function currentPath() {
  const hash = location.hash.replace(/^#/, "");
  if (!hash) return "/";
  return hash.startsWith("/") ? hash : `/${hash}`;
}

async function refreshSession() {
  try {
    state.user = await api.me();
  } catch {
    state.user = null;
  }
  return state.user;
}

function handleUnauthorized() {
  state.user = null;
  renderChrome();
  location.hash = "#/login";
}

function renderChrome() {
  const loggedIn = Boolean(state.user);
  const loginLink = document.getElementById("nav-login");
  loginLink.hidden = loggedIn;
  loginLink.textContent = state.setupRequired && !loggedIn ? "Set up" : "Log in";
  loginLink.href = state.setupRequired && !loggedIn ? "#/setup" : "#/login";

  document.getElementById("nav-ledgers").hidden = !loggedIn;
  document.getElementById("nav-settings").hidden = !loggedIn;
  document.getElementById("nav-admin").hidden =
    !loggedIn || state.user.role !== "admin";

  const userArea = document.getElementById("user-area");
  userArea.hidden = !loggedIn;
  userArea.innerHTML = loggedIn
    ? `<span class="who">${escapeHtml(state.user.username)}</span>
       <span class="role">${escapeHtml(state.user.role)}</span>
       <button class="btn small" id="logout-btn" type="button">Log out</button>`
    : "";
  if (!loggedIn) return;

  userArea.querySelector("#logout-btn").addEventListener("click", async () => {
    try {
      await api.logout();
    } catch {
      // The session is discarded locally even if the request fails.
    }
    state.user = null;
    renderChrome();
    if (location.hash === "#/" || location.hash === "") route();
    else location.hash = "#/";
  });
}

async function onAuthSuccess() {
  state.setupRequired = false;
  await refreshSession();
  renderChrome();
  location.hash = "#/ledgers";
}

function requireLogin() {
  if (state.user) return true;
  location.hash = "#/login";
  return false;
}

async function route() {
  closeModal();
  const path = currentPath();

  if (path.startsWith("/l/")) {
    let id = path.slice(3);
    try {
      id = decodeURIComponent(id);
    } catch {
      // Let the ledger view handle a malformed id as not found.
    }
    renderLedger(root, id);
    return;
  }

  if (state.setupRequired && !state.user && path !== "/setup") {
    location.hash = "#/setup";
    return;
  }
  if (path === "/setup") {
    if (state.user) location.hash = "#/";
    else renderSetup(root, onAuthSuccess);
    return;
  }
  if (path === "/login") {
    if (state.user) location.hash = "#/";
    else renderLogin(root, onAuthSuccess);
    return;
  }
  if (path === "/ledgers") {
    if (requireLogin()) renderLedgers(root, state);
    return;
  }
  if (path === "/settings") {
    if (requireLogin()) renderSettings(root, state);
    return;
  }
  if (path === "/admin") {
    if (!requireLogin()) return;
    if (state.user.role === "admin") renderAdmin(root, state);
    else location.hash = "#/";
    return;
  }

  renderLanding(root, state);
}

async function bootstrap() {
  try {
    const status = await api.setupStatus();
    state.setupRequired = Boolean(status.setup_required);
  } catch {
    state.setupRequired = false;
  }
  await refreshSession();
  state.refreshSession = refreshSession;
  state.refreshChrome = renderChrome;
  state.handleUnauthorized = handleUnauthorized;
  renderChrome();
  window.addEventListener("hashchange", route);
  await route();
  registerServiceWorker();
}

bootstrap();
