// Вкладка «Агент»: простой чат с моделью
const Agent = (function () {
  const STORAGE_KEY = "crm_agent_history";
  let history = [];

  function loadHistory() {
    try { history = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]"); } catch { history = []; }
  }
  function saveHistory() {
    try { sessionStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-40))); } catch {}
  }

  function renderMessages(holder) {
    if (!history.length) {
      holder.innerHTML = '<div class="empty-state">Напишите первое сообщение модели.</div>';
      return;
    }
    holder.innerHTML = history
      .map(
        (m) => `<div class="agent-msg ${m.role}">
          <div class="agent-role">${m.role === "user" ? "Вы" : "Агент"}</div>
          <div class="agent-text">${U.esc(m.content || "").replace(/\n/g, "<br>")}</div>
        </div>`
      )
      .join("");
    holder.scrollTop = holder.scrollHeight;
  }

  async function render(container) {
    loadHistory();
    const status = await API.get("/api/ai/status").catch(() => ({ configured: false }));

    container.innerHTML = `
      <div class="page-head">
        <h2>Агент</h2>
        <div class="spacer"></div>
        <span class="muted" style="font-size:12px">${status.configured ? "модель: " + U.esc(status.model || "") : "ИИ не настроен"}</span>
        <button class="btn btn-outline btn-sm" id="agentNew">Новый диалог</button>
      </div>
      ${
        status.configured
          ? ""
          : `<div class="empty-state" style="text-align:left">
               ИИ не настроен. Заполните в файле <code>backend/.env</code>:
               <code>LLM_BASE_URL</code>, <code>LLM_API_KEY</code>, <code>LLM_MODEL</code>
               и перезапустите сервис.
             </div>`
      }
      <div class="agent-card">
        <div class="agent-messages" id="agentMessages"></div>
        <div class="agent-input">
          <textarea id="agentInput" rows="2" placeholder="Спросите что-нибудь… (Enter — отправить, Shift+Enter — новая строка)"></textarea>
          <button class="btn" id="agentSend" ${status.configured ? "" : "disabled"}>Отправить</button>
        </div>
      </div>
    `;

    const holder = document.getElementById("agentMessages");
    const input = document.getElementById("agentInput");
    renderMessages(holder);

    document.getElementById("agentNew").addEventListener("click", () => {
      history = [];
      saveHistory();
      renderMessages(holder);
    });

    async function send() {
      const text = input.value.trim();
      if (!text) return;
      if (!status.configured) { U.toast("ИИ не настроен", true); return; }
      input.value = "";
      history.push({ role: "user", content: text });
      saveHistory();
      renderMessages(holder);
      holder.innerHTML += '<div class="agent-msg assistant" id="agentPending"><div class="agent-role">Агент</div><div class="agent-text">…</div></div>';
      holder.scrollTop = holder.scrollHeight;
      try {
        const r = await API.post("/api/ai/chat", { messages: history.slice(-30) });
        history.push({ role: "assistant", content: r.answer || "" });
        saveHistory();
        renderMessages(holder);
      } catch (e) {
        const pending = document.getElementById("agentPending");
        if (pending) pending.remove();
        U.toast(e.message, true);
      }
    }

    document.getElementById("agentSend").addEventListener("click", send);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });
  }

  return { render };
})();
