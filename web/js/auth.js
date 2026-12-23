import { api } from "./api.js";
import { toast } from "./ui.js";

export function renderLogin(root, onSuccess) {
  root.innerHTML = `
    <section class="centered-card paper-card">
      <p><a class="back" href="#/">← Main app</a></p>
      <h1 class="hand-title">Log in</h1>
      <form id="login-form" autocomplete="off">
        <label>Username
          <input type="text" name="username" required autocomplete="username" autofocus>
        </label>
        <label>Password
          <input type="password" name="password" required autocomplete="current-password">
        </label>
        <button class="btn primary" type="submit">Log in</button>
      </form>
      <p class="muted small">No account? Ask your site admin to create one.</p>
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
      <p><a class="back" href="#/">← Main app</a></p>
      <h1 class="hand-title">Set up admin</h1>
      <p class="muted">Create the first admin account for this Treewise instance. This is only available once.</p>
      <form id="setup-form" autocomplete="off">
        <label>Admin username
          <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="username" autofocus>
        </label>
        <label>Password
          <input type="password" name="password" required minlength="6" autocomplete="new-password">
        </label>
        <label>Confirm password
          <input type="password" name="confirm" required minlength="6" autocomplete="new-password">
        </label>
        <button class="btn primary" type="submit">Create admin account</button>
      </form>
    </section>`;

  const form = root.querySelector("#setup-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = form.elements["username"].value.trim();
    const password = form.elements["password"].value;
    const confirm = form.elements["confirm"].value;

    if (!username) {
      toast("Choose an admin username", "error");
      return;
    }
    if (password.length < 6) {
      toast("Password must be at least 6 characters", "error");
      return;
    }
    if (password !== confirm) {
      toast("Passwords do not match", "error");
      return;
    }

    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await api.setup({ username, password });
      toast("Admin account created");
      await onSuccess();
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });
}
