import { api } from "./api.js";
import { escapeHtml, toast } from "./ui.js";
import { ledgerListHtml, wireLedgerListActions } from "./ledgers.js";
import { t } from "./i18n.js";

function openModal(innerHtml, wire) {
  const modalRoot = document.getElementById("modal-root");
  modalRoot.innerHTML = `
    <div class="modal-overlay" id="admin-modal-overlay">
      <div class="modal-card" role="dialog" aria-modal="true">${innerHtml}</div>
    </div>`;
  document.body.classList.add("modal-open");
  const overlay = document.getElementById("admin-modal-overlay");
  const close = () => {
    modalRoot.innerHTML = "";
    document.body.classList.remove("modal-open");
    document.removeEventListener("keydown", onKeyDown);
  };
  const onKeyDown = (event) => {
    if (event.key === "Escape") close();
  };
  document.addEventListener("keydown", onKeyDown);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  wire(modalRoot, close);
}

function userModal(user, onSaved) {
  const editing = Boolean(user);
  openModal(
    `
      <div class="modal-header">
        <h2>${t(editing ? "admin.editUser" : "admin.addUserTitle")}</h2>
        <button class="modal-close" type="button" data-cancel aria-label="${t("common.close")}">×</button>
      </div>
      <label>${t("admin.username")}
        <input type="text" name="username" required minlength="3" maxlength="60" autocomplete="off" value="${escapeHtml(user?.username || "")}" autofocus>
      </label>
      <label>${t(editing ? "admin.newPasswordKeep" : "admin.password")}
        <input type="password" name="password" ${editing ? "" : "required"} minlength="6" autocomplete="new-password">
      </label>
      <label>${t("admin.role")}
        <select name="role">
          <option value="member">${t("admin.roleMember")}</option>
          <option value="admin">${t("admin.roleAdmin")}</option>
        </select>
      </label>
      <div class="modal-actions">
        <button class="btn" type="button" data-cancel>${t("common.cancel")}</button>
        <button class="btn primary" type="button" data-save>${t("common.save")}</button>
      </div>`,
    (modalRoot, close) => {
      const usernameInput = modalRoot.querySelector('input[name="username"]');
      const passwordInput = modalRoot.querySelector('input[name="password"]');
      const roleSelect = modalRoot.querySelector('select[name="role"]');
      roleSelect.value = user?.role || "member";

      modalRoot.querySelectorAll("[data-cancel]").forEach((button) => {
        button.onclick = close;
      });
      modalRoot.querySelector("[data-save]").onclick = async () => {
        const username = usernameInput.value.trim();
        const password = passwordInput.value;
        const role = roleSelect.value;
        if (!username) return toast(t("admin.usernameRequired"), "error");
        if (!editing && !password) return toast(t("admin.passwordRequired"), "error");
        if (password && password.length < 6) return toast(t("admin.passwordMin"), "error");
        const button = modalRoot.querySelector("[data-save]");
        button.disabled = true;
        try {
          if (editing) {
            const body = { username, role };
            if (password) body.password = password;
            await api.updateUser(user.id, body);
          } else {
            await api.createUser({ username, password, role });
          }
          toast(t("admin.saved"));
          close();
          await onSaved();
        } catch (err) {
          toast(err.message, "error");
          button.disabled = false;
        }
      };
    }
  );
}

export async function renderAdmin(root, state) {
  root.innerHTML = `<div class="loading">${t("common.loadingAdmin")}</div>`;

  let users;
  let ledgers;
  try {
    [users, ledgers] = await Promise.all([api.users(), api.ledgers()]);
  } catch (err) {
    if (err.status === 401) return state.handleUnauthorized?.();
    if (err.status === 403) {
      location.hash = "#/";
      return;
    }
    root.innerHTML = `
      <section class="centered-card paper-card">
        <p><a class="back" href="#/">← ${t("common.home")}</a></p>
        <h1 class="hand-title">${t("admin.title")}</h1>
        <div class="error-box">${escapeHtml(err.message)}</div>
      </section>`;
    return;
  }

  const usersHtml = users
    .map(
      (user) => `<tr>
        <td><strong>${escapeHtml(user.username)}</strong></td>
        <td>${t(`role.${user.role}`)}</td>
        <td class="admin-actions-cell">
          <div class="admin-actions">
            <button class="btn small" type="button" data-edit-user="${escapeHtml(user.id)}">${t("admin.edit")}</button>
            <button class="btn small danger" type="button" data-del-user="${escapeHtml(user.id)}" ${
              user.id === state.user.id ? "disabled" : ""
            }>${t("ledgers.delete")}</button>
          </div>
        </td>
      </tr>`
    )
    .join("");

  const countText = t(
    ledgers.length === 1 ? "ledgers.countAllOne" : "ledgers.countAllMany",
    { count: ledgers.length }
  );

  root.innerHTML = `
    <div class="notebook-page">
      <header class="notebook-header">
        <div class="topline">
          <a class="back" href="#/">← ${t("common.home")}</a>
          <div class="header-actions">
            <button class="btn small" id="admin-refresh" type="button">${t("common.refresh")}</button>
          </div>
        </div>
        <h1 class="hand-title">${t("admin.title")}</h1>
        <p class="muted">${t("admin.signedIn", { username: `<strong>${escapeHtml(state.user.username)}</strong>` })}</p>
      </header>

      <section class="sheet-section">
        <div class="section-head">
          <h2>${t("admin.users")}</h2>
          <button class="btn small primary" id="add-user" type="button">${t("admin.addUser")}</button>
        </div>
        <div class="admin-table-wrap">
          <table class="admin-table">
            <thead><tr><th>${t("admin.username")}</th><th>${t("admin.role")}</th><th></th></tr></thead>
            <tbody>${usersHtml}</tbody>
          </table>
        </div>
      </section>

      <section class="sheet-section">
        <h2>${t("common.ledgersBack")}</h2>
        <p class="muted">${countText}</p>
        ${ledgerListHtml(ledgers)}
      </section>
    </div>`;

  const refresh = async () => {
    if (state.refreshSession) await state.refreshSession();
    await renderAdmin(root, state);
  };

  root.querySelector("#admin-refresh").addEventListener("click", refresh);
  root.querySelector("#add-user").addEventListener("click", () => userModal(null, refresh));
  root.querySelectorAll("[data-edit-user]").forEach((button) => {
    button.addEventListener("click", () => {
      const user = users.find((item) => item.id === button.dataset.editUser);
      if (user) userModal(user, refresh);
    });
  });
  root.querySelectorAll("[data-del-user]").forEach((button) => {
    button.addEventListener("click", async () => {
      const user = users.find((item) => item.id === button.dataset.delUser);
      if (!user || !confirm(t("admin.confirmDelete", { username: user.username }))) return;
      button.disabled = true;
      try {
        await api.deleteUser(user.id);
        toast(t("admin.userDeleted"));
        await refresh();
      } catch (err) {
        if (err.status === 401) return state.handleUnauthorized?.();
        toast(err.message, "error");
        button.disabled = false;
      }
    });
  });

  wireLedgerListActions(root, ledgers, refresh, state);
}
