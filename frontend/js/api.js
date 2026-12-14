// Общий API-клиент и утилиты
const API = {
  token() { return localStorage.getItem("crm_token"); },
  setToken(t) { localStorage.setItem("crm_token", t); },
  clearToken() { localStorage.removeItem("crm_token"); localStorage.removeItem("crm_user"); },

  async req(method, path, body, isForm) {
    const headers = {};
    const t = this.token();
    if (t) headers["Authorization"] = "Bearer " + t;
    let payload;
    if (body !== undefined) {
      if (isForm) { payload = body; }
      else { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
    }
    const res = await fetch(path, { method, headers, body: payload });
    if (res.status === 401) {
      this.clearToken();
      if (!location.pathname.endsWith("login")) location.href = "/login";
      throw new Error("Не авторизован");
    }
    if (res.status === 204) return null;
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Ошибка запроса");
      return data;
    }
    if (!res.ok) throw new Error("Ошибка запроса");
    return res;
  },
  get(p) { return this.req("GET", p); },
  post(p, b) { return this.req("POST", p, b); },
  patch(p, b) { return this.req("PATCH", p, b); },
  del(p) { return this.req("DELETE", p); },
  postForm(p, form) { return this.req("POST", p, form, true); },
};

const U = {
  esc(s) {
    if (s === null || s === undefined) return "";
    return String(s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  },
  // Разбор ISO-строки как «локального» времени без сдвига UTC.
  // "2026-11-05" -> 5 окт? нет: 5 ноября;  "2026-11-05T03:00:00" -> то же 5 ноября 03:00.
  parseLocal(s) {
    if (!s) return null;
    const m = String(s).match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/);
    if (!m) return null;
    const [, y, mo, da, hh, mi, ss] = m;
    return new Date(+y, +mo - 1, +da, +(hh || 0), +(mi || 0), +(ss || 0));
  },
  fmtDate(s) {
    if (!s) return "—";
    const d = this.parseLocal(s) || new Date(s);
    if (isNaN(d)) return s;
    return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" });
  },
  fmtDateTime(s) {
    if (!s) return "—";
    const d = this.parseLocal(s) || new Date(s);
    if (isNaN(d)) return s;
    return d.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  },
  // Дней до дедлайна (по локальной дате). null — если нет дедлайна.
  daysLeft(deadline) {
    const dl = this.parseLocal(deadline);
    if (!dl) return null;
    const today = new Date();
    const a = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    const b = new Date(dl.getFullYear(), dl.getMonth(), dl.getDate());
    return Math.round((b - a) / 86400000);
  },
  isoDate(d) {
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  },
  tagLabel(tag) {
    return { urgent: "Срочная", normal: "Обычная", regular: "Регулярная" }[tag] || tag;
  },
  tagHtml(tag) {
    return `<span class="tag ${tag}"><span class="dot"></span>${U.tagLabel(tag)}</span>`;
  },
  statusLabel(s) {
    return { assigned: "Назначено", in_progress: "В работе", done: "Завершена", cancelled: "Задача снята" }[s] || s;
  },
  statusHtml(s) {
    return `<span class="status ${s}">${U.statusLabel(s)}</span>`;
  },
  statusOptions() {
    return [
      { value: "assigned", label: "Назначено" },
      { value: "in_progress", label: "В работе" },
      { value: "done", label: "Завершена" },
      { value: "cancelled", label: "Задача снята" },
    ];
  },
  tagOptions() {
    return [
      { value: "urgent", label: "Срочная" },
      { value: "normal", label: "Обычная" },
      { value: "regular", label: "Регулярная" },
    ];
  },
  // Готовые варианты фильтра по дедлайну
  deadlineOptions() {
    return [
      { value: "overdue", label: "Просрочено" },
      { value: "today", label: "Сегодня" },
      { value: "tomorrow", label: "Завтра" },
      { value: "week", label: "На этой неделе" },
      { value: "month", label: "В этом месяце" },
      { value: "none", label: "Без срока" },
    ];
  },
  recurrenceLabel(r, days) {
    if (!r || r === "none") return "";
    if (r === "weekly") return "еженедельно";
    if (r === "monthly") return "ежемесячно";
    if (r === "interval") return `каждые ${days || "?"} дн.`;
    return r;
  },
  // Переключатель «Информирование»: «Не требуется» (normal) / «Требуется» (mailing)
  kindRadio(name, current) {
    const cur = current === "mailing" ? "mailing" : "normal";
    return `<div class="radio-row">
      <label class="radio-opt"><input type="radio" name="${name}" value="normal"${cur === "normal" ? " checked" : ""}> Не требуется</label>
      <label class="radio-opt"><input type="radio" name="${name}" value="mailing"${cur === "mailing" ? " checked" : ""}> Требуется</label>
    </div>`;
  },
  roleLabel(r) {
    return {
      worker: "Работник",
      lawyer: "Юрист",
      accountant: "Бухгалтер",
      boss: "Руководитель",
      manager: "Управляющий",
      admin: "Админ",
    }[r] || r;
  },
  // Варианты для выпадающих списков ролей
  roleOptions() {
    return [
      { value: "worker", label: "Работник" },
      { value: "lawyer", label: "Юрист" },
      { value: "accountant", label: "Бухгалтер" },
      { value: "boss", label: "Руководитель" },
      { value: "manager", label: "Управляющий" },
      { value: "admin", label: "Админ" },
    ];
  },
  daysLeftText(days) {
    if (days === null || days === undefined) return "Дедлайн не указан";
    if (days < 0) return `Просрочено на ${-days} дн.`;
    if (days === 0) return "Дедлайн сегодня";
    if (days === 1) return "Остался 1 день";
    return `Осталось ${days} дн.`;
  },
  toast(msg, isError) {
    let el = document.getElementById("toast");
    if (!el) { el = document.createElement("div"); el.id = "toast"; el.className = "toast"; document.body.appendChild(el); }
    el.textContent = msg;
    el.className = "toast show" + (isError ? " error" : "");
    clearTimeout(el._t);
    el._t = setTimeout(() => (el.className = "toast" + (isError ? " error" : "")), 3000);
  },
};

function currentUser() {
  try { return JSON.parse(localStorage.getItem("crm_user") || "null"); } catch { return null; }
}
function setCurrentUser(u) { localStorage.setItem("crm_user", JSON.stringify(u)); }
