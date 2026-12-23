import { getLocale } from "./i18n.js";

const PINNED_CURRENCIES = ["ARS", "EUR", "GBP", "USD"];

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function formatMoney(amount, currency) {
  const number = Number(amount);
  try {
    return new Intl.NumberFormat(getLocale(), {
      style: "currency",
      currency,
    }).format(number);
  } catch {
    return `${number.toFixed(2)} ${currency}`;
  }
}

export function formatTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString(getLocale());
}

export function toast(message, kind = "info") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  const el = document.createElement("div");
  el.className = `toast ${kind === "error" ? "error" : ""}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function currencyRow(code, selected) {
  return `<label class="check-row" data-search="${escapeHtml(code.toLowerCase())}">
    <input type="checkbox" value="${escapeHtml(code)}" ${selected.has(code) ? "checked" : ""}>
    <span class="code">${escapeHtml(code)}</span>
  </label>`;
}

export function renderCurrencyOptions(container, codes, selectedCodes = []) {
  const selected = new Set(selectedCodes);
  const pinned = PINNED_CURRENCIES.filter((code) => codes.includes(code));
  const rest = codes.filter((code) => !pinned.includes(code));
  const html = pinned.map((code) => currencyRow(code, selected));
  if (pinned.length && rest.length) {
    html.push(`<div class="check-separator" aria-hidden="true">----</div>`);
  }
  html.push(...rest.map((code) => currencyRow(code, selected)));
  container.innerHTML = html.join("");
}

export function wireCurrencyFilter(input, container) {
  if (!input) return;
  input.addEventListener("input", () => {
    const query = input.value.trim().toLowerCase();
    container.querySelectorAll(".check-row").forEach((row) => {
      row.hidden = Boolean(query) && !row.dataset.search.includes(query);
    });
    container.querySelectorAll(".check-separator").forEach((row) => {
      row.hidden = Boolean(query);
    });
  });
}

export function selectedCurrencies(container) {
  return [...container.querySelectorAll('input[type="checkbox"]:checked')].map(
    (checkbox) => checkbox.value
  );
}
