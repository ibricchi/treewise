import { api } from "./api.js";
import { toast } from "./ui.js";
import { t } from "./i18n.js";

export function renderLogin(root, onSuccess) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← ${t("common.mainApp")}</a></p>
      <h1 class="hand-title">${t("auth.loginTitle")}</h1>
      <form id="login-form" autocomplete="off">
        <label>${t("auth.username")}
          <input type="text" name="username" required autocomplete="username" autofocus>
        </label>
        <label>${t("auth.password")}
          <input type="password" name="password" required autocomplete="current-password">
        </label>
        <button class="btn primary" type="submit">${t("auth.loginTitle")}</button>
      </form>
      <p class="muted small">${t("auth.noAccount")}</p>
    </section>`;

  const form = root.querySelector("#login-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.login({
        username: form.elements["username"].value.trim(),
        password: form.elements["password"].value,
      });
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}

export function renderSetup(root, onSuccess) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← ${t("common.mainApp")}</a></p>
      <h1 class="hand-title">${t("auth.setupTitle")}</h1>
      <p class="muted">${t("auth.setupDescription")}</p>
      <form id="setup-form" autocomplete="off">
        <label>${t("auth.adminUsername")}
          <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="username" autofocus>
        </label>
        <label>${t("auth.password")}
          <input type="password" name="password" required minlength="6" autocomplete="new-password">
        </label>
        <label>${t("auth.confirmPassword")}
          <input type="password" name="confirm" required minlength="6" autocomplete="new-password">
        </label>
        <button class="btn primary" type="submit">${t("auth.createAdmin")}</button>
      </form>
    </section>`;

  const form = root.querySelector("#setup-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = form.elements["username"].value.trim();
    const password = form.elements["password"].value;
    const confirm = form.elements["confirm"].value;

    if (!username) {
      toast(t("auth.chooseUsername"), "error");
      return;
    }
    if (password.length < 6) {
      toast(t("auth.passwordMin"), "error");
      return;
    }
    if (password !== confirm) {
      toast(t("auth.passwordMismatch"), "error");
      return;
    }

    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.setup({ username, password });
      toast(t("auth.adminCreated"));
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}
