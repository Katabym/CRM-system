// Вкладка «Агент»: чат с моделью и прикрепление файлов к сообщению
const Agent = (function () {
  const STORAGE_KEY = "crm_agent_history";
  let history = [];
  let pendingFiles = [];   // File[] — вложения, ещё не отправленные
  let sending = false;

  function loadHistory() {
    try { history = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]"); } catch { history = []; }
  }
  function saveHistory() {
    const plain = history.slice(-40);
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(plain));
    } catch {
      // не влезло в лимит — урезаем длинные тексты вложений
      try {
        const slim = plain.map((m) => {
          if (!Array.isArray(m.parts) || !m.parts.length) return m;
          return {
            ...m,
            parts: m.parts.map((p) =>
              p.type === "text"
                ? { type: "text", text: String(p.text || "").slice(0, 1500) }
                : { type: "text", text: "[вложение]" }
            ),
          };
        });
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify(slim));
      } catch {}
    }
  }

  // История в формате API: сообщения с вложениями уходят массивом частей
  function apiMessages() {
    return history.slice(-30).map((m) => {
      if (Array.isArray(m.parts) && m.parts.length) {
        const arr = [];
        if (m.content) arr.push({ type: "text", text: m.content });
        return { role: m.role, content: arr.concat(m.parts) };
      }
      return { role: m.role, content: m.content || "" };
    });
  }

  function fileIcon(kind) {
    if (kind === "image") return "🖼";
    if (kind === "audio") return "🎵";
    if (kind === "document") return "📄";
    return "📎";
  }
  function fmtSize(n) {
    if (n == null) return "";
    if (n < 1024) return n + " Б";
    if (n < 1024 * 1024) return Math.round(n / 1024) + " КБ";
    return (n / (1024 * 1024)).toFixed(1).replace(".", ",") + " МБ";
  }

  function attachChips(list, removable) {
    return list
      .map((a, i) => {
        const kind = a.kind || "file";
        const note = a.note ? ` title="${U.esc(a.note)}"` : "";
        const x = removable
          ? `<span class="agent-chip-x" data-i="${i}" role="button" title="Убрать">✕</span>`
          : "";
        const st = a.status === "skip" ? " agent-chip-skip" : "";
        return `<span class="agent-chip${st}"${note}>${fileIcon(kind)} ${U.esc(a.name)}${
          a.size ? ` <span class="agent-chip-size">${fmtSize(a.size)}</span>` : ""
        }${x}</span>`;
      })
      .join("");
  }

  function renderMessages(holder) {
    if (!history.length) {
      holder.innerHTML = '<div class="empty-state">Напишите первое сообщение модели. Можно приложить файл: PDF, DOCX, XLSX, TXT, картинку или аудио.</div>';
      return;
    }
    holder.innerHTML = history
      .map((m) => {
        const att = Array.isArray(m.attachments) && m.attachments.length
          ? `<div class="agent-attachments">${attachChips(m.attachments, false)}</div>`
          : "";
        return `<div class="agent-msg ${m.role}">
          <div class="agent-role">${m.role === "user" ? "Вы" : "Агент"}</div>
          <div class="agent-text">${U.esc(m.content || "").replace(/\n/g, "<br>")}</div>
          ${att}
        </div>`;
      })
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
        <div class="agent-foot">
          <div class="agent-attach-list" id="agentAttachList"></div>
          <div class="agent-input">
            <button class="btn btn-outline btn-sm agent-clip" id="agentClip" type="button"
                    title="Прикрепить файл" ${status.configured ? "" : "disabled"}>📎</button>
            <input type="file" id="agentFiles" multiple class="hidden">
            <textarea id="agentInput" rows="2" placeholder="Спросите что-нибудь… (Enter — отправить, Shift+Enter — новая строка)"></textarea>
            <button class="btn" id="agentSend" ${status.configured ? "" : "disabled"}>Отправить</button>
          </div>
          <div class="agent-hint muted">
            Текст из PDF, DOCX, XLSX, TXT, CSV читается всегда. Изображения и аудио —
            только если модель их поддерживает.
          </div>
        </div>
      </div>
    `;

    const holder = document.getElementById("agentMessages");
    const input = document.getElementById("agentInput");
    const fileInput = document.getElementById("agentFiles");
    const attachList = document.getElementById("agentAttachList");
    const sendBtn = document.getElementById("agentSend");
    const clipBtn = document.getElementById("agentClip");
    renderMessages(holder);

    function renderPending() {
      if (!pendingFiles.length) {
        attachList.innerHTML = "";
        attachList.classList.add("hidden");
        return;
      }
      attachList.classList.remove("hidden");
      attachList.innerHTML = attachChips(
        pendingFiles.map((f) => ({ name: f.name, size: f.size, kind: guessKind(f.name) })),
        true
      );
      attachList.querySelectorAll(".agent-chip-x").forEach((x) => {
        x.addEventListener("click", () => {
          pendingFiles.splice(Number(x.dataset.i), 1);
          renderPending();
        });
      });
    }

    function guessKind(name) {
      const ext = (name.split(".").pop() || "").toLowerCase();
      if (["png", "jpg", "jpeg", "webp", "gif"].includes(ext)) return "image";
      if (["mp3", "wav", "ogg", "m4a", "flac", "aac"].includes(ext)) return "audio";
      if (["pdf", "docx", "xlsx", "xlsm", "txt", "csv", "md"].includes(ext)) return "document";
      return "file";
    }

    function addFiles(list) {
      const maxMb = 10;
      Array.from(list || []).forEach((f) => {
        if (f.size > maxMb * 1024 * 1024) {
          U.toast(`«${f.name}» больше ${maxMb} МБ`, true);
          return;
        }
        const dupe = pendingFiles.some((p) => p.name === f.name && p.size === f.size);
        if (!dupe) pendingFiles.push(f);
      });
      renderPending();
      fileInput.value = "";
    }

    renderPending();

    document.getElementById("agentNew").addEventListener("click", () => {
      history = [];
      pendingFiles = [];
      renderPending();
      saveHistory();
      renderMessages(holder);
    });

    clipBtn.addEventListener("click", () => {
      if (!status.configured) { U.toast("ИИ не настроен", true); return; }
      fileInput.click();
    });
    fileInput.addEventListener("change", () => addFiles(fileInput.files));

    // Перетаскивание файлов на карточку
    const card = container.querySelector(".agent-card");
    ["dragover", "dragenter"].forEach((ev) =>
      card.addEventListener(ev, (e) => { e.preventDefault(); card.classList.add("agent-drop"); })
    );
    ["dragleave", "drop"].forEach((ev) =>
      card.addEventListener(ev, (e) => { e.preventDefault(); card.classList.remove("agent-drop"); })
    );
    card.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
        addFiles(e.dataTransfer.files);
      }
    });

    async function send() {
      if (sending) return;
      const text = input.value.trim();
      if (!text && !pendingFiles.length) return;
      if (!status.configured) { U.toast("ИИ не настроен", true); return; }

      sending = true;
      sendBtn.disabled = true;
      const filesToSend = pendingFiles.slice();

      const msgs = apiMessages();
      msgs.push({ role: "user", content: text });
      const payload = JSON.stringify({ messages: msgs.slice(-30) });

      input.value = "";
      pendingFiles = [];
      renderPending();

      holder.innerHTML += '<div class="agent-msg assistant" id="agentPending"><div class="agent-role">Агент</div><div class="agent-text">…</div></div>';
      holder.scrollTop = holder.scrollHeight;

      try {
        const fd = new FormData();
        fd.append("payload", payload);
        filesToSend.forEach((f) => fd.append("files", f, f.name));
        const r = await API.postForm("/api/ai/chat", fd);

        history.push({
          role: "user",
          content: text,
          attachments: (r.attachments && r.attachments.length)
            ? r.attachments
            : filesToSend.map((f) => ({ name: f.name, size: f.size, kind: guessKind(f.name) })),
          parts: Array.isArray(r.history_parts) ? r.history_parts : [],
        });
        history.push({ role: "assistant", content: r.answer || "" });
        saveHistory();
        renderMessages(holder);

        if (Array.isArray(r.warnings) && r.warnings.length) {
          U.toast(r.warnings[0], true);
        }
      } catch (e) {
        const pending = document.getElementById("agentPending");
        if (pending) pending.remove();
        U.toast(e.message || "Не удалось отправить", true);
      } finally {
        sending = false;
        sendBtn.disabled = !status.configured;
      }
    }

    sendBtn.addEventListener("click", send);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        send();
      }
    });
    input.addEventListener("paste", (e) => {
      const items = e.clipboardData && e.clipboardData.files;
      if (items && items.length) {
        e.preventDefault();
        addFiles(items);
      }
    });
  }

  return { render };
})();
