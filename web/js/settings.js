import { api } from "./api.js";
import { escapeHtml, toast } from "./ui.js";

export function renderSettings(root, state) {
  const user = state.user;
  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← Home</a>
        </div>
        <h1 class="hand-title">Settings</h1>
        <p class="muted">Signed in as <strong>${escapeHtml(user.username)}</strong> (${escapeHtml(user.role)})</p>
      </header>

      <section class="sheet-section">
        <h2>Profile</h2>
        <form id="profile-form" class="note-box" autocomplete="off">
          <label>Username
            <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="username" value="${escapeHtml(user.username)}">
          </label>
          <button class="btn primary" type="submit">Save username</button>
        </form>
      </section>

      <section class="sheet-section">
        <h2>Change password</h2>
        <form id="password-form" class="note-box" autocomplete="off">
          <label>Current password
            <input type="password" name="current_password" required autocomplete="current-password">
          </label>
          <label>New password
            <input type="password" name="new_password" required minlength="6" autocomplete="new-password">
          </label>
          <label>Confirm new password
            <input type="password" name="confirm" required minlength="6" autocomplete="new-password">
          </label>
          <button class="btn primary" type="submit">Change password</button>
        </form>
      </section>
    </div>`;

  const profileForm = root.querySelector("#profile-form");
  profileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = profileForm.elements["username"].value.trim();
    if (!username) {
      toast("Username required", "error");
      return;
    }
    if (username === state.user.username) {
      toast("That's already your username");
      return;
    }
    const button = profileForm.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const updated = await api.updateProfile({ username });
      state.user = updated;
      state.refreshChrome?.();
      toast("Username updated");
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
      toast("Fill in all password fields", "error");
      return;
    }
    if (next.length < 6) {
      toast("New password must be at least 6 characters", "error");
      return;
    }
    if (next !== confirm) {
      toast("New passwords do not match", "error");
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
      toast("Password changed");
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
