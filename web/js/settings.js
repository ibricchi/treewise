import { api } from "./api.js";
import { escapeHtml, toast } from "./ui.js";
import { t } from "./i18n.js";

export function renderSettings(root, state) {
  const user = state.user;
  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← ${t("common.home")}</a>
        </div>
        <h1 class="hand-title">${t("settings.title")}</h1>
        <p class="muted">${t("settings.signedIn", {
          username: `<strong>${escapeHtml(user.username)}</strong>`,
          role: escapeHtml(t(`role.${user.role}`)),
        })}</p>
      </header>

      <section class="sheet-section">
        <h2>${t("settings.profile")}</h2>
        <form id="profile-form" class="note-box" autocomplete="off">
          <label>${t("auth.username")}
            <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="username" value="${escapeHtml(user.username)}">
          </label>
          <button class="btn primary" type="submit">${t("settings.saveUsername")}</button>
        </form>
      </section>

      <section class="sheet-section">
        <h2>${t("settings.changePassword")}</h2>
        <form id="password-form" class="note-box" autocomplete="off">
          <label>${t("settings.currentPassword")}
            <input type="password" name="current_password" required autocomplete="current-password">
          </label>
          <label>${t("settings.newPassword")}
            <input type="password" name="new_password" required minlength="6" autocomplete="new-password">
          </label>
          <label>${t("settings.confirmNewPassword")}
            <input type="password" name="confirm" required minlength="6" autocomplete="new-password">
          </label>
          <button class="btn primary" type="submit">${t("settings.changePassword")}</button>
        </form>
      </section>
    </div>`;

  const profileForm = root.querySelector("#profile-form");
  profileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = profileForm.elements["username"].value.trim();
    if (!username) {
      toast(t("settings.usernameRequired"), "error");
      return;
    }
    if (username === state.user.username) {
      toast(t("settings.sameUsername"));
      return;
    }
    const button = profileForm.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const updated = await api.updateProfile({ username });
      state.user = updated;
      state.refreshChrome?.();
      toast(t("settings.usernameUpdated"));
    } catch (err) {
      if (err.status === 401) {
        state.handleUnauthorized?.();
        return;
      }
      toast(err.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  const passwordForm = root.querySelector("#password-form");
  passwordForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const current = passwordForm.elements["current_password"].value;
    const next = passwordForm.elements["new_password"].value;
    const confirm = passwordForm.elements["confirm"].value;
    if (!current || !next || !confirm) {
      toast(t("settings.fillPasswords"), "error");
      return;
    }
    if (next.length < 6) {
      toast(t("settings.newPasswordMin"), "error");
      return;
    }
    if (next !== confirm) {
      toast(t("settings.newPasswordsMismatch"), "error");
      return;
    }
    const button = passwordForm.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const updated = await api.updateProfile({
        current_password: current,
        new_password: next,
      });
      state.user = updated;
      passwordForm.reset();
      toast(t("settings.passwordChanged"));
    } catch (err) {
      if (err.status === 401) {
        state.handleUnauthorized?.();
        return;
      }
      toast(err.message, "error");
    } finally {
      button.disabled = false;
    }
  });
}
