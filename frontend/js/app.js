// Каркас панели: боковое меню, навигация, шапка
const App = (function () {
  // Группы ролей (см. backend/app/models.py)
  const MANAGEMENT = ["boss", "manager", "admin"];
  const ADMINS = ["admin"];
  let state = { view: "tasks", projectId: null };
  let projects = [];

  function me() { return currentUser(); }
  function isBoss() { return MANAGEMENT.includes(me().role); }
  function isAdmin() { return ADMINS.includes(me().role); }

  function navItem(id, label, icon, extraClass) {
    return `<div class="nav-item ${extraClass || ""}" data-nav="${id}">${icon ? `<span>${icon}</span>` : ""}<span>${label}</span></div>`;
  }

  function renderSidebar() {
    const sb = document.getElementById("sidebar");
    let html = "";
    html += navItem("tasks", "Задачи", "🗂️");
    html += navItem("completed", "Завершённые и снятые", "✅");
    html += navItem("calendar", "Календарь", "📅");
    // Проекты (раскрывающаяся группа)
    const projAddBtn = isBoss() ? `<button class="btn btn-sm btn-outline" id="addProjBtn" title="Создать проект" style="padding:2px 8px;margin-left:6px;">+</button>` : "";
    html += `<div class="nav-item nav-group-title" id="projectsHeader"><span>📁</span><span style="flex:1">Проекты</span>${projAddBtn}<span class="caret" id="projCaret">▶</span></div>`;
    html += `<div class="nav-sub collapsed" id="projectsSub"></div>`;
    html += navItem("storage", "Хранилище", "🗄️");
    html += navItem("contractors", "Контрагенты", "🤝");
    html += navItem("letters", "Письма", "✉️");
    html += navItem("agent", "Агент", "🤖");
    if (isBoss()) {
      html += `<div class="side-sep"></div>`;
      html += navItem("employees", "Сотрудники", "👥");
      html += navItem("exports", "Выгрузка", "📤");
      html += navItem("stats", "Статистика", "📊");
    }
    if (isAdmin()) {
      html += `<div class="side-sep"></div>`;
      html += navItem("admin", "Администрирование", "⚙️");
    }
    sb.innerHTML = html;

    document.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", () => {
        const v = el.getAttribute("data-nav");
        if (v === "tasks" || v === "completed") { state.projectId = null; }
        navigate(v);
      });
    });

    // Проекты
    const header = document.getElementById("projectsHeader");
    const sub = document.getElementById("projectsSub");
    const caret = document.getElementById("projCaret");
    header.addEventListener("click", () => {
      sub.classList.toggle("collapsed");
      caret.classList.toggle("open");
    });
    sub.innerHTML = projects
      .map(
        (p) => `<div class="nav-item" data-project="${p.id}">
          <span class="proj-name">${U.esc(p.name)}</span>${
            isBoss()
              ? `<span class="proj-btns">
                   <button class="proj-btn" data-proj-ren="${p.id}" title="Переименовать проект">✎</button>
                   <button class="proj-btn" data-proj-del="${p.id}" title="Удалить проект">×</button>
                 </span>`
              : ""
          }
        </div>`
      )
      .join("");
    sub.querySelectorAll("[data-project]").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.closest(".proj-btn")) return;
        const id = Number(el.getAttribute("data-project"));
        state.projectId = id;
        navigate("project");
      });
    });
    sub.querySelectorAll("[data-proj-ren]").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        openRenameProject(Number(el.getAttribute("data-proj-ren")));
      })
    );
    sub.querySelectorAll("[data-proj-del]").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        deleteProject(Number(el.getAttribute("data-proj-del")));
      })
    );

    // Кнопка создания проекта (начальник/админ)
    const addProjBtn = document.getElementById("addProjBtn");
    if (addProjBtn) {
      addProjBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        openCreateProjectModal();
      });
    }
  }

  async function openCreateProjectModal() {
    const handle = Modal.open({
      title: "Новый проект",
      bodyHtml: `<div class="field"><label>Название проекта *</label><input id="projName" placeholder="Например: Проект_3" /></div>`,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="projSave">Создать</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    handle.modal.querySelector("#projSave").addEventListener("click", async () => {
      const name = handle.modal.querySelector("#projName").value.trim();
      if (!name) { U.toast("Введите название", true); return; }
      try {
        await API.post("/api/projects", { name });
        U.toast("Проект создан");
        handle.close();
        await App.refreshProjects();
        renderSidebar();
      } catch (e) { U.toast(e.message, true); }
    });
  }

  function openRenameProject(projectId) {
    const p = projects.find((x) => x.id === projectId);
    if (!p) return;
    const handle = Modal.open({
      title: "Переименовать проект",
      bodyHtml: `<div class="field"><label>Название проекта *</label><input id="projRenameName" value="${U.esc(p.name)}" /></div>`,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="projRenameSave">Сохранить</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    const input = handle.modal.querySelector("#projRenameName");
    input.focus();
    input.select();
    let busy = false;
    async function save() {
      if (busy) return;
      const name = input.value.trim();
      if (!name) { U.toast("Введите название", true); return; }
      if (name === p.name) { handle.close(); return; }
      busy = true;
      try {
        await API.patch("/api/projects/" + projectId, { name });
        handle.close();
        U.toast("Проект переименован");
        projects = await API.get("/api/projects");
        renderSidebar();
        if (state.view === "project" && state.projectId === projectId) navigate("project");
      } catch (e) {
        U.toast(e.message, true);
      } finally {
        busy = false;
      }
    }
    handle.modal.querySelector("#projRenameSave").addEventListener("click", save);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });
  }

  async function deleteProject(projectId) {
    const p = projects.find((x) => x.id === projectId);
    if (!p) return;
    let count = null;
    try {
      const tasks = await API.get(
        `/api/tasks?scope=project&project_id=${projectId}&show_completed=true`
      );
      count = tasks.length;
    } catch (e) {
      count = null;
    }
    if (count) {
      U.toast(`В проекте «${p.name}» ${count} задач(и) — удалить можно только проект без задач`, true);
      return;
    }
    if (!confirm(`Удалить проект «${p.name}»? Действие необратимо.`)) return;
    try {
      await API.del("/api/projects/" + projectId);
      U.toast("Проект удалён");
      const wasCurrent = state.view === "project" && state.projectId === projectId;
      projects = await API.get("/api/projects");
      renderSidebar();
      if (wasCurrent) {
        state.projectId = null;
        state.view = "tasks";
        navigate("tasks");
      }
    } catch (e) {
      U.toast(e.message, true);
    }
  }

  function highlightNav() {
    document.querySelectorAll("[data-nav],[data-project]").forEach((el) => el.classList.remove("active"));
    if (state.view === "project") {
      const el = document.querySelector(`[data-project="${state.projectId}"]`);
      if (el) { el.classList.add("active"); document.getElementById("projectsSub").classList.remove("collapsed"); document.getElementById("projCaret").classList.add("open"); }
    } else {
      const el = document.querySelector(`[data-nav="${state.view}"]`);
      if (el) el.classList.add("active");
    }
  }

  async function navigate(view) {
    state.view = view;
    highlightNav();
    const content = document.getElementById("content");
    content.innerHTML = '<div class="loader">Загрузка…</div>';
    try {
      if (view === "tasks") await Tasks.render(content, { scope: "mine" });
      else if (view === "completed") await Tasks.render(content, { scope: "completed" });
      else if (view === "calendar") await Calendar.render(content);
      else if (view === "storage") await Storage.render(content);
      else if (view === "contractors") await Contractors.render(content);
      else if (view === "letters") await Letters.render(content);
      else if (view === "agent") await Agent.render(content);
      else if (view === "project") await Tasks.render(content, { scope: "project", projectId: state.projectId });
      else if (view === "employees") await Employees.render(content);
      else if (view === "exports") await Exports.render(content);
      else if (view === "stats") await Stats.render(content);
      else if (view === "admin") await renderAdmin(content);
    } catch (e) {
      content.innerHTML = `<div class="empty-state">Ошибка: ${U.esc(e.message)}</div>`;
    }
  }

  async function renderAdmin(content) {
    content.innerHTML = `
      <div class="page-head"><h2>Администрирование</h2></div>
      <div class="stat-grid" style="max-width:900px">
        <div class="stat-card"><div class="label">Создать сотрудника (сразу подтверждён)</div>
          <button class="btn" id="adminCreateUser" style="margin-top:10px">Добавить сотрудника</button></div>
        <div class="stat-card"><div class="label">Импорт задач из xlsx</div>
          <input type="file" id="importTasksFile" accept=".xlsx,.xlsm" style="margin-top:10px" />
          <button class="btn btn-outline btn-sm" id="importTasksBtn" style="margin-top:8px">Импортировать</button></div>
        <div class="stat-card"><div class="label">Экспорт всех задач</div>
          <button class="btn btn-outline" id="exportAllTasks" style="margin-top:10px">Скачать xlsx</button></div>
        <div class="stat-card"><div class="label">Экспорт сотрудников</div>
          <button class="btn btn-outline" id="exportAllEmps" style="margin-top:10px">Скачать xlsx</button></div>
        <div class="stat-card"><div class="label">Роли пользователей</div>
          <button class="btn btn-outline" id="roleManage" style="margin-top:10px">Управлять ролями</button></div>
        <div class="stat-card"><div class="label">Почта: проверка отправки</div>
          <button class="btn btn-outline" id="testMailBtn" style="margin-top:10px">Отправить тестовое письмо</button></div>
      </div>
    `;
    document.getElementById("adminCreateUser").addEventListener("click", Admin.createUser);
    document.getElementById("importTasksBtn").addEventListener("click", Admin.importTasks);
    document.getElementById("exportAllTasks").addEventListener("click", () => Admin.download("/api/import/tasks-export", "all_tasks.xlsx"));
    document.getElementById("exportAllEmps").addEventListener("click", () => Admin.download("/api/import/employees-export", "employees.xlsx"));
    document.getElementById("roleManage").addEventListener("click", Admin.manageRoles);
    document.getElementById("testMailBtn").addEventListener("click", Admin.testMail);
  }

  // ---- Прямые ссылки: #/doc/12, #/folder/3, #/task/45 ----
  async function handleHash() {
    const m = (location.hash || "").match(/^#\/(doc|folder|task|contractor)\/(\d+)$/);
    if (!m) return;
    const kind = m[1];
    const id = Number(m[2]);
    try {
      if (kind === "task") {
        await navigate("tasks");
        TaskModal.openTask(id);
      } else if (kind === "doc") {
        await navigate("storage");
        Storage.openDocument(id);
      } else if (kind === "folder") {
        await navigate("storage");
        Storage.selectFolder(id);
      } else if (kind === "contractor") {
        await navigate("contractors");
        Contractors.openCard(id);
      }
    } catch (e) {
      U.toast("Не удалось открыть ссылку", true);
    }
  }

  // ---- Инициализация ----
  async function init() {
    const user = currentUser();
    if (!API.token() || !user) { location.href = "/login"; return; }
    document.getElementById("userLabel").textContent = `${user.full_name} · ${U.roleLabel(user.role)}`;
    try {
      projects = await API.get("/api/projects");
    } catch (e) {
      projects = [];
    }
    renderSidebar();
    await navigate("tasks");
    Notifications.init();
    await handleHash();
    window.addEventListener("hashchange", handleHash);
  }

  // ---- Выход ----
  document.addEventListener("DOMContentLoaded", () => {
    const logout = document.getElementById("logoutBtn");
    if (logout) logout.addEventListener("click", () => { API.clearToken(); location.href = "/login"; });
    init();
    document.addEventListener("tasks-changed", () => {
      if (["tasks", "completed", "project", "calendar"].includes(state.view)) navigate(state.view);
    });
  });

  const Admin = {
    async createUser() {
      Employees.openCreateUserModal({ admin: true });
    },
    async importTasks() {
      const input = document.getElementById("importTasksFile");
      if (!input.files.length) { U.toast("Выберите файл", true); return; }
      const fd = new FormData();
      fd.append("file", input.files[0]);
      try {
        const res = await API.postForm("/api/import/tasks", fd);
        U.toast(`Импортировано задач: ${res.tasks_created}, проектов: ${res.projects_created}`);
        projects = await API.get("/api/projects");
        renderSidebar();
        navigate(state.view);
      } catch (e) { U.toast(e.message, true); }
    },
    async download(path, filename) {
      const res = await API.get(path);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
      URL.revokeObjectURL(url);
    },
    async manageRoles() {
      const users = await API.get("/api/users/active");
      const all = [];
      // также добавим резервных через отдельных запросов не нужно — берём активных + текущих
      const body = `<table class="data"><thead><tr><th>ФИО</th><th>Роль</th><th></th></tr></thead><tbody id="roleRows"></tbody></table>`;
      const handle = Modal.open({ title: "Назначение ролей", bodyHtml: body, wide: true });
      const tbody = handle.modal.querySelector("#roleRows");
      // загрузим полный список пользователей (активных как минимум)
      for (const u of users) {
        const tr = document.createElement("tr");
        const opts = U.roleOptions()
          .map((o) => `<option value="${o.value}"${o.value === u.role ? " selected" : ""}>${o.label}</option>`)
          .join("");
        tr.innerHTML = `<td>${U.esc(u.full_name)}</td>
          <td><select data-r="${u.id}">${opts}</select></td>
          <td><button class="btn btn-sm" data-save="${u.id}">Сохранить</button></td>`;
        tbody.appendChild(tr);
        tr.querySelector("[data-save]").addEventListener("click", async () => {
          const role = tr.querySelector("select").value;
          try { await API.patch(`/api/users/${u.id}/role`, { role }); U.toast("Роль обновлена"); }
          catch (e) { U.toast(e.message, true); }
        });
      }
    },
    async testMail() {
      const me = currentUser();
      const to = prompt("Кому отправить тестовое письмо?", (me && me.email) || "");
      if (to === null) return;
      try {
        const r = await API.post("/api/system/test-email", { to: to.trim() });
        if (r.ok) U.toast(`Письмо отправлено: ${r.to} (${r.status})`);
        else U.toast(`Письмо не отправлено: ${r.status}`, true);
      } catch (e) { U.toast(e.message, true); }
    },
  };

  return { navigate, getProjects: () => projects, isBoss, isAdmin, state, refreshProjects: async () => { projects = await API.get("/api/projects"); } };
})();
