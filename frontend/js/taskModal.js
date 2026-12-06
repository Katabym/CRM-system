// Модальное окно задачи: подробности, редактирование, комментарии, вложения
const TaskModal = (function () {
  const LEVEL = { worker: 1, boss: 2, admin: 3 };

  let activeUsersCache = null;
  async function getActiveUsers() {
    if (activeUsersCache) return activeUsersCache;
    activeUsersCache = await API.get("/api/users/active");
    return activeUsersCache;
  }

  function openTask(taskId, opts) {
    opts = opts || {};
    const me = currentUser();
    return API.get("/api/tasks/" + taskId)
      .then((task) => render(task, me, taskId, opts))
      .catch((e) => { U.toast(e.message, true); });
  }

  async function render(task, me, taskId, opts) {
    const isBoss = LEVEL[me.role] >= 2;
    const isCreator = task.creator.id === me.id;
    const isAssignee = task.assignees.some((a) => a.id === me.id);
    const canComment = isBoss || isCreator || isAssignee;
    const canEdit = isBoss || isCreator || isAssignee;
    const canDelete = isBoss || isCreator;

    const assigneesHtml = task.assignees.length
      ? task.assignees.map((a) => `<span class="chip">${U.esc(a.full_name)}</span>`).join(" ")
      : '<span class="muted">не назначены</span>';

    const deadlineCls = task.days_left !== null && task.days_left < 0 ? "deadline-over" : "";
    const filesHtml = task.attachments.length
      ? task.attachments
          .map(
            (f) =>
              `<div><a href="#" data-att="${f.id}">📎 ${U.esc(f.filename)}</a> <span class="muted">(${Math.round(f.size / 1024)} КБ)</span></div>`
          )
          .join("")
      : '<span class="muted">нет вложений</span>';

    const commentsHtml = task.comments.length
      ? task.comments
          .map(
            (c) =>
              `<div class="comment"><div class="meta">${U.esc(c.author.full_name)} · ${U.fmtDateTime(c.created_at)}</div>${U.esc(c.text)}</div>`
          )
          .join("")
      : '<div class="muted">Комментариев пока нет.</div>';

    // Блок редактирования статуса/тега/ответственных/дедлайна
    const canEditDeadline = isBoss || isCreator;
    const deadlineEditField = canEditDeadline
      ? `<div class="field"><label>Дедлайн</label>
           <input type="date" id="editDeadline" value="${task.deadline ? task.deadline.slice(0, 10) : ""}" />
         </div>`
      : "";
    const editBlock = canEdit
      ? `
      <div class="section-title">Изменить задачу</div>
      <div class="grid-2">
        <div class="field"><label>Статус</label>
          <select id="editStatus">
            <option value="unassigned" ${task.status === "unassigned" ? "selected" : ""}>Не назначена</option>
            <option value="in_progress" ${task.status === "in_progress" ? "selected" : ""}>В работе</option>
            <option value="done" ${task.status === "done" ? "selected" : ""}>Завершена</option>
          </select>
        </div>
        <div class="field"><label>Тег</label>
          <select id="editTag">
            <option value="normal" ${task.tag === "normal" ? "selected" : ""}>Обычная</option>
            <option value="urgent" ${task.tag === "urgent" ? "selected" : ""}>Срочная</option>
            <option value="regular" ${task.tag === "regular" ? "selected" : ""}>Регулярная</option>
          </select>
        </div>
      </div>
      <div class="field"><label>Ответственные (начните вводить ФИО)</label>
        <div class="autocomplete">
          <input id="editAssigneeInput" placeholder="Поиск сотрудника..." autocomplete="off" />
          <div class="ac-list" id="editAcList"></div>
        </div>
        <div class="tag-preview-list" id="editChips"></div>
      </div>
      ${deadlineEditField}
      <div style="text-align:right;"><button class="btn btn-sm" id="saveEditBtn">Сохранить изменения</button></div>
      `
      : "";

    const attachBlock = canEdit
      ? `
      <div class="field" style="margin-top:10px;">
        <input type="file" id="attachFile" />
        <button class="btn btn-sm" id="attachBtn" style="margin-top:6px;">Прикрепить файл</button>
      </div>`
      : "";

    const body = `
      <div class="detail-row"><div class="k">Статус</div><div class="v" id="curStatus">${U.statusHtml(task.status)} &nbsp; ${U.tagHtml(task.tag)}</div></div>
      <div class="detail-row"><div class="k">Поставил задачу</div><div class="v">${U.esc(task.creator.full_name)}</div></div>
      <div class="detail-row"><div class="k">Ответственные</div><div class="v" id="curAssignees">${assigneesHtml}</div></div>
      <div class="detail-row"><div class="k">Дата публикации</div><div class="v">${U.fmtDate(task.created_at)}</div></div>
      <div class="detail-row"><div class="k">Дедлайн</div><div class="v ${deadlineCls}">${U.fmtDate(task.deadline)} — ${U.daysLeftText(task.days_left)}</div></div>

      <div class="section-title">Описание</div>
      <div>${task.description ? U.esc(task.description).replace(/\n/g, "<br>") : '<span class="muted">—</span>'}</div>

      <div class="section-title">Этапы и действия</div>
      <div>${task.stages ? U.esc(task.stages).replace(/\n/g, "<br>") : '<span class="muted">—</span>'}</div>

      <div class="section-title">Комментарий инициатора</div>
      <div>${task.initiator_comment ? U.esc(task.initiator_comment) : '<span class="muted">—</span>'}</div>

      <div class="section-title">Вложения</div>
      <div id="filesHolder">${filesHtml}</div>
      ${attachBlock}

      ${editBlock}

      <div class="section-title">Комментарии</div>
      <div class="comment-list">${commentsHtml}</div>
      ${
        canComment
          ? `<div class="field" style="margin-top:10px;">
               <textarea id="newComment" rows="2" placeholder="Написать комментарий..."></textarea>
               <button class="btn btn-sm" id="addCommentBtn" style="margin-top:6px;">Отправить</button>
             </div>`
          : `<div class="muted" style="margin-top:8px;">Комментировать могут только ответственные и создатель.</div>`
      }
      ${
        canDelete
          ? `<div style="margin-top:16px;text-align:right;"><button class="btn btn-danger btn-sm" id="delTaskBtn">Удалить задачу</button></div>`
          : ""
      }
    `;

    const handle = Modal.open({
      title: task.title,
      bodyHtml: body,
      wide: true,
      second: opts.second,
    });

    function bindDownload() {
      handle.modal.querySelectorAll("[data-att]").forEach((a) => {
        a.addEventListener("click", async (e) => {
          e.preventDefault();
          const id = a.getAttribute("data-att");
          const res = await API.get("/api/tasks/attachments/" + id + "/download");
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = url;
          link.download = a.textContent.replace("📎 ", "").trim();
          link.click();
          URL.revokeObjectURL(url);
        });
      });
    }
    bindDownload();

    // ---- Редактирование статуса/тега/ответственных ----
    if (canEdit) {
      const selected = task.assignees.map((a) => ({ id: a.id, full_name: a.full_name, position: a.position }));
      const chipsEl = handle.modal.querySelector("#editChips");
      const input = handle.modal.querySelector("#editAssigneeInput");
      const acList = handle.modal.querySelector("#editAcList");
      const statusSel = handle.modal.querySelector("#editStatus");
      const tagSel = handle.modal.querySelector("#editTag");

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
      renderChips();

      const users = await getActiveUsers();
      function showAc() {
        const q = input.value.trim().toLowerCase();
        const list = users.filter(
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
            const u = users.find((x) => x.id === Number(el.getAttribute("data-uid")));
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

      handle.modal.querySelector("#saveEditBtn").addEventListener("click", async () => {
        try {
          const dlEl = handle.modal.querySelector("#editDeadline");
          const payload = {
            status: statusSel.value,
            tag: tagSel.value,
            assignee_ids: selected.map((u) => u.id),
          };
          // Дедлайн: пустое поле -> null, иначе дата
          if (dlEl) payload.deadline = dlEl.value || null;
          const updated = await API.patch("/api/tasks/" + taskId, payload);
          U.toast("Изменения сохранены");
          if (window.dispatchEvent) window.dispatchEvent(new Event("tasks-changed"));
          const keep = opts.second;
          handle.close();
          openTask(taskId, { second: keep, onDeleted: opts.onDeleted });
          return updated;
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }

    // ---- Прикрепление файла ----
    if (canEdit) {
      handle.modal.querySelector("#attachBtn").addEventListener("click", async () => {
        const input = handle.modal.querySelector("#attachFile");
        if (!input.files.length) { U.toast("Выберите файл", true); return; }
        if (input.files[0].size > 20 * 1024 * 1024) { U.toast("Файл больше 20 МБ", true); return; }
        const fd = new FormData();
        fd.append("file", input.files[0]);
        try {
          await API.postForm(`/api/tasks/${taskId}/attachments`, fd);
          U.toast("Файл прикреплён");
          const keep = opts.second;
          handle.close();
          openTask(taskId, { second: keep, onDeleted: opts.onDeleted });
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }

    // ---- Комментарий ----
    const addBtn = handle.modal.querySelector("#addCommentBtn");
    if (addBtn) {
      addBtn.addEventListener("click", async () => {
        const ta = handle.modal.querySelector("#newComment");
        const text = ta.value.trim();
        if (!text) return;
        try {
          await API.post(`/api/tasks/${taskId}/comments`, { text });
          U.toast("Комментарий добавлен");
          const keep = opts.second;
          handle.close();
          openTask(taskId, { second: keep, onDeleted: opts.onDeleted });
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }

    // ---- Удаление ----
    const delBtn = handle.modal.querySelector("#delTaskBtn");
    if (delBtn) {
      delBtn.addEventListener("click", async () => {
        if (!confirm("Удалить задачу безвозвратно?")) return;
        try {
          await API.del("/api/tasks/" + taskId);
          U.toast("Задача удалена");
          handle.close();
          if (opts.onDeleted) opts.onDeleted();
          else if (window.dispatchEvent) window.dispatchEvent(new Event("tasks-changed"));
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }
    return handle;
  }

  return { openTask };
})();
