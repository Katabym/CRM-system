// Модальное окно задачи: подробности, редактирование, комментарии, вложения
const TaskModal = (function () {
  let activeUsersCache = null;
  async function getActiveUsers() {
    if (activeUsersCache) return activeUsersCache;
    activeUsersCache = await API.get("/api/users/active");
    return activeUsersCache;
  }

  function openTask(taskId, opts) {
    opts = opts || {};
    return API.get("/api/tasks/" + taskId)
      .then((task) => render(task, taskId, opts))
      .catch((e) => { U.toast(e.message, true); });
  }

  function multiline(text) {
    return text ? U.esc(text).replace(/\n/g, "<br>") : '<span class="muted">—</span>';
  }

  function revisionText(value) {
    return value ? U.esc(value).replace(/\n/g, "<br>") : '<span class="muted">—</span>';
  }

  async function render(task, taskId, opts) {
    const canEdit = !!task.can_edit;
    const canComment = !!task.can_comment;
    const canDelete = !!task.can_delete;

    const assigneesHtml = task.assignees.length
      ? task.assignees.map((a) => `<span class="chip">${U.esc(a.full_name)}</span>`).join(" ")
      : '<span class="muted">не назначены</span>';

    const contractors = task.contractors || [];
    const contractorsHtml = contractors.length
      ? contractors
          .map((c) => `<span class="chip chip-link" data-contractor="${c.id}">${U.esc(c.name)}</span>`)
          .join(" ")
      : '<span class="muted">не указаны</span>';

    const isCancelled = task.status === "cancelled";
    const deadlineCls = !isCancelled && task.days_left !== null && task.days_left < 0 ? "deadline-over" : "";
    const docs = task.documents || [];
    const filesHtml = docs.length
      ? docs
          .map(
            (f) =>
              `<div class="doc-row"><a href="#" data-doc="${f.id}">📄 ${U.esc(f.filename)}</a>
                <span class="muted">(${Math.round((f.size || 0) / 1024)} КБ)</span>
                ${canEdit ? `<span class="doc-unlink" data-unlink="${f.id}" title="Открепить">✕</span>` : ""}
              </div>`
          )
          .join("")
      : '<span class="muted">документов нет</span>';

    const commentsHtml = task.comments.length
      ? task.comments
          .map(
            (c) =>
              `<div class="comment"><div class="meta">${U.esc(c.author.full_name)} · ${U.fmtDateTime(c.created_at)}</div>${U.esc(c.text)}</div>`
          )
          .join("")
      : '<div class="muted">Комментариев пока нет.</div>';

    const revisions = task.revisions || [];
    const revisionsHtml = revisions.length
      ? revisions
          .map(
            (r) => `<details class="rev">
              <summary><b>${U.esc(r.label)}</b> · ${U.esc(r.author.full_name)} · ${U.fmtDateTime(r.created_at)}</summary>
              <div class="rev-cols">
                <div><div class="muted">Было</div><div class="rev-text">${revisionText(r.old_value)}</div></div>
                <div><div class="muted">Стало</div><div class="rev-text">${revisionText(r.new_value)}</div></div>
              </div>
            </details>`
          )
          .join("")
      : '<span class="muted">Изменений пока не было.</span>';

    let recurrenceRow = "";
    if (task.recurrence && task.recurrence !== "none") {
      const label = U.recurrenceLabel(task.recurrence, task.recurrence_days);
      const state = task.recurrence_active
        ? `следующая ${U.fmtDate(task.next_run_date)}`
        : "остановлено";
      recurrenceRow = `<div class="detail-row"><div class="k">Повтор задачи</div><div class="v">${U.esc(label)} · ${U.esc(state)}</div></div>`;
    }

    // ---- форма редактирования ----
    let editBlock = "";
    if (canEdit) {
      const statusOpts = U.statusOptions()
        .map((o) => `<option value="${o.value}" ${task.status === o.value ? "selected" : ""}>${o.label}</option>`)
        .join("");
      const tagOpts = U.tagOptions()
        .map((o) => `<option value="${o.value}" ${task.tag === o.value ? "selected" : ""}>${o.label}</option>`)
        .join("");
      const recValue = task.recurrence || "none";
      const recOpts = [
        { value: "none", label: "Не повторяется" },
        { value: "weekly", label: "Еженедельно" },
        { value: "monthly", label: "Ежемесячно" },
        { value: "interval", label: "Каждые N дней" },
      ]
        .map((o) => `<option value="${o.value}" ${recValue === o.value ? "selected" : ""}>${o.label}</option>`)
        .join("");
      const recActive = task.recurrence && task.recurrence !== "none" && task.recurrence_active;

      editBlock = `
      <div class="section-title">Редактировать задачу</div>
      <div class="field"><label>Название задачи</label><textarea id="eTitle" rows="1">${U.esc(task.title)}</textarea></div>
      <div class="field"><label>Суть задачи</label><textarea id="eDesc" rows="4">${U.esc(task.description || "")}</textarea></div>
      <div class="field"><label>Реализация задачи</label><textarea id="eStages" rows="5">${U.esc(task.stages || "")}</textarea></div>
      <div class="grid-2">
        <div class="field"><label>Статус</label><select id="eStatus">${statusOpts}</select></div>
        <div class="field"><label>Периодичность</label><select id="eTag">${tagOpts}</select></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Дедлайн</label><input type="date" id="eDeadline" value="${task.deadline ? task.deadline.slice(0, 10) : ""}" /></div>
        <div class="field"><label>Повтор задачи</label><select id="eRec">${recOpts}</select></div>
      </div>
      <div class="field ${recValue === "interval" ? "" : "hidden"}" id="eRecDaysWrap">
        <label>Повторять каждые, дней</label>
        <input type="number" id="eRecDays" min="1" max="3650" value="${task.recurrence_days || 30}" />
      </div>
      <div class="field"><label>Ответственные (начните вводить ФИО)</label>
        <div class="autocomplete">
          <input id="eAssigneeInput" placeholder="Поиск сотрудника..." autocomplete="off" />
          <div class="ac-list" id="eAcList"></div>
        </div>
        <div class="tag-preview-list" id="eChips"></div>
      </div>
      <div class="field"><label>Контрагенты</label>
        <div class="autocomplete">
          <input id="eContractorInput" placeholder="Начните вводить название..." autocomplete="off" />
          <div class="ac-list" id="eContractorAc"></div>
        </div>
        <div class="tag-preview-list" id="eContractorChips"></div>
      </div>
      <div class="field"><label>Информирование</label>${U.kindRadio("eKind", task.kind)}</div>
      <div id="eMail" class="${task.kind === "mailing" ? "" : "hidden"}"></div>
      <div class="edit-actions">
        ${recActive ? `<button class="btn btn-outline btn-sm" id="stopRecBtn">Остановить повторение</button>` : ""}
        ${task.kind === "mailing" ? `<button class="btn btn-outline btn-sm" id="prevMailBtn">Предпросмотр</button>
          <button class="btn btn-outline btn-sm" id="prevMailAiBtn">Предпросмотр с ИИ</button>
          <button class="btn btn-warm btn-sm" id="sendMailBtn">Отправить сейчас</button>` : ""}
        <div class="spacer"></div>
        <button class="btn btn-sm" id="saveEditBtn">Сохранить изменения</button>
      </div>
      `;
    }

    const attachBlock = canEdit
      ? `
      <div class="field" style="margin-top:10px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
        <input type="file" id="attachFile" />
        <button class="btn btn-sm" id="attachBtn">Загрузить в задачу</button>
        <button class="btn btn-sm btn-outline" id="pickDocBtn">Выбрать из Хранилища</button>
      </div>`
      : "";

    const body = `
      <div class="detail-row"><div class="k">Статус</div><div class="v" id="curStatus">${U.statusHtml(task.status)} &nbsp; ${U.tagHtml(task.tag)}</div></div>
      ${task.cancelled_at ? `<div class="detail-row"><div class="k">Снята</div><div class="v">${U.fmtDateTime(task.cancelled_at)}</div></div>` : ""}
      <div class="detail-row"><div class="k">Инициатор</div><div class="v">${U.esc(task.creator.full_name)}, ${U.fmtDate(task.created_at)}</div></div>
      <div class="detail-row"><div class="k">Ответственные</div><div class="v" id="curAssignees">${assigneesHtml}</div></div>
      <div class="detail-row"><div class="k">Контрагенты</div><div class="v" id="curContractors">${contractorsHtml}</div></div>
      ${
        task.kind === "mailing"
          ? `<div class="detail-row"><div class="k">Информирование</div><div class="v">
               требуется · шаблон: ${U.esc(task.mailing_template_name || "—")} ·
               канал: ${U.esc({ email: "Почта", telegram: "Telegram", sms: "SMS" }[task.mailing_channel] || "как в шаблоне")} ·
               получатели: ${task.mailing_source === "manual" ? "вручную" : "контрагенты задачи"}
             </div></div>`
          : ""
      }
      <div class="detail-row"><div class="k">Дата постановки</div><div class="v">${U.fmtDate(task.created_at)}</div></div>
      <div class="detail-row"><div class="k">Дедлайн</div><div class="v ${deadlineCls}">${U.fmtDate(task.deadline)}${isCancelled ? "" : " — " + U.daysLeftText(task.days_left)}</div></div>
      ${recurrenceRow}

      <div class="section-title">Суть задачи</div>
      <div>${multiline(task.description)}</div>

      <div class="section-title">Реализация задачи</div>
      <div>${multiline(task.stages)}</div>

      <div class="section-title">Комментарий инициатора</div>
      <div>${multiline(task.initiator_comment)}</div>

      <div class="section-title">История изменений</div>
      <div class="rev-list">${revisionsHtml}</div>

      <div class="section-title">Документы</div>
      <div id="filesHolder">${filesHtml}</div>
      ${attachBlock}

      <div class="section-title">Комментарии</div>
      <div class="comment-list">${commentsHtml}</div>
      ${
        canComment
          ? `<div class="field" style="margin-top:10px;">
               <textarea id="newComment" rows="3" placeholder="Написать комментарий..."></textarea>
               <button class="btn btn-sm" id="addCommentBtn" style="margin-top:6px;">Отправить</button>
             </div>`
          : `<div class="muted" style="margin-top:8px;">Комментировать могут только ответственные, инициатор и руководство.</div>`
      }
      ${editBlock ? `<div style="margin-top:20px;border-top:1px solid var(--border);padding-top:4px;">${editBlock}</div>` : ""}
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

    function reopen() {
      const keep = opts.second;
      handle.close();
      openTask(taskId, { second: keep, onDeleted: opts.onDeleted });
    }

    // ---- контрагенты в карточке ----
    handle.modal.querySelectorAll("[data-contractor]").forEach((el) => {
      el.addEventListener("click", () => Contractors.openCard(Number(el.getAttribute("data-contractor"))));
    });

    // ---- документы: открыть карточку / открепить ----
    handle.modal.querySelectorAll("[data-doc]").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        Storage.openDocument(Number(a.getAttribute("data-doc")));
      });
    });
    handle.modal.querySelectorAll("[data-unlink]").forEach((x) => {
      x.addEventListener("click", async () => {
        if (!confirm("Открепить документ от задачи? Сам файл останется в Хранилище.")) return;
        try {
          await API.del(`/api/tasks/${taskId}/documents/${x.getAttribute("data-unlink")}`);
          U.toast("Документ откреплён");
          window.dispatchEvent(new Event("tasks-changed"));
          reopen();
        } catch (e) { U.toast(e.message, true); }
      });
    });

    // ---- редактирование ----
    if (canEdit) {
      const selected = task.assignees.map((a) => ({ id: a.id, full_name: a.full_name, position: a.position }));
      const chipsEl = handle.modal.querySelector("#eChips");
      const input = handle.modal.querySelector("#eAssigneeInput");
      const acList = handle.modal.querySelector("#eAcList");
      const recSel = handle.modal.querySelector("#eRec");
      const recDaysWrap = handle.modal.querySelector("#eRecDaysWrap");

      function syncRec() {
        recDaysWrap.classList.toggle("hidden", recSel.value !== "interval");
      }
      recSel.addEventListener("change", syncRec);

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

      // ---- контрагенты в форме редактирования ----
      const selContractors = contractors.map((c) => ({ id: c.id, name: c.name }));
      const cChips = handle.modal.querySelector("#eContractorChips");
      const cInput = handle.modal.querySelector("#eContractorInput");
      const cAc = handle.modal.querySelector("#eContractorAc");

      function renderChips2() {
        cChips.innerHTML = selContractors
          .map((c) => `<span class="chip">${U.esc(c.name)}<span class="x" data-rmc="${c.id}">×</span></span>`)
          .join("");
        cChips.querySelectorAll("[data-rmc]").forEach((x) =>
          x.addEventListener("click", () => {
            const cid = Number(x.getAttribute("data-rmc"));
            const i = selContractors.findIndex((c) => c.id === cid);
            if (i >= 0) selContractors.splice(i, 1);
            renderChips2();
          })
        );
      }
      renderChips2();

      async function showCAc() {
        const q = cInput.value.trim();
        const list = (await API.get("/api/contractors?q=" + encodeURIComponent(q))).filter(
          (c) => !selContractors.some((s) => s.id === c.id)
        );
        if (!list.length) { cAc.classList.remove("open"); return; }
        cAc.innerHTML = list
          .slice(0, 12)
          .map((c) => `<div class="ac-item" data-cid="${c.id}">${U.esc(c.name)}</div>`)
          .join("");
        cAc.classList.add("open");
        cAc.querySelectorAll("[data-cid]").forEach((el) =>
          el.addEventListener("click", () => {
            const c = list.find((x) => x.id === Number(el.getAttribute("data-cid")));
            if (c) selContractors.push({ id: c.id, name: c.name });
            renderChips2();
            cInput.value = "";
            cAc.classList.remove("open");
          })
        );
      }
      let cTmr2;
      cInput.addEventListener("input", () => { clearTimeout(cTmr2); cTmr2 = setTimeout(showCAc, 250); });
      cInput.addEventListener("focus", showCAc);

      // ---- рассылка в форме редактирования ----
      let mailFields = null;
      const mailHostE = handle.modal.querySelector("#eMail");
      function getKindE() {
        const r = handle.modal.querySelector('input[name="eKind"]:checked');
        return r ? r.value : "normal";
      }
      async function syncKindE() {
        const isMail = getKindE() === "mailing";
        mailHostE.classList.toggle("hidden", !isMail);
        if (isMail && !mailFields) {
          mailFields = await MailFields.mount(mailHostE, {
            template_id: task.mailing_template_id,
            channel: task.mailing_channel,
            source: task.mailing_source,
            recipients: task.mailing_recipients,
            vars: task.mailing_vars,
          });
        }
      }
      handle.modal.querySelectorAll('input[name="eKind"]').forEach((r) =>
        r.addEventListener("change", syncKindE)
      );
      if (task.kind === "mailing") await syncKindE();

      handle.modal.querySelector("#saveEditBtn").addEventListener("click", async () => {
        try {
          const rec = recSel.value;
          const payload = {
            title: handle.modal.querySelector("#eTitle").value.trim(),
            description: handle.modal.querySelector("#eDesc").value,
            stages: handle.modal.querySelector("#eStages").value,
            status: handle.modal.querySelector("#eStatus").value,
            tag: handle.modal.querySelector("#eTag").value,
            deadline: handle.modal.querySelector("#eDeadline").value || null,
            assignee_ids: selected.map((u) => u.id),
            contractor_ids: selContractors.map((c) => c.id),
            recurrence: rec,
            recurrence_days: rec === "interval" ? Number(handle.modal.querySelector("#eRecDays").value) || null : null,
          };
          if (!payload.title) { U.toast("Название задачи не может быть пустым", true); return; }
          payload.kind = getKindE();
          if (getKindE() === "mailing" && mailFields) {
            Object.assign(payload, mailFields.values());
          }
          await API.patch("/api/tasks/" + taskId, payload);
          U.toast("Изменения сохранены");
          window.dispatchEvent(new Event("tasks-changed"));
          reopen();
        } catch (e) {
          U.toast(e.message, true);
        }
      });

      const stopBtn = handle.modal.querySelector("#stopRecBtn");
      if (stopBtn) {
        stopBtn.addEventListener("click", async () => {
          if (!confirm("Остановить повторение этой задачи? Новые копии создаваться не будут.")) return;
          try {
            await API.patch("/api/tasks/" + taskId, { recurrence_active: false });
            U.toast("Повторение остановлено");
            window.dispatchEvent(new Event("tasks-changed"));
            reopen();
          } catch (e) {
            U.toast(e.message, true);
          }
        });
      }

      // ---- предпросмотр и отправка рассылки ----
      async function showPreview(useAi) {
        try {
          const r = await API.post(`/api/tasks/${taskId}/preview${useAi ? "?use_ai=true" : ""}`);
          const missing = (r.missing || []).length
            ? `<div class="detail-row"><div class="k">Не найдено</div><div class="v" style="color:var(--red)">${U.esc(r.missing.join(", "))}</div></div>`
            : "";
          const aiNote = r.ai_used
            ? '<div class="detail-row"><div class="k">ИИ</div><div class="v">часть полей дозаполнена из документов</div></div>'
            : "";
          const h = Modal.open({
            title: "Предпросмотр письма",
            bodyHtml: `
              <div class="detail-row"><div class="k">Получатель</div><div class="v">${U.esc(r.recipient || "—")}</div></div>
              <div class="detail-row"><div class="k">Канал</div><div class="v">${U.esc(r.channel)}</div></div>
              <div class="detail-row"><div class="k">Всего получателей</div><div class="v">${r.recipients_total}</div></div>
              ${(r.attachments || []).length ? `<div class="detail-row"><div class="k">Вложения</div><div class="v">${(r.attachments || []).map((n) => U.esc(n)).join(", ")}</div></div>` : ""}
              ${aiNote}
              ${missing}
              <div class="section-title">Тема</div><div>${U.esc(r.subject || "—")}</div>
              <div class="section-title">Текст</div>
              <div class="letter-body">${U.esc(r.body || "").replace(/\n/g, "<br>")}</div>`,
            wide: true,
            footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
          });
          h.modal.querySelector("[data-close]").addEventListener("click", () => h.close());
        } catch (e) { U.toast(e.message, true); }
      }

      const prevMailBtn = handle.modal.querySelector("#prevMailBtn");
      if (prevMailBtn) prevMailBtn.addEventListener("click", () => showPreview(false));
      const prevMailAiBtn = handle.modal.querySelector("#prevMailAiBtn");
      if (prevMailAiBtn) prevMailAiBtn.addEventListener("click", () => showPreview(true));

      const sendMailBtn = handle.modal.querySelector("#sendMailBtn");
      if (sendMailBtn) {
        sendMailBtn.addEventListener("click", async () => {
          if (!confirm("Отправить письма сейчас? Уже отправленным получателям повторно не уйдёт.")) return;
          try {
            const r = await API.post(`/api/tasks/${taskId}/send`);
            const res = r.result || {};
            let msg = `Отправлено: ${res.sent || 0}, ошибок: ${res.failed || 0}`;
            if ((res.problems || []).length) msg += "\n" + res.problems.slice(0, 5).join("\n");
            if (res.error) msg = res.error;
            U.toast(msg, !res.ok);
            window.dispatchEvent(new Event("tasks-changed"));
            reopen();
          } catch (e) { U.toast(e.message, true); }
        });
      }

      handle.modal.querySelector("#attachBtn").addEventListener("click", async () => {
        const fileInput = handle.modal.querySelector("#attachFile");
        if (!fileInput.files.length) { U.toast("Выберите файл", true); return; }
        if (fileInput.files[0].size > 20 * 1024 * 1024) { U.toast("Файл больше 20 МБ", true); return; }
        const fd = new FormData();
        fd.append("file", fileInput.files[0]);
        try {
          await API.postForm(`/api/tasks/${taskId}/attachments`, fd);
          U.toast("Файл прикреплён");
          window.dispatchEvent(new Event("tasks-changed"));
          reopen();
        } catch (e) {
          U.toast(e.message, true);
        }
      });

      const pickBtn = handle.modal.querySelector("#pickDocBtn");
      if (pickBtn) {
        pickBtn.addEventListener("click", () =>
          Storage.pickDocument(async (docId) => {
            try {
              await API.post(`/api/tasks/${taskId}/documents/${docId}`);
              U.toast("Документ прикреплён");
              window.dispatchEvent(new Event("tasks-changed"));
              reopen();
            } catch (e) { U.toast(e.message, true); }
          })
        );
      }
    }

    // ---- комментарий ----
    const addBtn = handle.modal.querySelector("#addCommentBtn");
    if (addBtn) {
      addBtn.addEventListener("click", async () => {
        const ta = handle.modal.querySelector("#newComment");
        const text = ta.value.trim();
        if (!text) return;
        try {
          await API.post(`/api/tasks/${taskId}/comments`, { text });
          U.toast("Комментарий добавлен");
          window.dispatchEvent(new Event("tasks-changed"));
          reopen();
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }

    // ---- удаление ----
    const delBtn = handle.modal.querySelector("#delTaskBtn");
    if (delBtn) {
      delBtn.addEventListener("click", async () => {
        if (!confirm("Удалить задачу безвозвратно?")) return;
        try {
          await API.del("/api/tasks/" + taskId);
          U.toast("Задача удалена");
          handle.close();
          if (opts.onDeleted) opts.onDeleted();
          else window.dispatchEvent(new Event("tasks-changed"));
        } catch (e) {
          U.toast(e.message, true);
        }
      });
    }
    return handle;
  }

  return { openTask };
})();
