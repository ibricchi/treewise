import { api } from "./api.js";
import { toast } from "./ui.js";

export async function renderLanding(root) {
  root.innerHTML = `
    <section class="landing">
      <div class="landing-title">
        <h1 class="hand-title">Treewise</h1>
        <p>No accounts. Start a ledger or open one with a 5-word id.</p>
      </div>

      <div class="landing-grid">
        <form id="new-ledger-form" class="paper-card" autocomplete="off">
          <h2>New ledger</h2>
          <label>Ledger name
            <input type="text" name="name" required maxlength="80" autocomplete="off" data-lpignore="true" data-1p-ignore="true" placeholder="e.g. Summer trip">
          </label>
          <label>Password (optional)
            <input type="text" class="secret-input" name="ledger_secret" minlength="4" autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" data-lpignore="true" data-1p-ignore="true" data-bwignore="true" data-form-type="other" placeholder="Leave blank for no password">
          </label>
          <p class="muted small">Every currency is allowed by default. You can restrict currencies later in Settings.</p>
          <button class="btn primary" type="submit">Create ledger</button>
        </form>

        <form id="open-ledger-form" class="paper-card" autocomplete="off">
          <h2>Open ledger</h2>
          <p class="muted">Write in the ledger id you were given.</p>
          <label>Ledger id
            <input type="text" name="ledger_id" required autocomplete="off" data-lpignore="true" data-1p-ignore="true" spellcheck="false" placeholder="apple-river-cloud-stone-tree">
          </label>
          <button class="btn" type="submit">Open ledger</button>
        </form>
      </div>
    </section>
  `;

  document.getElementById("new-ledger-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button[type=submit]");
    const password = form.elements["ledger_secret"].value;
    const body = {
      name: form.elements["name"].value,
    };
    if (password) body.password = password;

    button.disabled = true;
    try {
      const ledger = await api.createLedger(body);
      location.hash = `#/l/${encodeURIComponent(ledger.id)}`;
    } catch (err) {
      toast(err.message, "error");
      button.disabled = false;
    }
  });

  document.getElementById("open-ledger-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const id = event.currentTarget.elements["ledger_id"].value.trim().toLowerCase();
    if (!id) {
      toast("Enter a ledger id", "error");
      return;
    }
    location.hash = `#/l/${encodeURIComponent(id)}`;
  });
}
