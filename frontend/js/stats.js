// Статистика
const Stats = (function () {
  async function render(container) {
    const s = await API.get("/api/stats");
    const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
    const projRows = s.by_project
      .map(
        (p) => `<tr>
          <td>${U.esc(p.project)}</td>
          <td>${p.total}</td>
          <td>${p.done}</td>
          <td>${p.total ? Math.round((p.done / p.total) * 100) : 0}%
            <div class="progressbar"><span style="width:${p.total ? Math.round((p.done / p.total) * 100) : 0}%"></span></div>
          </td>
        </tr>`
      )
      .join("");

    container.innerHTML = `
      <div class="page-head"><h2>Статистика</h2></div>
      <div class="stat-grid">
        <div class="stat-card"><div class="value">${s.total}</div><div class="label">Всего задач</div></div>
        <div class="stat-card blue"><div class="value">${s.in_progress}</div><div class="label">В работе</div></div>
        <div class="stat-card"><div class="value">${s.done}</div><div class="label">Завершено</div>
          <div class="progressbar"><span style="width:${pct}%"></span></div></div>
        <div class="stat-card"><div class="value">${s.done_this_month}</div><div class="label">Закрыто за месяц</div></div>
        <div class="stat-card warn"><div class="value">${s.overdue}</div><div class="label">Просрочено</div></div>
        <div class="stat-card warn"><div class="value">${s.due_soon}</div><div class="label">Дедлайн в ближайшие 2 дня</div></div>
        <div class="stat-card"><div class="value">${s.unassigned}</div><div class="label">Не назначено</div></div>
      </div>
      <div class="section-title">По проектам</div>
      <div class="table-card"><table class="data">
        <thead><tr><th>Проект</th><th>Всего</th><th>Завершено</th><th>Выполнение</th></tr></thead>
        <tbody>${projRows || '<tr><td colspan="4" class="muted">Нет данных</td></tr>'}</tbody>
      </table></div>
    `;
  }
  return { render };
})();
