// Общие поля задачи-рассылки (используются в форме создания и в карточке)
const MailFields = (function () {
  const STANDARD = [
    "Наименование", "ИНН", "Адрес", "Телефон", "Email", "Контактные лица",
    "Объект.Адрес", "Объект.Площадь", "Размер ОП", "Размер АП", "Срок оплаты АП",
    "Индексация АП", "Реквизиты договора", "Дата окончания договора",
    "Задача.Название", "Задача.Описание", "Дедлайн", "Сегодня", "Месяц",
  ];
  const PLACEHOLDER_RE = /\{\{\s*([^{}]+?)\s*\}\}/g;

  function placeholders(text) {
    const found = [];
    let m;
    PLACEHOLDER_RE.lastIndex = 0;
    while ((m = PLACEHOLDER_RE.exec(text || "")) !== null) {
      const key = m[1].trim();
      if (key && !found.includes(key)) found.push(key);
    }
    return found;
  }

  /**
   * @param {HTMLElement} host
   * @param {Object} init {template_id, channel, source, recipients, vars}
   * @returns {Promise<{values: function}>}
   */
  async function mount(host, init) {
    init = init || {};
    const templates = await API.get("/api/templates").catch(() => []);
    const vars = init.vars || {};

    host.innerHTML = `
      <div class="grid-2">
        <div class="field"><label>Шаблон письма *</label>
          <select id="mfTemplate">
            <option value="">— не выбран —</option>
            ${templates.map((t) => `<option value="${t.id}" ${String(init.template_id) === String(t.id) ? "selected" : ""}>${U.esc(t.name)}</option>`).join("")}
          </select>
        </div>
        <div class="field"><label>Канал отправки</label>
          <select id="mfChannel">
            <option value="">как в шаблоне</option>
            <option value="email" ${init.channel === "email" ? "selected" : ""}>Почта</option>
            <option value="telegram" ${init.channel === "telegram" ? "selected" : ""}>Telegram</option>
            <option value="sms" ${init.channel === "sms" ? "selected" : ""}>SMS</option>
          </select>
        </div>
      </div>
      <div class="grid-2">
        <div class="field"><label>Получатели</label>
          <select id="mfSource">
            <option value="contractors" ${(init.source || "contractors") === "contractors" ? "selected" : ""}>Контрагенты задачи</option>
            <option value="manual" ${init.source === "manual" ? "selected" : ""}>Вручную</option>
          </select>
        </div>
        <div class="field" id="mfRecipientsWrap"><label>Адреса (по одному в строке)</label>
          <textarea id="mfRecipients" rows="3" placeholder="mail@example.com или chat_id">${U.esc(init.recipients || "")}</textarea>
        </div>
      </div>
      <div id="mfVarsWrap"></div>
      <div class="muted" style="font-size:12px">Документы, прикреплённые к задаче, отправляются вложением к письму (для канала «Почта»).</div>
    `;

    const tplSel = host.querySelector("#mfTemplate");
    const srcSel = host.querySelector("#mfSource");
    const recWrap = host.querySelector("#mfRecipientsWrap");
    const varsWrap = host.querySelector("#mfVarsWrap");

    function syncSource() {
      recWrap.classList.toggle("hidden", srcSel.value !== "manual");
    }
    srcSel.addEventListener("change", syncSource);
    syncSource();

    async function renderVars() {
      const id = tplSel.value;
      if (!id) { varsWrap.innerHTML = ""; return; }
      let tpl;
      try { tpl = await API.get("/api/templates/" + id); } catch { varsWrap.innerHTML = ""; return; }
      const keys = placeholders((tpl.subject || "") + "\n" + (tpl.body || "")).filter(
        (k) => !STANDARD.includes(k)
      );
      if (!keys.length) {
        varsWrap.innerHTML = '<div class="muted" style="font-size:12px">Все переменные шаблона берутся из данных автоматически.</div>';
        return;
      }
      varsWrap.innerHTML = `<div class="field"><label>Значения для этого шаблона (если данных нет в карточке)</label>
        ${keys.map((k) => `<div class="grid-2" style="margin-bottom:6px">
            <div class="muted" style="font-size:13px;align-self:center">{{${U.esc(k)}}}</div>
            <input data-mfvar="${U.esc(k)}" value="${U.esc(vars[k] || "")}" placeholder="значение" />
          </div>`).join("")}
      </div>`;
    }
    tplSel.addEventListener("change", renderVars);
    await renderVars();

    return {
      values() {
        const collected = {};
        host.querySelectorAll("[data-mfvar]").forEach((el) => {
          const key = el.getAttribute("data-mfvar");
          if (el.value.trim()) collected[key] = el.value.trim();
        });
        return {
          mailing_template_id: tplSel.value ? Number(tplSel.value) : null,
          mailing_channel: host.querySelector("#mfChannel").value,
          mailing_source: srcSel.value,
          mailing_recipients: host.querySelector("#mfRecipients").value,
          mailing_vars: collected,
        };
      },
    };
  }

  return { mount, placeholders, STANDARD };
})();
