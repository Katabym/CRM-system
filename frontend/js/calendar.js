// Календарь: сетка месяца, задачи полосами от постановки до дедлайна
const Calendar = (function () {
  const MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
    "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
  const MAX_LANES = 3;

  let view = { year: 0, month: 0 };
  let tasks = [];
  let empFilter = [];
  let selectedDay = null;
  let msEmp = null;

  function dateOnly(value) {
    const d = U.parseLocal(value);
    if (!d) return null;
    return new Date(d.getFullYear(), d.getMonth(), d.getDate());
  }
  function addDays(d, n) {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
  }
  function difDays(a, b) {
    return Math.round((a - b) / 86400000);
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
        <h2>Календарь</h2>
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
        <div class="cal-daylist" id="calDayList"></div>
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
      selectedDay = U.isoDate(d);
      load();
    });
    document.getElementById("calAdd").addEventListener("click", () =>
      TaskForm.open({
        projectId: App.getProjects()[0] && App.getProjects()[0].id,
        deadline: selectedDay || U.isoDate(new Date()),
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
    document.getElementById("calTitle").textContent = `${MONTHS[view.month]} ${view.year}`;

    const params = new URLSearchParams();
    params.set("from", U.isoDate(start));
    params.set("to", U.isoDate(end));
    (empFilter || []).forEach((v) => params.append("user_id", v));

    tasks = (await API.get("/api/calendar?" + params.toString())).map((t) => {
      const s = dateOnly(t.created_at) || new Date();
      const e = t.deadline ? dateOnly(t.deadline) : s;
      return Object.assign({}, t, { start: s, end: e < s ? s : e });
    });

    renderGrid(start);
    renderDayList();
  }

  // ---- сетка ----
  function renderGrid(start) {
    const holder = document.getElementById("calWeeks");
    const todayIso = U.isoDate(new Date());
    let html = "";
    for (let w = 0; w < 6; w++) {
      const weekStart = addDays(start, w * 7);
      const days = [...Array(7)].map((_, i) => addDays(weekStart, i));
      const events = tasks
        .filter((t) => t.start <= days[6] && t.end >= days[0])
        .sort((a, b) => a.start - b.start || b.end - a.end);

      // раскладка по строкам
      const laneEnd = [];
      const placed = [];
      const overflow = new Array(7).fill(0);
      events.forEach((ev) => {
        const sc = Math.max(0, difDays(ev.start, weekStart));
        const ec = Math.min(6, difDays(ev.end, weekStart));
        let lane = 0;
        while (lane < laneEnd.length && laneEnd[lane] >= sc) lane++;
        if (lane >= laneEnd.length) laneEnd.push(-1);
        laneEnd[lane] = ec;
        if (lane < MAX_LANES) {
          placed.push({ ev, lane, sc, ec, contLeft: ev.start < weekStart, contRight: ev.end > days[6] });
        } else {
          for (let c = sc; c <= ec; c++) overflow[c] += 1;
        }
      });

      const lanes = Math.max(1, Math.min(MAX_LANES, laneEnd.length));
      const rows = `24px repeat(${lanes}, minmax(26px, auto))`;

      let week = `<div class="cal-week" style="grid-template-rows:${rows}">`;
      days.forEach((d, i) => {
        const iso = U.isoDate(d);
        const other = d.getMonth() !== view.month;
        const cls = ["cal-daycol"];
        if (other) cls.push("other");
        if (iso === todayIso) cls.push("today");
        if (iso === selectedDay) cls.push("selected");
        // точки для узкого экрана
        const dayTasks = tasks.filter((t) => t.start <= d && t.end >= d);
        const dots = dayTasks.slice(0, 4).map((t) => `<i class="cal-dot ${t.tag}"></i>`).join("");
        week += `<div class="${cls.join(" ")}" data-date="${iso}" style="grid-column:${i + 1}">
          <span class="cal-num">${d.getDate()}</span>
          ${overflow[i] ? `<span class="cal-more">+${overflow[i]}</span>` : ""}
          <span class="cal-dots">${dots}</span>
        </div>`;
      });

      placed.forEach(({ ev, lane, sc, ec, contLeft, contRight }) => {
        const cls = ["cal-bar", ev.tag];
        if (ev.status === "done") cls.push("done");
        if (ev.status !== "done" && ev.status !== "cancelled" && ev.end < new Date(new Date().toDateString())) cls.push("overdue");
        if (contLeft) cls.push("cont-left");
        if (contRight) cls.push("cont-right");
        const title = U.esc(ev.title);
        week += `<div class="${cls.join(" ")}" data-task="${ev.id}"
          style="grid-column:${sc + 1} / ${ec + 2}; grid-row:${lane + 2}"
          title="${title}">${title}</div>`;
      });
      week += "</div>";
      html += week;
    }
    holder.innerHTML = html;

    // клики
    holder.querySelectorAll(".cal-daycol").forEach((el) => {
      el.addEventListener("click", () => onDayClick(el.getAttribute("data-date")));
    });
    holder.querySelectorAll(".cal-bar").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        TaskModal.openTask(Number(el.getAttribute("data-task")), { onDeleted: load });
      });
    });
  }

  function onDayClick(iso) {
    selectedDay = iso;
    if (isNarrow()) {
      renderGrid(gridStart(view.year, view.month));
      renderDayList();
    } else {
      TaskForm.open({
        projectId: App.getProjects()[0] && App.getProjects()[0].id,
        deadline: iso,
        onSaved: load,
      });
    }
  }

  // ---- список задач выбранного дня (узкий экран) ----
  function renderDayList() {
    const holder = document.getElementById("calDayList");
    if (!selectedDay) {
      holder.innerHTML = "";
      return;
    }
    const d = dateOnly(selectedDay);
    const list = tasks.filter((t) => t.start <= d && t.end >= d);
    const rows = list.length
      ? list
          .map(
            (t) => `<div class="emp-task-row" data-task="${t.id}">
              <div class="left"><span class="cal-dot ${t.tag}"></span> <span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
              <span class="muted">${U.fmtDate(t.deadline)}</span>
            </div>`
          )
          .join("")
      : '<div class="muted">На этот день задач нет.</div>';
    holder.innerHTML = `
      <div class="cal-daylist-head">
        <div class="section-title" style="margin:0">${U.fmtDate(selectedDay)}</div>
        <div class="spacer"></div>
        <button class="btn btn-sm" id="calDayAdd">+ Задача на этот день</button>
      </div>
      <div class="comment-list" style="max-height:none">${rows}</div>
    `;
    holder.querySelector("#calDayAdd").addEventListener("click", () =>
      TaskForm.open({
        projectId: App.getProjects()[0] && App.getProjects()[0].id,
        deadline: selectedDay,
        onSaved: load,
      })
    );
    holder.querySelectorAll("[data-task]").forEach((el) =>
      el.addEventListener("click", () => TaskModal.openTask(Number(el.getAttribute("data-task")), { onDeleted: load }))
    );
  }

  return { render };
})();
