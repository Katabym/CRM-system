// Контрагенты: карточки, фильтры, документы, telegram
const Contractors = (function () {
  const state = { q: "", directions: [], statuses: [] };
  let meta = { directions: [], statuses: {} };

  function canDelete() {
    return currentUser() && currentUser().role !== "worker";
  }
  function statusBadge(status) {
    const label = meta.statuses[status] || status;
    return `<span class="c-status ${status}">${U.esc(label)}</span>`;
  }

  async function render(container) {
    meta = await API.get("/api/contractors/meta").catch(() => ({ directions: [], statuses: {} }));
    container.innerHTML = `
      <div class="page-head">
        <h2>Контрагенты</h2>
        <div class="spacer"></div>
        <button class="btn" id="cAdd">+ Добавить контрагента</button>
      </div>
      <div class="filters">
        <div class="field"><label>Название</label><input id="cQ" placeholder="название, ИНН, контакт" value="${U.esc(state.q)}"></div>
        <div class="field"><label>Направление</label><div id="cDir"></div></div>
        <div class="field"><label>Статус</label><div id="cStatus"></div></div>
        <button class="btn btn-outline btn-sm" id="cReset">Сбросить</button>
      </div>
      <div id="cHolder"><div class="loader">Загрузка…</div></div>
    `;

    MultiSelect.create(document.getElementById("cDir"), {
      options: meta.directions.map((d) => ({ value: d, label: d })),
      selected: state.directions,
      placeholder: "Все",
      onChange: (v) => { state.directions = v; load(); },
    });
    MultiSelect.create(document.getElementById("cStatus"), {
      options: Object.keys(meta.statuses).map((k) => ({ value: k, label: meta.statuses[k] })),
      selected: state.statuses,
      placeholder: "Все",
      onChange: (v) => { state.statuses = v; load(); },
    });
    const qEl = document.getElementById("cQ");
    qEl.addEventListener("input", () => {
      clearTimeout(qEl._t);
      qEl._t = setTimeout(() => { state.q = qEl.value.trim(); load(); }, 350);
    });
    document.getElementById("cReset").addEventListener("click", () => {
      state.q = ""; state.directions = []; state.statuses = [];
      render(container);
    });
    document.getElementById("cAdd").addEventListener("click", () => openCard(null, load));
    await load();
  }

  async function load() {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    state.directions.forEach((d) => params.append("direction", d));
    state.statuses.forEach((s) => params.append("status", s));
    const list = await API.get("/api/contractors?" + params.toString());
    const holder = document.getElementById("cHolder");
    if (!list.length) {
      holder.innerHTML = '<div class="empty-state">Контрагентов не найдено.</div>';
      return;
    }
    holder.innerHTML = `<div class="c-grid">${list
      .map(
        (c) => `<div class="c-card" data-c="${c.id}">
          <div class="c-card-head">
            <div class="c-name">${U.esc(c.name)}</div>
            ${statusBadge(c.status)}
          </div>
          <div class="c-chips">${
            c.directions.length
              ? c.directions.map((d) => `<span class="c-chip">${U.esc(d)}</span>`).join("")
              : '<span class="muted">направления не заданы</span>'
          }</div>
          <div class="c-meta">
            ${c.phone ? `<span>☎ ${U.esc(c.phone)}</span>` : ""}
            <span class="muted">📄 ${c.documents_count} · 🗂 ${c.tasks_count}</span>
          </div>
        </div>`
      )
      .join("")}</div>`;
    holder.querySelectorAll("[data-c]").forEach((el) =>
      el.addEventListener("click", () => openCard(Number(el.getAttribute("data-c")), load))
    );
  }

  // ---------- карточка ----------
  async function openCard(id, onChanged) {
    const isNew = !id;
    const c = isNew
      ? { name: "", identifiers: "", contacts: "", address: "", phone: "", email: "",
          comments: "", obligations: "", status: "active", directions: [], telegram_chat_id: null }
      : await API.get("/api/contractors/" + id);

    const dirChips = meta.directions
      .map(
        (d) => `<label class="c-dir"><input type="checkbox" value="${U.esc(d)}" ${
          (c.directions || []).includes(d) ? "checked" : ""
        } /><span>${U.esc(d)}</span></label>`
      )
      .join("");

    const docsBlock = isNew
      ? '<div class="muted">Документы можно добавить после сохранения карточки.</div>'
      : `<div id="cDocs"><div class="loader">Загрузка…</div></div>
         <div class="field" style="margin-top:8px"><input type="file" id="cDocFile" multiple />
         <button class="btn btn-sm" id="cDocUpload" style="margin-top:6px">Загрузить документы</button>
         <button class="btn btn-sm btn-outline" id="cDocPick" style="margin-top:6px">Выбрать из Хранилища</button></div>`;

    const tasksBlock = isNew
      ? ""
      : `<div class="section-title">Задачи с контрагентом</div><div id="cTasks"><div class="loader">Загрузка…</div></div>`;

    const body = `
      <div class="field"><label>Наименование *</label><input id="cName" value="${U.esc(c.name)}" /></div>
      <div class="field"><label>ИНН / ОГРН / ОГРНИП / паспортные данные</label><textarea id="cIdent" rows="2">${U.esc(c.identifiers)}</textarea></div>
      <div class="field"><label>Контактные лица (кто, за что отвечает, контакты, ДР)</label><textarea id="cContacts" rows="3">${U.esc(c.contacts)}</textarea></div>
      <div class="field"><label>Адрес</label><textarea id="cAddress" rows="2">${U.esc(c.address)}</textarea></div>
      <div class="grid-2">
        <div class="field"><label>Телефон</label><input id="cPhone" value="${U.esc(c.phone)}" /></div>
        <div class="field"><label>Электронный адрес</label><input id="cEmail" value="${U.esc(c.email)}" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Статус</label><select id="cStatusSel">
          ${Object.keys(meta.statuses).map((k) => `<option value="${k}" ${c.status === k ? "selected" : ""}>${meta.statuses[k]}</option>`).join("")}
        </select></div>
        <div class="field"><label>Telegram</label>
          <input id="cChat" value="${U.esc(c.telegram_chat_id || "")}" placeholder="chat_id (необязательно)" />
        </div>
      </div>
      <div class="field"><label>Направления</label><div class="c-dirs">${dirChips}</div></div>
      <div class="field"><label>Комментарии</label><textarea id="cComments" rows="3">${U.esc(c.comments)}</textarea></div>
      <div class="field"><label>Информация об обязательствах</label><textarea id="cObligations" rows="3">${U.esc(c.obligations)}</textarea></div>
      ${isNew ? "" : `<div class="section-title">Документы</div>${docsBlock}`}
      ${tasksBlock}
    `;

    const footer = isNew
      ? `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="cSave">Создать</button>`
      : `<button class="btn btn-danger btn-sm" id="cDel">Удалить</button>
         <div class="spacer" style="flex:1"></div>
         <button class="btn btn-outline btn-sm" id="cTg">Подключить Telegram</button>
         <button class="btn" id="cSave">Сохранить</button>`;

    const handle = Modal.open({ title: isNew ? "Новый контрагент" : c.name, bodyHtml: body, wide: true, footerHtml: footer });
    const m = handle.modal;
    const closeBtn = m.querySelector("[data-close]");
    if (closeBtn) closeBtn.addEventListener("click", () => handle.close());

    function collect() {
      return {
        name: m.querySelector("#cName").value.trim(),
        identifiers: m.querySelector("#cIdent").value,
        contacts: m.querySelector("#cContacts").value,
        address: m.querySelector("#cAddress").value,
        phone: m.querySelector("#cPhone").value.trim(),
        email: m.querySelector("#cEmail").value.trim(),
        comments: m.querySelector("#cComments").value,
        obligations: m.querySelector("#cObligations").value,
        status: m.querySelector("#cStatusSel").value,
        directions: Array.from(m.querySelectorAll(".c-dir input:checked")).map((i) => i.value),
      };
    }

    m.querySelector("#cSave").addEventListener("click", async () => {
      const payload = collect();
      if (!payload.name) { U.toast("Введите наименование", true); return; }
      try {
        let saved;
        if (isNew) saved = await API.post("/api/contractors", payload);
        else saved = await API.patch("/api/contractors/" + id, payload);
        const chat = m.querySelector("#cChat").value.trim();
        if (!isNew && chat !== (c.telegram_chat_id || "")) {
          await API.post(`/api/contractors/${id}/telegram-chat`, { chat_id: chat });
        }
        U.toast("Сохранено");
        handle.close();
        if (onChanged) onChanged();
        if (isNew) openCard(saved.id, onChanged);
      } catch (e) { U.toast(e.message, true); }
    });

    if (!isNew) {
      m.querySelector("#cTg").addEventListener("click", async () => {
        try {
          const r = await API.post(`/api/contractors/${id}/telegram-link`);
          const text = r.link || "(бот не настроен — впишите chat_id вручную)";
          Modal.open({
            title: "Подключить Telegram",
            bodyHtml: `<div class="field"><label>Ссылка для контрагента</label>
                <input value="${U.esc(text)}" readonly onclick="this.select()" /></div>
              <div class="muted" style="font-size:12px">${U.esc(r.instructions)}</div>`,
            footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
          }).modal.querySelector("[data-close]").addEventListener("click", (e) => e.target.closest(".modal").remove());
        } catch (e) { U.toast(e.message, true); }
      });

      m.querySelector("#cDel").addEventListener("click", async () => {
        if (!confirm("Удалить контрагента?")) return;
        try {
          await API.del("/api/contractors/" + id);
          U.toast("Контрагент удалён");
          handle.close();
          if (onChanged) onChanged();
        } catch (e) {
          if (String(e.message).includes("привязан")) {
            if (confirm(e.message + "\n\nУдалить всё равно?")) {
              try {
                await API.del(`/api/contractors/${id}?force=true`);
                U.toast("Контрагент удалён");
                handle.close();
                if (onChanged) onChanged();
              } catch (err) { U.toast(err.message, true); }
            }
          } else U.toast(e.message, true);
        }
      });

      // документы
      const docsHolder = m.querySelector("#cDocs");
      async function loadDocs() {
        try {
          const docs = await API.get(`/api/contractors/${id}/documents`);
          docsHolder.innerHTML = docs.length
            ? docs
                .map(
                  (d) => `<div class="doc-row"><a href="#" data-doc="${d.id}">📄 ${U.esc(d.filename)}</a>
                    <span class="muted">(${Math.round((d.size || 0) / 1024)} КБ)</span></div>`
                )
                .join("")
            : '<span class="muted">документов нет</span>';
          docsHolder.querySelectorAll("[data-doc]").forEach((a) =>
            a.addEventListener("click", (e) => { e.preventDefault(); Storage.openDocument(Number(a.getAttribute("data-doc"))); })
          );
        } catch (e) { docsHolder.innerHTML = '<span class="muted">не удалось загрузить</span>'; }
      }
      await loadDocs();

      m.querySelector("#cDocUpload").addEventListener("click", async () => {
        const input = m.querySelector("#cDocFile");
        if (!input.files.length) { U.toast("Выберите файлы", true); return; }
        const fd = new FormData();
        Array.from(input.files).forEach((f) => fd.append("files", f));
        fd.append("contractor_id", String(id));
        if (c.folder_id) fd.append("folder_id", String(c.folder_id));
        try {
          await API.postForm("/api/documents", fd);
          U.toast("Документы загружены");
          await loadDocs();
        } catch (e) { U.toast(e.message, true); }
      });

      m.querySelector("#cDocPick").addEventListener("click", () =>
        Storage.pickDocument(async (docId) => {
          try {
            await API.patch("/api/documents/" + docId, { contractor_id: id });
            U.toast("Документ прикреплён к контрагенту");
            await loadDocs();
          } catch (e) { U.toast(e.message, true); }
        })
      );

      // задачи
      const tHolder = m.querySelector("#cTasks");
      try {
        const tasks = await API.get(`/api/contractors/${id}/tasks`);
        tHolder.innerHTML = tasks.length
          ? tasks
              .map(
                (t) => `<div class="emp-task-row" data-task="${t.id}">
                  <div class="left"><span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
                  <span class="muted">${U.fmtDate(t.deadline)}</span>
                </div>`
              )
              .join("")
          : '<span class="muted">задач нет</span>';
        tHolder.querySelectorAll("[data-task]").forEach((el) =>
          el.addEventListener("click", () => TaskModal.openTask(Number(el.getAttribute("data-task")), { second: true }))
        );
      } catch { tHolder.innerHTML = '<span class="muted">не удалось загрузить</span>'; }
    }
  }

  return { render, openCard };
})();
