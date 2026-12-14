// Хранилище документов: папки, загрузка, поиск, привязка к задачам
const Storage = (function () {
  const state = {
    folderId: localStorage.getItem("crm_st_folder") || null,
    q: "",
    page: 1,
    size: 20,
    projectIds: [],
    uploaderIds: [],
    kind: "",
    dateFrom: "",
    dateTo: "",
  };
  let folders = [];
  let openDocId = null;

  function canDeleteRef() {
    return currentUser() && currentUser().role !== "worker";
  }
  function fmtSize(bytes) {
    if (!bytes) return "0 Б";
    if (bytes < 1024) return bytes + " Б";
    if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " КБ";
    return (bytes / 1024 / 1024).toFixed(1) + " МБ";
  }
  function extOf(name) {
    const i = (name || "").lastIndexOf(".");
    return i >= 0 ? name.slice(i + 1).toLowerCase() : "";
  }
  function docLink(id) {
    return location.origin + "/#/doc/" + id;
  }

  // ---------- дерево папок ----------
  function renderTree(holder) {
    const byParent = {};
    folders.forEach((f) => {
      const key = f.parent_id === null ? "root" : String(f.parent_id);
      (byParent[key] = byParent[key] || []).push(f);
    });
    function branch(parentKey, depth) {
      return (byParent[parentKey] || [])
        .sort((a, b) => a.name.localeCompare(b.name, "ru"))
        .map((f) => {
          const active = String(f.id) === String(state.folderId);
          const btns = canDeleteRef()
            ? `<span class="st-fbtn" data-ren="${f.id}" title="Переименовать">✎</span><span class="st-fbtn" data-del="${f.id}" title="Удалить">×</span>`
            : "";
          return `<div class="st-folder ${active ? "active" : ""}" data-folder="${f.id}" style="padding-left:${6 + depth * 14}px">
              <span class="st-fname">📁 ${U.esc(f.name)}</span>
              <span class="st-fcount">${f.documents_count}</span>
              <span class="st-fbtns">${btns}</span>
            </div>` + branch(String(f.id), depth + 1);
        })
        .join("");
    }
    holder.innerHTML = `
      <div class="st-folder ${!state.folderId ? "active" : ""}" data-folder="">
        <span class="st-fname">🗂 Все документы</span>
      </div>
      ${branch("root", 0)}
      <div class="st-folder st-fnew" id="stNewFolder">+ Новая папка</div>
    `;
    holder.querySelectorAll("[data-folder]").forEach((el) =>
      el.addEventListener("click", (e) => {
        if (e.target.closest(".st-fbtn")) return;
        state.folderId = el.getAttribute("data-folder") || null;
        state.page = 1;
        localStorage.setItem("crm_st_folder", state.folderId || "");
        load();
      })
    );
    holder.querySelectorAll("[data-ren]").forEach((el) =>
      el.addEventListener("click", async (e) => {
        e.stopPropagation();
        const f = folders.find((x) => x.id === Number(el.getAttribute("data-ren")));
        const name = prompt("Новое название папки", f ? f.name : "");
        if (!name) return;
        try { await API.patch("/api/folders/" + f.id, { name }); await loadTree(); load(); }
        catch (err) { U.toast(err.message, true); }
      })
    );
    holder.querySelectorAll("[data-del]").forEach((el) =>
      el.addEventListener("click", async (e) => {
        e.stopPropagation();
        const id = Number(el.getAttribute("data-del"));
        if (!confirm("Удалить папку? Удалить можно только пустую папку.")) return;
        try {
          await API.del("/api/folders/" + id);
          if (String(state.folderId) === String(id)) state.folderId = null;
          await loadTree();
          load();
        } catch (err) { U.toast(err.message, true); }
      })
    );
    holder.querySelector("#stNewFolder").addEventListener("click", () => createFolder());
  }

  async function loadTree() {
    folders = await API.get("/api/folders");
    const holder = document.getElementById("stTree");
    if (holder) renderTree(holder);
  }

  async function createFolder() {
    const name = prompt("Название новой папки");
    if (!name) return;
    try {
      const parent = state.folderId ? Number(state.folderId) : null;
      await API.post("/api/folders", { name, parent_id: parent });
      U.toast("Папка создана");
      await loadTree();
      load();
    } catch (e) { U.toast(e.message, true); }
  }

  // ---------- таблица документов ----------
  async function load() {
    const params = new URLSearchParams();
    if (state.folderId) params.set("folder_id", state.folderId);
    if (state.q) params.set("q", state.q);
    if (state.kind) params.set("kind", state.kind);
    if (state.dateFrom) params.set("date_from", state.dateFrom);
    if (state.dateTo) params.set("date_to", state.dateTo);
    state.projectIds.forEach((v) => params.append("project_id", v));
    state.uploaderIds.forEach((v) => params.append("uploaded_by", v));
    params.set("page", state.page);
    params.set("size", state.size);

    const data = await API.get("/api/documents?" + params.toString());
    const holder = document.getElementById("stTable");
    if (!data.items.length) {
      holder.innerHTML = '<div class="empty-state">Документов не найдено.</div>';
      document.getElementById("stPager").innerHTML = "";
      return;
    }
    const folderName = (id) => (folders.find((f) => f.id === id) || {}).name || "—";
    const rows = data.items
      .map(
        (d) => `<tr data-doc="${d.id}">
          <td><span class="doc-name">${U.esc(d.filename)}</span>${
            d.description ? `<div class="muted" style="font-size:11px">${U.esc(d.description)}</div>` : ""
          }</td>
          <td>${U.esc(folderName(d.folder_id))}</td>
          <td>${d.uploader ? U.esc(d.uploader.full_name) : "—"}</td>
          <td>${U.fmtDate(d.created_at)}</td>
          <td class="nowrap">${fmtSize(d.size)}</td>
          <td class="doc-actions">
            <button class="btn btn-sm btn-outline" data-dl="${d.id}" title="Скачать">⬇</button>
            <button class="btn btn-sm btn-outline" data-link="${d.id}" title="Скопировать ссылку">🔗</button>
            <button class="btn btn-sm btn-outline" data-attach="${d.id}" title="Прикрепить к задаче">📎</button>
            ${canDeleteRef() ? `<button class="btn btn-sm btn-outline" data-del="${d.id}" title="Удалить">🗑</button>` : ""}
          </td>
        </tr>`
      )
      .join("");
    holder.innerHTML = `<div class="table-card"><table class="data">
      <thead><tr><th>Название</th><th>Папка</th><th>Загрузил</th><th>Дата</th><th>Размер</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;

    holder.querySelectorAll("[data-dl]").forEach((b) =>
      b.addEventListener("click", (e) => { e.stopPropagation(); download(Number(b.getAttribute("data-dl"))); })
    );
    holder.querySelectorAll("[data-link]").forEach((b) =>
      b.addEventListener("click", async (e) => {
        e.stopPropagation();
        const url = docLink(Number(b.getAttribute("data-link")));
        try { await navigator.clipboard.writeText(url); U.toast("Ссылка скопирована"); }
        catch { U.toast(url); }
      })
    );
    holder.querySelectorAll("[data-attach]").forEach((b) =>
      b.addEventListener("click", (e) => { e.stopPropagation(); attachToTask(Number(b.getAttribute("data-attach"))); })
    );
    holder.querySelectorAll("[data-del]").forEach((b) =>
      b.addEventListener("click", async (e) => {
        e.stopPropagation();
        const id = Number(b.getAttribute("data-del"));
        if (!confirm("Удалить документ? Файл будет удалён с диска.")) return;
        try { await API.del("/api/documents/" + id); U.toast("Документ удалён"); await loadTree(); load(); }
        catch (err) { U.toast(err.message, true); }
      })
    );
    holder.querySelectorAll("tr[data-doc]").forEach((tr) =>
      tr.addEventListener("click", () => openDocument(Number(tr.getAttribute("data-doc"))))
    );

    const pages = Math.max(1, Math.ceil(data.total / data.size));
    document.getElementById("stPager").innerHTML = `
      <button class="btn btn-sm btn-outline" id="stPrev" ${state.page <= 1 ? "disabled" : ""}>‹</button>
      <span class="muted">стр. ${state.page} из ${pages} · всего ${data.total}</span>
      <button class="btn btn-sm btn-outline" id="stNext" ${state.page >= pages ? "disabled" : ""}>›</button>
    `;
    const prev = document.getElementById("stPrev");
    const next = document.getElementById("stNext");
    if (prev) prev.addEventListener("click", () => { state.page = Math.max(1, state.page - 1); load(); });
    if (next) next.addEventListener("click", () => { state.page += 1; load(); });
  }

  async function download(id) {
    const res = await API.get(`/api/documents/${id}/download`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const doc = await API.get("/api/documents/" + id).catch(() => null);
    a.download = doc ? doc.filename : "document";
    a.click();
    URL.revokeObjectURL(url);
  }

  // ---------- загрузка ----------
  function openUploadDialog(folderId) {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = true;
    input.addEventListener("change", async () => {
      if (!input.files.length) return;
      const fd = new FormData();
      Array.from(input.files).forEach((f) => fd.append("files", f));
      if (folderId) fd.append("folder_id", folderId);
      try {
        await API.postForm("/api/documents", fd);
        U.toast("Файлы загружены");
        await loadTree();
        load();
      } catch (e) { U.toast(e.message, true); }
    });
    input.click();
  }

  // ---------- привязка к задаче ----------
  async function attachToTask(docId) {
    const body = `
      <div class="field"><label>Поиск задачи</label><input id="atQuery" placeholder="название задачи" /></div>
      <div id="atList" class="comment-list" style="max-height:320px"></div>
    `;
    const handle = Modal.open({
      title: "Прикрепить документ к задаче",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Закрыть</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    const qEl = handle.modal.querySelector("#atQuery");
    const listEl = handle.modal.querySelector("#atList");

    async function search() {
      const q = qEl.value.trim();
      const params = new URLSearchParams({ scope: "mine" });
      if (q) params.set("title", q);
      const tasks = await API.get("/api/tasks?" + params.toString());
      listEl.innerHTML = tasks.length
        ? tasks
            .map(
              (t) => `<div class="emp-task-row" data-t="${t.id}">
                <div class="left"><span>${U.esc(t.title)}</span> ${U.statusHtml(t.status)}</div>
                <span class="muted">${U.fmtDate(t.deadline)}</span>
              </div>`
            )
            .join("")
        : '<div class="muted">Задач не найдено.</div>';
      listEl.querySelectorAll("[data-t]").forEach((el) =>
        el.addEventListener("click", async () => {
          try {
            await API.post(`/api/tasks/${el.getAttribute("data-t")}/documents/${docId}`);
            U.toast("Документ прикреплён к задаче");
            handle.close();
          } catch (e) { U.toast(e.message, true); }
        })
      );
    }
    qEl.addEventListener("input", () => { clearTimeout(qEl._t); qEl._t = setTimeout(search, 300); });
    await search();
  }

  // ---------- выбор документа из хранилища (для карточки задачи) ----------
  async function pickDocument(onPick) {
    const body = `
      <div class="field"><label>Поиск</label><input id="pkQuery" placeholder="название файла" /></div>
      <div id="pkList" class="comment-list" style="max-height:340px"></div>
    `;
    const handle = Modal.open({
      title: "Выбрать документ из Хранилища",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" data-close>Отмена</button>`,
    });
    handle.modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    const qEl = handle.modal.querySelector("#pkQuery");
    const listEl = handle.modal.querySelector("#pkList");

    async function search() {
      const params = new URLSearchParams({ size: "30" });
      if (qEl.value.trim()) params.set("q", qEl.value.trim());
      const data = await API.get("/api/documents?" + params.toString());
      listEl.innerHTML = data.items.length
        ? data.items
            .map(
              (d) => `<div class="emp-task-row" data-d="${d.id}">
                <div class="left"><span>${U.esc(d.filename)}</span></div>
                <span class="muted">${fmtSize(d.size)} · ${U.fmtDate(d.created_at)}</span>
              </div>`
            )
            .join("")
        : '<div class="muted">Документов не найдено.</div>';
      listEl.querySelectorAll("[data-d]").forEach((el) =>
        el.addEventListener("click", () => {
          handle.close();
          onPick(Number(el.getAttribute("data-d")));
        })
      );
    }
    qEl.addEventListener("input", () => { clearTimeout(qEl._t); qEl._t = setTimeout(search, 300); });
    await search();
  }

  // ---------- карточка документа ----------
  function folderPath(id) {
    const byId = {};
    (folders || []).forEach((f) => { byId[f.id] = f; });
    const parts = [];
    let cur = byId[id];
    let guard = 0;
    while (cur && guard++ < 50) {
      parts.unshift(cur.name);
      cur = byId[cur.parent_id];
    }
    return parts.join(" / ");
  }

  async function openDocument(id) {
    const d = await API.get("/api/documents/" + id).catch(() => null);
    if (!d) { U.toast("Документ не найден", true); return; }
    if (!folders.length) {
      try { folders = await API.get("/api/folders"); } catch (e) { folders = []; }
    }
    const folderOpts = folders
      .slice()
      .sort((a, b) => folderPath(a.id).localeCompare(folderPath(b.id), "ru"))
      .map(
        (f) => `<option value="${f.id}" ${String(d.folder_id) === String(f.id) ? "selected" : ""}>${U.esc(folderPath(f.id))}</option>`
      )
      .join("");
    const isRoot = d.folder_id === null || d.folder_id === undefined;
    const body = `
      <div class="detail-row"><div class="k">Размер</div><div class="v">${fmtSize(d.size)}</div></div>
      <div class="detail-row"><div class="k">Тип</div><div class="v">${U.esc(d.mime || extOf(d.filename) || "—")}</div></div>
      <div class="detail-row"><div class="k">Загрузил</div><div class="v">${d.uploader ? U.esc(d.uploader.full_name) : "—"}</div></div>
      <div class="detail-row"><div class="k">Дата</div><div class="v">${U.fmtDateTime(d.created_at)}</div></div>
      <div class="field"><label>Название файла</label><input id="docEditName" value="${U.esc(d.filename)}" /></div>
      <div class="field"><label>Папка (перемещение документа)</label>
        <select id="docEditFolder">
          <option value="" ${isRoot ? "selected" : ""}>— без папки (корень) —</option>
          ${folderOpts}
        </select>
      </div>
      <div class="field"><label>Описание</label><textarea id="docEditDescr" rows="2">${U.esc(d.description || "")}</textarea></div>
    `;
    const handle = Modal.open({
      title: "Документ",
      bodyHtml: body,
      wide: true,
      footerHtml: `<button class="btn btn-outline" id="docCopy">Скопировать ссылку</button>
        <button class="btn btn-outline" id="docDl">Скачать</button>
        <button class="btn" id="docSave">Сохранить</button>`,
    });
    handle.modal.querySelector("#docDl").addEventListener("click", () => download(d.id));
    handle.modal.querySelector("#docCopy").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(docLink(d.id)); U.toast("Ссылка скопирована"); }
      catch { U.toast(docLink(d.id)); }
    });
    handle.modal.querySelector("#docSave").addEventListener("click", async () => {
      const name = handle.modal.querySelector("#docEditName").value.trim();
      if (!name) { U.toast("Введите название файла", true); return; }
      const folderVal = handle.modal.querySelector("#docEditFolder").value;
      try {
        await API.patch("/api/documents/" + d.id, {
          filename: name,
          folder_id: folderVal ? Number(folderVal) : null,
          description: handle.modal.querySelector("#docEditDescr").value,
        });
        U.toast("Документ сохранён");
        handle.close();
        await loadTree();
        load();
      } catch (e) { U.toast(e.message, true); }
    });
    openDocId = d.id;
  }

  function selectFolder(id) {
    state.folderId = id ? String(id) : null;
    state.page = 1;
    localStorage.setItem("crm_st_folder", state.folderId || "");
    load();
  }

  // ---------- экран ----------
  async function render(container) {
    const projects = App.getProjects();
    const users = await API.get("/api/users/active").catch(() => []);
    container.innerHTML = `
      <div class="page-head">
        <h2>Хранилище</h2>
        <div class="spacer"></div>
        <button class="btn" id="stUpload">+ Загрузить файлы</button>
      </div>
      <div class="storage-layout">
        <aside class="st-tree" id="stTree"><div class="loader">Загрузка…</div></aside>
        <div class="st-main" id="stMain">
          <div class="filters">
            <div class="field"><label>Поиск</label><input id="stQ" placeholder="название или описание" value="${U.esc(state.q)}"></div>
            <div class="field"><label>Проект</label><div id="stProject"></div></div>
            <div class="field"><label>Загрузил</label><div id="stUploader"></div></div>
            <div class="field"><label>Тип</label>
              <select id="stKind">
                <option value="">Любой</option>
                ${["pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png", "zip", "txt"]
                  .map((e) => `<option value="${e}"${state.kind === e ? " selected" : ""}>${e.toUpperCase()}</option>`)
                  .join("")}
              </select>
            </div>
            <div class="field"><label>Дата с</label><input type="date" id="stFrom" value="${state.dateFrom || ""}"></div>
            <div class="field"><label>по</label><input type="date" id="stTo" value="${state.dateTo || ""}"></div>
            <button class="btn btn-outline btn-sm" id="stReset">Сбросить</button>
          </div>
          <div id="stTable"><div class="loader">Загрузка…</div></div>
          <div class="st-pager" id="stPager"></div>
        </div>
      </div>
    `;

    MultiSelect.create(document.getElementById("stProject"), {
      options: projects.map((p) => ({ value: String(p.id), label: p.name })),
      selected: state.projectIds,
      placeholder: "Все",
      onChange: (v) => { state.projectIds = v; state.page = 1; load(); },
    });
    MultiSelect.create(document.getElementById("stUploader"), {
      options: users.map((u) => ({ value: String(u.id), label: u.full_name })),
      selected: state.uploaderIds,
      placeholder: "Любой",
      onChange: (v) => { state.uploaderIds = v; state.page = 1; load(); },
    });

    const qEl = document.getElementById("stQ");
    qEl.addEventListener("input", () => {
      clearTimeout(qEl._t);
      qEl._t = setTimeout(() => { state.q = qEl.value.trim(); state.page = 1; load(); }, 350);
    });
    document.getElementById("stKind").addEventListener("change", (e) => {
      state.kind = e.target.value; state.page = 1; load();
    });
    ["stFrom", "stTo"].forEach((id) => {
      const el = document.getElementById(id);
      el.addEventListener("change", () => {
        state.dateFrom = document.getElementById("stFrom").value;
        state.dateTo = document.getElementById("stTo").value;
        state.page = 1;
        load();
      });
    });
    document.getElementById("stReset").addEventListener("click", () => {
      state.q = ""; state.kind = ""; state.dateFrom = ""; state.dateTo = "";
      state.projectIds = []; state.uploaderIds = []; state.page = 1;
      state.folderId = null;
      render(container);
    });
    document.getElementById("stUpload").addEventListener("click", () =>
      openUploadDialog(state.folderId ? Number(state.folderId) : null)
    );

    // перетаскивание файлов
    const main = document.getElementById("stMain");
    main.addEventListener("dragover", (e) => { e.preventDefault(); main.classList.add("drag"); });
    main.addEventListener("dragleave", () => main.classList.remove("drag"));
    main.addEventListener("drop", async (e) => {
      e.preventDefault();
      main.classList.remove("drag");
      const files = e.dataTransfer && e.dataTransfer.files;
      if (!files || !files.length) return;
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append("files", f));
      if (state.folderId) fd.append("folder_id", state.folderId);
      try {
        await API.postForm("/api/documents", fd);
        U.toast("Файлы загружены");
        await loadTree();
        load();
      } catch (err) { U.toast(err.message, true); }
    });

    await loadTree();
    await load();
  }

  return { render, pickDocument, openDocument, selectFolder };
})();
