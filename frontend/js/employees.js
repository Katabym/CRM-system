// Сотрудники (начальник/админ)
const Employees = (function () {
  async function render(container) {
    container.innerHTML = `
      <div class="page-head">
        <h2>Сотрудники</h2>
        <div class="spacer"></div>
        <label class="checkbox-row"><input type="checkbox" id="showReserve"><span>Резерв</span></label>
        <button class="btn" id="addEmpBtn">+ Добавить сотрудника</button>
      </div>
      <div id="empHolder"><div class="loader">Загрузка…</div></div>
    `;
    const showReserve = document.getElementById("showReserve");
    const holder = document.getElementById("empHolder");

    async function load() {
      const reserve = showReserve.checked;
      const list = await API.get("/api/users?reserve=" + (reserve ? "true" : "false"));
      if (!list.length) {
        holder.innerHTML = `<div class="empty-state">${reserve ? "В резерве нет сотрудников." : "Нет активных сотрудников."}</div>`;
        return;
      }
      const rows = list
        .map(
          (u) => `<tr data-emp="${u.id}">
            <td>${U.esc(u.full_name)}</td>
            <td>${U.esc(u.position || "—")}</td>
            <td>${u.total_tasks}</td>
            <td>${u.closed_this_month}</td>
          </tr>`
        )
        .join("");
      holder.innerHTML = `<div class="table-card"><table class="data">
        <thead><tr><th>ФИО</th><th>Должность</th><th>Всего задач</th><th>Закрыто за месяц</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
      holder.querySelectorAll("[data-emp]").forEach((tr) =>
        tr.addEventListener("click", () => openEmployee(Number(tr.getAttribute("data-emp")), load))
      );
    }

    showReserve.addEventListener("change", load);
    document.getElementById("addEmpBtn").addEventListener("click", () => openPendingModal(load));
    await load();
  }

  async function openEmployee(userId, onChanged) {
    const u = await API.get("/api/users/" + userId);
    const tasks = await API.get(`/api/users/${userId}/tasks`);
    const isReserve = u.status === "reserve";

    const taskRows = tasks.length
      ? tasks
          .map((t) => {
            const mark = t.status === "done"
              ? '<span class="mark-done">✔</span>'
              : t.status === "in_progress"
              ? '<span class="mark-progress">●</span>'
              : '<span class="muted">○</span>';
            return `<div class="emp-task-row" data-task="${t.id}">
              <div class="left">${mark} <span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
              <span class="muted">${U.fmtDate(t.deadline)}</span>
            </div>`;
          })
          .join("")
      : '<div class="muted">Задач нет.</div>';

    const body = `
      <div class="detail-row"><div class="k">ФИО</div><div class="v">${U.esc(u.full_name)}</div></div>
      <div class="detail-row"><div class="k">Должность</div><div class="v">${U.esc(u.position || "—")}</div></div>
      <div class="detail-row"><div class="k">Дата рождения</div><div class="v">${U.fmtDate(u.birth_date)}</div></div>
      <div class="detail-row"><div class="k">Email</div><div class="v">${U.esc(u.email)}</div></div>
      <div class="detail-row"><div class="k">Закрыто за месяц</div><div class="v">${u.closed_this_month} из ${u.total_tasks}</div></div>
      <div class="section-title">Задачи сотрудника</div>
      <div class="comment-list" style="max-height:none">${taskRows}</div>
    `;

    const handle = Modal.open({
      title: "Сотрудник",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn ${isReserve ? "btn-warm" : "btn-outline"}" id="reserveBtn">
        ${isReserve ? "Вывести из резерва" : "В резерв"}</button>`,
    });

    handle.modal.querySelectorAll("[data-task]").forEach((el) =>
      el.addEventListener("click", () => TaskModal.openTask(Number(el.getAttribute("data-task")), { second: true }))
    );

    handle.modal.querySelector("#reserveBtn").addEventListener("click", async () => {
      try {
        await API.post(`/api/users/${userId}/toggle-reserve`);
        U.toast("Статус изменён");
        handle.close();
        if (onChanged) onChanged();
      } catch (e) { U.toast(e.message, true); }
    });
  }

  async function openPendingModal(onChanged) {
    const pending = await API.get("/api/users/pending");
    const body = pending.length
      ? pending
          .map(
            (u) => `<div class="emp-task-row" data-pending="${u.id}">
              <div class="left"><span>${U.esc(u.full_name)}</span> <span class="muted">${U.esc(u.position || "")}</span></div>
              <span class="muted">${U.fmtDateTime(u.created_at)}</span>
            </div>`
          )
          .join("")
      : '<div class="empty-state">Нет заявок на регистрацию.</div>';
    const handle = Modal.open({
      title: "Заявки на регистрацию",
      bodyHtml: body + (pending.length ? '<div id="pendingDetail"></div>' : ""),
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());

    handle.modal.querySelectorAll("[data-pending]").forEach((el) =>
      el.addEventListener("click", async () => {
        const id = Number(el.getAttribute("data-pending"));
        const detail = handle.modal.querySelector("#pendingDetail");
        await openPendingDetail(id, detail, () => { handle.close(); if (onChanged) onChanged(); });
      })
    );
  }

  async function openPendingDetail(userId, container, onDone) {
    const u = await API.get("/api/users/" + userId);
    container.innerHTML = `<div class="section-title">Заявка: ${U.esc(u.full_name)}</div>
      <div class="detail-row"><div class="k">ФИО</div><div class="v">${U.esc(u.full_name)}</div></div>
      <div class="detail-row"><div class="k">Должность</div><div class="v">${U.esc(u.position || "—")}</div></div>
      <div class="detail-row"><div class="k">Дата рождения</div><div class="v">${U.fmtDate(u.birth_date)}</div></div>
      <div class="detail-row"><div class="k">Email</div><div class="v">${U.esc(u.email)}</div></div>
      <div style="margin-top:12px;display:flex;gap:10px">
        <button class="btn" id="approveBtn">Добавить</button>
        <button class="btn btn-danger" id="rejectBtn">Отклонить</button>
      </div>`;
    container.querySelector("#approveBtn").addEventListener("click", async () => {
      try { await API.post(`/api/users/${userId}/approve`); U.toast("Сотрудник добавлен"); onDone(); }
      catch (e) { U.toast(e.message, true); }
    });
    container.querySelector("#rejectBtn").addEventListener("click", async () => {
      if (!confirm("Отклонить регистрацию? Запись будет удалена.")) return;
      try { await API.post(`/api/users/${userId}/reject`); U.toast("Заявка отклонена"); onDone(); }
      catch (e) { U.toast(e.message, true); }
    });
  }

  async function openCreateUserModal(opts) {
    const body = `
      <div class="grid-2">
        <div class="field"><label>ФИО *</label><input id="cuName" placeholder="Иванов И.И." /></div>
        <div class="field"><label>Должность</label><input id="cuPos" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Дата рождения</label><input type="date" id="cuBirth" /></div>
        <div class="field"><label>Email *</label><input type="email" id="cuEmail" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Телефон</label><input type="tel" id="cuPhone" placeholder="+7 900 000-00-00" /></div>
        <div class="field"><label>Пароль *</label><input type="password" id="cuPass" /></div>
      </div>
      <div class="field"><label>Роль</label><select id="cuRole">
        ${U.roleOptions().map((o) => `<option value="${o.value}"${o.value === "worker" ? " selected" : ""}>${o.label}</option>`).join("")}
      </select></div>
    `;
    const handle = Modal.open({
      title: "Добавить сотрудника", bodyHtml: body, wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="cuSave">Создать</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    handle.modal.querySelector("#cuSave").addEventListener("click", async () => {
      const payload = {
        full_name: handle.modal.querySelector("#cuName").value.trim(),
        position: handle.modal.querySelector("#cuPos").value.trim(),
        birth_date: handle.modal.querySelector("#cuBirth").value || null,
        email: handle.modal.querySelector("#cuEmail").value.trim(),
        phone: handle.modal.querySelector("#cuPhone").value.trim() || null,
        password: handle.modal.querySelector("#cuPass").value,
        role: handle.modal.querySelector("#cuRole").value,
      };
      if (!payload.full_name || !payload.email || !payload.password) { U.toast("Заполните ФИО, email и пароль", true); return; }
      try {
        await API.post("/api/users", payload);
        U.toast("Сотрудник создан");
        handle.close();
        if (opts && opts.onChanged) opts.onChanged();
        else if (App.state.view === "employees") App.navigate("employees");
      } catch (e) { U.toast(e.message, true); }
    });
  }

  return { render, openCreateUserModal };
})();
