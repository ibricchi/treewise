const KEY = "treewise.recentLedgers";
const LIMIT = 10;

function read() {
  try {
    const value = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function write(items) {
  localStorage.setItem(KEY, JSON.stringify(items));
}

export function getRecentLedgers() {
  return read();
}

export function rememberLedger(ledger) {
  const item = {
    id: ledger.id,
    name: ledger.name || "",
    locked: Boolean(ledger.locked),
  };
  if (ledger.created_at) item.created_at = ledger.created_at;
  if (ledger.currencies) item.currencies = ledger.currencies;
  if (ledger.people) {
    item.people = ledger.people
      .filter((person) => person.kind === "person")
      .map((person) => person.name);
  }
  write([item, ...read().filter((entry) => entry.id !== item.id)].slice(0, LIMIT));
}

export function forgetLedger(id) {
  write(read().filter((entry) => entry.id !== id));
}
