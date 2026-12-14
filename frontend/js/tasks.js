// Вкладки задач: таблица + фильтры + создание задачи
const Tasks = (function () {
  function deadlineCell(t) {
    if (!t.deadline) return `<td>${U.fmtDate(t.deadline)}</td>`;
    const dl = U.daysLeft(t.deadline);
    let cls = "";
    let title = "";
    if (t.status !== "done" && t.status !== "cancelled" && dl !== null) {
      if (dl < 0) { cls = "deadline-over"; title = `Просрочено на ${-dl} дн.`; }
      else if (dl === 0) { cls = "deadline-soon"; title = "Дедлайн сегодня"; }
      else if (dl <= 2) { cls = "deadline-soon"; title = `Осталось ${dl} дн.`; }
    }
    return `<td class="${cls}" title="${title}">${U.fmtDate(t.deadline)}</td>`;
  }

  function recurrenceBadge(t) {
    if (!t.recurrence || t.recurrence === "none" || !t.recurrence_active) return "";
    const label = U.recurrenceLabel(t.recurrence, t.recurrence_days);
    const next = t.next_run_date ? ` · след. ${U.fmtDate(t.next_run_date)}` : "";
    return `<span class="rec-badge" title="Повторение: ${U.esc(label + next)}">⟳</span>`;
  }

  function renderTable(tasks, ctx) {
    if (!tasks.length) return '<div class="empty-state">Задач не найдено.</div>';
    const showProject = ctx.scope !== "project";
    const rows = tasks
      .map((t) => {
        const creator = `${U.esc(t.creator.full_name)}, ${U.fmtDate(t.created_at)}`;
        const assignees = t.assignees.length
          ? t.assignees.map((a) => U.esc(a.full_name)).join(", ")
          : '<span class="muted">не назначены</span>';
        const project = t.project ? U.esc(t.project.name) : "—";
        return `<tr data-task="${t.id}">
          <td>${creator}</td>
          <td>${U.statusHtml(t.status)}</td>
          <td>${U.tagHtml(t.tag)}</td>
          <td>${recurrenceBadge(t)}${t.kind === "mailing" ? '<span class="inf-badge" title="Информирование требуется">✉</span>' : ""}${U.esc(t.title)}</td>
          <td>${assignees}</td>
          ${showProject ? `<td>${project}</td>` : ""}
          ${deadlineCell(t)}
        </tr>`;
      })
      .join("");
    return `<div class="table-card"><table class="data">
      <thead><tr>
        <th>Инициатор</th><th>Статус</th><th>Периодичность</th><th>Название задачи</th>
        <th>Ответственный</th>${showProject ? "<th>Проект</th>" : ""}<th>Дедлайн</th>
      </tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function storageKey(ctx) {
    return `crm_filters_${ctx.scope}${ctx.projectId ? "_p" + ctx.projectId : ""}`;
  }
  function loadSaved(ctx) {
    try { return JSON.parse(localStorage.getItem(storageKey(ctx)) || "{}"); } catch { return {}; }
  }
  function saveFilters(ctx, data) {
    try { localStorage.setItem(storageKey(ctx), JSON.stringify(data)); } catch {}
  }

  async function render(container, ctx) {
    let title = "Мои задачи";
    if (ctx.scope === "completed") title = "Завершённые и снятые задачи";
    else if (ctx.scope === "project") {
      const p = App.getProjects().find((x) => x.id === ctx.projectId);
      title = p ? p.name : "Проект";
    }

    const saved = loadSaved(ctx);
    const users = await API.get("/api/users/active").catch(() => []);
    const projectOptions = App.getProjects().map((p) => ({ value: String(p.id), label: p.name }));
    const userOptions = users.map((u) => ({ value: String(u.id), label: u.full_name }));

    container.innerHTML = `
      <div class="page-head">
        <h2>${U.esc(title)}</h2>
        <div class="spacer"></div>
        <button class="btn" id="createTaskBtn">+ Создать задачу</button>
      </div>
      ${ctx.scope === "project" ? `<div id="projectObject"></div>` : ""}
      <div class="filters">
        <div class="field"><label>Название</label><input id="fTitle" placeholder="поиск по названию" value="${U.esc(saved.title || "")}"></div>
        <div class="field"><label>Ответственный</label><div id="fAssignee"></div></div>
        <div class="field"><label>Инициатор</label><input id="fCreator" placeholder="ФИО" value="${U.esc(saved.creator || "")}"></div>
        ${ctx.scope !== "project" ? `<div class="field"><label>Проект</label><div id="fProject"></div></div>` : ""}
        ${ctx.scope !== "completed" ? `<div class="field"><label>Статус</label><div id="fStatus"></div></div>` : ""}
        <div class="field"><label>Периодичность</label><div id="fTag"></div></div>
        <div class="field"><label>Дедлайн</label><div id="fDeadline"></div></div>
        <div class="field"><label>Дата постановки с</label><input type="date" id="fFrom" value="${saved.dateFrom || ""}"></div>
        <div class="field"><label>по</label><input type="date" id="fTo" value="${saved.dateTo || ""}"></div>
        ${ctx.scope === "project" ? `
        <div class="field checkbox-row"><input type="checkbox" id="fShowDone" ${saved.showDone ? "checked" : ""}><label for="fShowDone" style="font-size:13px;color:var(--text)">Показать завершённые и снятые</label></div>` : ""}
        <button class="btn btn-outline btn-sm" id="resetFilters">Сбросить</button>
      </div>
      <div id="tableHolder"><div class="loader">Загрузка…</div></div>
    `;

    const ms = {};
    if (ctx.scope === "project") ObjectCard.mount(document.getElementById("projectObject"), ctx.projectId);
    ms.assignee = MultiSelect.create(document.getElementById("fAssignee"), {
      options: userOptions,
      selected: saved.assigneeIds || [],
      placeholder: "Все",
      onChange: () => load(),
    });
    if (document.getElementById("fProject")) {
      ms.project = MultiSelect.create(document.getElementById("fProject"), {
        options: projectOptions,
        selected: saved.projectIds || [],
        placeholder: "Все",
        onChange: () => load(),
      });
    }
    if (document.getElementById("fStatus")) {
      ms.status = MultiSelect.create(document.getElementById("fStatus"), {
        options: U.statusOptions(),
        selected: saved.statuses || [],
        placeholder: "Все",
        onChange: () => load(),
      });
    }
    ms.tag = MultiSelect.create(document.getElementById("fTag"), {
      options: U.tagOptions(),
      selected: saved.tags || [],
      placeholder: "Все",
      onChange: () => load(),
    });
    ms.deadline = MultiSelect.create(document.getElementById("fDeadline"), {
      options: U.deadlineOptions(),
      selected: saved.deadlines || [],
      placeholder: "Любой",
      onChange: () => load(),
    });

    function currentFilters() {
      return {
        title: document.getElementById("fTitle").value.trim(),
        creator: document.getElementById("fCreator").value.trim(),
        dateFrom: document.getElementById("fFrom").value || "",
        dateTo: document.getElementById("fTo").value || "",
        showDone: !!(document.getElementById("fShowDone") || {}).checked,
        assigneeIds: ms.assignee.value,
        projectIds: ms.project ? ms.project.value : [],
        statuses: ms.status ? ms.status.value : [],
        tags: ms.tag.value,
        deadlines: ms.deadline.value,
      };
    }

    async function load() {
      const f = currentFilters();
      saveFilters(ctx, f);

      const params = new URLSearchParams();
      params.set("scope", ctx.scope);
      if (ctx.projectId) params.append("project_id", ctx.projectId);
      if (f.title) params.set("title", f.title);
      if (f.creator) params.set("creator", f.creator);
      if (f.dateFrom) params.set("date_from", f.dateFrom);
      if (f.dateTo) params.set("date_to", f.dateTo);
      if (f.showDone) params.set("show_completed", "true");
      f.assigneeIds.forEach((v) => params.append("assignee_id", v));
      if (!ctx.projectId) f.projectIds.forEach((v) => params.append("project_id", v));
      f.statuses.forEach((v) => params.append("status", v));
      f.tags.forEach((v) => params.append("tag", v));
      f.deadlines.forEach((v) => params.append("deadline", v));

      const tasks = await API.get("/api/tasks?" + params.toString());
      const holder = document.getElementById("tableHolder");
      holder.innerHTML = renderTable(tasks, ctx);
      holder.querySelectorAll("[data-task]").forEach((tr) => {
        tr.addEventListener("click", () =>
          TaskModal.openTask(Number(tr.getAttribute("data-task")), { onDeleted: () => load() })
        );
      });
    }

    document.getElementById("createTaskBtn").addEventListener("click", () =>
      TaskForm.open({
        projectId: ctx.projectId || (App.getProjects()[0] && App.getProjects()[0].id),
        onSaved: load,
      })
    );

    document.getElementById("resetFilters").addEventListener("click", () => {
      document.getElementById("fTitle").value = "";
      document.getElementById("fCreator").value = "";
      document.getElementById("fFrom").value = "";
      document.getElementById("fTo").value = "";
      const sd = document.getElementById("fShowDone");
      if (sd) sd.checked = false;
      Object.values(ms).forEach((m) => m.set([]));
      load();
    });

    ["fTitle", "fCreator"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        let tmr;
        el.addEventListener("input", () => { clearTimeout(tmr); tmr = setTimeout(load, 350); });
      }
    });
    ["fFrom", "fTo"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("change", load);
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
        <div class="field"><label>Периодичность</label>
          <select id="tfTag">
            <option value="normal" selected>Обычная</option>
            <option value="urgent">Срочная</option>
            <option value="regular">Регулярная</option>
          </select>
        </div>
      </div>
      <div class="field"><label>Информирование</label>${U.kindRadio("tfKind", "normal")}</div>
      <div id="tfMail" class="hidden"></div>
      <div class="field"><label>Название задачи *</label><textarea id="tfTitle" rows="1" placeholder="Коротко: что нужно сделать"></textarea></div>
      <div class="field"><label>Суть задачи</label><textarea id="tfDesc" rows="4" placeholder="Подробное описание задачи"></textarea></div>
      <div class="field"><label>Реализация задачи</label><textarea id="tfStages" rows="4" placeholder="Этапы и действия по выполнению"></textarea></div>
      <div class="field"><label>Ответственные (начните вводить ФИО)</label>
        <div class="autocomplete">
          <input id="tfAssigneeInput" placeholder="Поиск сотрудника..." autocomplete="off" />
          <div class="ac-list" id="tfAcList"></div>
        </div>
        <div class="tag-preview-list" id="tfChips"></div>
      </div>
      <div class="field"><label>Контрагенты (необязательно, можно несколько)</label>
        <div class="autocomplete">
          <input id="tfContractorInput" placeholder="Начните вводить название..." autocomplete="off" />
          <div class="ac-list" id="tfContractorAc"></div>
        </div>
        <div class="tag-preview-list" id="tfContractorChips"></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Дедлайн</label><input type="date" id="tfDeadline" value="${opts.deadline || ""}" /></div>
        <div class="field"><label>Повтор задачи</label>
          <select id="tfRec">
            <option value="none" selected>Не повторяется</option>
            <option value="weekly">Еженедельно</option>
            <option value="monthly">Ежемесячно</option>
            <option value="interval">Каждые N дней</option>
          </select>
        </div>
      </div>
      <div class="field hidden" id="tfRecDaysWrap"><label>Повторять каждые, дней</label><input type="number" id="tfRecDays" min="1" max="3650" value="30" /></div>
      <div class="field"><label>Комментарий инициатора (опционально)</label><textarea id="tfComment" rows="3"></textarea></div>
      <div class="field"><label>Прикрепить документ (до 20 МБ, опционально)</label><input type="file" id="tfFile" /></div>
    `;

    const handle = Modal.open({
      title: "Новая задача",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="tfSave">Создать</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());

    const recSel = handle.modal.querySelector("#tfRec");
    const recDaysWrap = handle.modal.querySelector("#tfRecDaysWrap");
    function syncRec() {
      recDaysWrap.classList.toggle("hidden", recSel.value !== "interval");
    }
    recSel.addEventListener("change", syncRec);

    // ---- информирование и поля рассылки ----
    const mailHost = handle.modal.querySelector("#tfMail");
    let mailFields = null;
    function getKind() {
      const r = handle.modal.querySelector('input[name="tfKind"]:checked');
      return r ? r.value : "normal";
    }
    async function syncKind() {
      const isMail = getKind() === "mailing";
      mailHost.classList.toggle("hidden", !isMail);
      if (isMail && !mailFields) {
        mailFields = await MailFields.mount(mailHost, {});
      }
    }
    handle.modal.querySelectorAll('input[name="tfKind"]').forEach((r) =>
      r.addEventListener("change", syncKind)
    );
    // тег «Регулярная» включает повторение по умолчанию
    handle.modal.querySelector("#tfTag").addEventListener("change", (e) => {
      if (e.target.value === "regular" && recSel.value === "none") {
        recSel.value = "weekly";
      }
      syncRec();
    });
    syncRec();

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

    // ---- контрагенты ----
    const selectedContractors = [];
    const cChipsEl = handle.modal.querySelector("#tfContractorChips");
    const cInput = handle.modal.querySelector("#tfContractorInput");
    const cAc = handle.modal.querySelector("#tfContractorAc");

    function renderContractorChips() {
      cChipsEl.innerHTML = selectedContractors
        .map((c) => `<span class="chip">${U.esc(c.name)}<span class="x" data-rmc="${c.id}">×</span></span>`)
        .join("");
      cChipsEl.querySelectorAll("[data-rmc]").forEach((x) =>
        x.addEventListener("click", () => {
          const id = Number(x.getAttribute("data-rmc"));
          const i = selectedContractors.findIndex((c) => c.id === id);
          if (i >= 0) selectedContractors.splice(i, 1);
          renderContractorChips();
        })
      );
    }

    async function showContractorAc() {
      const q = cInput.value.trim();
      const list = (await API.get("/api/contractors?q=" + encodeURIComponent(q))).filter(
        (c) => !selectedContractors.some((s) => s.id === c.id)
      );
      if (!list.length) { cAc.classList.remove("open"); return; }
      cAc.innerHTML = list
        .slice(0, 12)
        .map((c) => `<div class="ac-item" data-cid="${c.id}">${U.esc(c.name)}${c.directions.length ? ` <span class="muted">· ${U.esc(c.directions.join(", "))}</span>` : ""}</div>`)
        .join("");
      cAc.classList.add("open");
      cAc.querySelectorAll("[data-cid]").forEach((el) =>
        el.addEventListener("click", () => {
          const c = list.find((x) => x.id === Number(el.getAttribute("data-cid")));
          if (c) selectedContractors.push(c);
          renderContractorChips();
          cInput.value = "";
          cAc.classList.remove("open");
          cInput.focus();
        })
      );
    }
    let cTmr;
    cInput.addEventListener("input", () => { clearTimeout(cTmr); cTmr = setTimeout(showContractorAc, 250); });
    cInput.addEventListener("focus", showContractorAc);

    handle.modal.querySelector("#tfSave").addEventListener("click", async () => {
      const title = handle.modal.querySelector("#tfTitle").value.trim();
      if (!title) { U.toast("Введите название задачи", true); return; }
      const recurrence = recSel.value;
      const payload = {
        project_id: Number(handle.modal.querySelector("#tfProject").value),
        title,
        description: handle.modal.querySelector("#tfDesc").value.trim(),
        stages: handle.modal.querySelector("#tfStages").value.trim(),
        tag: handle.modal.querySelector("#tfTag").value,
        deadline: handle.modal.querySelector("#tfDeadline").value || null,
        initiator_comment: handle.modal.querySelector("#tfComment").value.trim(),
        assignee_ids: selected.map((u) => u.id),
        contractor_ids: selectedContractors.map((c) => c.id),
        recurrence,
        recurrence_days: recurrence === "interval" ? Number(handle.modal.querySelector("#tfRecDays").value) || null : null,
        kind: getKind(),
      };
      if (getKind() === "mailing" && mailFields) {
        Object.assign(payload, mailFields.values());
        if (!payload.mailing_template_id) { U.toast("Выберите шаблон письма", true); return; }
      }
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
