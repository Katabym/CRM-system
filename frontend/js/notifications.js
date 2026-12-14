// Уведомления: колокольчик, выдвижная панель, привязка Telegram
const Notifications = (function () {
  const PAGE = 30;
  let pollTimer = null;
  let items = [];
  let offset = 0;
  let hasMore = false;
  let loadToken = 0;

  function bodyEl() { return document.getElementById("drawerBody"); }
  function drawerEl() { return document.getElementById("drawer"); }

  function init() {
    const bell = document.getElementById("bellBtn");
    const drawer = drawerEl();
    const close = document.getElementById("drawerClose");
    bell.addEventListener("click", () => {
      drawer.classList.toggle("open");
      if (drawer.classList.contains("open")) reload();
      refreshBadge();
    });
    close.addEventListener("click", () => drawer.classList.remove("open"));
    document.getElementById("markAllRead").addEventListener("click", markAllRead);
    document.getElementById("tgConnectBtn").addEventListener("click", connectTelegram);

    refreshBadge();
    // периодическое обновление счётчика
    pollTimer = setInterval(refreshBadge, 60000);
  }

  // Точное число непрочитанных с сервера (не зависит от первой страницы списка)
  async function refreshBadge() {
    try {
      const res = await API.get("/api/notifications/unread-count");
      const unread = (res && res.unread) || 0;
      const badge = document.getElementById("notifBadge");
      if (unread > 0) {
        badge.textContent = unread > 99 ? "99+" : String(unread);
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
      return unread;
    } catch (e) {
      return 0;
    }
  }

  // Загрузка первой страницы. Номера токенов защищают от гонки: устаревший
  // ответ (например, запрос, начатый до «Прочитать все») ничего не перерисует.
  async function reload() {
    const token = ++loadToken;
    const body = bodyEl();
    if (!body) return;
    if (!items.length) body.innerHTML = '<div class="loader">Загрузка…</div>';
    try {
      const page = await API.get(`/api/notifications?limit=${PAGE}&offset=0`);
      if (token !== loadToken) return;
      items = page;
      offset = page.length;
      hasMore = page.length === PAGE;
      render();
    } catch (e) {
      if (token === loadToken) body.innerHTML = '<div class="empty-state">Не удалось загрузить уведомления.</div>';
    }
  }

  async function loadMore() {
    const token = ++loadToken;
    try {
      const page = await API.get(`/api/notifications?limit=${PAGE}&offset=${offset}`);
      if (token !== loadToken) return;
      items = items.concat(page);
      offset = items.length;
      hasMore = page.length === PAGE;
      render();
    } catch (e) {
      U.toast("Не удалось загрузить ещё", true);
    }
  }

  function render() {
    const body = bodyEl();
    if (!body) return;
    if (!items.length) {
      body.innerHTML = '<div class="empty-state">Уведомлений нет.</div>';
      return;
    }
    body.innerHTML =
      items
        .map(
          (n, i) => `<div class="notif ${n.is_read ? "" : "unread"} ${n.type === "overdue" ? "overdue" : ""}" data-notif="${i}">
            <div>${U.esc(n.message)}</div>
            <div class="meta">${U.fmtDateTime(n.created_at)}${n.task_id ? " · нажмите, чтобы открыть задачу" : ""}</div>
          </div>`
        )
        .join("") +
      (hasMore
        ? '<div style="text-align:center;margin-top:10px"><button class="btn btn-sm btn-outline" id="notifMore">Показать ещё</button></div>'
        : "");
    body.querySelectorAll("[data-notif]").forEach((el) =>
      el.addEventListener("click", () => onItemClick(Number(el.getAttribute("data-notif"))))
    );
    const more = document.getElementById("notifMore");
    if (more) more.addEventListener("click", loadMore);
  }

  async function onItemClick(index) {
    const n = items[index];
    if (!n) return;
    if (!n.is_read) {
      try {
        await API.post(`/api/notifications/${n.id}/read`);
        n.is_read = true;
        render();
        refreshBadge();
      } catch (e) {
        /* ignore */
      }
    }
    if (n.task_id) {
      drawerEl().classList.remove("open");
      TaskModal.openTask(n.task_id);
    }
  }

  async function markAllRead() {
    const btn = document.getElementById("markAllRead");
    if (btn) btn.disabled = true;
    try {
      await API.post("/api/notifications/read-all");
      // строго последовательно: сначала POST, потом чтение списка и счётчика
      items = items.map((n) => Object.assign({}, n, { is_read: true }));
      render();
      await reload();
      await refreshBadge();
    } catch (e) {
      U.toast("Не удалось отметить уведомления прочитанными", true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function connectTelegram() {
    const status = document.getElementById("tgStatus");
    try {
      const res = await API.post("/api/notifications/telegram-link");
      status.innerHTML = `Код привязки: <b>${res.code}</b><br>Отправьте боту команду:<br><code>/start ${res.code}</code>`;
      U.toast("Отправьте /start " + res.code + " боту");
    } catch (e) { U.toast(e.message, true); }
  }

  return { init, load: reload, refreshBadge };
})();
