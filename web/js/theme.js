const BASE = "/static/theme";
const STORAGE_KEY = "treewise.theme";

let themes = [];
let current = "light";

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`failed to load ${url}`);
  return res.json();
}

function applyTheme(id) {
  const theme = themes.find((item) => item.id === id);
  if (!theme) return;
  current = theme.id;
  for (const [key, value] of Object.entries(theme.colors)) {
    document.documentElement.style.setProperty(key, value);
  }
  document.documentElement.style.colorScheme = theme.scheme;
  document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", theme.scheme);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme.themeColor);
}

export async function initTheme() {
  const ids = await fetchJson("/api/themes");
  themes = await Promise.all(
    ids.map(async (id) => ({
      id,
      ...(await fetchJson(`${BASE}/${id}.json`)),
    }))
  );
  const saved = localStorage.getItem(STORAGE_KEY);
  applyTheme(ids.includes(saved) ? saved : ids.includes("light") ? "light" : ids[0]);
}

export function themeIcon() {
  return themes.find((item) => item.id === current)?.icon || "";
}

export function cycleTheme() {
  const index = themes.findIndex((item) => item.id === current);
  const next = themes[(index + 1) % themes.length].id;
  localStorage.setItem(STORAGE_KEY, next);
  applyTheme(next);
}
