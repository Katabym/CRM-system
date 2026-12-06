// Вкладки задач: таблица + фильтры + создание задачи
const Tasks = (function () {
  function deadlineCell(t) {
    if (!t.deadline) return `<td>${U.fmtDate(t.deadline)}</td>`;
    const dl = U.daysLeft(t.deadline);
    let cls = "";
    let title = "";
    if (t.status !== "done" && dl !== null) {
      if (dl < 0) { cls = "deadline-over"; title = `Просрочено на ${-dl} дн.`; }
      else if (dl === 0) { cls = "deadline-soon"; title = "Дедлайн сегодня"; }
      else if (dl <= 2) { cls = "deadline-soon"; title = `Осталось ${dl} дн.`; }
    }
    return `<td class="${cls}" title="${title}">${U.fmtDate(t.deadline)}</td>`;
  }

  function renderTable(tasks, ctx) {
    if (!tasks.length) return '<div class="empty-state">Задач не найдено.</div>';
    const rows = tasks
      .map((t) => {
        const creators = U.esc(t.creator.full_name);
        const assignees = t.assignees.length ? t.assignees.map((a) => U.esc(a.full_name)).join(", ") : '<span class="muted">не назначены</span>';
        return `<tr data-task="${t.id}">
          <td>${creators}</td>
          <td>${U.statusHtml(t.status)}</td>
          <td>${U.tagHtml(t.tag)}</td>
          <td>${U.esc(t.title)}</td>
          <td>${assignees}</td>
          <td>${U.fmtDate(t.created_at)}</td>
          ${deadlineCell(t)}
        </tr>`;
      })
      .join("");
    return `<div class="table-card"><table class="data">
      <thead><tr>
        <th>Поставил</th><th>Статус</th><th>Тег</th><th>Суть задачи</th>
        <th>Ответственный</th><th>Дата</th><th>Дедлайн</th>
      </tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  async function render(container, ctx) {
    let title = "Мои задачи";
    if (ctx.scope === "completed") title = "Завершённые задачи";
    else if (ctx.scope === "project") {
      const p = App.getProjects().find((x) => x.id === ctx.projectId);
      title = p ? p.name : "Проект";
    }

    container.innerHTML = `
      <div class="page-head">
        <h2>${U.esc(title)}</h2>
        <div class="spacer"></div>
        <button class="btn" id="createTaskBtn">+ Создать задачу</button>
      </div>
      ${ctx.scope !== "completed" ? `
      <div class="filters">
        <div class="field"><label>Название</label><input id="fTitle" placeholder="поиск по названию"></div>
        <div class="field"><label>Ответственный (ФИО)</label><input id="fAssignee" placeholder="ФИО"></div>
        <div class="field"><label>Создатель (ФИО)</label><input id="fCreator" placeholder="ФИО"></div>
        <div class="field"><label>Дата с</label><input type="date" id="fFrom"></div>
        <div class="field"><label>Дата по</label><input type="date" id="fTo"></div>
        ${ctx.scope === "project" ? `
        <div class="field checkbox-row"><input type="checkbox" id="fShowDone"><label for="fShowDone" style="font-size:13px;color:var(--text)">Показать завершённые</label></div>` : ""}
        <button class="btn btn-outline btn-sm" id="applyFilters">Применить</button>
      </div>` : ""}
      <div id="tableHolder"><div class="loader">Загрузка…</div></div>
    `;

    async function load() {
      const params = new URLSearchParams();
      params.set("scope", ctx.scope === "project" ? "project" : ctx.scope);
      if (ctx.projectId) params.set("project_id", ctx.projectId);
      const fi = document.getElementById("fTitle");
      if (fi && fi.value.trim()) params.set("title", fi.value.trim());
      const fa = document.getElementById("fAssignee");
      if (fa && fa.value.trim()) params.set("assignee", fa.value.trim());
      const fc = document.getElementById("fCreator");
      if (fc && fc.value.trim()) params.set("creator", fc.value.trim());
      const ff = document.getElementById("fFrom");
      if (ff && ff.value) params.set("date_from", ff.value);
      const ft = document.getElementById("fTo");
      if (ft && ft.value) params.set("date_to", ft.value);
      const sd = document.getElementById("fShowDone");
      if (sd && sd.checked) params.set("show_completed", "true");

      const tasks = await API.get("/api/tasks?" + params.toString());
      const holder = document.getElementById("tableHolder");
      holder.innerHTML = renderTable(tasks, ctx);
      holder.querySelectorAll("[data-task]").forEach((tr) => {
        tr.addEventListener("click", () => TaskModal.openTask(Number(tr.getAttribute("data-task")), { onDeleted: () => load() }));
      });
    }

    document.getElementById("createTaskBtn").addEventListener("click", () =>
      TaskForm.open({ projectId: ctx.projectId || (App.getProjects()[0] && App.getProjects()[0].id), onSaved: load })
    );

    const apply = document.getElementById("applyFilters");
    if (apply) apply.addEventListener("click", load);
    // авто-применение при вводе
    ["fTitle", "fAssignee", "fCreator"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) { let tmr; el.addEventListener("input", () => { clearTimeout(tmr); tmr = setTimeout(load, 350); }); }
    });
    const sd = document.getElementById("fShowDone");
    if (sd) sd.addEventListener("change", load);

    await load();
  }

  return { render };
})();

// Форма создания задачи (модальное окно) с автокомплитом ответственных
const TaskForm = (function () {
  async function open(opts) {
    opts = opts || {};
    const projects = App.getProjects();
    const activeUsers = await API.get("/api/users/active");

    const projectOptions = projects
      .map((p) => `<option value="${p.id}" ${p.id === opts.projectId ? "selected" : ""}>${U.esc(p.name)}</option>`)
      .join("");

    const body = `
      <div class="grid-2">
        <div class="field"><label>Проект</label><select id="tfProject">${projectOptions}</select></div>
        <div class="field"><label>Тег</label>
          <select id="tfTag">
            <option value="normal" selected>Обычная</option>
            <option value="urgent">Срочная</option>
            <option value="regular">Регулярная</option>
          </select>
        </div>
      </div>
      <div class="field"><label>Краткое описание задачи *</label><input id="tfTitle" placeholder="Суть задачи" /></div>
      <div class="field"><label>Подробное описание</label><textarea id="tfDesc" rows="2"></textarea></div>
      <div class="field"><label>Этапы и действия по выполнению</label><textarea id="tfStages" rows="3"></textarea></div>
      <div class="field"><label>Ответственные (начните вводить ФИО)</label>
        <div class="autocomplete">
          <input id="tfAssigneeInput" placeholder="Поиск сотрудника..." autocomplete="off" />
          <div class="ac-list" id="tfAcList"></div>
        </div>
        <div class="tag-preview-list" id="tfChips"></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Дедлайн</label><input type="date" id="tfDeadline" /></div>
        <div class="field"><label>Статус</label>
          <select id="tfStatus">
            <option value="unassigned" selected>Не назначена</option>
            <option value="in_progress">В работе</option>
            <option value="done">Завершена</option>
          </select>
        </div>
      </div>
      <div class="field"><label>Комментарий инициатора (опционально)</label><textarea id="tfComment" rows="2"></textarea></div>
      <div class="field"><label>Прикрепить документ (до 20 МБ, опционально)</label><input type="file" id="tfFile" /></div>
    `;

    const handle = Modal.open({
      title: "Новая задача",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="tfSave">Создать</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());

    const selected = [];
    const chipsEl = handle.modal.querySelector("#tfChips");
    const input = handle.modal.querySelector("#tfAssigneeInput");
    const acList = handle.modal.querySelector("#tfAcList");

    function renderChips() {
      chipsEl.innerHTML = selected
        .map((u) => `<span class="chip">${U.esc(u.full_name)}<span class="x" data-rm="${u.id}">×</span></span>`)
        .join("");
      chipsEl.querySelectorAll("[data-rm]").forEach((x) =>
        x.addEventListener("click", () => {
          const id = Number(x.getAttribute("data-rm"));
          const i = selected.findIndex((u) => u.id === id);
          if (i >= 0) selected.splice(i, 1);
          renderChips();
        })
      );
    }

    function showAc() {
      const q = input.value.trim().toLowerCase();
      const list = activeUsers.filter(
        (u) => !selected.some((s) => s.id === u.id) && (!q || u.full_name.toLowerCase().includes(q))
      );
      if (!list.length) { acList.classList.remove("open"); return; }
      acList.innerHTML = list
        .slice(0, 20)
        .map((u) => `<div class="ac-item" data-uid="${u.id}">${U.esc(u.full_name)}${u.position ? ` <span class="muted">· ${U.esc(u.position)}</span>` : ""}</div>`)
        .join("");
      acList.classList.add("open");
      acList.querySelectorAll("[data-uid]").forEach((el) =>
        el.addEventListener("click", () => {
          const u = activeUsers.find((x) => x.id === Number(el.getAttribute("data-uid")));
          selected.push(u);
          renderChips();
          input.value = "";
          acList.classList.remove("open");
          input.focus();
        })
      );
    }
    input.addEventListener("input", showAc);
    input.addEventListener("focus", showAc);
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".autocomplete")) acList.classList.remove("open");
    });

    handle.modal.querySelector("#tfSave").addEventListener("click", async () => {
      const title = handle.modal.querySelector("#tfTitle").value.trim();
      if (!title) { U.toast("Введите краткое описание", true); return; }
      const payload = {
        project_id: Number(handle.modal.querySelector("#tfProject").value),
        title,
        description: handle.modal.querySelector("#tfDesc").value.trim(),
        stages: handle.modal.querySelector("#tfStages").value.trim(),
        tag: handle.modal.querySelector("#tfTag").value,
        status: handle.modal.querySelector("#tfStatus").value,
        deadline: handle.modal.querySelector("#tfDeadline").value || null,
        initiator_comment: handle.modal.querySelector("#tfComment").value.trim(),
        assignee_ids: selected.map((u) => u.id),
      };
      try {
        const created = await API.post("/api/tasks", payload);
        const fileInput = handle.modal.querySelector("#tfFile");
        if (fileInput.files.length) {
          const fd = new FormData();
          fd.append("file", fileInput.files[0]);
          await API.postForm(`/api/tasks/${created.id}/attachments`, fd);
        }
        U.toast("Задача создана");
        handle.close();
        if (opts.onSaved) opts.onSaved();
        else window.dispatchEvent(new Event("tasks-changed"));
      } catch (e) {
        U.toast(e.message, true);
      }
    });
  }

  return { open };
})();
