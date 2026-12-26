/* Khidmat AI — Main multi-portal operations frontend (Admin, Donor, Beneficiary, Volunteer). */
(function () {
  "use strict";

  const api = window.KhidmatApi;
  const ui = window.KhidmatUI;
  const charts = window.KhidmatCharts;
  const i18n = window.KhidmatI18n;
  const { icon } = window.KhidmatIcons;
  const { esc, t } = { esc: ui.esc, t: i18n.t };

  const state = {
    meta: null,
    data: null,
    view: "overview",
    authTab: "login",
    sidebarCollapsed: false,
    mobileNavOpen: false,
    notifOpen: false,
    filters: {
      reqSearch: "",
      reqStatus: "",
      reqCat: "",
      reqPage: 1,
      donSearch: "",
      donStatus: "",
      donCat: "",
      donPage: 1,
      delStatus: "",
      delPage: 1,
      auditSearch: "",
      auditPage: 1,
    },
    lastAiResult: null,
  };

  function catLabel(catId) {
    const found = state.meta && state.meta.categories.find((c) => c.id === catId);
    return found ? found.label : (catId || "").replace(/_/g, " ");
  }

  function catOptions(selected) {
    const list = (state.meta && state.meta.categories) || [];
    return list
      .map((c) => `<option value="${esc(c.id)}" ${c.id === selected ? "selected" : ""}>${esc(c.label)}</option>`)
      .join("");
  }

  function unitOptions(selected) {
    const list = (state.meta && state.meta.units) || ["meals", "packs", "liters", "kits", "kg"];
    return list
      .map((u) => `<option value="${esc(u)}" ${u === selected ? "selected" : ""}>${esc(u)}</option>`)
      .join("");
  }

  function areaOptions(selected) {
    const list = (state.meta && state.meta.karachi_areas) || ["Karachi"];
    return list
      .map((a) => `<option value="${esc(a)}" ${a === selected ? "selected" : ""}>${esc(a)}</option>`)
      .join("");
  }

  function langSelectHtml(id) {
    const cur = i18n.getLang();
    return `<select id="${id}" class="lang-select" aria-label="Select language">
      <option value="en" ${cur === "en" ? "selected" : ""}>English</option>
      <option value="roman_ur" ${cur === "roman_ur" ? "selected" : ""}>Roman Urdu</option>
      <option value="ur" ${cur === "ur" ? "selected" : ""}>اردو</option>
    </select>`;
  }

  function bindLangSelect(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.onchange = async () => {
      i18n.setLang(el.value);
      if (state.data && state.data.user) {
        try {
          await api.post("/api/profile/language", { preferred_language: el.value });
        } catch {
          /* non-fatal preference sync */
        }
        renderShell();
      } else {
        renderAuth();
      }
    };
  }

  function getNavItems(role) {
    const d = state.data;
    if (role === "admin") {
      const pendingCount = (d.requests || []).filter((r) => r.status === "Pending" || r.status === "Needs Info").length;
      const matchCount = (d.matches || []).length;
      const excCount = (d.deliveries || []).filter((dl) => dl.status === "Failed").length;
      return [
        { id: "overview", label: t("nav.overview"), ico: "grid" },
        { id: "requests", label: t("nav.requests"), ico: "inbox", badge: pendingCount || null },
        { id: "allocations", label: t("nav.allocations"), ico: "check", badge: matchCount || null },
        { id: "donations", label: t("nav.donations"), ico: "package" },
        { id: "deliveries", label: t("nav.deliveries"), ico: "truck", badge: excCount || null },
        { id: "volunteers", label: t("nav.volunteers"), ico: "users" },
        { id: "analytics", label: t("nav.analytics"), ico: "chart" },
        { id: "audit", label: t("nav.audit"), ico: "shield" },
      ];
    }
    if (role === "donor") {
      return [
        { id: "overview", label: t("nav.overview"), ico: "grid" },
        { id: "new-donation", label: t("nav.newDonation"), ico: "plus" },
        { id: "donations", label: t("nav.myDonations"), ico: "package", badge: (d.donations || []).length || null },
        { id: "updates", label: t("nav.donorUpdates"), ico: "heart" },
      ];
    }
    if (role === "beneficiary") {
      const activeCount = (d.requests || []).filter((r) => !["Delivered", "Rejected", "Withdrawn"].includes(r.status)).length;
      return [
        { id: "overview", label: t("nav.overview"), ico: "grid" },
        { id: "new-request", label: t("nav.newRequest"), ico: "plus" },
        { id: "requests", label: t("nav.myRequests"), ico: "inbox", badge: activeCount || null },
      ];
    }
    const openTasks = (d.deliveries || []).filter((dl) => ["Assigned", "Pickup Confirmed", "In Transit"].includes(dl.status)).length;
    return [
      { id: "overview", label: t("nav.overview"), ico: "grid" },
      { id: "tasks", label: t("nav.activeTasks"), ico: "truck", badge: openTasks || null },
      { id: "history", label: t("nav.taskHistory"), ico: "history" },
    ];
  }

  function makeIdempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return `alloc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  }

  async function refreshData() {
    const data = await api.get("/api/data");
    state.data = data;
    api.setCsrfToken(data.csrf_token);
    if (data.user && data.user.preferred_language && !localStorage.getItem("khidmat_lang")) {
      i18n.setLang(data.user.preferred_language);
    }
    renderShell();
  }

  function showAuthError(msg) {
    const box = document.getElementById("auth-error");
    if (!box) return;
    if (!msg) {
      box.hidden = true;
      box.textContent = "";
    } else {
      box.hidden = false;
      box.innerHTML = `${icon("alert")}<span>${esc(msg)}</span>`;
    }
  }

  // ── Auth Screen ────────────────────────────────────────────────────────

  function renderAuth() {
    document.getElementById("app-shell").hidden = true;
    document.getElementById("main-content").innerHTML = "";
    const authEl = document.getElementById("auth-view");
    authEl.hidden = false;

    const demoEnabled = Boolean(state.meta && state.meta.demo_mode);
    const isReg = state.authTab === "register";

    authEl.innerHTML = `
      <section class="auth-hero">
        <div class="brand-lockup">
          <span class="brand-mark">${icon("brand")}</span>
          <div>
            <span class="brand-name">${esc(t("brandName"))}</span>
            <span class="brand-sub">${esc(t("brandSub"))}</span>
          </div>
        </div>
        <div class="hero-body">
          <div class="eyebrow">${icon("shield")} ${esc(t("heroEyebrow"))}</div>
          <h1 class="hero-title">${esc(t("heroTitle"))}</h1>
          <p class="hero-copy">${esc(t("heroCopy"))}</p>
          <div class="hero-pillars">
            <div class="pillar"><strong>${esc(t("pillar1Title"))}</strong><span>${esc(t("pillar1Body"))}</span></div>
            <div class="pillar"><strong>${esc(t("pillar2Title"))}</strong><span>${esc(t("pillar2Body"))}</span></div>
            <div class="pillar"><strong>${esc(t("pillar3Title"))}</strong><span>${esc(t("pillar3Body"))}</span></div>
            <div class="pillar"><strong>${esc(t("pillar4Title"))}</strong><span>${esc(t("pillar4Body"))}</span></div>
          </div>
        </div>
        <p class="hero-foot mb-0">${esc(t("heroFoot"))}</p>
      </section>

      <section class="auth-panel">
        <div class="auth-lang">${langSelectHtml("auth-lang-select")}</div>
        <div class="auth-card">
          <div class="auth-tabs" role="tablist">
            <button type="button" class="auth-tab ${!isReg ? "active" : ""}" id="tab-login" role="tab" aria-selected="${!isReg}">${esc(t("signIn"))}</button>
            <button type="button" class="auth-tab ${isReg ? "active" : ""}" id="tab-register" role="tab" aria-selected="${isReg}">${esc(t("createAccount"))}</button>
          </div>
          <h2>${esc(isReg ? t("registerTitle") : t("welcomeBack"))}</h2>
          <p class="muted small">${esc(isReg ? t("registerSub") : t("signInSub"))}</p>
          <div id="auth-error" class="inline-alert error" role="alert" hidden></div>

          ${isReg ? `
            <form id="register-form" novalidate>
              <div class="field">
                <label for="reg-name">${esc(t("username"))}</label>
                <input id="reg-name" name="name" type="text" autocomplete="username" minlength="3" maxlength="100" required placeholder="you@gmail.com or mustafa">
                <span class="hint">${esc(t("usernameHint"))}</span>
              </div>
              <div class="field">
                <label for="reg-display">${esc(t("displayName"))}</label>
                <input id="reg-display" name="display_name" type="text" maxlength="80" placeholder="e.g. Mustafa">
              </div>
              <div class="form-grid">
                <div class="field">
                  <label for="reg-role">${esc(t("role"))}</label>
                  <select id="reg-role" name="role">
                    <option value="donor">${esc(t("roles.donor"))}</option>
                    <option value="beneficiary">${esc(t("roles.beneficiary"))}</option>
                    <option value="volunteer">${esc(t("roles.volunteer"))}</option>
                  </select>
                </div>
                <div class="field">
                  <label for="reg-area">${esc(t("area"))}</label>
                  <select id="reg-area" name="service_area">${areaOptions("Korangi")}</select>
                </div>
              </div>
              <div class="field">
                <label for="reg-pw">${esc(t("password"))}</label>
                <input id="reg-pw" name="password" type="password" autocomplete="new-password" minlength="8" required>
                <span class="hint">${esc(t("passwordHint"))}</span>
              </div>
              <button type="submit" class="btn btn-primary btn-block btn-lg">${esc(t("createAccount"))}</button>
            </form>
          ` : `
            <form id="signin-form" novalidate>
              <div class="field">
                <label for="login-name">${esc(t("username"))}</label>
                <input id="login-name" name="name" type="text" autocomplete="username" maxlength="100" required placeholder="you@gmail.com or admin">
              </div>
              <div class="field">
                <label for="login-pw">${esc(t("password"))}</label>
                <input id="login-pw" name="password" type="password" autocomplete="current-password" required>
              </div>
              <button type="submit" class="btn btn-primary btn-block btn-lg">${esc(t("signIn"))}</button>
            </form>
            ${demoEnabled ? `
              <div class="demo-box">
                <div class="demo-box-title">${icon("key")} ${esc(t("demoQuickTitle"))}</div>
                <div class="demo-grid">
                  <button type="button" class="demo-chip" data-demo="admin">Admin<small>Operations Lead</small></button>
                  <button type="button" class="demo-chip" data-demo="donor">Donor<small>Al-Khair Kitchen</small></button>
                  <button type="button" class="demo-chip" data-demo="beneficiary">Beneficiary<small>Household Member</small></button>
                  <button type="button" class="demo-chip" data-demo="volunteer">Volunteer<small>Bilal Q., Rider</small></button>
                </div>
                <p class="muted small mt-2 mb-0" dir="auto">${esc(t("demoPasswordNote"))}</p>
              </div>
            ` : ""}
          `}
        </div>
      </section>`;

    bindLangSelect("auth-lang-select");
    document.getElementById("tab-login").onclick = () => { state.authTab = "login"; renderAuth(); };
    document.getElementById("tab-register").onclick = () => { state.authTab = "register"; renderAuth(); };

    const signinForm = document.getElementById("signin-form");
    if (signinForm) {
      signinForm.onsubmit = async (ev) => {
        ev.preventDefault();
        showAuthError("");
        const btn = signinForm.querySelector("button[type=submit]");
        btn.disabled = true;
        try {
          const res = await api.post("/api/login", Object.fromEntries(new FormData(signinForm)));
          api.setCsrfToken(res.csrf_token);
          state.view = "overview";
          await refreshData();
        } catch (err) {
          showAuthError(err.message);
        } finally {
          btn.disabled = false;
        }
      };
      authEl.querySelectorAll("[data-demo]").forEach((btn) => {
        btn.onclick = () => {
          document.getElementById("login-name").value = btn.dataset.demo;
          document.getElementById("login-pw").value = "Demo12345!";
        };
      });
    }

    const regForm = document.getElementById("register-form");
    if (regForm) {
      regForm.onsubmit = async (ev) => {
        ev.preventDefault();
        showAuthError("");
        const btn = regForm.querySelector("button[type=submit]");
        btn.disabled = true;
        try {
          const payload = Object.fromEntries(new FormData(regForm));
          payload.preferred_language = i18n.getLang();
          const res = await api.post("/api/register", payload);
          api.setCsrfToken(res.csrf_token);
          state.authTab = "login";
          state.view = "overview";
          await refreshData();
          ui.toast("Account created successfully.", "success");
        } catch (err) {
          showAuthError(err.message);
        } finally {
          btn.disabled = false;
        }
      };
    }
  }

  // ── Authenticated Shell ────────────────────────────────────────────────

  function renderShell() {
    const authEl = document.getElementById("auth-view");
    authEl.hidden = true;
    authEl.innerHTML = "";
    const shell = document.getElementById("app-shell");
    shell.hidden = false;

    const d = state.data;
    const u = d.user;
    const navItems = getNavItems(d.role);
    if (!navItems.some((item) => item.id === state.view)) {
      state.view = navItems[0].id;
    }

    const sidebar = document.getElementById("sidebar");
    sidebar.className = `sidebar${state.sidebarCollapsed ? " collapsed" : ""}${state.mobileNavOpen ? " open" : ""}`;
    const backdrop = document.getElementById("sidebar-backdrop");
    backdrop.hidden = !state.mobileNavOpen;
    backdrop.onclick = () => { state.mobileNavOpen = false; renderShell(); };

    const initials = (u.display_name || u.name || "U")
      .split(/\s+/)
      .slice(0, 2)
      .map((p) => p[0] || "")
      .join("")
      .toUpperCase();

    sidebar.innerHTML = `
      <div class="sidebar-head">
        <div class="brand-lockup">
          <span class="brand-mark">${icon("brand")}</span>
          <div class="brand-text">
            <span class="brand-name">${esc(t("brandName"))}</span>
            <span class="brand-sub">${esc(t("brandSub"))}</span>
          </div>
        </div>
        <button type="button" class="collapse-btn" id="collapse-sidebar-btn" aria-label="Toggle sidebar">${icon("chevronLeft")}</button>
      </div>
      <button type="button" class="sidebar-role-card" id="open-profile-btn" title="${esc(t("accountSecurity"))}">
        <span class="role-avatar">${esc(initials)}</span>
        <div class="role-meta">
          <strong>${esc(u.display_name)}</strong>
          <span>${esc(t(`roles.${u.role}`, u.role))}</span>
        </div>
      </button>
      <div class="sidebar-section-label">${esc(t("workspace"))}</div>
      <nav class="sidebar-nav" aria-label="Main navigation">
        ${navItems
          .map(
            (item) => `
          <button type="button" class="nav-item ${state.view === item.id ? "active" : ""}" data-nav="${esc(item.id)}" title="${esc(item.label)}">
            ${icon(item.ico)}
            <span class="nav-label">${esc(item.label)}</span>
            ${item.badge ? `<span class="nav-badge">${item.badge}</span>` : ""}
          </button>`
          )
          .join("")}
      </nav>
      <div class="sidebar-foot">
        <button type="button" class="nav-item" id="sidebar-logout-btn">${icon("logout")}<span class="nav-label">${esc(t("signOut"))}</span></button>
      </div>`;

    sidebar.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.onclick = () => {
        state.view = btn.dataset.nav;
        state.mobileNavOpen = false;
        state.notifOpen = false;
        renderShell();
        window.scrollTo({ top: 0, behavior: "auto" });
      };
    });
    const colBtn = document.getElementById("collapse-sidebar-btn");
    if (colBtn) {
      colBtn.onclick = () => { state.sidebarCollapsed = !state.sidebarCollapsed; renderShell(); };
    }
    document.getElementById("sidebar-logout-btn").onclick = handleLogout;
    document.getElementById("open-profile-btn").onclick = openAccountSecurityModal;

    const currentItem = navItems.find((i) => i.id === state.view) || navItems[0];
    const unread = d.unread_notifications || 0;
    const topbar = document.getElementById("topbar");
    topbar.innerHTML = `
      <div class="topbar-left">
        <button type="button" class="icon-btn mobile-menu-btn" id="mobile-menu-btn" aria-label="Open menu">${icon("menu")}</button>
        <div class="breadcrumb">
          <span class="bc-root">${esc(t("brandName"))}</span>
          <span class="bc-root">/</span>
          <span class="bc-root">${esc(t(`roles.${d.role}`, d.role))}</span>
          <span class="bc-root">/</span>
          <strong>${esc(currentItem.label)}</strong>
        </div>
      </div>
      <div class="topbar-right">
        ${langSelectHtml("top-lang-select")}
        <div class="notif-wrap">
          <button type="button" class="icon-btn" id="notif-btn" aria-label="${esc(t("common.notifications"))}" aria-expanded="${state.notifOpen}">
            ${icon("bell")}
            ${unread ? `<span class="notif-dot">${unread > 9 ? "9+" : unread}</span>` : ""}
          </button>
          ${state.notifOpen ? renderNotifPopover() : ""}
        </div>
        <button type="button" class="icon-btn" id="refresh-btn" aria-label="${esc(t("common.refresh"))}" title="${esc(t("common.refresh"))}">${icon("refresh")}</button>
      </div>`;

    document.getElementById("mobile-menu-btn").onclick = () => { state.mobileNavOpen = !state.mobileNavOpen; renderShell(); };
    bindLangSelect("top-lang-select");
    document.getElementById("refresh-btn").onclick = async () => {
      try {
        await refreshData();
        ui.toast("Workspace refreshed.", "info");
      } catch (err) {
        ui.toast(err.message, "error");
      }
    };
    document.getElementById("notif-btn").onclick = (ev) => {
      ev.stopPropagation();
      state.notifOpen = !state.notifOpen;
      renderShell();
    };
    const markReadBtn = document.getElementById("mark-read-btn");
    if (markReadBtn) {
      markReadBtn.onclick = async () => {
        try {
          await api.post("/api/notifications/read", {});
          state.notifOpen = false;
          await refreshData();
        } catch (err) {
          ui.toast(err.message, "error");
        }
      };
    }

    const demoBanner = document.getElementById("demo-banner");
    if (d.has_demo_data || (state.meta && state.meta.demo_mode)) {
      demoBanner.hidden = false;
      demoBanner.innerHTML = `${icon("alert")}<span>${esc(t("demoBanner"))}</span>`;
    } else {
      demoBanner.hidden = true;
    }

    document.getElementById("footer-copy").textContent = t("footer");

    const main = document.getElementById("main-content");
    if (d.role === "admin") renderAdminView(main);
    else if (d.role === "donor") renderDonorView(main);
    else if (d.role === "beneficiary") renderBeneficiaryView(main);
    else renderVolunteerView(main);

    ui.hydrateBars(main);
  }

  function renderNotifPopover() {
    const items = (state.data && state.data.notifications) || [];
    return `
      <div class="notif-popover" role="region" aria-label="${esc(t("common.notifications"))}">
        <div class="notif-head">
          <strong>${esc(t("common.notifications"))}</strong>
          ${items.length ? `<button type="button" class="btn btn-ghost btn-sm" id="mark-read-btn">${esc(t("common.markAllRead"))}</button>` : ""}
        </div>
        ${items.length
          ? items
              .slice(0, 12)
              .map(
                (n) => `
            <div class="notif-item ${n.is_read ? "" : "unread"}">
              <strong>${esc(n.title)}</strong>
              <div>${esc(n.message)}</div>
              <small>${esc(ui.formatDate(n.created_at))}</small>
            </div>`
              )
              .join("")
          : `<div class="notif-item muted">${esc(t("common.noNotifications"))}</div>`}
      </div>`;
  }

  function openAccountSecurityModal() {
    const u = state.data.user;
    ui.openModal({
      title: t("accountSecurity"),
      bodyHtml: `
        <div class="inline-alert info">
          ${icon("shield")}
          <div>
            <strong>${esc(u.display_name)}</strong> (<span class="mono">@${esc(u.name)}</span>)<br>
            <span class="small">${esc(t(`roles.${u.role}`, u.role))}, ${esc(u.service_area)}</span>
          </div>
        </div>
        <form id="change-pw-form">
          <div class="field">
            <label for="cp-current">${esc(t("currentPassword"))}</label>
            <input id="cp-current" name="current_password" type="password" autocomplete="current-password" required>
          </div>
          <div class="field">
            <label for="cp-new">${esc(t("newPassword"))}</label>
            <input id="cp-new" name="new_password" type="password" autocomplete="new-password" minlength="8" required>
            <span class="hint">${esc(t("passwordHint"))}</span>
          </div>
          <div class="modal-foot">
            <button type="button" class="btn btn-secondary" id="cp-cancel">${esc(t("common.cancel"))}</button>
            <button type="submit" class="btn btn-primary">${icon("key")} ${esc(t("changePassword"))}</button>
          </div>
        </form>`,
      onMount: (root) => {
        root.querySelector("#cp-cancel").onclick = ui.closeModal;
        root.querySelector("#change-pw-form").onsubmit = async (ev) => {
          ev.preventDefault();
          const btn = ev.target.querySelector("button[type=submit]");
          btn.disabled = true;
          try {
            const fd = new FormData(ev.target);
            await api.post("/api/password", {
              current_password: fd.get("current_password"),
              new_password: fd.get("new_password"),
            });
            ui.closeModal();
            ui.toast("Password updated. Other active sessions were signed out.", "success");
          } catch (err) {
            ui.toast(err.message, "error");
            btn.disabled = false;
          }
        };
      },
    });
  }

  async function handleLogout() {
    try {
      await api.post("/api/logout", {});
    } catch {
      /* ignore network hiccup on logout */
    }
    api.setCsrfToken(null);
    state.data = null;
    state.lastAiResult = null;
    state.authTab = "login";
    state.notifOpen = false;
    state.mobileNavOpen = false;
    renderAuth();
  }

  // ── ADMIN PORTAL ───────────────────────────────────────────────────────

  function kpiCard(label, value, sub, ico, tone = "") {
    return `
      <article class="kpi-card ${tone}">
        <div class="kpi-top">
          <span class="kpi-label">${esc(label)}</span>
          <span class="kpi-icon">${icon(ico)}</span>
        </div>
        <div class="kpi-value">${esc(value)}</div>
        <div class="kpi-sub">${esc(sub)}</div>
      </article>`;
  }

  function renderAdminView(root) {
    const v = state.view;
    if (v === "overview") return renderAdminOverview(root);
    if (v === "requests") return renderAdminRequests(root);
    if (v === "allocations") return renderAdminAllocations(root);
    if (v === "donations") return renderAdminDonations(root);
    if (v === "deliveries") return renderAdminDeliveries(root);
    if (v === "volunteers") return renderAdminVolunteers(root);
    if (v === "analytics") return renderAdminAnalytics(root);
    if (v === "audit") return renderAdminAudit(root);
  }

  function renderAdminOverview(root) {
    const a = state.data.analytics;
    const matches = state.data.matches || [];
    const audit = (state.data.audit || []).slice(0, 6);
    const failedCount = a.failed_deliveries || 0;
    const expiredCount = a.expired_batches || 0;

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Operations Overview</h1>
          <p class="page-desc">Current Karachi requests, stock safety alerts, and matches waiting for approval.</p>
        </div>
        <div class="page-actions">
          <button type="button" class="btn btn-secondary" id="go-requests-btn">${icon("inbox")} Review Queue (${a.pending_requests})</button>
          <button type="button" class="btn btn-primary" id="go-alloc-btn">${icon("check")} Allocation Review (${matches.length})</button>
        </div>
      </div>

      ${failedCount || expiredCount ? `
        <div class="inline-alert warn">
          ${icon("alert")}
          <div>
            <strong>Operational attention required:</strong>
            ${failedCount ? `${failedCount} failed delivery exception(s) await resolution. ` : ""}
            ${expiredCount ? `${expiredCount} expired donation batch(es) automatically blocked from matching.` : ""}
          </div>
        </div>` : ""}

      <div class="kpi-grid">
        ${kpiCard("Total Requests", a.total_requests, `${a.pending_requests} pending, ${a.approved_requests} approved`, "inbox")}
        ${kpiCard("Available Inventory", a.available_stock, `${a.allocated_stock} units allocated (${a.utilization_rate}%)`, "package", "gold")}
        ${kpiCard("Deliveries in Progress", a.in_progress_deliveries, `${a.pending_pickups} awaiting pickup`, "truck")}
        ${kpiCard("Completed Deliveries", a.completed_deliveries, `${a.fulfillment_rate}% fulfillment rate`, "check")}
      </div>

      <div class="grid-2">
        <section class="card">
          <div class="card-head">
            <div><h2 class="card-title">Request vs Delivery Trend</h2><p class="card-sub">Past 7 days from recorded timestamps</p></div>
          </div>
          ${charts.trendChart(a.trend)}
        </section>
        <section class="card">
          <div class="card-head">
            <div><h2 class="card-title">Fulfillment Pipeline</h2><p class="card-sub">Current distribution across operational stages</p></div>
          </div>
          ${charts.pipelineChart(a.pipeline)}
        </section>
      </div>

      <div class="grid-2">
        <section class="card">
          <div class="card-head">
            <div><h2 class="card-title">Inventory by Category</h2><p class="card-sub">Unexpired allocatable stock vs total requests</p></div>
          </div>
          ${charts.categoryChart(a.by_category)}
        </section>
        <section class="card">
          <div class="card-head">
            <div><h2 class="card-title">Recent Audit Activity</h2><p class="card-sub">Recorded operational actions & human decisions</p></div>
            <button type="button" class="btn btn-ghost btn-sm" id="view-all-audit">View all</button>
          </div>
          ${audit.length
            ? `<div class="table-wrap"><table><thead><tr><th>Event</th><th>Actor</th><th>Detail</th><th>Time</th></tr></thead><tbody>
                ${audit.map((x) => `<tr><td class="mono">${esc(x.event)}</td><td>${esc(x.actor_name)}</td><td class="small">${esc(x.detail || "None")}</td><td class="small muted">${esc(ui.formatDate(x.created_at))}</td></tr>`).join("")}
              </tbody></table></div>`
            : ui.emptyState("No audit entries yet", "Operational actions will appear here.", "shield")}
        </section>
      </div>`;

    document.getElementById("go-requests-btn").onclick = () => { state.view = "requests"; renderShell(); };
    document.getElementById("go-alloc-btn").onclick = () => { state.view = "allocations"; renderShell(); };
    document.getElementById("view-all-audit").onclick = () => { state.view = "audit"; renderShell(); };
  }

  function renderAdminRequests(root) {
    const f = state.filters;
    const all = state.data.requests || [];
    const filtered = all.filter((r) => {
      if (f.reqStatus && r.status !== f.reqStatus) return false;
      if (f.reqCat && r.category !== f.reqCat) return false;
      if (f.reqSearch) {
        const hay = `${r.ref_code} ${r.description} ${r.area} ${r.owner_label}`.toLowerCase();
        if (!hay.includes(f.reqSearch.toLowerCase())) return false;
      }
      return true;
    });
    const pg = ui.paginate(filtered, f.reqPage, 10);

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Beneficiary Requests Queue</h1>
          <p class="page-desc">Review, triage with privacy-safe AI assistance, inspect duplicate warnings, and record human decisions.</p>
        </div>
      </div>
      <section class="card">
        <div class="toolbar">
          <input type="search" id="req-search" class="search-input" placeholder="${esc(t("common.search"))}" value="${esc(f.reqSearch)}">
          <select id="req-status-filter" aria-label="Filter by status">
            <option value="">${esc(t("common.allStatuses"))}</option>
            ${["Pending", "Needs Info", "Approved", "Partially Allocated", "Assigned", "Pickup Confirmed", "In Transit", "Delivered", "Exception", "Rejected", "Withdrawn"]
              .map((s) => `<option value="${s}" ${f.reqStatus === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
          <select id="req-cat-filter" aria-label="Filter by category">
            <option value="">${esc(t("common.allCategories"))}</option>
            ${catOptions(f.reqCat)}
          </select>
        </div>
        ${pg.items.length
          ? `<div class="table-wrap"><table>
              <thead><tr><th>Ref</th><th>Request & Area</th><th>Category / Need</th><th>Urgency</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                ${pg.items.map((r) => `
                  <tr>
                    <td class="mono cell-primary">${esc(r.ref_code)}<span class="cell-meta">${esc(ui.langLabel(r.language))}</span>${r.is_demo ? ' <span class="badge badge-gold">Demo</span>' : ""}</td>
                    <td>
                      <div class="cell-primary" dir="auto">${esc(r.description)}</div>
                      <span class="cell-meta">${icon("mapPin")} ${esc(r.area)}, household of ${r.household_size}, ${esc(ui.formatDate(r.created_at))}</span>
                      ${r.duplicate_of ? `<span class="badge badge-warn mt-2">Possible duplicate of #${r.duplicate_of}</span>` : ""}
                      ${r.review_reason ? `<span class="cell-meta">Decision: ${esc(r.review_reason)}</span>` : ""}
                    </td>
                    <td class="tabular">${esc(catLabel(r.category))}<span class="cell-meta">${r.quantity_allocated}/${r.quantity} ${esc(r.unit)} allocated</span></td>
                    <td>${ui.urgencyBadge(r.urgency)}</td>
                    <td>${ui.statusBadge(r.status)}</td>
                    <td>
                      <div class="row-actions">
                        <button type="button" class="btn btn-secondary btn-sm" data-ai-req="${r.id}">${icon("sparkles")} Summarize</button>
                        ${!["Assigned", "Pickup Confirmed", "In Transit", "Delivered", "Withdrawn"].includes(r.status)
                          ? `<button type="button" class="btn btn-primary btn-sm" data-review-req="${r.id}">Review</button>`
                          : ""}
                      </div>
                    </td>
                  </tr>`).join("")}
              </tbody>
            </table></div>${ui.renderPagination(pg, "req-pg")}`
          : ui.emptyState(t("common.noRecords"), t("common.noRecordsSub"))}
      </section>`;

    const restoreFocus = (id, pos) => {
      const el = document.getElementById(id);
      if (el) { el.focus(); try { el.setSelectionRange(pos, pos); } catch { /* ignore */ } }
    };
    document.getElementById("req-search").oninput = (e) => {
      const pos = e.target.selectionStart || 0;
      f.reqSearch = e.target.value; f.reqPage = 1; renderAdminRequests(root); restoreFocus("req-search", pos);
    };
    document.getElementById("req-status-filter").onchange = (e) => { f.reqStatus = e.target.value; f.reqPage = 1; renderAdminRequests(root); };
    document.getElementById("req-cat-filter").onchange = (e) => { f.reqCat = e.target.value; f.reqPage = 1; renderAdminRequests(root); };
    const prev = document.getElementById("req-pg-prev"); if (prev) prev.onclick = () => { f.reqPage--; renderAdminRequests(root); };
    const next = document.getElementById("req-pg-next"); if (next) next.onclick = () => { f.reqPage++; renderAdminRequests(root); };

    root.querySelectorAll("[data-review-req]").forEach((btn) => {
      btn.onclick = () => openReviewModal(Number(btn.dataset.reviewReq));
    });
    root.querySelectorAll("[data-ai-req]").forEach((btn) => {
      btn.onclick = () => openAdminAiModal(Number(btn.dataset.aiReq));
    });
  }

  function openReviewModal(reqId) {
    const req = (state.data.requests || []).find((r) => r.id === reqId);
    if (!req) return;
    ui.openModal({
      title: `Review ${req.ref_code}`,
      bodyHtml: `
        <p class="small muted">${esc(req.description)}</p>
        ${req.context_note ? `<p class="small">${esc(req.context_note)}</p>` : ""}
        <form id="review-form">
          <div class="field">
            <label for="rev-decision">Administrative decision</label>
            <select id="rev-decision" name="decision" required>
              <option value="Approved" ${req.status === "Pending" || req.status === "Approved" ? "selected" : ""}>Approve for Allocation</option>
              <option value="Needs Info">Needs More Information</option>
              <option value="Rejected">Reject (reason recorded & shown to beneficiary)</option>
              <option value="Pending">Return to Pending</option>
            </select>
          </div>
          <div class="field">
            <label for="rev-reason">Recorded explanation (shared transparently)</label>
            <textarea id="rev-reason" name="reason" required minlength="4" maxlength="400" placeholder="Record clear operational reasoning..."></textarea>
          </div>
          ${req.duplicate_of ? `<label class="checkbox-row field"><input type="checkbox" name="clear_duplicate"> Clear duplicate warning after manual verification</label>` : ""}
          <div class="modal-foot">
            <button type="button" class="btn btn-secondary" id="rev-cancel">${esc(t("common.cancel"))}</button>
            <button type="submit" class="btn btn-primary">Record Decision</button>
          </div>
        </form>`,
      onMount: (root) => {
        root.querySelector("#rev-cancel").onclick = ui.closeModal;
        root.querySelector("#review-form").onsubmit = async (ev) => {
          ev.preventDefault();
          const btn = ev.target.querySelector("button[type=submit]");
          btn.disabled = true;
          try {
            const fd = new FormData(ev.target);
            await api.post(`/api/requests/${req.id}/review`, {
              decision: fd.get("decision"),
              reason: fd.get("reason"),
              clear_duplicate: fd.get("clear_duplicate") === "on",
            });
            ui.closeModal();
            ui.toast(`Decision recorded for ${req.ref_code}.`, "success");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
            btn.disabled = false;
          }
        };
      },
    });
  }

  function openAdminAiModal(reqId) {
    const req = (state.data.requests || []).find((r) => r.id === reqId);
    if (!req) return;
    ui.openModal({
      title: `Summarize Request ${req.ref_code}`,
      bodyHtml: `
        <p class="small muted">Personal details are stripped first. ${state.meta.gemini_configured ? "Google Gemini is connected." : "Gemini is not connected, so a local summary will be used."}</p>
        <div class="inline-alert info">${icon("shield")}<span>Summaries never approve, rank, or deny assistance.</span></div>
        <div id="admin-ai-output"><button type="button" class="btn btn-primary btn-block" id="run-admin-ai">${icon("sparkles")} Confirm & Summarize</button></div>`,
      onMount: (root) => {
        root.querySelector("#run-admin-ai").onclick = async (ev) => {
          ev.target.disabled = true;
          try {
            const res = await api.post("/api/ai/analyze", {
              consent: true,
              request_id: req.id,
              description: req.description,
              area: req.area,
              category: req.category,
            });
            root.querySelector("#admin-ai-output").innerHTML = renderAiResultCard(res);
          } catch (err) {
            ui.toast(err.message, "error");
            ev.target.disabled = false;
          }
        };
      },
    });
  }

  function renderAiResultCard(res) {
    const srcBadge = res.source === "gemini"
      ? `<span class="badge badge-ok">Gemini (${esc(res.model || "live")})</span>`
      : `<span class="badge badge-gold">Local summary</span>`;
    const dupes = res.potential_duplicates || [];
    const pii = res.pii_redacted || [];
    return `
      <div class="ai-box">
        <div class="ai-box-head">
          <strong>Request Summary</strong>
          ${srcBadge}
        </div>
        <p class="mb-0" dir="auto">${esc(res.english_summary)}</p>
        <div class="ai-meta-tags">
          <span class="badge badge-emerald">Language: ${esc(ui.langLabel(res.language_detected))}</span>
          <span class="badge badge-info">Category: ${esc(catLabel(res.category_suggested))}</span>
          <span class="badge badge-muted">Urgency cue: ${esc(res.urgency_signal)}</span>
          ${res.extracted_quantity ? `<span class="badge badge-muted">Qty hint: ${res.extracted_quantity}</span>` : ""}
          ${res.extracted_area ? `<span class="badge badge-muted">Area: ${esc(res.extracted_area)}</span>` : ""}
          ${pii.length ? `<span class="badge badge-ok">Hidden before send: ${esc(pii.join(", "))}</span>` : ""}
          ${(res.safety_flags || []).map((fl) => `<span class="badge badge-danger">Review flag: ${esc(fl.replace(/_/g, " "))}</span>`).join("")}
        </div>
        ${dupes.length ? `<div class="inline-alert warn mt-3 mb-0">${icon("alert")}<span>Possible open duplicate: ${dupes.map((d) => `${esc(d.ref_code)} (${Math.round(d.similarity * 100)}%)`).join(", ")}</span></div>` : ""}
        <p class="cell-meta mt-2 mb-0">${esc(res.disclaimer)}</p>
      </div>`;
  }

  function renderAdminAllocations(root) {
    const matches = state.data.matches || [];
    const volunteers = (state.data.volunteers || []).filter((v) => v.is_active);
    const openReqs = (state.data.requests || []).filter((r) => ["Pending", "Approved", "Partially Allocated"].includes(r.status));
    const availDons = (state.data.donations || []).filter((d) => ["Available", "Partially Allocated"].includes(d.status) && d.quantity > 0);

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Allocation Review</h1>
          <p class="page-desc">Clear, rule-based matches ranked by urgency, wait time, household size, category, area, and expiry. Staff approve every dispatch.</p>
        </div>
      </div>

      <section class="card">
        <div class="card-head">
          <div><h2 class="card-title">Suggested Matches (${matches.length})</h2><p class="card-sub">Scoring never uses religion, ethnicity, gender, or politics.</p></div>
        </div>
        ${matches.length
          ? matches.map((m, idx) => `
            <article class="match-card">
              <div>${charts.scoreRing(m.score)}<div class="score-ring-lbl">Score / 100</div></div>
              <div>
                <div class="row-actions">
                  <span class="mono cell-primary">${esc(m.donation_ref)}</span>
                  <span class="muted small">to</span>
                  <span class="mono cell-primary">${esc(m.request_ref)}</span>
                  <span class="badge ${m.fulfillment_type === "full" ? "badge-ok" : "badge-gold"}">${m.fulfillment_type === "full" ? "Full match" : "Partial match"}</span>
                  ${ui.urgencyBadge(m.urgency)}
                </div>
                <p class="small mt-2 mb-0">${esc(m.reason)}</p>
                <div class="factor-grid">
                  <div class="factor-item">Urgency: <strong>${m.factors.urgency}/30</strong><div class="bar-track"><div class="bar-fill danger" data-pct="${(m.factors.urgency / 30) * 100}"></div></div></div>
                  <div class="factor-item">Wait (${m.factors.hours_waiting}h): <strong>${m.factors.wait_time}/20</strong><div class="bar-track"><div class="bar-fill info" data-pct="${(m.factors.wait_time / 20) * 100}"></div></div></div>
                  <div class="factor-item">Household (${m.household_size}): <strong>${m.factors.household_need}/10</strong><div class="bar-track"><div class="bar-fill" data-pct="${(m.factors.household_need / 10) * 100}"></div></div></div>
                  <div class="factor-item">Category Match: <strong>${m.factors.category_match}/15</strong><div class="bar-track"><div class="bar-fill" data-pct="${(m.factors.category_match / 15) * 100}"></div></div></div>
                  <div class="factor-item">${esc(ui.areaRelationLabel(m.factors.area_relation))}: <strong>${m.factors.area_proximity}/15</strong><div class="bar-track"><div class="bar-fill gold" data-pct="${(m.factors.area_proximity / 15) * 100}"></div></div></div>
                  <div class="factor-item">Expiry Priority: <strong>${m.factors.fefo_expiry}/10</strong><div class="bar-track"><div class="bar-fill gold" data-pct="${(m.factors.fefo_expiry / 10) * 100}"></div></div></div>
                </div>
                <p class="cell-meta mt-2 mb-0">Stock: ${m.available_stock} ${esc(m.unit)}, Need: ${m.remaining_need} ${esc(m.unit)}, Route: ${esc(m.donation_area)} to ${esc(m.request_area)}</p>
              </div>
              <form class="match-action-box" data-match-form="${idx}">
                <input type="hidden" name="request" value="${m.request}">
                <input type="hidden" name="donation" value="${m.donation}">
                <div class="field"><label for="mv-${idx}">Assign Volunteer</label>
                  <select id="mv-${idx}" name="volunteer" required>
                    ${volunteers.map((v) => `<option value="${v.id}">${esc(v.display_name)}</option>`).join("")}
                  </select>
                </div>
                <div class="field"><label for="mq-${idx}">Allocate Qty (${esc(m.unit)})</label>
                  <input id="mq-${idx}" name="quantity" type="number" min="1" max="${m.recommended_quantity}" value="${m.recommended_quantity}" required>
                </div>
                <div class="field"><label for="mr-${idx}">Approval Reason</label>
                  <input id="mr-${idx}" name="reason" type="text" maxlength="300" required value="Approved (score ${m.score})">
                </div>
                <div class="field"><label for="route-${idx}">Pickup and meeting points</label><input id="route-${idx}" name="pickup_instructions" maxlength="300" placeholder="Public landmarks only"></div>
                <button type="submit" class="btn btn-primary btn-block" ${!volunteers.length ? "disabled" : ""}>${icon("check")} Approve & Dispatch</button>
              </form>
            </article>`).join("")
          : ui.emptyState("No automatic matches right now", "Add compatible unexpired donations or review pending requests.", "sparkles")}
      </section>

      <section class="card">
        <div class="card-head"><div><h2 class="card-title">Manual Allocation Override</h2><p class="card-sub">Explicitly pair compatible inventory and dispatch a volunteer.</p></div></div>
        ${openReqs.length && availDons.length && volunteers.length
          ? `<form id="manual-alloc-form">
              <div class="form-grid-3">
                <div class="field"><label for="ma-req">Request</label>
                  <select id="ma-req" name="request" required>${openReqs.map((r) => `<option value="${r.id}">${esc(r.ref_code)} (${esc(catLabel(r.category))}, ${r.quantity - r.quantity_allocated} ${esc(r.unit)} left, ${esc(r.area)})</option>`).join("")}</select>
                </div>
                <div class="field"><label for="ma-don">Donation</label>
                  <select id="ma-don" name="donation" required>${availDons.map((d) => `<option value="${d.id}">${esc(d.ref_code)} (${esc(catLabel(d.category))}, ${d.quantity} ${esc(d.unit)}, ${esc(d.area)})</option>`).join("")}</select>
                </div>
                <div class="field"><label for="ma-vol">Volunteer</label>
                  <select id="ma-vol" name="volunteer" required>${volunteers.map((v) => `<option value="${v.id}">${esc(v.display_name)}</option>`).join("")}</select>
                </div>
              </div>
              <div class="form-grid">
                <div class="field"><label for="ma-qty">Quantity (optional partial)</label><input id="ma-qty" name="quantity" type="number" min="1" max="10000" placeholder="Leave blank for max compatible"></div>
                <div class="field"><label for="ma-route">Pickup and meeting points</label><input id="ma-route" name="pickup_instructions" maxlength="300" placeholder="Public landmarks only"></div>
                <div class="field"><label for="ma-reason">Approval reason</label><input id="ma-reason" name="reason" type="text" required minlength="3" placeholder="Verified compatibility & food safety"></div>
              </div>
              <button type="submit" class="btn btn-primary">${icon("check")} Approve Manual Allocation</button>
            </form>`
          : `<p class="muted small mb-0">Manual allocation requires at least one open request, one unexpired available donation, and one active volunteer.</p>`}
      </section>`;

    root.querySelectorAll("[data-match-form]").forEach((form) => {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const btn = form.querySelector("button[type=submit]");
        btn.disabled = true;
        try {
          const fd = new FormData(form);
          await api.post("/api/allocate", {
            request: Number(fd.get("request")),
            donation: Number(fd.get("donation")),
            volunteer: Number(fd.get("volunteer")),
            quantity: Number(fd.get("quantity")),
            reason: fd.get("reason"),
            pickup_instructions: fd.get("pickup_instructions"),
            idempotency_key: makeIdempotencyKey(),
          });
          ui.toast("Allocation approved and dispatched to volunteer.", "success");
          await refreshData();
        } catch (err) {
          ui.toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });

    const manualForm = document.getElementById("manual-alloc-form");
    if (manualForm) {
      manualForm.onsubmit = async (ev) => {
        ev.preventDefault();
        const btn = manualForm.querySelector("button[type=submit]");
        btn.disabled = true;
        try {
          const fd = new FormData(manualForm);
          const payload = {
            request: Number(fd.get("request")),
            donation: Number(fd.get("donation")),
            volunteer: Number(fd.get("volunteer")),
            reason: fd.get("reason"),
            pickup_instructions: fd.get("pickup_instructions"),
            idempotency_key: makeIdempotencyKey(),
          };
          if (fd.get("quantity")) payload.quantity = Number(fd.get("quantity"));
          await api.post("/api/allocate", payload);
          ui.toast("Manual allocation approved.", "success");
          await refreshData();
        } catch (err) {
          ui.toast(err.message, "error");
          btn.disabled = false;
        }
      };
    }
  }

  function renderAdminDonations(root) {
    const f = state.filters;
    const filtered = (state.data.donations || []).filter((d) => {
      if (f.donStatus && d.status !== f.donStatus) return false;
      if (f.donCat && d.category !== f.donCat) return false;
      if (f.donSearch) {
        const hay = `${d.ref_code} ${d.description} ${d.area} ${d.donor_label || ""}`.toLowerCase();
        if (!hay.includes(f.donSearch.toLowerCase())) return false;
      }
      return true;
    });
    const pg = ui.paginate(filtered, f.donPage, 10);

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Donations & Food Safety</h1>
          <p class="page-desc">Track stock levels, FEFO expiry windows, and automatically blocked expired batches.</p>
        </div>
      </div>
      <section class="card">
        <div class="toolbar">
          <input type="search" id="don-search" class="search-input" placeholder="${esc(t("common.search"))}" value="${esc(f.donSearch)}">
          <select id="don-status-filter" aria-label="Filter by status">
            <option value="">${esc(t("common.allStatuses"))}</option>
            ${["Available", "Partially Allocated", "Allocated", "Expired", "Withdrawn"]
              .map((s) => `<option value="${s}" ${f.donStatus === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
          <select id="don-cat-filter" aria-label="Filter by category">
            <option value="">${esc(t("common.allCategories"))}</option>
            ${catOptions(f.donCat)}
          </select>
        </div>
        ${pg.items.length
          ? `<div class="table-wrap"><table>
              <thead><tr><th>Ref</th><th>Item & Donor</th><th>Stock</th><th>Safety / Expiry</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                ${pg.items.map((d) => {
                  const pct = d.quantity_initial ? Math.round((d.quantity / d.quantity_initial) * 100) : 0;
                  return `<tr>
                    <td class="mono cell-primary">${esc(d.ref_code)}${d.is_demo ? '<br><span class="badge badge-gold">Demo</span>' : ""}</td>
                    <td><div class="cell-primary">${esc(d.description)}</div><span class="cell-meta">${esc(catLabel(d.category))}, ${esc(d.area)}${d.donor_label ? `, ${esc(d.donor_label)}` : ""}</span>${d.handling_notes ? `<span class="cell-meta">Handling: ${esc(d.handling_notes)}</span>` : ""}</td>
                    <td class="tabular"><strong>${d.quantity}</strong> / ${d.quantity_initial} ${esc(d.unit)}<div class="bar-track mt-2"><div class="bar-fill" data-pct="${pct}"></div></div></td>
                    <td>${ui.expiryBadge(d.expires_at, d.status)}<span class="cell-meta">${esc(d.pickup_window || "Not set")}</span></td>
                    <td>${ui.statusBadge(d.status)}</td>
                    <td>${["Available", "Partially Allocated"].includes(d.status) ? `<button type="button" class="btn btn-danger btn-sm" data-wd-don="${d.id}">Withdraw</button>` : '<span class="muted small">Closed</span>'}</td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table></div>${ui.renderPagination(pg, "don-pg")}`
          : ui.emptyState(t("common.noRecords"), t("common.noRecordsSub"), "package")}
      </section>`;

    document.getElementById("don-search").oninput = (e) => {
      const pos = e.target.selectionStart || 0;
      f.donSearch = e.target.value; f.donPage = 1; renderAdminDonations(root);
      const el = document.getElementById("don-search"); if (el) { el.focus(); try { el.setSelectionRange(pos, pos); } catch { /* ignore */ } }
    };
    document.getElementById("don-status-filter").onchange = (e) => { f.donStatus = e.target.value; f.donPage = 1; renderAdminDonations(root); };
    document.getElementById("don-cat-filter").onchange = (e) => { f.donCat = e.target.value; f.donPage = 1; renderAdminDonations(root); };
    const prev = document.getElementById("don-pg-prev"); if (prev) prev.onclick = () => { f.donPage--; renderAdminDonations(root); };
    const next = document.getElementById("don-pg-next"); if (next) next.onclick = () => { f.donPage++; renderAdminDonations(root); };
    root.querySelectorAll("[data-wd-don]").forEach((b) => {
      b.onclick = () => confirmWithdrawDonation(Number(b.dataset.wdDon));
    });
  }

  function confirmWithdrawDonation(donId) {
    ui.openModal({
      title: "Withdraw Donation Batch",
      bodyHtml: `<p class="small">Withdraw this donation from active matching? Existing dispatched deliveries remain unchanged.</p>
        <div class="modal-foot">
          <button type="button" class="btn btn-secondary" id="wd-no">${esc(t("common.cancel"))}</button>
          <button type="button" class="btn btn-danger" id="wd-yes">Confirm Withdrawal</button>
        </div>`,
      onMount: (r) => {
        r.querySelector("#wd-no").onclick = ui.closeModal;
        r.querySelector("#wd-yes").onclick = async () => {
          try {
            await api.post(`/api/donations/${donId}/withdraw`, {});
            ui.closeModal();
            ui.toast("Donation withdrawn.", "info");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  function renderAdminDeliveries(root) {
    const f = state.filters;
    const filtered = (state.data.deliveries || []).filter((dl) => !f.delStatus || dl.status === f.delStatus);
    const pg = ui.paginate(filtered, f.delPage, 10);

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Deliveries & Exceptions</h1>
          <p class="page-desc">Track each stage from Assigned to Delivered and resolve reported issues.</p>
        </div>
      </div>
      <section class="card">
        <div class="toolbar">
          <select id="del-status-filter" aria-label="Filter deliveries">
            <option value="">${esc(t("common.allStatuses"))}</option>
            ${["Assigned", "Pickup Confirmed", "In Transit", "Delivered", "Failed", "Cancelled"]
              .map((s) => `<option value="${s}" ${f.delStatus === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
        </div>
        ${pg.items.length
          ? `<div class="table-wrap"><table>
              <thead><tr><th>Ref</th><th>Linkage</th><th>Route</th><th>Volunteer</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                ${pg.items.map((dl) => `
                  <tr>
                    <td class="mono cell-primary">${esc(dl.ref_code)}</td>
                    <td class="small">${esc(dl.donation_ref)} to ${esc(dl.request_ref)}<span class="cell-meta">${dl.quantity} ${esc(dl.unit)}, ${esc(catLabel(dl.category))}</span></td>
                    <td class="small">${esc(dl.donation_area)} to ${esc(dl.request_area)}</td>
                    <td class="small">${esc(dl.volunteer_name)}</td>
                    <td>${ui.statusBadge(dl.status)}${dl.issue_note ? `<span class="cell-meta">${esc(dl.issue_note)}</span>` : ""}</td>
                    <td>${!["Delivered", "Cancelled"].includes(dl.status) ? `<button type="button" class="btn btn-secondary btn-sm" data-resolve-del="${dl.id}">Resolve / Reassign</button>` : `<span class="cell-meta">${esc(ui.formatDate(dl.delivered_at || dl.updated_at))}</span>`}</td>
                  </tr>`).join("")}
              </tbody>
            </table></div>${ui.renderPagination(pg, "del-pg")}`
          : ui.emptyState(t("common.noRecords"), t("common.noRecordsSub"), "truck")}
      </section>`;

    document.getElementById("del-status-filter").onchange = (e) => { f.delStatus = e.target.value; f.delPage = 1; renderAdminDeliveries(root); };
    const prev = document.getElementById("del-pg-prev"); if (prev) prev.onclick = () => { f.delPage--; renderAdminDeliveries(root); };
    const next = document.getElementById("del-pg-next"); if (next) next.onclick = () => { f.delPage++; renderAdminDeliveries(root); };
    root.querySelectorAll("[data-resolve-del]").forEach((btn) => {
      btn.onclick = () => openResolveModal(Number(btn.dataset.resolveDel));
    });
  }

  function openResolveModal(delId) {
    const dl = (state.data.deliveries || []).find((x) => x.id === delId);
    const vols = (state.data.volunteers || []).filter((v) => v.is_active);
    if (!dl) return;
    ui.openModal({
      title: `Resolve ${dl.ref_code}`,
      bodyHtml: `
        <form id="resolve-form">
          <div class="field"><label for="res-act">Action</label>
            <select id="res-act" name="action">
              <option value="reassign">Reassign to volunteer</option>
              <option value="cancel">Cancel delivery</option>
            </select>
          </div>
          <div class="field" id="res-vol-wrap"><label for="res-vol">Target volunteer</label>
            <select id="res-vol" name="volunteer">${vols.map((v) => `<option value="${v.id}">${esc(v.display_name)}</option>`).join("")}</select>
          </div>
          <label class="checkbox-row field" id="res-restock-wrap" hidden><input type="checkbox" name="restock"> Safely return units to donation stock (only if unexpired & unspoiled)</label>
          <div class="field"><label for="res-note">Resolution note</label><textarea id="res-note" name="note" required minlength="4" maxlength="400"></textarea></div>
          <div class="modal-foot">
            <button type="button" class="btn btn-secondary" id="res-cancel">${esc(t("common.cancel"))}</button>
            <button type="submit" class="btn btn-primary">Apply Resolution</button>
          </div>
        </form>`,
      onMount: (r) => {
        const actSel = r.querySelector("#res-act");
        const sync = () => {
          const isCancel = actSel.value === "cancel";
          r.querySelector("#res-vol-wrap").hidden = isCancel;
          r.querySelector("#res-restock-wrap").hidden = !isCancel;
        };
        actSel.onchange = sync;
        r.querySelector("#res-cancel").onclick = ui.closeModal;
        r.querySelector("#resolve-form").onsubmit = async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          try {
            const payload = { action: fd.get("action"), note: fd.get("note"), restock: fd.get("restock") === "on" };
            if (fd.get("action") === "reassign") payload.volunteer = Number(fd.get("volunteer"));
            await api.post(`/api/deliveries/${dl.id}/resolve`, payload);
            ui.closeModal();
            ui.toast(`Delivery ${dl.ref_code} updated.`, "success");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  function renderAdminVolunteers(root) {
    const vols = state.data.volunteers || [];
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">Volunteer Roster</h1><p class="page-desc">Active field riders and dispatch workload across Karachi service areas.</p></div>
      </div>
      <div class="grid-3">
        ${vols.length
          ? vols.map((v) => `
            <article class="task-card">
              <div class="card-head mb-0">
                <div><div class="cell-primary">${esc(v.display_name)}</div><span class="cell-meta">@${esc(v.name)}, ${esc(v.service_area)}</span></div>
                <span class="badge ${v.is_active ? "badge-ok" : "badge-muted"}">${v.is_active ? "Active" : "Inactive"}</span>
              </div>
              <div class="grid-2 mt-2">
                <div><div class="kpi-value">${v.active_tasks || 0}</div><span class="cell-meta">Active tasks</span></div>
                <div><div class="kpi-value">${v.completed_tasks || 0}</div><span class="cell-meta">Delivered</span></div>
              </div>
            </article>`).join("")
          : ui.emptyState("No volunteers registered", "Create volunteer accounts in Audit & Users.", "users")}
      </div>`;
  }

  function renderAdminAnalytics(root) {
    const a = state.data.analytics;
    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Analytics</h1>
          <p class="page-desc">Figures update live from recorded requests, donations, and deliveries.</p>
        </div>
        <a class="btn btn-secondary" href="/api/audit/export">${icon("download")} ${esc(t("common.exportCsv"))}</a>
      </div>
      ${a.is_synthetic_demo ? `<div class="inline-alert info">${icon("alert")}<span><strong>Note:</strong> Figures include sample demo records.</span></div>` : ""}
      <div class="kpi-grid">
        ${kpiCard("Fulfillment Rate", `${a.fulfillment_rate}%`, `${a.fulfilled_requests} delivered requests`, "check")}
        ${kpiCard("Stock Utilization", `${a.utilization_rate}%`, `${a.allocated_stock} units assigned`, "package", "gold")}
        ${kpiCard("Avg Open Wait", `${a.avg_wait_hours}h`, "Across currently open requests", "clock")}
        ${kpiCard("Perishable Routed", a.perishable_units_routed, "Tracked meal/nutrition units moved before expiry", "heart")}
      </div>
      <div class="grid-2">
        <section class="card"><div class="card-head"><h2 class="card-title">Unmet Demand Bottlenecks</h2></div>
          ${a.bottlenecks.length
            ? a.bottlenecks.map((b) => {
                const max = Math.max(1, a.bottlenecks[0].unmet_units);
                return `<div class="bar-row"><div class="bar-head"><span>${esc(b.area)}</span><strong>${b.unmet_units} units unmet</strong></div><div class="bar-track"><div class="bar-fill danger" data-pct="${(b.unmet_units / max) * 100}"></div></div></div>`;
              }).join("")
            : ui.emptyState("No unmet bottlenecks", "All active requests are currently matched.", "check")}
        </section>
        <section class="card"><div class="card-head"><h2 class="card-title">7-Day Throughput</h2></div>${charts.trendChart(a.trend)}</section>
      </div>`;
  }

  function renderAdminAudit(root) {
    const f = state.filters;
    const users = state.data.users || [];
    const filteredAudit = (state.data.audit || []).filter((a) => {
      if (!f.auditSearch) return true;
      return `${a.event} ${a.actor_name} ${a.detail}`.toLowerCase().includes(f.auditSearch.toLowerCase());
    });
    const pg = ui.paginate(filteredAudit, f.auditPage, 12);

    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">Audit Trail & User Management</h1><p class="page-desc">Role provisioning, account status controls, and exportable operational audit logs.</p></div>
        <div class="page-actions">
          <a class="btn btn-secondary" href="/api/audit/export">${icon("download")} ${esc(t("common.exportCsv"))}</a>
          <button type="button" class="btn btn-primary" id="new-user-btn">${icon("plus")} Create User</button>
        </div>
      </div>

      <section class="card">
        <div class="card-head"><h2 class="card-title">User Accounts (${users.length})</h2></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Username</th><th>Display Name</th><th>Role</th><th>Area</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${users.map((u) => `
              <tr>
                <td class="mono cell-primary">${esc(u.name)}</td>
                <td>${esc(u.display_name)}${u.is_demo ? ' <span class="badge badge-gold">Demo</span>' : ""}</td>
                <td><span class="badge badge-emerald">${esc(t(`roles.${u.role}`, u.role))}</span></td>
                <td>${esc(u.service_area)}</td>
                <td><span class="badge ${u.is_active ? "badge-ok" : "badge-danger"}">${u.is_active ? "Active" : "Disabled"}</span></td>
                <td>${u.id !== state.data.user.id ? `<button type="button" class="btn btn-secondary btn-sm" data-toggle-user="${u.id}" data-next="${u.is_active ? "0" : "1"}">${u.is_active ? "Disable" : "Enable"}</button>` : '<span class="cell-meta">You</span>'}</td>
              </tr>`).join("")}
          </tbody>
        </table></div>
      </section>

      <section class="card">
        <div class="card-head"><h2 class="card-title">Audit Events</h2></div>
        <div class="toolbar"><input type="search" id="audit-search" class="search-input" placeholder="Filter events, actors, details..." value="${esc(f.auditSearch)}"></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Time</th><th>Actor</th><th>Role</th><th>Event</th><th>Detail</th></tr></thead>
          <tbody>
            ${pg.items.map((a) => `<tr><td class="small muted">${esc(ui.formatDate(a.created_at))}</td><td class="mono">${esc(a.actor_name)}</td><td>${esc(a.actor_role)}</td><td class="mono cell-primary">${esc(a.event)}</td><td class="small">${esc(a.detail)}</td></tr>`).join("")}
          </tbody>
        </table></div>
        ${ui.renderPagination(pg, "audit-pg")}
      </section>`;

    document.getElementById("new-user-btn").onclick = openCreateUserModal;
    document.getElementById("audit-search").oninput = (e) => {
      const pos = e.target.selectionStart || 0;
      f.auditSearch = e.target.value; f.auditPage = 1; renderAdminAudit(root);
      const el = document.getElementById("audit-search"); if (el) { el.focus(); try { el.setSelectionRange(pos, pos); } catch { /* ignore */ } }
    };
    const prev = document.getElementById("audit-pg-prev"); if (prev) prev.onclick = () => { f.auditPage--; renderAdminAudit(root); };
    const next = document.getElementById("audit-pg-next"); if (next) next.onclick = () => { f.auditPage++; renderAdminAudit(root); };
    root.querySelectorAll("[data-toggle-user]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api.post(`/api/users/${btn.dataset.toggleUser}/status`, { is_active: btn.dataset.next === "1" });
          ui.toast("User status updated.", "success");
          await refreshData();
        } catch (err) {
          ui.toast(err.message, "error");
        }
      };
    });
  }

  function openCreateUserModal() {
    ui.openModal({
      title: "Provision Account",
      bodyHtml: `
        <form id="create-user-form">
          <div class="form-grid">
            <div class="field"><label for="cu-name">Email or username</label><input id="cu-name" name="name" required minlength="3" maxlength="100"></div>
            <div class="field"><label for="cu-role">Role</label>
              <select id="cu-role" name="role">
                <option value="volunteer">Volunteer</option><option value="donor">Donor</option>
                <option value="beneficiary">Beneficiary</option><option value="admin">Admin</option>
              </select>
            </div>
          </div>
          <div class="field"><label for="cu-disp">Display Name</label><input id="cu-disp" name="display_name" required maxlength="80"></div>
          <div class="field"><label for="cu-area">Karachi Area</label><select id="cu-area" name="service_area">${areaOptions("Karachi")}</select></div>
          <div class="field"><label for="cu-pw">Temporary Password</label><input id="cu-pw" name="password" type="password" required minlength="8"><span class="hint">${esc(t("passwordHint"))}</span></div>
          <div class="modal-foot">
            <button type="button" class="btn btn-secondary" id="cu-cancel">${esc(t("common.cancel"))}</button>
            <button type="submit" class="btn btn-primary">Create Account</button>
          </div>
        </form>`,
      onMount: (r) => {
        r.querySelector("#cu-cancel").onclick = ui.closeModal;
        r.querySelector("#create-user-form").onsubmit = async (ev) => {
          ev.preventDefault();
          try {
            await api.post("/api/users", Object.fromEntries(new FormData(ev.target)));
            ui.closeModal();
            ui.toast("User account created.", "success");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  // ── DONOR PORTAL ───────────────────────────────────────────────────────

  function renderDonorView(root) {
    const v = state.view;
    if (v === "overview") return renderDonorOverview(root);
    if (v === "new-donation") return renderDonorNew(root);
    if (v === "donations") return renderDonorList(root);
    return renderDonorUpdates(root);
  }

  function renderDonorOverview(root) {
    const imp = state.data.analytics || {};
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">Donor Impact Portal</h1><p class="page-desc">Contribute verified food and essentials across Karachi while protecting beneficiary privacy.</p></div>
        <button type="button" class="btn btn-primary" id="donor-new-btn">${icon("plus")} Offer Donation</button>
      </div>
      <div class="inline-alert info">${icon("shield")}<span><strong>Privacy safeguard:</strong> Allocation confirmations report general areas and quantities only. Beneficiary identities are never shared.</span></div>
      <div class="kpi-grid">
        ${kpiCard("Units Offered", imp.total_offered || 0, `${imp.total_donations || 0} donation batches`, "package")}
        ${kpiCard("Available Stock", imp.total_available || 0, "Ready for safe matching", "check", "gold")}
        ${kpiCard("Allocated Units", imp.total_allocated || 0, "Assigned by human admins", "truck")}
        ${kpiCard("Units Delivered", imp.total_delivered || 0, `${imp.deliveries_completed || 0} completed deliveries`, "heart")}
      </div>
      <section class="card">
        <div class="card-head"><h2 class="card-title">Areas Served (Anonymized)</h2></div>
        ${(imp.areas_served || []).length
          ? `<div class="ai-meta-tags">${imp.areas_served.map((a) => `<span class="badge badge-emerald">${icon("mapPin")} ${esc(a)}</span>`).join("")}</div>`
          : ui.emptyState("No deliveries completed yet", "Offer a donation to begin supporting Karachi communities.", "heart")}
      </section>`;
    document.getElementById("donor-new-btn").onclick = () => { state.view = "new-donation"; renderShell(); };
  }

  function renderDonorNew(root) {
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">Offer a Donation</h1><p class="page-desc">Provide accurate food safety and expiry details so operators can prioritize perishable meals first (FEFO).</p></div>
      </div>
      <section class="card">
        <form id="donation-form">
          <div class="field"><label for="dn-desc">Item description</label><textarea id="dn-desc" name="description" required minlength="3" maxlength="1000" placeholder="Example: Freshly packed daal-chawal dinner boxes, hygienically sealed."></textarea></div>
          <div class="form-grid-3">
            <div class="field"><label for="dn-cat">Category</label><select id="dn-cat" name="category">${catOptions("cooked_meals")}</select></div>
            <div class="field"><label for="dn-qty">Quantity</label><input id="dn-qty" name="quantity" type="number" min="1" max="10000" required value="20"></div>
            <div class="field"><label for="dn-unit">Unit</label><select id="dn-unit" name="unit">${unitOptions("meals")}</select></div>
          </div>
          <div class="form-grid">
            <div class="field"><label for="dn-area">Pickup area (Karachi)</label><select id="dn-area" name="area">${areaOptions(state.data.user.service_area || "Gulshan-e-Iqbal")}</select></div>
            <div class="field"><label for="dn-win">Pickup window</label><input id="dn-win" name="pickup_window" type="text" maxlength="120" placeholder="e.g. Today 18:00 - 21:00 PKT"></div>
          </div>
          <div class="form-grid">
            <div class="field"><label for="dn-prep">Prepared at (local time)</label><input id="dn-prep" name="prepared_at" type="datetime-local"></div>
            <div class="field"><label for="dn-exp">Safe until (required for perishables)</label><input id="dn-exp" name="expires_at" type="datetime-local"></div>
          </div>
          <div class="field"><label for="dn-notes">Special handling instructions</label><textarea id="dn-notes" name="handling_notes" maxlength="300" placeholder="Keep insulated, check seal before dispatch, allergens if any..."></textarea></div>
          <button type="submit" class="btn btn-primary btn-lg">${icon("check")} Submit Donation Offer</button>
        </form>
      </section>`;

    const DON_DEFAULT_UNIT = {
      cooked_meals: "meals",
      dry_ration: "packs",
      water_beverages: "liters",
      baby_nutrition: "kits",
      hygiene_supplies: "kits",
      medical_essentials: "kits",
    };
    document.getElementById("dn-cat").onchange = (ev) => {
      const u = DON_DEFAULT_UNIT[ev.target.value];
      if (u) document.getElementById("dn-unit").value = u;
    };

    document.getElementById("donation-form").onsubmit = async (ev) => {
      ev.preventDefault();
      const btn = ev.target.querySelector("button[type=submit]");
      btn.disabled = true;
      try {
        const fd = new FormData(ev.target);
        const payload = {};
        fd.forEach((val, key) => { if (String(val).trim() !== "") payload[key] = val; });
        payload.quantity = Number(payload.quantity);
        for (const key of ["prepared_at", "expires_at"]) {
          if (payload[key]) payload[key] = new Date(payload[key]).toISOString();
        }
        await api.post("/api/donations", payload);
        ui.toast("Donation added to available inventory.", "success");
        state.view = "donations";
        await refreshData();
      } catch (err) {
        ui.toast(err.message, "error");
        btn.disabled = false;
      }
    };
  }

  function renderDonorList(root) {
    const dons = state.data.donations || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">My Donations</h1><p class="page-desc">Allocation progress and food safety status for every offered batch.</p></div></div>
      <section class="card">
        ${dons.length
          ? `<div class="table-wrap"><table><thead><tr><th>Ref</th><th>Item & Area</th><th>Remaining</th><th>Safety / Expiry</th><th>Status</th><th>Action</th></tr></thead><tbody>
              ${dons.map((d) => {
                const pct = d.quantity_initial ? Math.round((d.quantity / d.quantity_initial) * 100) : 0;
                return `<tr>
                  <td class="mono cell-primary">${esc(d.ref_code)}</td>
                  <td><div class="cell-primary">${esc(d.description)}</div><span class="cell-meta">${esc(catLabel(d.category))}, ${esc(d.area)}, ${esc(d.pickup_window || "Flexible")}</span></td>
                  <td class="tabular"><strong>${d.quantity}</strong>/${d.quantity_initial} ${esc(d.unit)}<div class="bar-track mt-2"><div class="bar-fill" data-pct="${pct}"></div></div></td>
                  <td>${ui.expiryBadge(d.expires_at, d.status)}</td>
                  <td>${ui.statusBadge(d.status)}</td>
                  <td>${["Available", "Partially Allocated"].includes(d.status) ? `<button type="button" class="btn btn-danger btn-sm" data-wd-don="${d.id}">Withdraw</button>` : '<span class="muted small">Closed</span>'}</td>
                </tr>`;
              }).join("")}
            </tbody></table></div>`
          : ui.emptyState("No donations yet", "Offer a meal or ration batch to support families in Karachi.", "package")}
      </section>`;
    root.querySelectorAll("[data-wd-don]").forEach((b) => { b.onclick = () => confirmWithdrawDonation(Number(b.dataset.wdDon)); });
  }

  function renderDonorUpdates(root) {
    const dels = state.data.deliveries || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Anonymized Delivery Updates</h1><p class="page-desc">Verified delivery progress without exposing personal beneficiary data.</p></div></div>
      <section class="card">
        ${dels.length
          ? `<div class="table-wrap"><table><thead><tr><th>Delivery</th><th>Donation</th><th>General Area</th><th>Quantity</th><th>Status</th><th>Updated</th></tr></thead><tbody>
              ${dels.map((d) => `<tr><td class="mono cell-primary">${esc(d.ref_code)}</td><td class="mono">${esc(d.donation_ref)}</td><td>${esc(d.general_area)}</td><td class="tabular">${d.quantity} ${esc(d.unit)}</td><td>${ui.statusBadge(d.status)}</td><td class="small muted">${esc(ui.formatDate(d.delivered_at || d.updated_at))}</td></tr>`).join("")}
            </tbody></table></div>`
          : ui.emptyState("No allocations yet", "You will receive updates as soon as operators assign your donations.", "truck")}
      </section>`;
  }

  // ── BENEFICIARY PORTAL ─────────────────────────────────────────────────

  function renderBeneficiaryView(root) {
    if (state.view === "overview") return renderBenOverview(root);
    if (state.view === "new-request") return renderBenNew(root);
    return renderBenList(root);
  }

  function renderStepper(status) {
    const stages = ["Pending", "Approved", "Assigned", "Pickup Confirmed", "In Transit", "Delivered"];
    const idx = stages.indexOf(status === "Partially Allocated" ? "Approved" : status);
    return `<div class="stepper" aria-label="Request progress: ${esc(status)}">
      ${stages.map((s, i) => {
        const cls = status === "Delivered" && i === idx ? "terminal" : i < idx ? "done" : i === idx ? "current" : "";
        return `<span class="step-node ${cls}">
          <span class="step-dot"></span>${esc(t(`status.${s}`, s))}
        </span>
        ${i < stages.length - 1 ? `<span class="step-line ${i < idx ? "done" : ""}"></span>` : ""}`;
      }).join("")}
    </div>`;
  }

  function recipientCodes(request) {
    return state.data.deliveries.filter(d => d.request_id === request.id && ["Assigned", "Pickup Confirmed", "In Transit"].includes(d.status))
      .map(d => `<div class="inline-alert success mb-0">${icon("key")}<span><bdi>${esc(d.ref_code)} · ${d.quantity} ${esc(d.unit)}</bdi><br>${esc(t("ben.handoverPrompt"))} <bdi class="mono"><strong>${esc(d.handover_code)}</strong></bdi></span></div>`).join("");
  }

  function renderBenOverview(root) {
    const reqs = state.data.requests || [];
    const active = reqs.filter((r) => !["Delivered", "Rejected", "Withdrawn"].includes(r.status)).length;
    const delivered = reqs.filter((r) => r.status === "Delivered").length;
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">${esc(t("ben.overviewTitle"))}</h1><p class="page-desc">${esc(t("ben.overviewDesc"))}</p></div>
        <button type="button" class="btn btn-primary btn-lg" id="ben-new-cta">${icon("plus")} ${esc(t("nav.newRequest"))}</button>
      </div>
      <div class="inline-alert info">${icon("shield")}<span>${esc(t("ben.privacyNote"))}</span></div>
      <div class="kpi-grid">
        ${kpiCard(t("nav.myRequests"), reqs.length, "", "inbox")}
        ${kpiCard("Active", active, "", "clock", "gold")}
        ${kpiCard(t("status.Delivered"), delivered, "", "check")}
        ${kpiCard(t("common.notifications"), state.data.unread_notifications || 0, "", "bell")}
      </div>
      <section class="card">
        <div class="card-head"><h2 class="card-title">${esc(t("ben.listTitle"))}</h2></div>
        ${reqs.length
          ? reqs.slice(0, 3).map((r) => `
            <article class="task-card mt-2">
              <div class="card-head mb-0">
                <div><span class="mono cell-primary">${esc(r.ref_code)}</span> ${r.is_demo ? '<span class="badge badge-gold">Demo</span> ' : ""}${esc(catLabel(r.category))} (${r.quantity} ${esc(r.unit)})</div>
                ${ui.statusBadge(r.status)}
              </div>
              <p class="small mb-0">${esc(r.description)}</p>
              ${renderStepper(r.status)}
              ${recipientCodes(r)}
              ${r.review_reason ? `<div class="small muted"><strong>${esc(t("ben.decisionLabel"))}</strong> <bdi>${esc(r.review_reason)}</bdi></div>` : ""}
            </article>`).join("")
          : ui.emptyState(t("ben.noRequests"), t("ben.noRequestsSub"))}
      </section>`;
    document.getElementById("ben-new-cta").onclick = () => { state.view = "new-request"; renderShell(); };
  }

  function renderBenNew(root) {
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">${esc(t("ben.newTitle"))}</h1><p class="page-desc">${esc(t("ben.newDesc"))}</p></div>
      </div>
      <section class="card">
        <form id="request-form">
          <div class="field">
            <label for="rq-desc">${esc(t("ben.descLabel"))}</label>
            <textarea id="rq-desc" name="description" required minlength="3" maxlength="1000" placeholder="${esc(t("ben.descPlaceholder"))}"></textarea>
          </div>
          <div class="form-grid-3">
            <div class="field"><label for="rq-cat">${esc(t("ben.catLabel"))}</label><select id="rq-cat" name="category">${catOptions("cooked_meals")}</select></div>
            <div class="field"><label for="rq-qty">${esc(t("ben.qtyLabel"))}</label><input id="rq-qty" name="quantity" type="number" min="1" max="10000" required value="4"></div>
            <div class="field"><label for="rq-unit">${esc(t("ben.unitLabel"))}</label><select id="rq-unit" name="unit">${unitOptions("meals")}</select></div>
          </div>
          <div class="form-grid">
            <div class="field"><label for="rq-area">${esc(t("area"))}</label><select id="rq-area" name="area">${areaOptions(state.data.user.service_area || "Korangi")}</select></div>
            <div class="field"><label for="rq-hh">${esc(t("ben.hhLabel"))}</label><input id="rq-hh" name="household_size" type="number" min="1" max="50" required value="4"></div>
          </div>
          <div class="field">
            <label>${esc(t("ben.urgLabel"))}</label>
            <div class="urgency-group">
              <label class="urgency-option" data-level="1"><input type="radio" name="urgency" value="1"><span>${esc(t("ben.urg1"))}</span></label>
              <label class="urgency-option" data-level="2"><input type="radio" name="urgency" value="2" checked><span>${esc(t("ben.urg2"))}</span></label>
              <label class="urgency-option" data-level="3"><input type="radio" name="urgency" value="3"><span>${esc(t("ben.urg3"))}</span></label>
            </div>
          </div>
          <div class="field">
            <label for="rq-note">${esc(t("ben.noteLabel"))}</label>
            <textarea id="rq-note" name="context_note" maxlength="400"></textarea>
          </div>
          <label class="checkbox-row field">
            <input type="checkbox" id="rq-consent" name="ai_consent">
            <span>${esc(t("ben.consentLabel"))}</span>
          </label>
          <div id="ai-preview-area">${state.lastAiResult ? renderAiResultCard(state.lastAiResult) : ""}</div>
          <div class="row-actions mt-3">
            <button type="button" class="btn btn-secondary btn-lg" id="ben-ai-btn">${icon("sparkles")} ${esc(t("ben.aiBtn"))}</button>
            <button type="submit" class="btn btn-primary btn-lg">${icon("check")} ${esc(t("ben.submitBtn"))}</button>
          </div>
        </form>
      </section>`;

    const DEFAULT_UNIT = {
      cooked_meals: "meals",
      dry_ration: "packs",
      water_beverages: "liters",
      baby_nutrition: "kits",
      hygiene_supplies: "kits",
      medical_essentials: "kits",
    };
    document.getElementById("rq-cat").onchange = (ev) => {
      const u = DEFAULT_UNIT[ev.target.value];
      if (u) document.getElementById("rq-unit").value = u;
    };

    const clearSummary = () => {
      state.lastAiResult = null;
      document.getElementById("ai-preview-area").innerHTML = "";
    };
    clearSummary();
    document.getElementById("rq-desc").oninput = clearSummary;
    document.getElementById("rq-consent").onchange = clearSummary;
    document.getElementById("ben-ai-btn").onclick = async (ev) => {
      const consent = document.getElementById("rq-consent").checked;
      const desc = document.getElementById("rq-desc").value.trim();
      if (!consent) {
        ui.toast("Please tick the AI consent checkbox first.", "error");
        return;
      }
      if (desc.length < 3) {
        ui.toast("Enter a short description of your request first.", "error");
        return;
      }
      ev.target.disabled = true;
      try {
        const res = await api.post("/api/ai/analyze", {
          consent: true,
          description: desc,
          area: document.getElementById("rq-area").value,
          category: document.getElementById("rq-cat").value,
        });
        if (!document.getElementById("rq-consent")?.checked || document.getElementById("rq-desc").value.trim() !== desc) return;
        state.lastAiResult = res;
        document.getElementById("ai-preview-area").innerHTML = renderAiResultCard(res);
        if (res.category_suggested) {
          document.getElementById("rq-cat").value = res.category_suggested;
          if (DEFAULT_UNIT[res.category_suggested]) {
            document.getElementById("rq-unit").value = DEFAULT_UNIT[res.category_suggested];
          }
        }
        if (res.extracted_quantity > 0) document.getElementById("rq-qty").value = res.extracted_quantity;
        if (res.household_size_hint > 0) document.getElementById("rq-hh").value = res.household_size_hint;
        if (res.extracted_area && (state.meta.karachi_areas || []).includes(res.extracted_area)) {
          document.getElementById("rq-area").value = res.extracted_area;
        }
        ui.toast(res.source === "gemini" ? "Summary ready (Gemini)." : "Summary ready (local mode).", "success");
      } catch (err) {
        ui.toast(err.message, "error");
      } finally {
        ev.target.disabled = false;
      }
    };

    document.getElementById("request-form").onsubmit = async (ev) => {
      ev.preventDefault();
      const btn = ev.target.querySelector("button[type=submit]");
      btn.disabled = true;
      try {
        const fd = new FormData(ev.target);
        const payload = {
          description: fd.get("description"),
          category: fd.get("category"),
          unit: fd.get("unit"),
          quantity: Number(fd.get("quantity")),
          household_size: Number(fd.get("household_size")),
          area: fd.get("area"),
          urgency: Number(fd.get("urgency")),
          context_note: fd.get("context_note") || "",
          language: i18n.getLang(),
          ai_consent: document.getElementById("rq-consent").checked,
          ai_summary: state.lastAiResult ? state.lastAiResult.english_summary : "",
          ai_source: state.lastAiResult ? state.lastAiResult.source : "",
        };
        const res = await api.post("/api/requests", payload);
        state.lastAiResult = null;
        ui.toast(`Request ${res.ref_code} submitted successfully.`, "success");
        state.view = "requests";
        await refreshData();
      } catch (err) {
        ui.toast(err.message, "error");
        btn.disabled = false;
      }
    };
  }

  function renderBenList(root) {
    const reqs = state.data.requests || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">${esc(t("ben.listTitle"))}</h1><p class="page-desc">${esc(t("ben.listDesc"))}</p></div></div>
      ${reqs.length
        ? reqs.map((r) => `
          <article class="card">
            <div class="card-head">
              <div><span class="mono cell-primary">${esc(r.ref_code)}</span> ${r.is_demo ? '<span class="badge badge-gold">Demo</span> ' : ""}<strong>${esc(catLabel(r.category))}</strong><span class="cell-meta">${esc(r.area)}, ${r.quantity_allocated}/${r.quantity} ${esc(r.unit)}, household of ${r.household_size}, ${esc(ui.formatDate(r.created_at))}</span></div>
              <div class="row-actions">${ui.urgencyBadge(r.urgency)}${ui.statusBadge(r.status)}</div>
            </div>
            <p class="mb-0"><bdi>${esc(r.description)}</bdi></p>
            ${r.ai_summary ? `<div class="ai-box mt-2"><strong class="small">${esc(t("ben.aiSummaryLabel"))} (<bdi>${esc(ui.aiSourceLabel(r.ai_source))}</bdi>):</strong> <span class="small"><bdi>${esc(r.ai_summary)}</bdi></span></div>` : ""}
            ${renderStepper(r.status)}
              ${recipientCodes(r)}
            ${r.review_reason ? `<div class="inline-alert info mt-3 mb-0"><span><strong>${esc(t("ben.decisionLabel"))}</strong> <bdi>${esc(r.review_reason)}</bdi></span></div>` : ""}
            ${["Pending", "Needs Info"].includes(r.status) ? `
              <div class="row-actions mt-3">
                <button type="button" class="btn btn-secondary btn-sm" data-edit-req="${r.id}">${esc(t("ben.editBtn"))}</button>
                <button type="button" class="btn btn-danger btn-sm" data-wd-req="${r.id}">${esc(t("ben.withdrawBtn"))}</button>
              </div>` : ""}
          </article>`).join("")
        : `<section class="card">${ui.emptyState(t("ben.noRequests"), t("ben.noRequestsSub"))}</section>`}`;

    root.querySelectorAll("[data-edit-req]").forEach((btn) => { btn.onclick = () => openBenEditModal(Number(btn.dataset.editReq)); });
    root.querySelectorAll("[data-wd-req]").forEach((btn) => { btn.onclick = () => confirmWithdrawRequest(Number(btn.dataset.wdReq)); });
  }

  function openBenEditModal(reqId) {
    const r = (state.data.requests || []).find((x) => x.id === reqId);
    if (!r) return;
    ui.openModal({
      title: `Update ${r.ref_code}`,
      bodyHtml: `<form id="ben-edit-form">
        <div class="field"><label for="be-desc">Description</label><textarea id="be-desc" name="description" required minlength="3" maxlength="1000">${esc(r.description)}</textarea></div>
        <div class="form-grid">
          <div class="field"><label for="be-qty">Quantity</label><input id="be-qty" name="quantity" type="number" min="1" max="10000" value="${r.quantity}" required></div>
          <div class="field"><label for="be-hh">Household size</label><input id="be-hh" name="household_size" type="number" min="1" max="50" value="${r.household_size}" required></div>
        </div>
        <div class="field"><label for="be-note">Context note</label><textarea id="be-note" name="context_note" maxlength="400">${esc(r.context_note || "")}</textarea></div>
        <div class="modal-foot"><button type="button" class="btn btn-secondary" id="be-cancel">${esc(t("common.cancel"))}</button><button type="submit" class="btn btn-primary">${esc(t("common.save"))}</button></div>
      </form>`,
      onMount: (root) => {
        root.querySelector("#be-cancel").onclick = ui.closeModal;
        root.querySelector("#ben-edit-form").onsubmit = async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          try {
            await api.patch(`/api/requests/${r.id}`, {
              action: "edit",
              description: fd.get("description"),
              quantity: Number(fd.get("quantity")),
              household_size: Number(fd.get("household_size")),
              context_note: fd.get("context_note"),
            });
            ui.closeModal();
            ui.toast("Request updated.", "success");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  function confirmWithdrawRequest(reqId) {
    ui.openModal({
      title: "Withdraw Request",
      bodyHtml: `<p class="small">Withdraw this request? You can submit a new request later if needed.</p>
        <div class="modal-foot"><button type="button" class="btn btn-secondary" id="wr-no">${esc(t("common.cancel"))}</button><button type="button" class="btn btn-danger" id="wr-yes">${esc(t("ben.withdrawBtn"))}</button></div>`,
      onMount: (r) => {
        r.querySelector("#wr-no").onclick = ui.closeModal;
        r.querySelector("#wr-yes").onclick = async () => {
          try {
            await api.patch(`/api/requests/${reqId}`, { action: "withdraw" });
            ui.closeModal();
            ui.toast("Request withdrawn.", "info");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  // ── VOLUNTEER PORTAL ───────────────────────────────────────────────────

  function renderVolunteerView(root) {
    if (state.view === "overview") return renderVolOverview(root);
    if (state.view === "tasks") return renderVolTasks(root, true);
    return renderVolTasks(root, false);
  }

  function renderVolOverview(root) {
    const a = state.data.analytics || {};
    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">Volunteer Operations</h1><p class="page-desc">Your assigned pickups, transit tasks, and verified delivery history.</p></div>
        <button type="button" class="btn btn-primary" id="vol-tasks-btn">${icon("truck")} Open Active Tasks</button>
      </div>
      <div class="kpi-grid">
        ${kpiCard("Assigned Pickups", a.assigned || 0, "Awaiting pickup confirmation", "package", "gold")}
        ${kpiCard("Pickup Confirmed", a.pickup_confirmed || 0, "Ready to start transit", "check")}
        ${kpiCard("In Transit", a.in_transit || 0, "Active route dispatches", "truck")}
        ${kpiCard("Delivered", a.delivered || 0, `${a.units_delivered || 0} total units delivered`, "heart")}
      </div>`;
    document.getElementById("vol-tasks-btn").onclick = () => { state.view = "tasks"; renderShell(); };
  }

  function renderVolTasks(root, activeOnly) {
    const all = state.data.deliveries || [];
    const list = activeOnly
      ? all.filter((d) => ["Assigned", "Pickup Confirmed", "In Transit", "Failed"].includes(d.status))
      : all.filter((d) => ["Delivered", "Cancelled"].includes(d.status));

    root.innerHTML = `
      <div class="page-header">
        <div><h1 class="page-title">${activeOnly ? "Active Delivery Tasks" : "Delivery History"}</h1><p class="page-desc">${activeOnly ? "Steps: Assigned, Pickup Confirmed, In Transit, then Delivered." : "Completed and closed assignments."}</p></div>
      </div>
      ${list.length
        ? `<div class="grid-2">${list.map((d) => `
          <article class="task-card">
            <div class="card-head mb-0">
              <div><span class="mono cell-primary">${esc(d.ref_code)}</span><span class="cell-meta">${esc(catLabel(d.category))}, ${d.quantity} ${esc(d.unit)}</span></div>
              ${ui.statusBadge(d.status)}
            </div>
            <div class="task-route">${icon("mapPin")} <span>${esc(d.pickup_area)} to ${esc(d.dropoff_area)}</span></div>
            ${d.expires_at ? `<div class="small"><strong>Safe until</strong> ${esc(ui.formatDate(d.expires_at))}</div>` : ""}
            ${d.status === "In Transit" ? `<div class="field"><label for="code-${d.id}">Recipient handover code</label><input id="code-${d.id}" autocomplete="off" placeholder="KH-123456" maxlength="9" required></div>` : ""}
            <div class="small muted"><strong>Instructions:</strong> ${esc(d.pickup_instructions || d.handling_notes || "Follow standard food safety guidelines.")}</div>
            ${d.pickup_window ? `<div class="small muted"><strong>Pickup window:</strong> ${esc(d.pickup_window)}</div>` : ""}
            ${d.issue_note ? `<div class="inline-alert warn mb-0"><span><strong>Issue:</strong> ${esc(d.issue_note)}</span></div>` : ""}
            ${activeOnly ? `
              <div class="row-actions mt-2">
                ${d.status === "Assigned" ? `<button type="button" class="btn btn-primary" data-step="pickup-confirm" data-id="${d.id}">${icon("check")} Confirm Pickup</button>` : ""}
                ${d.status === "Pickup Confirmed" ? `<button type="button" class="btn btn-primary" data-step="transit" data-id="${d.id}">${icon("truck")} Start Transit</button>` : ""}
                ${d.status === "In Transit" ? `<button type="button" class="btn btn-gold" data-step="deliver" data-id="${d.id}">${icon("check")} Mark Delivered</button>` : ""}
                ${["Assigned", "Pickup Confirmed", "In Transit"].includes(d.status) ? `<button type="button" class="btn btn-danger btn-sm" data-issue-id="${d.id}">Report Issue</button>` : ""}
              </div>` : `<div class="cell-meta">Closed: ${esc(ui.formatDate(d.delivered_at || d.updated_at))}</div>`}
          </article>`).join("")}</div>`
        : `<section class="card">${ui.emptyState(activeOnly ? "No active tasks assigned" : "No delivery history yet", activeOnly ? "New assignments from operations admins will appear here." : "Completed deliveries will be logged here.", "truck")}</section>`}`;

    root.querySelectorAll("[data-step]").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const code = document.getElementById(`code-${btn.dataset.id}`);
          await api.post(`/api/deliveries/${btn.dataset.id}/${btn.dataset.step}`, code ? { handover_code: code.value } : {});
          ui.toast("Delivery status updated.", "success");
          await refreshData();
        } catch (err) {
          ui.toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });
    root.querySelectorAll("[data-issue-id]").forEach((btn) => {
      btn.onclick = () => openIssueModal(Number(btn.dataset.issueId));
    });
  }

  function openIssueModal(delId) {
    ui.openModal({
      title: "Report Operational Issue",
      bodyHtml: `<form id="issue-form">
        <div class="field"><label for="iss-note">Describe the issue (no beneficiary phone/CNIC)</label><textarea id="iss-note" name="note" required minlength="5" maxlength="400" placeholder="e.g. Pickup closed or packaging damaged; awaiting dispatcher instructions."></textarea></div>
        <div class="modal-foot"><button type="button" class="btn btn-secondary" id="iss-cancel">${esc(t("common.cancel"))}</button><button type="submit" class="btn btn-danger">Report Exception</button></div>
      </form>`,
      onMount: (r) => {
        r.querySelector("#iss-cancel").onclick = ui.closeModal;
        r.querySelector("#issue-form").onsubmit = async (ev) => {
          ev.preventDefault();
          try {
            await api.post(`/api/deliveries/${delId}/issue`, { note: new FormData(ev.target).get("note") });
            ui.closeModal();
            ui.toast("Issue reported to operations team.", "info");
            await refreshData();
          } catch (err) {
            ui.toast(err.message, "error");
          }
        };
      },
    });
  }

  // Close notification popover on outside click.
  document.addEventListener("click", (ev) => {
    if (state.notifOpen && !ev.target.closest(".notif-wrap")) {
      state.notifOpen = false;
      if (state.data) renderShell();
    }
  });

  // Boot.
  async function boot() {
    try {
      state.meta = await api.get("/api/meta");
    } catch {
      state.meta = { categories: [], units: ["meals", "packs"], karachi_areas: ["Karachi"], demo_mode: false, gemini_configured: false };
    }
    try {
      await refreshData();
    } catch {
      renderAuth();
    }
  }

  boot();
})();
