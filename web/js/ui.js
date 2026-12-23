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
    return new Intl.NumberFormat(undefined, {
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
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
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

export function renderCurrencyOptions(container, codes, selectedCodes = []) {
  const selected = new Set(selectedCodes);
  container.innerHTML = codes
    .map(
      (code) => `<label class="check-row" data-search="${escapeHtml(code.toLowerCase())}">
        <input type="checkbox" value="${escapeHtml(code)}" ${selected.has(code) ? "checked" : ""}>
        <span class="code">${escapeHtml(code)}</span>
      </label>`
    )
    .join("");
}

export function wireCurrencyFilter(input, container) {
  if (!input) return;
  input.addEventListener("input", () => {
    const query = input.value.trim().toLowerCase();
    container.querySelectorAll(".check-row").forEach((row) => {
      row.hidden = Boolean(query) && !row.dataset.search.includes(query);
    });
  });
}

export function selectedCurrencies(container) {
  return [...container.querySelectorAll('input[type="checkbox"]:checked')].map(
    (checkbox) => checkbox.value
  );
}
