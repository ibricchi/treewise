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
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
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
    const message = body && body.error ? body.error : `${res.status} ${res.statusText}`;
    throw new ApiError(message, res.status);
  }
  return body;
}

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

  createLedger(body) {
    return request("/api/ledgers", { method: "POST", body: JSON.stringify(body) });
  },
  getLedger(id) {
    return request(`/api/ledgers/${encodeURIComponent(id)}`);
  },
  unlockLedger(id, password) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/unlock`, {
      method: "POST",
      body: JSON.stringify({ password }),
    });
  },
  lockLedger(id) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/lock`, { method: "POST" });
  },
  updateConfig(id, body) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/config`, {
      method: "PUT",
      body: JSON.stringify(body),
    });
  },
  addPerson(id, body) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/people`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  deletePerson(id, personId) {
    return request(
      `/api/ledgers/${encodeURIComponent(id)}/people/${encodeURIComponent(personId)}`,
      { method: "DELETE" }
    );
  },
  addExpense(id, body) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/transactions`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  addConversion(id, body) {
    return request(`/api/ledgers/${encodeURIComponent(id)}/conversion`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  deleteLedger(id) {
    return request(`/api/ledgers/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  adminStatus() {
    return request("/api/admin/status");
  },
  adminSetup(body) {
    return request("/api/admin/setup", { method: "POST", body: JSON.stringify(body) });
  },
  adminLogin(body) {
    return request("/api/admin/login", { method: "POST", body: JSON.stringify(body) });
  },
  adminLogout() {
    return request("/api/admin/logout", { method: "POST" });
  },
  adminLedgers() {
    return request("/api/admin/ledgers");
  },
};
