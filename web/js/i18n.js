const BASE = "/static/i18n";
const STORAGE_KEY = "treewise.lang";

let languages = [];
let locale = "en";

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`failed to load ${url}`);
  return res.json();
}

export async function initI18n() {
  const codes = await fetchJson(`${BASE}/languages.json`);
  const files = await Promise.all(codes.map((code) => fetchJson(`${BASE}/${code}.json`)));
  languages = codes.map((code, index) => ({ code, ...files[index] }));
  const saved = localStorage.getItem(STORAGE_KEY);
  locale = languages.some((item) => item.code === saved)
    ? saved
    : languages[0]?.code || "en";
  document.documentElement.lang = locale;
  return locale;
}

export function getLocale() {
  return locale;
}

export function localeFlag() {
  return languages.find((item) => item.code === locale)?.flag || "";
}

export function cycleLocale() {
  if (!languages.length) return locale;
  const index = languages.findIndex((item) => item.code === locale);
  locale = languages[(index + 1) % languages.length].code;
  localStorage.setItem(STORAGE_KEY, locale);
  document.documentElement.lang = locale;
  return locale;
}

export function t(key, vars = {}) {
  const current = languages.find((item) => item.code === locale)?.messages || {};
  const english = languages.find((item) => item.code === "en")?.messages || {};
  const text = current[key] ?? english[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => vars[name] ?? `{${name}}`);
}
