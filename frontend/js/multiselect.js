// Мультивыбор для фильтров: выпадающий список с галочками и поиском.
const MultiSelect = (function () {
  /**
   * @param {HTMLElement} host  контейнер
   * @param {Object} opts
   *   options: [{value, label}]
   *   selected: массив значений
   *   placeholder: подпись, когда ничего не выбрано
   *   onChange: функция(selectedValues)
   */
  function create(host, opts) {
    opts = opts || {};
    const options = opts.options || [];
    const placeholder = opts.placeholder || "Все";
    const onChange = opts.onChange || function () {};
    const selected = new Set(opts.selected || []);
    let open = false;

    host.classList.add("ms");
    host.innerHTML = `
      <button type="button" class="ms-btn"><span class="ms-caption"></span><span class="ms-caret">▾</span></button>
      <div class="ms-panel hidden">
        <input type="text" class="ms-search" placeholder="Поиск…" />
        <div class="ms-list"></div>
        <div class="ms-foot"><button type="button" class="link-btn ms-clear">Сбросить</button></div>
      </div>
    `;
    const btn = host.querySelector(".ms-btn");
    const caption = host.querySelector(".ms-caption");
    const panel = host.querySelector(".ms-panel");
    const search = host.querySelector(".ms-search");
    const list = host.querySelector(".ms-list");

    function labelOf(value) {
      const o = options.find((x) => x.value === value);
      return o ? o.label : value;
    }

    function updateCaption() {
      if (!selected.size) {
        caption.textContent = placeholder;
        btn.classList.remove("has-value");
      } else if (selected.size === 1) {
        caption.textContent = labelOf([...selected][0]);
        btn.classList.add("has-value");
      } else {
        caption.textContent = `${placeholder.replace(/^Все\s*/, "")} (${selected.size})`.trim();
        btn.classList.add("has-value");
      }
    }

    function renderList() {
      const q = (search.value || "").trim().toLowerCase();
      const items = options.filter((o) => !q || String(o.label).toLowerCase().includes(q));
      if (!items.length) {
        list.innerHTML = '<div class="ms-empty">Ничего не найдено</div>';
        return;
      }
      list.innerHTML = items
        .map(
          (o) =>
            `<label class="ms-item"><input type="checkbox" value="${U.esc(o.value)}" ${
              selected.has(o.value) ? "checked" : ""
            } /><span>${U.esc(o.label)}</span></label>`
        )
        .join("");
      list.querySelectorAll("input[type=checkbox]").forEach((cb) => {
        cb.addEventListener("change", () => {
          if (cb.checked) selected.add(cb.value);
          else selected.delete(cb.value);
          updateCaption();
          onChange([...selected]);
        });
      });
    }

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      open = !open;
      panel.classList.toggle("hidden", !open);
      if (open) {
        search.value = "";
        renderList();
        search.focus();
      }
    });

    search.addEventListener("input", renderList);
    search.addEventListener("click", (e) => e.stopPropagation());
    panel.addEventListener("click", (e) => e.stopPropagation());
    host.querySelector(".ms-clear").addEventListener("click", () => {
      selected.clear();
      renderList();
      updateCaption();
      onChange([]);
    });
    document.addEventListener("click", () => {
      if (open) {
        open = false;
        panel.classList.add("hidden");
      }
    });

    updateCaption();

    return {
      get value() {
        return [...selected];
      },
      set(values) {
        selected.clear();
        (values || []).forEach((v) => selected.add(v));
        updateCaption();
        if (open) renderList();
      },
    };
  }

  return { create };
})();
