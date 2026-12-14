// Сотрудники (руководство/админ)
const Employees = (function () {
  function taskIsOverdue(t) {
    if (t.status === "done" || t.status === "cancelled" || !t.deadline) return false;
    const dl = U.parseLocal(t.deadline);
    const today = new Date();
    const a = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    const b = new Date(dl.getFullYear(), dl.getMonth(), dl.getDate());
    return b < a;
  }

  function taskIsLateDone(t) {
    if (t.status !== "done" || !t.deadline || !t.completed_at) return false;
    const done = U.parseLocal(t.completed_at);
    const dl = U.parseLocal(t.deadline);
    if (!done || !dl) return false;
    const d1 = new Date(done.getFullYear(), done.getMonth(), done.getDate());
    const d2 = new Date(dl.getFullYear(), dl.getMonth(), dl.getDate());
    return d1 > d2;
  }

  function statCell(value, kind, userId, warn) {
    if (!value) return `<td class="muted">0</td>`;
    return `<td><span class="emp-stat-link ${warn ? "warn" : ""}" data-kind="${kind}" data-emp="${userId}">${value}</span></td>`;
  }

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
            <td>${U.esc(U.roleLabel(u.role))}</td>
            <td>${u.total_tasks}</td>
            <td>${u.closed_this_month}</td>
            ${statCell(u.overdue_count, "overdue", u.id, true)}
            ${statCell(u.late_done_count, "late", u.id, false)}
          </tr>`
        )
        .join("");
      holder.innerHTML = `<div class="table-card"><table class="data">
        <thead><tr>
          <th>ФИО</th><th>Должность</th><th>Роль</th><th>Всего задач</th><th>Закрыто за месяц</th>
          <th>Просрочено</th><th>Выполнено не в срок</th>
        </tr></thead>
        <tbody>${rows}</tbody></table></div>`;

      holder.querySelectorAll("tr[data-emp]").forEach((tr) =>
        tr.addEventListener("click", () => openEmployee(Number(tr.getAttribute("data-emp")), load))
      );
      // числа-ссылки: список конкретных задач
      holder.querySelectorAll(".emp-stat-link").forEach((el) =>
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          const id = Number(el.getAttribute("data-emp"));
          const emp = list.find((x) => x.id === id);
          openTaskList(id, el.getAttribute("data-kind"), emp ? emp.full_name : "");
        })
      );
    }

    showReserve.addEventListener("change", load);
    document.getElementById("addEmpBtn").addEventListener("click", () => openPendingModal(load));
    await load();
  }

  // ---- список задач сотрудника по категории ----
  async function openTaskList(userId, kind, name) {
    const tasks = await API.get(`/api/users/${userId}/tasks`);
    const filtered = kind === "overdue" ? tasks.filter(taskIsOverdue) : tasks.filter(taskIsLateDone);
    const title = kind === "overdue" ? "Просроченные задачи" : "Выполнено не в срок";
    const rows = filtered.length
      ? filtered
          .map(
            (t) => `<div class="emp-task-row" data-task="${t.id}">
              <div class="left"><span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
              <span class="muted">дедлайн ${U.fmtDate(t.deadline)}${
                t.completed_at ? ` · закрыта ${U.fmtDate(t.completed_at)}` : ""
              }</span>
            </div>`
          )
          .join("")
      : '<div class="empty-state">Задач нет.</div>';

    const handle = Modal.open({
      title: `${title}${name ? " — " + name : ""}`,
      bodyHtml: `<div class="comment-list" style="max-height:none">${rows}</div>`,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    handle.modal.querySelectorAll("[data-task]").forEach((el) =>
      el.addEventListener("click", () => TaskModal.openTask(Number(el.getAttribute("data-task")), { second: true }))
    );
  }

  // ---- карточка сотрудника ----
  async function openEmployee(userId, onChanged) {
    const u = await API.get("/api/users/" + userId);
    const tasks = await API.get(`/api/users/${userId}/tasks`);
    const isReserve = u.status === "reserve";

    const taskRows = tasks.length
      ? tasks
          .map((t) => {
            const mark = t.status === "done"
              ? '<span class="mark-done">✔</span>'
              : t.status === "cancelled"
              ? '<span class="muted">✖</span>'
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

    const roleSelect = App.isAdmin()
      ? `<div class="field"><label>Роль</label><select id="empRole">
           ${U.roleOptions().map((o) => `<option value="${o.value}"${u.role === o.value ? " selected" : ""}>${o.label}</option>`).join("")}
         </select></div>`
      : `<div class="detail-row"><div class="k">Роль</div><div class="v">${U.esc(U.roleLabel(u.role))}</div></div>`;

    const body = `
      <div class="section-title">Данные сотрудника</div>
      <div class="grid-2">
        <div class="field"><label>ФИО</label><input id="empName" value="${U.esc(u.full_name)}" /></div>
        <div class="field"><label>Должность</label><input id="empPos" value="${U.esc(u.position || "")}" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Дата рождения</label><input type="date" id="empBirth" value="${u.birth_date ? String(u.birth_date).slice(0, 10) : ""}" /></div>
        <div class="field"><label>Телефон</label><input type="tel" id="empPhone" value="${U.esc(u.phone || "")}" placeholder="+7 900 000-00-00" /></div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Email</label><input type="email" id="empEmail" value="${U.esc(u.email)}" /></div>
        ${roleSelect}
      </div>
      <div class="detail-row"><div class="k">Статус</div><div class="v">${
        { active: "Активен", reserve: "Резерв", pending: "Ожидает подтверждения" }[u.status] || u.status
      }</div></div>
      <div class="detail-row"><div class="k">Задачи</div><div class="v">закрыто за месяц ${u.closed_this_month} из ${u.total_tasks}</div></div>
      <div class="detail-row"><div class="k">Просрочено / не в срок</div><div class="v">
        <span class="emp-stat-link warn" data-kind="overdue" data-emp="${u.id}">${u.overdue_count}</span> /
        <span class="emp-stat-link" data-kind="late" data-emp="${u.id}">${u.late_done_count}</span>
      </div></div>
      <div style="margin-top:12px;text-align:right"><button class="btn btn-sm" id="empSave">Сохранить данные</button></div>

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
    handle.modal.querySelectorAll(".emp-stat-link").forEach((el) =>
      el.addEventListener("click", () => {
        openTaskList(u.id, el.getAttribute("data-kind"), u.full_name);
      })
    );

    handle.modal.querySelector("#empSave").addEventListener("click", async () => {
      const payload = {
        full_name: handle.modal.querySelector("#empName").value.trim(),
        position: handle.modal.querySelector("#empPos").value.trim(),
        birth_date: handle.modal.querySelector("#empBirth").value || null,
        phone: handle.modal.querySelector("#empPhone").value.trim() || null,
        email: handle.modal.querySelector("#empEmail").value.trim(),
      };
      if (!payload.full_name) { U.toast("ФИО не может быть пустым", true); return; }
      try {
        await API.patch("/api/users/" + userId, payload);
        const roleEl = handle.modal.querySelector("#empRole");
        if (roleEl && roleEl.value !== u.role) {
          await API.patch(`/api/users/${userId}/role`, { role: roleEl.value });
        }
        U.toast("Данные сохранены");
        handle.close();
        if (onChanged) onChanged();
      } catch (e) { U.toast(e.message, true); }
    });

    handle.modal.querySelector("#reserveBtn").addEventListener("click", async () => {
      try {
        await API.post(`/api/users/${userId}/toggle-reserve`);
        U.toast("Статус изменён");
        handle.close();
        if (onChanged) onChanged();
      } catch (e) { U.toast(e.message, true); }
    });
  }

  // ---- заявки на регистрацию ----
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
      <div class="detail-row"><div class="k">Телефон</div><div class="v">${U.esc(u.phone || "—")}</div></div>
      <div class="field" style="margin-top:10px"><label>Роль при подтверждении</label>
        <select id="pendingRole">
          ${U.roleOptions().map((o) => `<option value="${o.value}"${o.value === "worker" ? " selected" : ""}>${o.label}</option>`).join("")}
        </select>
      </div>
      <div style="margin-top:12px;display:flex;gap:10px">
        <button class="btn" id="approveBtn">Добавить</button>
        <button class="btn btn-danger" id="rejectBtn">Отклонить</button>
      </div>`;
    container.querySelector("#approveBtn").addEventListener("click", async () => {
      try {
        const role = container.querySelector("#pendingRole").value;
        await API.post(`/api/users/${userId}/approve`, { role });
        U.toast("Сотрудник добавлен");
        onDone();
      }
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
