/* Reusable accessible UI primitives (escaping, badges, toasts, modals, progress hydration). */
(function () {
  "use strict";

  const { icon } = window.KhidmatIcons;
  const { t } = window.KhidmatI18n;

  function esc(val) {
    return String(val ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[c]));
  }

  function statusClass(status) {
    const map = {
      Delivered: "badge-ok",
      Available: "badge-ok",
      Approved: "badge-info",
      "In Transit": "badge-info",
      "Pickup Confirmed": "badge-emerald",
      Assigned: "badge-emerald",
      "Partially Allocated": "badge-gold",
      Allocated: "badge-emerald",
      Pending: "badge-warn",
      "Needs Info": "badge-warn",
      Expired: "badge-danger",
      Rejected: "badge-danger",
      Failed: "badge-danger",
      Exception: "badge-danger",
      Withdrawn: "badge-muted",
      Cancelled: "badge-muted",
    };
    return map[status] || "badge-muted";
  }

  function statusBadge(status) {
    const label = t(`status.${status}`, status);
    return `<span class="badge ${statusClass(status)}">${esc(label)}</span>`;
  }

  function urgencyBadge(u) {
    const level = Number(u) || 1;
    if (level === 3) return `<span class="badge badge-danger">${esc(t("ben.urg3", "Critical"))}</span>`;
    if (level === 2) return `<span class="badge badge-warn">${esc(t("ben.urg2", "Urgent"))}</span>`;
    return `<span class="badge badge-muted">${esc(t("ben.urg1", "Standard"))}</span>`;
  }

  function langLabel(code) {
    const map = { en: "English", ur: "Urdu", roman_ur: "Roman Urdu", mixed: "Mixed" };
    return map[code] || String(code || "English");
  }

  function areaRelationLabel(code) {
    const map = {
      exact_area: "Same area",
      adjacent_zone: "Nearby area",
      city_wide: "City-wide",
      cross_town: "Cross-town",
    };
    return map[code] || "Area";
  }

  function aiSourceLabel(source) {
    if (source === "gemini") return "Gemini";
    if (source === "deterministic_fallback") return "Local summary";
    return source ? String(source) : "Summary";
  }

  function formatDate(iso) {
    if (!iso) return "Not set";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return esc(iso);
      return d.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return esc(iso);
    }
  }

  function expiryBadge(expiresAt, status) {
    if (!expiresAt) return '<span class="cell-meta">Non-expiring</span>';
    if (status === "Expired") return '<span class="badge badge-danger">Expired, blocked</span>';
    const msLeft = new Date(expiresAt).getTime() - Date.now();
    if (msLeft <= 0) return '<span class="badge badge-danger">Expired</span>';
    const hrs = Math.round(msLeft / 36e5);
    if (hrs <= 6) return `<span class="badge badge-danger">${hrs}h left (FEFO)</span>`;
    if (hrs <= 24) return `<span class="badge badge-warn">${hrs}h left</span>`;
    const days = Math.round(hrs / 24);
    return `<span class="badge badge-ok">${days}d left</span>`;
  }

  function toast(message, type = "info") {
    const root = document.getElementById("toast-root");
    if (!root) return;
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.setAttribute("role", type === "error" ? "alert" : "status");
    const ico = type === "error" ? "alert" : type === "success" ? "check" : "bell";
    el.innerHTML = `${icon(ico)}<span dir="auto">${esc(message)}</span>`;
    root.appendChild(el);
    setTimeout(() => el.remove(), type === "error" ? 5500 : 3800);
  }

  let activeModalClose = null;
  let lastFocused = null;

  function closeModal() {
    const root = document.getElementById("modal-root");
    if (!root) return;
    root.hidden = true;
    root.innerHTML = "";
    document.removeEventListener("keydown", onModalKey);
    if (activeModalClose) {
      const cb = activeModalClose;
      activeModalClose = null;
      cb();
    }
    if (lastFocused && typeof lastFocused.focus === "function") {
      lastFocused.focus();
      lastFocused = null;
    }
  }

  function onModalKey(ev) {
    if (ev.key === "Escape") {
      closeModal();
    }
  }

  function openModal({ title, bodyHtml, onMount, onClose }) {
    const root = document.getElementById("modal-root");
    if (!root) return;
    lastFocused = document.activeElement;
    activeModalClose = onClose || null;
    root.innerHTML = `
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title-el">
        <div class="modal-head">
          <h2 id="modal-title-el" class="modal-title">${esc(title)}</h2>
          <button type="button" class="icon-btn" id="modal-close-x" aria-label="${esc(t("common.close"))}">${icon("x")}</button>
        </div>
        <div id="modal-body">${bodyHtml}</div>
      </div>`;
    root.hidden = false;
    root.onclick = (e) => {
      if (e.target === root) closeModal();
    };
    const closeX = document.getElementById("modal-close-x");
    if (closeX) closeX.onclick = closeModal;
    document.addEventListener("keydown", onModalKey);
    if (typeof onMount === "function") onMount(root);
    const firstInput = root.querySelector("input, select, textarea, button:not(#modal-close-x)");
    if (firstInput) firstInput.focus();
  }

  function emptyState(title, subtitle, icoName = "inbox") {
    return `<div class="empty-state">${icon(icoName)}<strong>${esc(title)}</strong><p class="small mb-0">${esc(subtitle)}</p></div>`;
  }

  function hydrateBars(container) {
    if (!container) return;
    container.querySelectorAll("[data-pct]").forEach((el) => {
      const pct = Math.max(0, Math.min(100, Number(el.dataset.pct) || 0));
      el.style.width = `${pct}%`;
    });
  }

  function paginate(rows, page, pageSize) {
    const total = rows.length;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const safePage = Math.max(1, Math.min(page, totalPages));
    const start = (safePage - 1) * pageSize;
    return {
      items: rows.slice(start, start + pageSize),
      page: safePage,
      totalPages,
      total,
      start: total ? start + 1 : 0,
      end: Math.min(total, start + pageSize),
    };
  }

  function renderPagination(p, idPrefix) {
    if (p.total <= 10 && p.totalPages === 1) return "";
    return `<div class="pagination">
      <span>${esc(t("common.showing"))} <strong>${p.start} to ${p.end}</strong> ${esc(t("common.of"))} <strong>${p.total}</strong></span>
      <div class="pagination-btns">
        <button type="button" class="btn btn-secondary btn-sm" id="${idPrefix}-prev" ${p.page <= 1 ? "disabled" : ""}>${esc(t("common.prev"))}</button>
        <button type="button" class="btn btn-secondary btn-sm" id="${idPrefix}-next" ${p.page >= p.totalPages ? "disabled" : ""}>${esc(t("common.next"))}</button>
      </div>
    </div>`;
  }

  window.KhidmatUI = {
    esc,
    statusBadge,
    urgencyBadge,
    expiryBadge,
    formatDate,
    langLabel,
    areaRelationLabel,
    aiSourceLabel,
    toast,
    openModal,
    closeModal,
    emptyState,
    hydrateBars,
    paginate,
    renderPagination,
  };
})();
