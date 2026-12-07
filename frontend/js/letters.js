// Вкладка «Письма»: журнал отправок и шаблоны
const Letters = (function () {
  const state = { page: 1, size: 20, channels: [], statuses: [], q: "", dateFrom: "", dateTo: "" };
  let meta = { variables: [] };

  const STATUS_LABEL = {
    sent: "Отправлено",
    logged: "В логе (не отправлено)",
    error: "Ошибка",
    missing_data: "Не хватает данных",
  };
  const CHANNEL_LABEL = { email: "Почта", telegram: "Telegram", sms: "SMS" };

  function statusBadge(s) {
    const cls = s === "sent" ? "active" : s === "logged" ? "waiting" : "error";
    return `<span class="c-status ${cls}">${STATUS_LABEL[s] || s}</span>`;
  }

  async function render(container) {
    container.innerHTML = `
      <div class="page-head">
        <h2>Письма</h2>
        <div class="spacer"></div>
        <button class="btn btn-outline" id="lTemplates">Шаблоны</button>
        <button class="btn" id="lNewTemplate">+ Шаблон</button>
      </div>
      <div class="filters">
        <div class="field"><label>Поиск</label><input id="lQ" placeholder="получатель или тема" value="${U.esc(state.q)}"></div>
        <div class="field"><label>Канал</label><div id="lChannel"></div></div>
        <div class="field"><label>Статус</label><div id="lStatus"></div></div>
        <div class="field"><label>Дата с</label><input type="date" id="lFrom" value="${state.dateFrom || ""}"></div>
        <div class="field"><label>по</label><input type="date" id="lTo" value="${state.dateTo || ""}"></div>
        <button class="btn btn-outline btn-sm" id="lReset">Сбросить</button>
      </div>
      <div id="lHolder"><div class="loader">Загрузка…</div></div>
      <div class="st-pager" id="lPager"></div>
    `;

    MultiSelect.create(document.getElementById("lChannel"), {
      options: Object.keys(CHANNEL_LABEL).map((k) => ({ value: k, label: CHANNEL_LABEL[k] })),
      selected: state.channels,
      placeholder: "Все",
      onChange: (v) => { state.channels = v; state.page = 1; load(); },
    });
    MultiSelect.create(document.getElementById("lStatus"), {
      options: Object.keys(STATUS_LABEL).map((k) => ({ value: k, label: STATUS_LABEL[k] })),
      selected: state.statuses,
      placeholder: "Все",
      onChange: (v) => { state.statuses = v; state.page = 1; load(); },
    });
    const qEl = document.getElementById("lQ");
    qEl.addEventListener("input", () => {
      clearTimeout(qEl._t);
      qEl._t = setTimeout(() => { state.q = qEl.value.trim(); state.page = 1; load(); }, 350);
    });
    ["lFrom", "lTo"].forEach((id) => {
      document.getElementById(id).addEventListener("change", () => {
        state.dateFrom = document.getElementById("lFrom").value;
        state.dateTo = document.getElementById("lTo").value;
        state.page = 1;
        load();
      });
    });
    document.getElementById("lReset").addEventListener("click", () => {
      state.channels = []; state.statuses = []; state.q = ""; state.dateFrom = ""; state.dateTo = ""; state.page = 1;
      render(container);
    });
    document.getElementById("lTemplates").addEventListener("click", () => openTemplates());
    document.getElementById("lNewTemplate").addEventListener("click", () => openTemplateEditor(null, () => load()));

    await load();
  }

  async function load() {
    const params = new URLSearchParams({ page: state.page, size: state.size });
    if (state.q) params.set("q", state.q);
    if (state.dateFrom) params.set("date_from", state.dateFrom);
    if (state.dateTo) params.set("date_to", state.dateTo);
    state.channels.forEach((c) => params.append("channel", c));
    state.statuses.forEach((s) => params.append("status", s));

    const data = await API.get("/api/messages?" + params.toString());
    const holder = document.getElementById("lHolder");
    if (!data.items.length) {
      holder.innerHTML = '<div class="empty-state">Отправленных писем пока нет.</div>';
      document.getElementById("lPager").innerHTML = "";
      return;
    }
    const rows = data.items
      .map(
        (m) => `<tr data-msg="${m.id}">
          <td>${U.fmtDateTime(m.created_at)}</td>
          <td>${CHANNEL_LABEL[m.channel] || U.esc(m.channel)}</td>
          <td>${U.esc(m.recipient)}</td>
          <td>${U.esc(m.subject || "—")}</td>
          <td>${statusBadge(m.status)}</td>
          <td>${m.task_id ? `<a href="#/task/${m.task_id}">№${m.task_id}</a>` : "—"}</td>
        </tr>`
      )
      .join("");
    holder.innerHTML = `<div class="table-card"><table class="data">
      <thead><tr><th>Дата</th><th>Канал</th><th>Получатель</th><th>Тема</th><th>Статус</th><th>Задача</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
    holder.querySelectorAll("tr[data-msg]").forEach((tr) =>
      tr.addEventListener("click", () => openMessage(Number(tr.getAttribute("data-msg"))))
    );

    const pages = Math.max(1, Math.ceil(data.total / data.size));
    document.getElementById("lPager").innerHTML = `
      <button class="btn btn-sm btn-outline" id="lPrev" ${state.page <= 1 ? "disabled" : ""}>‹</button>
      <span class="muted">стр. ${state.page} из ${pages} · всего ${data.total}</span>
      <button class="btn btn-sm btn-outline" id="lNext" ${state.page >= pages ? "disabled" : ""}>›</button>`;
    const prev = document.getElementById("lPrev");
    const next = document.getElementById("lNext");
    if (prev) prev.addEventListener("click", () => { state.page = Math.max(1, state.page - 1); load(); });
    if (next) next.addEventListener("click", () => { state.page += 1; load(); });
  }

  async function openMessage(id) {
    const m = await API.get("/api/messages/" + id);
    const body = `
      <div class="detail-row"><div class="k">Дата</div><div class="v">${U.fmtDateTime(m.created_at)}</div></div>
      <div class="detail-row"><div class="k">Канал</div><div class="v">${CHANNEL_LABEL[m.channel] || m.channel}</div></div>
      <div class="detail-row"><div class="k">Получатель</div><div class="v">${U.esc(m.recipient)}</div></div>
      <div class="detail-row"><div class="k">Статус</div><div class="v">${statusBadge(m.status)}</div></div>
      ${m.error ? `<div class="detail-row"><div class="k">Ошибка</div><div class="v" style="color:var(--red)">${U.esc(m.error)}</div></div>` : ""}
      <div class="section-title">Тема</div><div>${U.esc(m.subject || "—")}</div>
      <div class="section-title">Текст</div>
      <div class="letter-body">${U.esc(m.body || "").replace(/\n/g, "<br>")}</div>
    `;
    const handle = Modal.open({
      title: "Письмо",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
  }

  // ---------- шаблоны ----------
  async function openTemplates() {
    meta = await API.get("/api/templates/meta").catch(() => meta);
    const list = await API.get("/api/templates");
    const rows = list.length
      ? list
          .map(
            (t) => `<div class="emp-task-row" data-tpl="${t.id}">
              <div class="left"><span>${U.esc(t.name)}</span>
                <span class="muted">· ${CHANNEL_LABEL[t.channel] || t.channel}${t.used_in_tasks ? ` · задач: ${t.used_in_tasks}` : ""}</span>
              </div>
              <span class="muted">${U.fmtDate(t.updated_at)}</span>
            </div>`
          )
          .join("")
      : '<div class="empty-state">Шаблонов ещё нет.</div>';

    const handle = Modal.open({
      title: "Шаблоны писем",
      bodyHtml: `<div class="comment-list" style="max-height:none">${rows}</div>`,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>
        <button class="btn" id="tplAdd">+ Новый шаблон</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    handle.modal.querySelector("#tplAdd").addEventListener("click", () => {
      handle.close();
      openTemplateEditor(null, () => openTemplates());
    });
    handle.modal.querySelectorAll("[data-tpl]").forEach((el) =>
      el.addEventListener("click", () => {
        handle.close();
        openTemplateEditor(Number(el.getAttribute("data-tpl")), () => openTemplates());
      })
    );
  }

  async function openTemplateEditor(templateId, onChanged) {
    const isNew = !templateId;
    const t = isNew
      ? { name: "", channel: "email", subject: "", body: "" }
      : await API.get("/api/templates/" + templateId);
    if (!meta.variables || !meta.variables.length) {
      meta = await API.get("/api/templates/meta").catch(() => ({ variables: [] }));
    }
    const contractors = await API.get("/api/contractors").catch(() => []);

    const vars = (meta.variables || [])
      .map((v) => `<button type="button" class="var-chip" data-var="${U.esc(v.key)}" title="${U.esc(v.hint)}">{{${U.esc(v.key)}}}</button>`)
      .join("");

    const body = `
      <div class="grid-2">
        <div class="field"><label>Название шаблона *</label><input id="tName" value="${U.esc(t.name)}" /></div>
        <div class="field"><label>Канал</label><select id="tChannel">
          ${Object.keys(CHANNEL_LABEL).map((k) => `<option value="${k}" ${t.channel === k ? "selected" : ""}>${CHANNEL_LABEL[k]}</option>`).join("")}
        </select></div>
      </div>
      <div class="field"><label>Тема (для почты)</label><input id="tSubject" value="${U.esc(t.subject || "")}" /></div>
      <div class="field"><label>Текст письма</label><textarea id="tBody" rows="10">${U.esc(t.body || "")}</textarea></div>
      <div class="field"><label>Переменные (нажмите, чтобы вставить)</label><div class="var-list">${vars}</div></div>
      <div class="edit-actions">
        ${isNew ? "" : `<button class="btn btn-danger btn-sm" id="tDel">Удалить</button>`}
        <div class="spacer"></div>
        <select id="tPreviewContractor" style="max-width:220px">
          <option value="">предпросмотр: без контрагента</option>
          ${contractors.map((c) => `<option value="${c.id}">${U.esc(c.name)}</option>`).join("")}
        </select>
        <button class="btn btn-outline btn-sm" id="tPreview">Предпросмотр</button>
        <button class="btn btn-sm" id="tSave">Сохранить</button>
      </div>
      <div id="tPreviewOut"></div>
    `;
    const handle = Modal.open({
      title: isNew ? "Новый шаблон" : t.name,
      bodyHtml: body,
      wide: true,
    });
    const m = handle.modal;
    const bodyEl = m.querySelector("#tBody");
    m.querySelectorAll("[data-var]").forEach((b) =>
      b.addEventListener("click", () => {
        const text = "{{" + b.getAttribute("data-var") + "}}";
        const start = bodyEl.selectionStart || bodyEl.value.length;
        bodyEl.value = bodyEl.value.slice(0, start) + text + bodyEl.value.slice(bodyEl.selectionEnd || start);
        bodyEl.focus();
        bodyEl.selectionStart = bodyEl.selectionEnd = start + text.length;
      })
    );

    m.querySelector("#tSave").addEventListener("click", async () => {
      const payload = {
        name: m.querySelector("#tName").value.trim(),
        channel: m.querySelector("#tChannel").value,
        subject: m.querySelector("#tSubject").value,
        body: m.querySelector("#tBody").value,
      };
      if (!payload.name) { U.toast("Введите название шаблона", true); return; }
      try {
        if (isNew) await API.post("/api/templates", payload);
        else await API.patch("/api/templates/" + templateId, payload);
        U.toast("Шаблон сохранён");
        handle.close();
        if (onChanged) onChanged();
      } catch (e) { U.toast(e.message, true); }
    });

    const delBtn = m.querySelector("#tDel");
    if (delBtn)
      delBtn.addEventListener("click", async () => {
        if (!confirm("Удалить шаблон?")) return;
        try {
          await API.del("/api/templates/" + templateId);
          U.toast("Шаблон удалён");
          handle.close();
          if (onChanged) onChanged();
        } catch (e) { U.toast(e.message, true); }
      });

    m.querySelector("#tPreview").addEventListener("click", async () => {
      const cid = m.querySelector("#tPreviewContractor").value;
      const out = m.querySelector("#tPreviewOut");
      try {
        let ctx = {};
        if (cid) {
          const c = await API.get("/api/contractors/" + cid);
          ctx = {
            "Наименование": c.name || "",
            "ИНН": c.identifiers || "",
            "Адрес": c.address || "",
            "Телефон": c.phone || "",
            "Email": c.email || "",
            "Контактные лица": c.contacts || "",
          };
        }
        const renderText = (text) =>
          U.esc(text || "").replace(/\{\{\s*([^{}]+?)\s*\}\}/g, (all, key) => {
            const v = ctx[key.trim()];
            return v ? U.esc(v) : `<span class="var-missing">${all}</span>`;
          }).replace(/\n/g, "<br>");
        out.innerHTML = `<div class="section-title">Предпросмотр</div>
          <div class="letter-body"><b>${renderText(m.querySelector("#tSubject").value)}</b><br><br>${renderText(bodyEl.value)}</div>`;
      } catch (e) { U.toast(e.message, true); }
    });
  }

  return { render, openTemplates };
})();
