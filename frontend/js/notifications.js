// Уведомления: колокольчик, выдвижная панель, привязка Telegram
const Notifications = (function () {
  let pollTimer = null;

  function init() {
    const bell = document.getElementById("bellBtn");
    const drawer = document.getElementById("drawer");
    const close = document.getElementById("drawerClose");
    bell.addEventListener("click", () => { drawer.classList.toggle("open"); load(); if (drawer.classList.contains("open")) markAllRead(); });
    close.addEventListener("click", () => drawer.classList.remove("open"));
    document.getElementById("markAllRead").addEventListener("click", markAllRead);
    document.getElementById("tgConnectBtn").addEventListener("click", connectTelegram);

    load();
    // периодическое обновление счётчика
    pollTimer = setInterval(refreshBadge, 60000);
  }

  async function refreshBadge() {
    try {
      const items = await API.get("/api/notifications");
      const unread = items.filter((n) => !n.is_read).length;
      const badge = document.getElementById("notifBadge");
      if (unread > 0) { badge.textContent = unread; badge.classList.remove("hidden"); }
      else badge.classList.add("hidden");
    } catch (e) { /* ignore */ }
  }

  async function load() {
    const body = document.getElementById("drawerBody");
    body.innerHTML = '<div class="loader">Загрузка…</div>';
    const items = await API.get("/api/notifications");
    if (!items.length) { body.innerHTML = '<div class="empty-state">Уведомлений нет.</div>'; refreshBadge(); return; }
    body.innerHTML = items
      .map(
        (n) => `<div class="notif ${n.is_read ? "" : "unread"} ${n.type === "overdue" ? "overdue" : ""}">
          <div>${U.esc(n.message)}</div>
          <div class="meta">${U.fmtDateTime(n.created_at)}</div>
        </div>`
      )
      .join("");
    refreshBadge();
  }

  async function markAllRead() {
    try { await API.post("/api/notifications/read-all"); refreshBadge(); load(); } catch (e) { /* ignore */ }
  }

  async function connectTelegram() {
    const status = document.getElementById("tgStatus");
    try {
      const res = await API.post("/api/notifications/telegram-link");
      status.innerHTML = `Код привязки: <b>${res.code}</b><br>Отправьте боту команду:<br><code>/start ${res.code}</code>`;
      U.toast("Отправьте /start " + res.code + " боту");
    } catch (e) { U.toast(e.message, true); }
  }

  return { init, load };
})();
