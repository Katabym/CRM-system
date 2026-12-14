// Вкладка «Агент»: чат с моделью, прикрепление файлов и задания по расписанию
const Agent = (function () {
  const STORAGE_KEY = "crm_agent_history";
  let history = [];
  let pendingFiles = [];   // File[] — вложения, ещё не отправленные
  let sending = false;
  let tab = "chat";

  function loadHistory() {
    try { history = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]"); } catch { history = []; }
  }
  function saveHistory() {
    const plain = history.slice(-40);
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(plain));
    } catch {
      // не влезло в лимит — урезаем длинные тексты вложений
      try {
        const slim = plain.map((m) => {
          if (!Array.isArray(m.parts) || !m.parts.length) return m;
          return {
            ...m,
            parts: m.parts.map((p) =>
              p.type === "text"
                ? { type: "text", text: String(p.text || "").slice(0, 1500) }
                : { type: "text", text: "[вложение]" }
            ),
          };
        });
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify(slim));
      } catch {}
    }
  }

  // История в формате API: сообщения с вложениями уходят массивом частей
  function apiMessages() {
    return history.slice(-30).map((m) => {
      if (Array.isArray(m.parts) && m.parts.length) {
        const arr = [];
        if (m.content) arr.push({ type: "text", text: m.content });
        return { role: m.role, content: arr.concat(m.parts) };
      }
      return { role: m.role, content: m.content || "" };
    });
  }

  function fileIcon(kind) {
    if (kind === "image") return "🖼";
    if (kind === "audio") return "🎵";
    if (kind === "document") return "📄";
    return "📎";
  }
  function fmtSize(n) {
    if (n == null) return "";
    if (n < 1024) return n + " Б";
    if (n < 1024 * 1024) return Math.round(n / 1024) + " КБ";
    return (n / (1024 * 1024)).toFixed(1).replace(".", ",") + " МБ";
  }

  function attachChips(list, removable) {
    return list
      .map((a, i) => {
        const kind = a.kind || "file";
        const note = a.note ? ` title="${U.esc(a.note)}"` : "";
        const x = removable
          ? `<span class="agent-chip-x" data-i="${i}" role="button" title="Убрать">✕</span>`
          : "";
        const st = a.status === "skip" ? " agent-chip-skip" : "";
        return `<span class="agent-chip${st}"${note}>${fileIcon(kind)} ${U.esc(a.name)}${
          a.size ? ` <span class="agent-chip-size">${fmtSize(a.size)}</span>` : ""
        }${x}</span>`;
      })
      .join("");
  }

  function renderMessages(holder) {
    if (!history.length) {
      holder.innerHTML = '<div class="empty-state">Спросите про задачи, контрагентов, документы или объекты — агент найдёт их в CRM. Можно приложить файл: PDF, DOCX, XLSX, TXT, картинку или аудио.</div>';
      return;
    }
    holder.innerHTML = history
      .map((m) => {
        const att = Array.isArray(m.attachments) && m.attachments.length
          ? `<div class="agent-attachments">${attachChips(m.attachments, false)}</div>`
          : "";
        const used = m.role === "assistant" && Array.isArray(m.used) && m.used.length
          ? `<div class="agent-used muted">Агент посмотрел: ${m.used.map((x) => U.esc(x)).join(" · ")}</div>`
          : "";
        return `<div class="agent-msg ${m.role}">
          <div class="agent-role">${m.role === "user" ? "Вы" : "Агент"}</div>
          <div class="agent-text">${U.esc(m.content || "").replace(/\n/g, "<br>")}</div>
          ${used}
          ${att}
        </div>`;
      })
      .join("");
    holder.scrollTop = holder.scrollHeight;
  }

  // ---------- вкладка «Чат» ----------
  async function renderChat(body, status) {
    loadHistory();
    body.innerHTML = `
      ${
        status.configured
          ? ""
          : `<div class="empty-state" style="text-align:left">
               ИИ не настроен. Заполните в файле <code>backend/.env</code>:
               <code>LLM_BASE_URL</code>, <code>LLM_API_KEY</code>, <code>LLM_MODEL</code>
               и перезапустите сервис.
             </div>`
      }
      <div class="agent-card">
        <div class="agent-messages" id="agentMessages"></div>
        <div class="agent-foot">
          <div class="agent-attach-list" id="agentAttachList"></div>
          <div class="agent-input">
            <button class="btn btn-outline btn-sm agent-clip" id="agentClip" type="button"
                    title="Прикрепить файл" ${status.configured ? "" : "disabled"}>📎</button>
            <input type="file" id="agentFiles" multiple class="hidden">
            <textarea id="agentInput" rows="2" placeholder="Спросите что-нибудь… (Enter — отправить, Shift+Enter — новая строка)"></textarea>
            <button class="btn" id="agentSend" ${status.configured ? "" : "disabled"}>Отправить</button>
          </div>
          <div class="agent-hint muted">
            Текст из PDF, DOCX, XLSX, TXT, CSV читается всегда. Изображения и аудио —
            только если модель их поддерживает.
          </div>
        </div>
      </div>
    `;

    const holder = document.getElementById("agentMessages");
    const input = document.getElementById("agentInput");
    const fileInput = document.getElementById("agentFiles");
    const attachList = document.getElementById("agentAttachList");
    const sendBtn = document.getElementById("agentSend");
    const clipBtn = document.getElementById("agentClip");
    renderMessages(holder);

    function renderPending() {
      if (!pendingFiles.length) {
        attachList.innerHTML = "";
        attachList.classList.add("hidden");
        return;
      }
      attachList.classList.remove("hidden");
      attachList.innerHTML = attachChips(
        pendingFiles.map((f) => ({ name: f.name, size: f.size, kind: guessKind(f.name) })),
        true
      );
      attachList.querySelectorAll(".agent-chip-x").forEach((x) => {
        x.addEventListener("click", () => {
          pendingFiles.splice(Number(x.dataset.i), 1);
          renderPending();
        });
      });
    }

    function guessKind(name) {
      const ext = (name.split(".").pop() || "").toLowerCase();
      if (["png", "jpg", "jpeg", "webp", "gif"].includes(ext)) return "image";
      if (["mp3", "wav", "ogg", "m4a", "flac", "aac"].includes(ext)) return "audio";
      if (["pdf", "docx", "xlsx", "xlsm", "txt", "csv", "md"].includes(ext)) return "document";
      return "file";
    }

    function addFiles(list) {
      const maxMb = 10;
      Array.from(list || []).forEach((f) => {
        if (f.size > maxMb * 1024 * 1024) {
          U.toast(`«${f.name}» больше ${maxMb} МБ`, true);
          return;
        }
        const dupe = pendingFiles.some((p) => p.name === f.name && p.size === f.size);
        if (!dupe) pendingFiles.push(f);
      });
      renderPending();
      fileInput.value = "";
    }

    renderPending();

    const newBtn = document.getElementById("agentNew");
    if (newBtn) {
      newBtn.addEventListener("click", () => {
        history = [];
        pendingFiles = [];
        renderPending();
        saveHistory();
        renderMessages(holder);
      });
    }

    clipBtn.addEventListener("click", () => {
      if (!status.configured) { U.toast("ИИ не настроен", true); return; }
      fileInput.click();
    });
    fileInput.addEventListener("change", () => addFiles(fileInput.files));

    // Перетаскивание файлов на карточку
    const card = body.querySelector(".agent-card");
    ["dragover", "dragenter"].forEach((ev) =>
      card.addEventListener(ev, (e) => { e.preventDefault(); card.classList.add("agent-drop"); })
    );
    ["dragleave", "drop"].forEach((ev) =>
      card.addEventListener(ev, (e) => { e.preventDefault(); card.classList.remove("agent-drop"); })
    );
    card.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        addFiles(e.dataTransfer.files);
      }
    });

    async function send() {
      if (sending) return;
      const text = input.value.trim();
      if (!text && !pendingFiles.length) return;
      if (!status.configured) { U.toast("ИИ не настроен", true); return; }

      sending = true;
      sendBtn.disabled = true;
      const filesToSend = pendingFiles.slice();

      const msgs = apiMessages();
      msgs.push({ role: "user", content: text });
      const payload = JSON.stringify({ messages: msgs.slice(-30) });

      input.value = "";
      pendingFiles = [];
      renderPending();

      holder.innerHTML += '<div class="agent-msg assistant" id="agentPending"><div class="agent-role">Агент</div><div class="agent-text">…</div></div>';
      holder.scrollTop = holder.scrollHeight;

      try {
        const fd = new FormData();
        fd.append("payload", payload);
        filesToSend.forEach((f) => fd.append("files", f, f.name));
        const r = await API.postForm("/api/ai/chat", fd);

        history.push({
          role: "user",
          content: text,
          attachments: (r.attachments && r.attachments.length)
            ? r.attachments
            : filesToSend.map((f) => ({ name: f.name, size: f.size, kind: guessKind(f.name) })),
          parts: Array.isArray(r.history_parts) ? r.history_parts : [],
        });
        history.push({ role: "assistant", content: r.answer || "", used: Array.isArray(r.used) ? r.used : [] });
        saveHistory();
        renderMessages(holder);

        if (Array.isArray(r.warnings) && r.warnings.length) {
          U.toast(r.warnings[0], true);
        }
      } catch (e) {
        const pending = document.getElementById("agentPending");
        if (pending) pending.remove();
        U.toast(e.message || "Не удалось отправить", true);
      } finally {
        sending = false;
        sendBtn.disabled = !status.configured;
      }
    }

    sendBtn.addEventListener("click", send);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });
    input.addEventListener("paste", (e) => {
      const items = e.clipboardData && e.clipboardData.files;
      if (items && items.length) {
        e.preventDefault();
        addFiles(items);
      }
    });
  }

  // ---------- вкладка «Задания» ----------
  function scheduleText(job) {
    const wd = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
    if (job.schedule === "monthly") return `Ежемесячно, ${job.day_of_month || 1} числа`;
    if (job.schedule === "weekly") return `Еженедельно, ${wd[(job.day_of_week || 1) - 1]}`;
    if (job.schedule === "interval") return `Каждые ${job.interval_days || 1} дн.`;
    if (job.schedule === "once") return `Однократно, ${U.fmtDate(job.run_date)}`;
    return job.schedule;
  }

  async function renderJobs(body, status) {
    body.innerHTML = '<div class="loader">Загрузка…</div>';
    let jobs = [];
    try {
      jobs = await API.get("/api/agent-jobs");
    } catch (e) {
      body.innerHTML = `<div class="empty-state">Не удалось загрузить задания: ${U.esc(e.message)}</div>`;
      return;
    }
    body.innerHTML = `
      <div class="aj-toolbar">
        <button class="btn" id="ajAdd">+ Создать задание</button>
        <span class="muted" style="font-size:12px">Агент выполняет задание по расписанию; проверка — раз в сутки в 09:15 МСК. Отчёт приходит получателям на почту (и в Telegram, если подключён).</span>
      </div>
      <div id="ajList"></div>
    `;
    document.getElementById("ajAdd").addEventListener("click", () =>
      openJobForm(null, () => renderJobs(body, status))
    );
    renderJobList(document.getElementById("ajList"), jobs, () => renderJobs(body, status));
  }

  function renderJobList(holder, jobs, reload) {
    if (!jobs.length) {
      holder.innerHTML = '<div class="empty-state">Заданий пока нет. Создайте задание — например, «Анализ изменений в законодательстве» раз в месяц.</div>';
      return;
    }
    holder.innerHTML = jobs
      .map(
        (job) => `<div class="aj-card ${job.is_active ? "" : "aj-off"}">
          <div class="aj-head">
            <div class="aj-title">${U.esc(job.title)}</div>
            ${job.use_web ? '<span class="aj-tag">веб-поиск</span>' : ""}
            ${job.save_to_storage ? '<span class="aj-tag">в хранилище</span>' : ""}
            ${job.is_active ? "" : '<span class="aj-tag aj-tag-off">приостановлено</span>'}
          </div>
          <div class="aj-meta">
            <span>📅 ${U.esc(scheduleText(job))}</span>
            <span>⏭ следующий запуск: ${job.next_run_date ? U.fmtDate(job.next_run_date) : "—"}</span>
            <span>🕘 последний: ${
              job.last_run_at
                ? U.fmtDateTime(job.last_run_at) + (job.last_status === "error" ? " · ошибка" : " · ок")
                : "ещё не запускалось"
            }</span>
            ${job.project_name ? `<span>📁 ${U.esc(job.project_name)}</span>` : ""}
            ${job.contractor_name ? `<span>🤝 ${U.esc(job.contractor_name)}</span>` : ""}
          </div>
          ${job.last_error ? `<div class="aj-error">${U.esc(job.last_error)}</div>` : ""}
          <div class="aj-actions">
            <button class="btn btn-sm btn-warm" data-aj-run="${job.id}">Выполнить сейчас</button>
            <button class="btn btn-sm btn-outline" data-aj-hist="${job.id}">История</button>
            <button class="btn btn-sm btn-outline" data-aj-edit="${job.id}">Редактировать</button>
            <button class="btn btn-sm btn-outline" data-aj-toggle="${job.id}">${job.is_active ? "Приостановить" : "Возобновить"}</button>
            <button class="btn btn-sm btn-danger" data-aj-del="${job.id}">Удалить</button>
          </div>
        </div>`
      )
      .join("");

    const byId = {};
    jobs.forEach((j) => { byId[j.id] = j; });

    holder.querySelectorAll("[data-aj-run]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const id = Number(btn.getAttribute("data-aj-run"));
        const job = byId[id];
        if (!confirm(`Выполнить задание «${job ? job.title : ""}» сейчас?`)) return;
        btn.disabled = true;
        btn.textContent = "Агент работает…";
        try {
          const res = await API.post(`/api/agent-jobs/${id}/run`);
          const r = res.result || {};
          if (r.ok) {
            U.toast("Задание выполнено");
            reload();
            openHistory(id, job ? job.title : "");
          } else {
            U.toast(r.error || "Не удалось выполнить задание", true);
            reload();
          }
        } catch (e) {
          U.toast(e.message, true);
          btn.disabled = false;
          btn.textContent = "Выполнить сейчас";
        }
      })
    );
    holder.querySelectorAll("[data-aj-hist]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const id = Number(btn.getAttribute("data-aj-hist"));
        const job = byId[id];
        openHistory(id, job ? job.title : "");
      })
    );
    holder.querySelectorAll("[data-aj-edit]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const id = Number(btn.getAttribute("data-aj-edit"));
        openJobForm(byId[id], reload);
      })
    );
    holder.querySelectorAll("[data-aj-toggle]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const id = Number(btn.getAttribute("data-aj-toggle"));
        const job = byId[id];
        try {
          await API.patch(`/api/agent-jobs/${id}`, { is_active: !job.is_active });
          U.toast(job.is_active ? "Задание приостановлено" : "Задание возобновлено");
          reload();
        } catch (e) { U.toast(e.message, true); }
      })
    );
    holder.querySelectorAll("[data-aj-del]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const id = Number(btn.getAttribute("data-aj-del"));
        const job = byId[id];
        if (!confirm(`Удалить задание «${job ? job.title : ""}» и его историю?`)) return;
        try {
          await API.del(`/api/agent-jobs/${id}`);
          U.toast("Задание удалено");
          reload();
        } catch (e) { U.toast(e.message, true); }
      })
    );
  }

  async function openHistory(jobId, title) {
    let runs = [];
    try { runs = await API.get(`/api/agent-jobs/${jobId}/runs`); } catch (e) { U.toast(e.message, true); return; }
    const body = runs.length
      ? runs
          .map((r, i) => {
            const links = (r.sources || [])
              .filter((s) => /^https?:\/\//i.test(s.url || ""))
              .map((s) => `<a href="${U.esc(s.url)}" target="_blank" rel="noopener">${U.esc(s.title || s.url)}</a>`)
              .join(" · ");
            const head = `${U.fmtDateTime(r.created_at)} · ${r.status === "ok" ? "готово" : "ошибка"}${
              r.cost ? " · " + Number(r.cost).toFixed(2) + " ₽" : ""
            }${r.web_searches ? " · поисков: " + r.web_searches : ""}`;
            return `<details class="aj-run ${r.status}" ${i === 0 ? "open" : ""}>
              <summary>${head}</summary>
              ${
                r.status === "error"
                  ? `<div class="aj-error">${U.esc(r.error)}</div>`
                  : `<div class="aj-report">${U.esc(r.report || "").replace(/\n/g, "<br>")}</div>`
              }
              ${links ? `<div class="aj-sources">Источники: ${links}</div>` : ""}
            </details>`;
          })
          .join("")
      : '<div class="muted">Запусков ещё не было.</div>';
    const handle = Modal.open({
      title: "История: " + (title || ""),
      bodyHtml: `<div class="aj-runs">${body}</div>`,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
  }

  async function openJobForm(job, onSaved) {
    const isNew = !job;
    const [users, contractors] = await Promise.all([
      API.get("/api/users/active").catch(() => []),
      API.get("/api/contractors").catch(() => []),
    ]);
    const projects = App.getProjects();
    const projectsOpts = projects
      .map((p) => `<option value="${p.id}" ${job && job.project_id === p.id ? "selected" : ""}>${U.esc(p.name)}</option>`)
      .join("");
    const contractorsOpts = contractors
      .map((c) => `<option value="${c.id}" ${job && job.contractor_id === c.id ? "selected" : ""}>${U.esc(c.name)}</option>`)
      .join("");
    const wd = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
    const curSchedule = job ? job.schedule : "monthly";

    const body = `
      <div class="field"><label>Название задания *</label><input id="ajTitle" value="${U.esc(job ? job.title : "")}" placeholder="Например: Анализ изменений в законодательстве" /></div>
      <div class="field"><label>Что собрать / проанализировать</label>
        <textarea id="ajPrompt" rows="4" placeholder="Опишите поручение: что найти, за какой период, что важно в отчёте">${U.esc(job ? job.prompt || "" : "")}</textarea>
      </div>
      <div class="grid-2">
        <div class="field"><label>Периодичность *</label>
          <select id="ajSchedule">
            <option value="monthly" ${curSchedule === "monthly" ? "selected" : ""}>Ежемесячно</option>
            <option value="weekly" ${curSchedule === "weekly" ? "selected" : ""}>Еженедельно</option>
            <option value="interval" ${curSchedule === "interval" ? "selected" : ""}>Каждые N дней</option>
            <option value="once" ${curSchedule === "once" ? "selected" : ""}>Один раз</option>
          </select>
        </div>
        <div class="field" id="ajMonthlyWrap"><label>Число месяца</label><input type="number" id="ajDayOfMonth" min="1" max="28" value="${job && job.day_of_month ? job.day_of_month : 1}" /></div>
        <div class="field" id="ajWeeklyWrap"><label>День недели</label>
          <select id="ajDayOfWeek">${wd.map((d, i) => `<option value="${i + 1}" ${job && job.day_of_week === i + 1 ? "selected" : ""}>${d}</option>`).join("")}</select>
        </div>
        <div class="field" id="ajIntervalWrap"><label>Каждые N дней</label><input type="number" id="ajIntervalDays" min="1" max="365" value="${job && job.interval_days ? job.interval_days : 30}" /></div>
        <div class="field" id="ajOnceWrap"><label>Дата запуска</label><input type="date" id="ajRunDate" value="${job && job.run_date ? String(job.run_date).slice(0, 10) : ""}" /></div>
      </div>
      <div class="field"><label>Модель</label><input id="ajModel" value="${U.esc(job ? job.model || "" : "")}" placeholder="ID модели (пусто — модель из настроек)" /></div>
      <div class="grid-2">
        <div class="field"><label>Проект (контекст, необязательно)</label><select id="ajProject"><option value="">— не выбран —</option>${projectsOpts}</select></div>
        <div class="field"><label>Контрагент (контекст, необязательно)</label><select id="ajContractor"><option value="">— не выбран —</option>${contractorsOpts}</select></div>
      </div>
      <div class="field"><label>Получатели-сотрудники</label><div id="ajUsers"></div></div>
      <div class="field"><label>Дополнительные адреса (по одному в строке)</label><textarea id="ajEmails" rows="2" placeholder="mail@example.com">${U.esc(job ? job.recipient_emails || "" : "")}</textarea></div>
      <div class="field"><label><input type="checkbox" id="ajUseWeb" ${!job || job.use_web ? "checked" : ""}> Искать в интернете (веб-поиск, ~0,50 ₽ за поиск)</label></div>
      <div class="field"><label><input type="checkbox" id="ajSaveStorage" ${job && job.save_to_storage ? "checked" : ""}> Сохранять отчёт в Хранилище</label></div>
    `;

    const handle = Modal.open({
      title: isNew ? "Новое задание агента" : "Задание агента",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button>
        <button class="btn" id="ajSave">${isNew ? "Создать" : "Сохранить"}</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());

    const msUsers = MultiSelect.create(handle.modal.querySelector("#ajUsers"), {
      options: users.map((u) => ({ value: String(u.id), label: u.full_name })),
      selected: (job ? job.recipient_user_ids || [] : []).map(String),
      placeholder: "Не выбраны",
    });

    const schedSel = handle.modal.querySelector("#ajSchedule");
    function syncSchedule() {
      const v = schedSel.value;
      ["Monthly", "Weekly", "Interval", "Once"].forEach((w) => {
        handle.modal.querySelector("#aj" + w + "Wrap").classList.toggle("hidden", v !== w.toLowerCase());
      });
    }
    schedSel.addEventListener("change", syncSchedule);
    syncSchedule();

    handle.modal.querySelector("#ajSave").addEventListener("click", async () => {
      const title = handle.modal.querySelector("#ajTitle").value.trim();
      if (!title) { U.toast("Введите название задания", true); return; }
      const payload = {
        title,
        prompt: handle.modal.querySelector("#ajPrompt").value,
        schedule: schedSel.value,
        model: handle.modal.querySelector("#ajModel").value.trim(),
        use_web: handle.modal.querySelector("#ajUseWeb").checked,
        save_to_storage: handle.modal.querySelector("#ajSaveStorage").checked,
        recipient_user_ids: msUsers.value.map(Number),
        recipient_emails: handle.modal.querySelector("#ajEmails").value,
        project_id: handle.modal.querySelector("#ajProject").value ? Number(handle.modal.querySelector("#ajProject").value) : null,
        contractor_id: handle.modal.querySelector("#ajContractor").value ? Number(handle.modal.querySelector("#ajContractor").value) : null,
        is_active: true,
      };
      if (schedSel.value === "monthly") {
        payload.day_of_month = Number(handle.modal.querySelector("#ajDayOfMonth").value) || 1;
      } else if (schedSel.value === "weekly") {
        payload.day_of_week = Number(handle.modal.querySelector("#ajDayOfWeek").value) || 1;
      } else if (schedSel.value === "interval") {
        payload.interval_days = Number(handle.modal.querySelector("#ajIntervalDays").value) || 30;
      } else if (schedSel.value === "once") {
        payload.run_date = handle.modal.querySelector("#ajRunDate").value || null;
      }
      try {
        if (isNew) await API.post("/api/agent-jobs", payload);
        else await API.patch("/api/agent-jobs/" + job.id, payload);
        U.toast(isNew ? "Задание создано" : "Задание сохранено");
        handle.close();
        if (onSaved) onSaved();
      } catch (e) { U.toast(e.message, true); }
    });
  }

  // ---------- модели и баланс Polza ----------
  function fmtRub(v) {
    if (v === null || v === undefined || isNaN(Number(v))) return "—";
    return Number(v).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " ₽";
  }

  function openModelsModal(onChanged) {
    const handle = Modal.open({
      title: "Модели ИИ",
      bodyHtml: `
        <div class="section-title">Подключённые модели</div>
        <div id="mmList"><div class="loader">Загрузка…</div></div>
        <div class="grid-2" style="margin-top:10px">
          <div class="field"><label>ID модели</label><input id="mmModelId" placeholder="например: openai/gpt-5.2" /></div>
          <div class="field"><label>Название модели</label><input id="mmTitle" placeholder="как показать в списке" /></div>
        </div>
        <button class="btn btn-sm" id="mmAdd">Подключить модель</button>
        <div class="muted" style="font-size:12px;margin-top:6px">ID модели проверяется у провайдера — он должен существовать в списке моделей.</div>
        <div class="section-title" style="margin-top:18px">Polza.ai: баланс и расходы</div>
        <div id="mmPolza"><div class="loader">Загрузка…</div></div>
      `,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    const m = handle.modal;
    m.querySelector("[data-close]").addEventListener("click", () => handle.close());

    async function loadModels() {
      const holder = m.querySelector("#mmList");
      try {
        const info = await API.get("/api/ai/models");
        const models = info.models || [];
        holder.innerHTML = models.length
          ? models
              .map(
                (mm) => `<div class="mm-row">
                  <div class="mm-info">
                    <div><b>${U.esc(mm.title)}</b> ${mm.is_active ? '<span class="aj-tag">по умолчанию</span>' : ""}</div>
                    <div class="muted" style="font-size:12px"><code>${U.esc(mm.model_id)}</code></div>
                  </div>
                  <div class="aj-actions">
                    ${mm.is_active ? "" : `<button class="btn btn-sm btn-outline" data-mm-active="${mm.id}">Сделать основной</button>`}
                    <button class="btn btn-sm btn-danger" data-mm-del="${mm.id}">Удалить</button>
                  </div>
                </div>`
              )
              .join("")
          : '<div class="muted">Модели не подключены — используется модель из настроек сервера.</div>';
        holder.querySelectorAll("[data-mm-active]").forEach((b) =>
          b.addEventListener("click", async () => {
            try {
              await API.patch("/api/ai/models/" + b.getAttribute("data-mm-active"), { is_active: true });
              U.toast("Основная модель изменена");
              await loadModels();
              if (onChanged) onChanged();
            } catch (e) { U.toast(e.message, true); }
          })
        );
        holder.querySelectorAll("[data-mm-del]").forEach((b) =>
          b.addEventListener("click", async () => {
            if (!confirm("Удалить модель из списка?")) return;
            try {
              await API.del("/api/ai/models/" + b.getAttribute("data-mm-del"));
              U.toast("Модель удалена");
              await loadModels();
              if (onChanged) onChanged();
            } catch (e) { U.toast(e.message, true); }
          })
        );
      } catch (e) {
        holder.innerHTML = `<div class="aj-error">${U.esc(e.message)}</div>`;
      }
    }

    m.querySelector("#mmAdd").addEventListener("click", async () => {
      const modelId = m.querySelector("#mmModelId").value.trim();
      const title = m.querySelector("#mmTitle").value.trim();
      if (!modelId) { U.toast("Введите ID модели", true); return; }
      const btn = m.querySelector("#mmAdd");
      btn.disabled = true;
      try {
        await API.post("/api/ai/models", { model_id: modelId, title });
        U.toast("Модель подключена");
        m.querySelector("#mmModelId").value = "";
        m.querySelector("#mmTitle").value = "";
        await loadModels();
        if (onChanged) onChanged();
      } catch (e) {
        U.toast(e.message, true);
      } finally {
        btn.disabled = false;
      }
    });

    async function loadPolza(refresh) {
      const host = m.querySelector("#mmPolza");
      host.innerHTML = '<div class="loader">Загрузка…</div>';
      let p;
      try {
        p = await API.get("/api/ai/polza" + (refresh ? "?refresh=true" : ""));
      } catch (e) {
        host.innerHTML = `<div class="aj-error">${U.esc(e.message)}</div>`;
        return;
      }
      const bal = p.balance || {};
      const key = p.key || {};
      const gens = p.generations || [];
      const gensHtml = gens.length
        ? gens
            .map(
              (g) => `<div class="mm-gen">
                <span>${U.esc(g.model || "—")}</span>
                <span>${fmtRub(g.cost)}</span>
                <span class="muted">${g.total_tokens != null ? g.total_tokens + " ток." : ""}</span>
                <span class="muted">${g.created_at ? U.fmtDateTime(g.created_at) : ""}</span>
                <span class="muted">${U.esc(g.status || "")}</span>
              </div>`
            )
            .join("")
        : '<div class="muted">Генераций сегодня нет.</div>';
      host.innerHTML = `
        <div class="mm-bal">
          <div class="stat-card"><div class="label">Баланс</div><div class="value">${fmtRub(bal.amount)}</div></div>
          <div class="stat-card"><div class="label">Доступно к трате</div><div class="value">${fmtRub(bal.available)}</div></div>
          <div class="stat-card"><div class="label">Потрачено за сегодня</div><div class="value">${fmtRub(key.usage_daily)}</div></div>
          <div class="stat-card"><div class="label">За месяц</div><div class="value">${fmtRub(key.usage_monthly)}</div></div>
        </div>
        <div class="aj-meta" style="margin-top:8px">
          ${key.limit != null
            ? `<span>лимит ключа: осталось ${fmtRub(key.limit_remaining)} из ${fmtRub(key.limit)}</span>`
            : "<span>лимит ключа не задан</span>"}
          <span>обновлено: ${bal.updated_at ? U.fmtDateTime(bal.updated_at) : (p.fetched_at ? U.fmtDateTime(p.fetched_at) : "—")}</span>
          ${p.cached ? '<span class="muted">(из кеша)</span>' : ""}
        </div>
        ${(p.errors || []).length ? `<div class="aj-error">${(p.errors || []).map((e) => U.esc(e)).join("<br>")}</div>` : ""}
        <details class="aj-run"><summary>Генерации сегодня (${gens.length})</summary><div class="mm-gens">${gensHtml}</div></details>
        <div style="margin-top:8px"><button class="btn btn-sm btn-outline" id="mmPolzaRefresh">Обновить</button></div>
      `;
      const rb = host.querySelector("#mmPolzaRefresh");
      if (rb) rb.addEventListener("click", () => loadPolza(true));
    }

    loadModels();
    loadPolza(false);
  }

  // ---------- общая отрисовка вкладки ----------
  async function render(container) {
    const [status, modelsInfo] = await Promise.all([
      API.get("/api/ai/status").catch(() => ({ configured: false })),
      API.get("/api/ai/models").catch(() => ({ models: [], selected_id: null, selected_model: "" })),
    ]);
    const models = modelsInfo.models || [];
    const modelControl = models.length
      ? `<select id="agentModelSel" class="agent-model-sel" title="Модель для чата">${models
          .map(
            (mm) => `<option value="${mm.id}" ${mm.id === modelsInfo.selected_id ? "selected" : ""}>${U.esc(mm.title)}${mm.is_active ? " (по умолчанию)" : ""}</option>`
          )
          .join("")}</select>`
      : `<span class="muted" style="font-size:12px">${status.configured ? "модель: " + U.esc(modelsInfo.selected_model || status.model || "") : "ИИ не настроен"}</span>`;
    container.innerHTML = `
      <div class="page-head">
        <h2>Агент</h2>
        <div class="agent-tabs">
          <button class="agent-tab ${tab === "chat" ? "active" : ""}" data-atab="chat">Чат</button>
          <button class="agent-tab ${tab === "jobs" ? "active" : ""}" data-atab="jobs">Задания</button>
        </div>
        <div class="spacer"></div>
        ${modelControl}
        ${App.isBoss() ? '<button class="btn btn-outline btn-sm" id="agentModelsBtn">Модели</button>' : ""}
        ${tab === "chat" ? '<button class="btn btn-outline btn-sm" id="agentNew">Новый диалог</button>' : ""}
      </div>
      <div id="agentTabBody"></div>
    `;
    const sel = document.getElementById("agentModelSel");
    if (sel) {
      sel.addEventListener("change", async () => {
        try {
          await API.post("/api/ai/models/select", { id: Number(sel.value) || null });
          U.toast("Модель выбрана");
        } catch (e) { U.toast(e.message, true); }
      });
    }
    const modelsBtn = document.getElementById("agentModelsBtn");
    if (modelsBtn) modelsBtn.addEventListener("click", () => openModelsModal(() => render(container)));
    container.querySelectorAll("[data-atab]").forEach((b) =>
      b.addEventListener("click", () => {
        tab = b.getAttribute("data-atab");
        render(container);
      })
    );
    const body = document.getElementById("agentTabBody");
    if (tab === "jobs") await renderJobs(body, status);
    else await renderChat(body, status);
  }

  return { render };
})();
