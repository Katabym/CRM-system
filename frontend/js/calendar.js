// Календарь дедлайнов: сколько незавершённых дедлайнов у каждого сотрудника в день.
// Клик по имени — список задач этого сотрудника с дедлайном в этот день.
const Calendar = (function () {
  const MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
    "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
  const MAX_ENTRIES = 4; // сколько имён показываем в клетке дня

  let view = { year: 0, month: 0 };
  let index = {};      // "ГГГГ-ММ-ДД" -> { ключ сотрудника: { key, userId, name, tasks } }
  let empFilter = [];
  let msEmp = null;

  function addDays(d, n) {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
  }
  function isNarrow() {
    return window.matchMedia("(max-width: 760px)").matches;
  }
  // Понедельник недели, в которую попадает 1-е число
  function gridStart(year, month) {
    const first = new Date(year, month, 1);
    const dow = (first.getDay() + 6) % 7; // 0 = понедельник
    return addDays(first, -dow);
  }

  // Группировка задач по дате дедлайна и ответственному
  function buildIndex(tasks) {
    const result = {};
    tasks.forEach((t) => {
      if (!t.deadline) return;
      const iso = String(t.deadline).slice(0, 10);
      const day = (result[iso] = result[iso] || {});
      const assignees = t.assignees && t.assignees.length
        ? t.assignees
        : [{ id: null, full_name: "Без ответственного" }];
      assignees.forEach((a) => {
        const key = a.id == null ? "none" : String(a.id);
        if (!day[key]) day[key] = { key, userId: a.id, name: a.full_name, tasks: [] };
        day[key].tasks.push(t);
      });
    });
    return result;
  }

  async function render(container) {
    const now = new Date();
    if (!view.year) {
      view.year = now.getFullYear();
      view.month = now.getMonth();
    }
    const empBlock = App.isBoss()
      ? `<div class="field cal-emp"><label>Сотрудник</label><div id="calEmp"></div></div>`
      : "";

    container.innerHTML = `
      <div class="page-head">
        <h2>Календарь дедлайнов</h2>
        <div class="spacer"></div>
        <button class="btn" id="calAdd">+ Создать задачу</button>
      </div>
      <div class="cal-card">
        <div class="cal-head">
          <button class="cal-arrow" id="calPrev" title="Предыдущий месяц">‹</button>
          <div class="cal-title" id="calTitle"></div>
          <button class="cal-arrow" id="calNext" title="Следующий месяц">›</button>
          <button class="btn btn-outline btn-sm" id="calToday">Сегодня</button>
          <div class="spacer"></div>
          ${empBlock}
        </div>
        <div class="cal-dow">
          ${["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => `<span>${d}</span>`).join("")}
        </div>
        <div class="cal-weeks" id="calWeeks"><div class="loader">Загрузка…</div></div>
        <div class="cal-legend muted">В клетке дня — сотрудник и число незавершённых задач с дедлайном в этот день. Нажмите на имя, чтобы увидеть задачи.</div>
      </div>
    `;

    if (App.isBoss()) {
      const users = await API.get("/api/users/active").catch(() => []);
      msEmp = MultiSelect.create(document.getElementById("calEmp"), {
        options: users.map((u) => ({ value: String(u.id), label: u.full_name })),
        selected: empFilter,
        placeholder: "Все",
        onChange: (vals) => { empFilter = vals; load(); },
      });
    }

    document.getElementById("calPrev").addEventListener("click", () => shiftMonth(-1));
    document.getElementById("calNext").addEventListener("click", () => shiftMonth(1));
    document.getElementById("calToday").addEventListener("click", () => {
      const d = new Date();
      view.year = d.getFullYear();
      view.month = d.getMonth();
      load();
    });
    document.getElementById("calAdd").addEventListener("click", () =>
      TaskForm.open({
        projectId: App.getProjects()[0] && App.getProjects()[0].id,
        deadline: U.isoDate(new Date()),
        onSaved: load,
      })
    );

    await load();
  }

  function shiftMonth(delta) {
    let m = view.month + delta;
    let y = view.year;
    if (m < 0) { m = 11; y -= 1; }
    if (m > 11) { m = 0; y += 1; }
    view.month = m;
    view.year = y;
    load();
  }

  async function load() {
    const start = gridStart(view.year, view.month);
    const end = addDays(start, 41);
    const titleEl = document.getElementById("calTitle");
    if (titleEl) titleEl.textContent = `${MONTHS[view.month]} ${view.year}`;

    const params = new URLSearchParams();
    params.set("from", U.isoDate(start));
    params.set("to", U.isoDate(end));
    (empFilter || []).forEach((v) => params.append("user_id", v));

    let tasks = [];
    try {
      tasks = await API.get("/api/calendar/deadlines?" + params.toString());
    } catch (e) {
      U.toast("Не удалось загрузить календарь", true);
    }
    index = buildIndex(tasks || []);
    renderGrid(start);
  }

  // ---- сетка месяца ----
  function renderGrid(start) {
    const holder = document.getElementById("calWeeks");
    if (!holder) return;
    const todayIso = U.isoDate(new Date());
    let html = "";
    for (let w = 0; w < 6; w++) {
      const weekStart = addDays(start, w * 7);
      html += '<div class="cal-week">';
      for (let i = 0; i < 7; i++) {
        const d = addDays(weekStart, i);
        const iso = U.isoDate(d);
        const other = d.getMonth() !== view.month;
        const day = index[iso] || {};
        const entries = Object.values(day).sort((a, b) => a.name.localeCompare(b.name, "ru"));
        const distinctTasks = new Set();
        entries.forEach((e) => e.tasks.forEach((t) => distinctTasks.add(t.id)));
        const total = distinctTasks.size;

        const cls = ["cal-daycol"];
        if (other) cls.push("other");
        if (iso === todayIso) cls.push("today");
        if (entries.length) cls.push("has");

        const entriesHtml = entries
          .slice(0, MAX_ENTRIES)
          .map(
            (e) => `<div class="cal-entry" data-date="${iso}" data-uid="${e.key}" title="${U.esc(e.name)} — дедлайнов: ${e.tasks.length}">
              <span class="cal-ename">${U.esc(e.name)}</span><span class="cal-ecount">${e.tasks.length}</span>
            </div>`
          )
          .join("");
        const moreHtml =
          entries.length > MAX_ENTRIES
            ? `<div class="cal-morelink" data-date="${iso}">ещё ${entries.length - MAX_ENTRIES}</div>`
            : "";

        html += `<div class="${cls.join(" ")}" data-date="${iso}">
          <div class="cal-dayhead">
            <span class="cal-daynum">${d.getDate()}</span>
            ${total ? `<span class="cal-total" title="Задач с дедлайном в этот день: ${total}">${total}</span>` : ""}
          </div>
          <div class="cal-entries">${entriesHtml}${moreHtml}</div>
        </div>`;
      }
      html += "</div>";
    }
    holder.innerHTML = html;

    holder.querySelectorAll(".cal-entry").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        openDay(el.getAttribute("data-date"), el.getAttribute("data-uid"));
      })
    );
    holder.querySelectorAll(".cal-morelink").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        openDay(el.getAttribute("data-date"), null);
      })
    );
    holder.querySelectorAll(".cal-daycol").forEach((el) =>
      el.addEventListener("click", () => onDayClick(el.getAttribute("data-date")))
    );
  }

  function onDayClick(iso) {
    if (isNarrow()) {
      openDay(iso, null);
    } else {
      TaskForm.open({
        projectId: App.getProjects()[0] && App.getProjects()[0].id,
        deadline: iso,
        onSaved: load,
      });
    }
  }

  // ---- список задач на день (по сотруднику или все) ----
  function openDay(iso, userKey) {
    const day = index[iso] || {};
    let keys = Object.keys(day);
    if (userKey !== null && userKey !== undefined) {
      keys = keys.filter((k) => k === String(userKey));
    }
    keys.sort((a, b) => day[a].name.localeCompare(day[b].name, "ru"));
    if (!keys.length) {
      U.toast("На этот день дедлайнов нет");
      return;
    }

    const groupsHtml = keys
      .map((k) => {
        const g = day[k];
        const rows = g.tasks
          .map(
            (t) => `<div class="emp-task-row" data-task="${t.id}">
              <div class="left"><span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
              <span class="muted">${t.project ? U.esc(t.project.name) : ""}</span>
            </div>`
          )
          .join("");
        return `<div class="section-title" style="margin-top:12px">${U.esc(g.name)} <span class="muted" style="font-weight:400">· ${g.tasks.length}</span></div>
          <div class="comment-list" style="max-height:none">${rows}</div>`;
      })
      .join("");

    const onlyOne = userKey !== null && userKey !== undefined && keys.length === 1;
    const title = onlyOne
      ? `${day[keys[0]].name} · дедлайны ${U.fmtDate(iso)}`
      : `Дедлайны на ${U.fmtDate(iso)}`;

    const handle = Modal.open({
      title,
      bodyHtml: groupsHtml,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    handle.modal.querySelectorAll("[data-task]").forEach((el) =>
      el.addEventListener("click", () => {
        const id = Number(el.getAttribute("data-task"));
        handle.close();
        TaskModal.openTask(id, { onDeleted: load });
      })
    );
  }

  return { render };
})();
