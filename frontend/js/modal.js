// Общий менеджер модальных окон (поддерживает стопку окон)
const Modal = (function () {
  const root = () => document.getElementById("modalRoot");
  const stack = [];

  function open(opts) {
    // opts: { title, bodyHtml, footerHtml, wide, onMount(el), second }
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay" + (opts.second ? " second" : "");
    const modal = document.createElement("div");
    modal.className = "modal" + (opts.wide ? " wide" : "");
    modal.innerHTML = `
      <div class="modal-head">
        <h3>${opts.title || ""}</h3>
        <button class="modal-close" data-close>×</button>
      </div>
      <div class="modal-body">${opts.bodyHtml || ""}</div>
      ${opts.footerHtml ? `<div class="modal-foot">${opts.footerHtml}</div>` : ""}
    `;
    overlay.appendChild(modal);
    root().appendChild(overlay);
    const handle = {
      el: overlay, body: modal.querySelector(".modal-body"), modal,
      close() {
        const i = stack.indexOf(handle);
        if (i >= 0) stack.splice(i, 1);
        overlay.remove();
      },
    };
    stack.push(handle);
    overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) handle.close(); });
    modal.querySelector("[data-close]").addEventListener("click", () => handle.close());
    if (opts.onMount) opts.onMount(handle);
    return handle;
  }

  function closeTop() {
    if (stack.length) stack[stack.length - 1].close();
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeTop(); });

  return { open, closeTop };
})();
