// Выгрузка xlsx (начальник/админ)
const Exports = (function () {
  async function render(container) {
    container.innerHTML = `
      <div class="page-head">
        <h2>Выгрузка</h2>
        <div class="spacer"></div>
        <button class="btn" id="exportMonth">Выгрузка за текущий месяц</button>
        <button class="btn btn-outline" id="exportPeriod">Выгрузка за период</button>
      </div>
      <div id="exportsHolder"><div class="loader">Загрузка…</div></div>
    `;

    async function load() {
      const list = await API.get("/api/exports");
      const holder = document.getElementById("exportsHolder");
      if (!list.length) {
        holder.innerHTML = '<div class="empty-state">Выгрузок ещё не производилось.</div>';
        return;
      }
      const rows = list
        .map(
          (e) => `<tr>
            <td>${U.fmtDateTime(e.created_at)}</td>
            <td>${e.kind === "month" ? "За месяц" : "За период"}</td>
            <td>${U.fmtDate(e.period_from)} — ${U.fmtDate(e.period_to)}</td>
            <td><button class="btn btn-sm btn-outline" data-dl="${e.id}">Скачать</button></td>
          </tr>`
        )
        .join("");
      holder.innerHTML = `<div class="table-card"><table class="data">
        <thead><tr><th>Дата выгрузки</th><th>Тип</th><th>Период</th><th></th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
      holder.querySelectorAll("[data-dl]").forEach((b) =>
        b.addEventListener("click", () => downloadExport(Number(b.getAttribute("data-dl"))))
      );
    }

    document.getElementById("exportMonth").addEventListener("click", async () => {
      try { await API.post("/api/exports/current-month"); U.toast("Выгрузка готова"); load(); }
      catch (e) { U.toast(e.message, true); }
    });
    document.getElementById("exportPeriod").addEventListener("click", () => openPeriodModal(load));
    await load();
  }

  async function downloadExport(id) {
    const res = await API.get(`/api/exports/${id}/download`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `export_${id}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function openPeriodModal(onDone) {
    const today = U.isoDate(new Date());
    const body = `
      <div class="grid-2">
        <div class="field"><label>Дата начала</label><input type="date" id="pdFrom" value="${today}" /></div>
        <div class="field"><label>Дата окончания</label><input type="date" id="pdTo" value="${today}" /></div>
      </div>
      <div class="field"><label>Календарь (нажмите по дням для выбора)</label>
        <div id="cal" class="calendar"></div>
      </div>
    `;
    const handle = Modal.open({
      title: "Выгрузка за период", bodyHtml: body, wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button><button class="btn" id="pdMake">Выгрузить</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    const fromEl = handle.modal.querySelector("#pdFrom");
    const toEl = handle.modal.querySelector("#pdTo");

    // простой календарь на 2 месяца — текущий и следующий
    const cal = handle.modal.querySelector("#cal");

    function renderMonth(year, month) {
      const first = new Date(year, month, 1);
      const days = new Date(year, month + 1, 0).getDate();
      const startDow = (first.getDay() + 6) % 7;
      const dow = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => `<span>${d}</span>`).join("");
      let html = `<div class="cal-month"><div class="cal-month-title">${first.toLocaleString("ru-RU", { month: "long", year: "numeric" })}</div>
        <div class="cal-dow">${dow}</div>
        <div class="cal-grid">`;
      for (let i = 0; i < startDow; i++) html += "<div></div>";
      for (let d = 1; d <= days; d++) {
        const iso = U.isoDate(new Date(year, month, d));
        html += `<div class="cal-day" data-date="${iso}">${d}</div>`;
      }
      html += "</div></div>";
      return html;
    }

    function redraw() {
      const now = new Date();
      cal.innerHTML = renderMonth(now.getFullYear(), now.getMonth()) + renderMonth(now.getFullYear(), now.getMonth() + 1);
      cal.querySelectorAll(".cal-day").forEach((el) =>
        el.addEventListener("click", () => {
          const d = el.getAttribute("data-date");
          if (!fromEl.value || (fromEl.value && toEl.value)) { fromEl.value = d; toEl.value = ""; }
          else if (d < fromEl.value) { fromEl.value = d; }
          else { toEl.value = d; }
          highlight();
        })
      );
      highlight();
    }
    function highlight() {
      cal.querySelectorAll(".cal-day").forEach((el) => {
        const d = el.getAttribute("data-date");
        const on = (fromEl.value && d === fromEl.value) || (toEl.value && d === toEl.value) || (fromEl.value && toEl.value && d > fromEl.value && d < toEl.value);
        el.style.background = on ? "var(--green)" : "";
        el.style.color = on ? "#fff" : "";
      });
    }
    redraw();

    handle.modal.querySelector("#pdMake").addEventListener("click", async () => {
      if (!fromEl.value || !toEl.value) { U.toast("Выберите даты начала и конца", true); return; }
      try {
        await API.post("/api/exports/period", { date_from: fromEl.value, date_to: toEl.value });
        U.toast("Выгрузка готова");
        handle.close();
        if (onDone) onDone();
      } catch (e) { U.toast(e.message, true); }
    });
  }

  return { render };
})();
