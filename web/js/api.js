// Thin fetch wrapper for the Treewise JSON API.
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const text = await res.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!res.ok) {
    const message = body?.error || `${res.status} ${res.statusText}`;
    throw new ApiError(message, res.status);
  }
  return body;
}

function send(method, path, body) {
  const options = { method };
  if (body !== undefined) options.body = JSON.stringify(body);
  return request(path, options);
}

const enc = encodeURIComponent;
let currencyPromise = null;

export const api = {
  currencies() {
    if (!currencyPromise) {
      currencyPromise = request("/api/currencies").catch((err) => {
        currencyPromise = null;
        throw err;
      });
    }
    return currencyPromise;
  },

  setupStatus: () => request("/api/setup/status"),
  setup: (body) => send("POST", "/api/setup", body),
  login: (body) => send("POST", "/api/auth/login", body),
  logout: () => send("POST", "/api/auth/logout"),
  me: () => request("/api/auth/me"),
  updateProfile: (body) => send("PUT", "/api/auth/profile", body),

  users: () => request("/api/users"),
  createUser: (body) => send("POST", "/api/users", body),
  updateUser: (id, body) => send("PUT", `/api/users/${enc(id)}`, body),
  deleteUser: (id) => send("DELETE", `/api/users/${enc(id)}`),

  ledgers: () => request("/api/ledgers"),
  createLedger: (body) => send("POST", "/api/ledgers", body),
  clearLedgerPassword: (id) => send("POST", `/api/ledgers/${enc(id)}/clear-password`),
  getLedger: (id) => request(`/api/ledgers/${enc(id)}`),
  unlockLedger: (id, password) =>
    send("POST", `/api/ledgers/${enc(id)}/unlock`, { password }),
  lockLedger: (id) => send("POST", `/api/ledgers/${enc(id)}/lock`),
  updateConfig: (id, body) => send("PUT", `/api/ledgers/${enc(id)}/config`, body),
  addPerson: (id, body) => send("POST", `/api/ledgers/${enc(id)}/people`, body),
  updatePerson: (id, personId, body) =>
    send("PUT", `/api/ledgers/${enc(id)}/people/${enc(personId)}`, body),
  deletePerson: (id, personId) =>
    send("DELETE", `/api/ledgers/${enc(id)}/people/${enc(personId)}`),
  addExpense: (id, body) =>
    send("POST", `/api/ledgers/${enc(id)}/transactions`, body),
  updateExpense: (id, txId, body) =>
    send("PUT", `/api/ledgers/${enc(id)}/transactions/${enc(txId)}`, body),
  deleteExpense: (id, txId) =>
    send("DELETE", `/api/ledgers/${enc(id)}/transactions/${enc(txId)}`),
  addConversion: (id, body) =>
    send("POST", `/api/ledgers/${enc(id)}/conversion`, body),
  deleteLedger: (id) => send("DELETE", `/api/ledgers/${enc(id)}`),
};
