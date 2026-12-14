// Карточка объекта в проекте: общая информация и аренда
const ObjectCard = (function () {
  const KINDS = ["Жилое", "Нежилое", "Иное"];
  const CONDITIONS = ["Стройвариант", "С отделкой", "Меблирован"];
  const MANAGEMENTS = ["Лично", "Через посредника"];
  const STATUSES = ["Аренда", "Выставлен на продажу", "Не используется"];

  function collapseKey(pid) { return "crm_obj_collapsed_" + pid; }
  function nl(text) { return text ? U.esc(text).replace(/\n/g, "<br>") : '<span class="muted">—</span>'; }
  function money(v) {
    if (v === null || v === undefined || v === "") return "—";
    return Number(v).toLocaleString("ru-RU") + " ₽";
  }

  async function mount(host, projectId) {
    if (!host) return;
    host.innerHTML = '<div class="loader">Загрузка объекта…</div>';
    try {
      const [obj, folders] = await Promise.all([
        API.get(`/api/projects/${projectId}/object`),
        API.get("/api/folders").catch(() => []),
      ]);
      render(host, projectId, obj, folders, false);
    } catch (e) {
      host.innerHTML = `<div class="empty-state">Не удалось загрузить карточку объекта: ${U.esc(e.message)}</div>`;
    }
  }

  function render(host, projectId, obj, folders, editMode) {
    const collapsed = localStorage.getItem(collapseKey(projectId)) === "1" && !editMode;
    const canEdit = App.isBoss();
    const folderName = (id) => (folders.find((f) => f.id === id) || {}).name || "";
    const tenantName = obj.tenant ? obj.tenant.name : "";

    const head = `
      <div class="obj-head">
        <button class="obj-toggle" id="objToggle">${collapsed ? "▶" : "▼"}</button>
        <div class="obj-title">Объект${obj.address ? " · " + U.esc(obj.address) : ""}</div>
        <div class="spacer"></div>
        ${canEdit && !editMode ? `<button class="btn btn-sm btn-outline" id="objEdit">Редактировать</button>` : ""}
      </div>`;

    if (collapsed) {
      host.innerHTML = `<div class="obj-card">${head}</div>`;
      host.querySelector("#objToggle").addEventListener("click", () => {
        localStorage.setItem(collapseKey(projectId), "0");
        mount(host, projectId);
      });
      const ed = host.querySelector("#objEdit");
      if (ed) ed.addEventListener("click", () => render(host, projectId, obj, folders, true));
      return;
    }

    const statusChips = (obj.statuses || []).length
      ? obj.statuses.map((s) => `<span class="c-chip">${U.esc(s)}</span>`).join("")
      : '<span class="muted">—</span>';

    const view = `
      <div class="obj-cols">
        <div>
          <div class="section-title">Общая информация</div>
          <div class="detail-row"><div class="k">Адрес</div><div class="v">${nl(obj.address)}</div></div>
          <div class="detail-row"><div class="k">Вид</div><div class="v">${U.esc(obj.kind || "—")}</div></div>
          <div class="detail-row"><div class="k">Площадь</div><div class="v">${obj.area ? obj.area + " м²" : "—"}</div></div>
          <div class="detail-row"><div class="k">Дата приобретения</div><div class="v">${U.fmtDate(obj.purchase_date)}</div></div>
          <div class="detail-row"><div class="k">Стоимость приобретения</div><div class="v">${money(obj.purchase_price)}</div></div>
          <div class="detail-row"><div class="k">Рыночная стоимость</div><div class="v">${money(obj.market_price)}</div></div>
          <div class="detail-row"><div class="k">Кадастровая стоимость</div><div class="v">${money(obj.cadastral_price)}</div></div>
          <div class="detail-row"><div class="k">Кадастровый номер</div><div class="v">${U.esc(obj.cadastral_number || "—")}</div></div>
          <div class="detail-row"><div class="k">Состояние</div><div class="v">${U.esc(obj.condition || "—")}</div></div>
          <div class="detail-row"><div class="k">Статус</div><div class="v">${statusChips}</div></div>
          <div class="detail-row"><div class="k">Управление</div><div class="v">${U.esc(obj.management || "—")}</div></div>
          <div class="detail-row"><div class="k">Собственник</div><div class="v">${nl(obj.owner)}</div></div>
        </div>
        <div>
          <div class="section-title">Аренда</div>
          <div class="detail-row"><div class="k">Арендатор</div><div class="v">${
            obj.tenant
              ? `<span class="chip chip-link" id="objTenant">${U.esc(obj.tenant.name)}</span>`
              : '<span class="muted">—</span>'
          }</div></div>
          <div class="detail-row"><div class="k">Реквизиты договора</div><div class="v">${nl(obj.contract_details)}${
            obj.contract_folder_id
              ? ` <a href="#" id="objContractFolder">📁 ${U.esc(folderName(obj.contract_folder_id) || "папка договора")}</a>`
              : ""
          }</div></div>
          <div class="detail-row"><div class="k">Дата заключения</div><div class="v">${U.fmtDate(obj.contract_date)}</div></div>
          <div class="detail-row"><div class="k">Дата передачи помещения</div><div class="v">${U.fmtDate(obj.handover_date)}</div></div>
          <div class="detail-row"><div class="k">Дата окончания договора</div><div class="v">${U.fmtDate(obj.contract_end_date)}</div></div>
          <div class="detail-row"><div class="k">Размер ОП</div><div class="v">${nl(obj.op_size)}</div></div>
          <div class="detail-row"><div class="k">Размер АП</div><div class="v">${nl(obj.ap_size)}</div></div>
          <div class="detail-row"><div class="k">Срок оплаты АП</div><div class="v">${nl(obj.ap_payment_term)}</div></div>
          <div class="detail-row"><div class="k">Индексация АП</div><div class="v">${nl(obj.ap_indexation)}</div></div>
          <div class="detail-row"><div class="k">ТО</div><div class="v">${nl(obj.maintenance)}</div></div>
          <div class="detail-row"><div class="k">Страхование</div><div class="v">${nl(obj.insurance)}</div></div>
          <div class="detail-row"><div class="k">Условия проверки объекта</div><div class="v">${nl(obj.inspection_conditions)}</div></div>
        </div>
      </div>
      <div class="section-title">Коммунальные услуги</div>
      <div class="obj-utilities">${nl(obj.utilities)}</div>
      <div id="objTenantDocs"></div>
    `;

    const input = (id, value, extra) =>
      `<input id="${id}" value="${U.esc(value === null || value === undefined ? "" : value)}" ${extra || ""} />`;
    const area = (id, value, rows) =>
      `<textarea id="${id}" rows="${rows || 3}">${U.esc(value || "")}</textarea>`;
    const dateInput = (id, value) =>
      `<input type="date" id="${id}" value="${value ? String(value).slice(0, 10) : ""}" />`;
    const numInput = (id, value) =>
      `<input type="number" step="0.01" id="${id}" value="${value !== null && value !== undefined ? value : ""}" />`;
    const optionsOf = (list, current) =>
      list.map((v) => `<option value="${v}" ${current === v ? "selected" : ""}>${v}</option>`).join("");
    const statusBoxes = STATUSES.map(
      (s) => `<label class="c-dir"><input type="checkbox" class="objStatus" value="${s}" ${
        (obj.statuses || []).includes(s) ? "checked" : ""
      } /><span>${s}</span></label>`
    ).join("");
    const folderOptions = ['<option value="">— не выбрана —</option>']
      .concat(folders.map((f) => `<option value="${f.id}" ${obj.contract_folder_id === f.id ? "selected" : ""}>${U.esc(f.name)}</option>`))
      .join("");

    const form = `
      <div class="obj-cols">
        <div>
          <div class="section-title">Общая информация</div>
          <div class="field"><label>Адрес</label>${area("oAddress", obj.address, 2)}</div>
          <div class="grid-2">
            <div class="field"><label>Вид</label>
              <input id="oKind" list="objKinds" value="${U.esc(obj.kind || "")}" />
              <datalist id="objKinds">${optionsOf(KINDS)}</datalist>
            </div>
            <div class="field"><label>Площадь, м²</label>${numInput("oArea", obj.area)}</div>
          </div>
          <div class="grid-2">
            <div class="field"><label>Дата приобретения</label>${dateInput("oPurchaseDate", obj.purchase_date)}</div>
            <div class="field"><label>Стоимость приобретения, ₽</label>${numInput("oPurchasePrice", obj.purchase_price)}</div>
          </div>
          <div class="grid-2">
            <div class="field"><label>Рыночная стоимость, ₽</label>${numInput("oMarketPrice", obj.market_price)}</div>
            <div class="field"><label>Кадастровая стоимость, ₽</label>${numInput("oCadastralPrice", obj.cadastral_price)}</div>
          </div>
          <div class="grid-2">
            <div class="field"><label>Кадастровый номер</label>${input("oCadastralNumber", obj.cadastral_number)}</div>
            <div class="field"><label>Состояние</label>
              <input id="oCondition" list="objConditions" value="${U.esc(obj.condition || "")}" />
              <datalist id="objConditions">${optionsOf(CONDITIONS)}</datalist>
            </div>
          </div>
          <div class="field"><label>Статус (можно несколько)</label><div class="c-dirs">${statusBoxes}</div></div>
          <div class="grid-2">
            <div class="field"><label>Управление</label>
              <input id="oManagement" list="objManagements" value="${U.esc(obj.management || "")}" />
              <datalist id="objManagements">${optionsOf(MANAGEMENTS)}</datalist>
            </div>
            <div class="field"><label>Собственник</label>${input("oOwner", obj.owner)}</div>
          </div>
        </div>
        <div>
          <div class="section-title">Аренда</div>
          <div class="field"><label>Арендатор (контрагент)</label>
            <div class="autocomplete">
              <input id="oTenantInput" placeholder="Начните вводить название..." autocomplete="off"
                     value="${U.esc(tenantName)}" />
              <div class="ac-list" id="oTenantAc"></div>
            </div>
            <div class="tag-preview-list" id="oTenantChips"></div>
          </div>
          <div class="field"><label>Реквизиты договора (№ и дата)</label>${input("oContractDetails", obj.contract_details)}</div>
          <div class="field"><label>Папка договора в Хранилище</label>
            <select id="oContractFolder">${folderOptions}</select>
          </div>
          <div class="grid-2">
            <div class="field"><label>Дата заключения</label>${dateInput("oContractDate", obj.contract_date)}</div>
            <div class="field"><label>Дата передачи помещения</label>${dateInput("oHandoverDate", obj.handover_date)}</div>
          </div>
          <div class="field"><label>Дата окончания договора</label>${dateInput("oContractEnd", obj.contract_end_date)}</div>
          <div class="field"><label>Размер ОП</label>${area("oOpSize", obj.op_size, 2)}</div>
          <div class="field"><label>Размер АП</label>${area("oApSize", obj.ap_size, 2)}</div>
          <div class="field"><label>Срок оплаты АП</label>${area("oApTerm", obj.ap_payment_term, 2)}</div>
          <div class="field"><label>Индексация АП</label>${area("oApIndex", obj.ap_indexation, 2)}</div>
          <div class="field"><label>ТО</label>${area("oMaintenance", obj.maintenance, 2)}</div>
          <div class="field"><label>Страхование</label>${area("oInsurance", obj.insurance, 2)}</div>
          <div class="field"><label>Условия проверки объекта</label>${area("oInspection", obj.inspection_conditions, 2)}</div>
        </div>
      </div>
      <div class="section-title">Коммунальные услуги</div>
      <div class="field">${area("oUtilities", obj.utilities, 6)}</div>
      <div class="edit-actions">
        <div class="spacer"></div>
        <button class="btn btn-outline btn-sm" id="objCancel">Отмена</button>
        <button class="btn btn-sm" id="objSave">Сохранить</button>
      </div>
    `;

    host.innerHTML = `<div class="obj-card">${head}<div class="obj-body">${editMode ? form : view}</div></div>`;

    host.querySelector("#objToggle").addEventListener("click", () => {
      const nowCollapsed = localStorage.getItem(collapseKey(projectId)) === "1";
      localStorage.setItem(collapseKey(projectId), nowCollapsed ? "0" : "1");
      mount(host, projectId);
    });
    const edBtn = host.querySelector("#objEdit");
    if (edBtn) edBtn.addEventListener("click", () => render(host, projectId, obj, folders, true));

    // ---- просмотр: арендатор и папка договора ----
    const tLink = host.querySelector("#objTenant");
    if (tLink) tLink.addEventListener("click", () => Contractors.openCard(obj.tenant_contractor_id));
    const fLink = host.querySelector("#objContractFolder");
    if (fLink) {
      fLink.addEventListener("click", (e) => {
        e.preventDefault();
        Storage.selectFolder(obj.contract_folder_id);
        App.navigate("storage");
      });
    }
    if (obj.tenant_contractor_id) {
      const docsHolder = host.querySelector("#objTenantDocs");
      API.get(`/api/contractors/${obj.tenant_contractor_id}/documents`)
        .then((docs) => {
          if (!docs.length) return;
          docsHolder.innerHTML =
            `<div class="section-title">Документы арендатора</div>` +
            docs.map((d) => `<div class="doc-row"><a href="#" data-doc="${d.id}">📄 ${U.esc(d.filename)}</a></div>`).join("");
          docsHolder.querySelectorAll("[data-doc]").forEach((a) =>
            a.addEventListener("click", (e) => { e.preventDefault(); Storage.openDocument(Number(a.getAttribute("data-doc"))); })
          );
        })
        .catch(() => {});
    }

    // ---- форма ----
    if (editMode) {
      let tenantId = obj.tenant_contractor_id || null;
      const chips = host.querySelector("#oTenantChips");
      const tInput = host.querySelector("#oTenantInput");
      const ac = host.querySelector("#oTenantAc");

      function renderTenantChip(name) {
        chips.innerHTML = tenantId
          ? `<span class="chip">${U.esc(name || "")}<span class="x" id="oRmTenant">×</span></span>`
          : "";
        const rm = chips.querySelector("#oRmTenant");
        if (rm) rm.addEventListener("click", () => { tenantId = null; tInput.value = ""; renderTenantChip(""); });
      }
      renderTenantChip(tenantName);

      async function searchTenant() {
        const q = tInput.value.trim();
        const list = await API.get("/api/contractors?q=" + encodeURIComponent(q));
        if (!list.length) { ac.classList.remove("open"); return; }
        ac.innerHTML = list
          .slice(0, 12)
          .map((c) => `<div class="ac-item" data-cid="${c.id}">${U.esc(c.name)}</div>`)
          .join("");
        ac.classList.add("open");
        ac.querySelectorAll("[data-cid]").forEach((el) =>
          el.addEventListener("click", () => {
            const c = list.find((x) => x.id === Number(el.getAttribute("data-cid")));
            tenantId = c.id;
            tInput.value = c.name;
            renderTenantChip(c.name);
            ac.classList.remove("open");
          })
        );
      }
      let tmr;
      tInput.addEventListener("input", () => { clearTimeout(tmr); tmr = setTimeout(searchTenant, 250); });
      tInput.addEventListener("focus", searchTenant);

      host.querySelector("#objCancel").addEventListener("click", () => mount(host, projectId));
      host.querySelector("#objSave").addEventListener("click", async () => {
        const val = (id) => {
          const el = host.querySelector("#" + id);
          return el ? el.value : "";
        };
        const num = (id) => {
          const el = host.querySelector("#" + id);
          if (!el || el.value === "") return null;
          const n = Number(el.value.replace(",", "."));
          return isNaN(n) ? null : n;
        };
        const payload = {
          address: val("oAddress"),
          kind: val("oKind"),
          area: num("oArea"),
          purchase_date: val("oPurchaseDate") || null,
          purchase_price: num("oPurchasePrice"),
          market_price: num("oMarketPrice"),
          cadastral_price: num("oCadastralPrice"),
          cadastral_number: val("oCadastralNumber"),
          condition: val("oCondition"),
          statuses: Array.from(host.querySelectorAll(".objStatus:checked")).map((i) => i.value),
          management: val("oManagement"),
          owner: val("oOwner"),
          tenant_contractor_id: tenantId,
          contract_details: val("oContractDetails"),
          contract_folder_id: val("oContractFolder") ? Number(val("oContractFolder")) : null,
          contract_date: val("oContractDate") || null,
          handover_date: val("oHandoverDate") || null,
          contract_end_date: val("oContractEnd") || null,
          op_size: val("oOpSize"),
          ap_size: val("oApSize"),
          ap_payment_term: val("oApTerm"),
          ap_indexation: val("oApIndex"),
          maintenance: val("oMaintenance"),
          utilities: val("oUtilities"),
          insurance: val("oInsurance"),
          inspection_conditions: val("oInspection"),
        };
        try {
          await API.req("PUT", `/api/projects/${projectId}/object`, payload);
          U.toast("Карточка объекта сохранена");
          mount(host, projectId);
        } catch (e) { U.toast(e.message, true); }
      });
    }
  }

  return { mount };
})();
