import { renderLanding } from "./landing.js";
import { renderLedger } from "./ledger.js";
import { registerServiceWorker } from "./pwa.js";

const root = document.getElementById("view");

function closeModal() {
  const modalRoot = document.getElementById("modal-root");
  if (modalRoot) modalRoot.innerHTML = "";
  document.body.classList.remove("modal-open");
}

function route() {
  closeModal();
  const hash = location.hash.replace(/^#/, "");
  if (hash.startsWith("/l/")) {
    let id = hash.slice(3);
    try {
      id = decodeURIComponent(id);
    } catch {
      // Malformed escape sequence: let the ledger view show "not found".
    }
    renderLedger(root, id);
  } else {
    renderLanding(root);
  }
}

window.addEventListener("hashchange", route);
route();
registerServiceWorker();
