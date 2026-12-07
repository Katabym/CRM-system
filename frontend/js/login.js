// Логика страницы авторизации/регистрации
(function () {
  // если уже авторизован — на панель
  if (API.token() && currentUser()) { location.href = "/"; return; }

  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const switchBtn = document.getElementById("switchBtn");
  const switchText = document.getElementById("switchText");
  const authTitle = document.getElementById("authTitle");
  const authSub = document.getElementById("authSub");
  const errBox = document.getElementById("errBox");
  const infoBox = document.getElementById("infoBox");

  let mode = "login";
  function showError(msg) { errBox.textContent = msg; errBox.style.display = "block"; infoBox.style.display = "none"; }
  function showInfo(msg) { infoBox.textContent = msg; infoBox.style.display = "block"; errBox.style.display = "none"; }
  function clearBoxes() { errBox.style.display = "none"; infoBox.style.display = "none"; }

  function setMode(m) {
    mode = m;
    clearBoxes();
    if (m === "login") {
      loginForm.classList.remove("hidden");
      registerForm.classList.add("hidden");
      authTitle.textContent = "Вход в CRM";
      authSub.textContent = "Система учёта и контроля задач";
      switchText.textContent = "Нет аккаунта?";
      switchBtn.textContent = "Регистрация";
    } else {
      loginForm.classList.add("hidden");
      registerForm.classList.remove("hidden");
      authTitle.textContent = "Регистрация";
      authSub.textContent = "Заполните данные — их подтвердит руководитель";
      switchText.textContent = "Уже есть аккаунт?";
      switchBtn.textContent = "Войти";
    }
  }
  switchBtn.addEventListener("click", () => setMode(mode === "login" ? "register" : "login"));

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearBoxes();
    try {
      const data = await API.post("/api/auth/login", {
        email: document.getElementById("loginEmail").value.trim(),
        password: document.getElementById("loginPassword").value,
      });
      API.setToken(data.access_token);
      setCurrentUser(data.user);
      location.href = "/";
    } catch (err) {
      showError(err.message);
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearBoxes();
    const body = {
      full_name: document.getElementById("regName").value.trim(),
      position: document.getElementById("regPosition").value.trim(),
      birth_date: document.getElementById("regBirth").value || null,
      email: document.getElementById("regEmail").value.trim(),
      phone: document.getElementById("regPhone").value.trim() || null,
      password: document.getElementById("regPassword").value,
    };
    try {
      await API.post("/api/auth/register", body);
      registerForm.reset();
      setMode("login");
      showInfo("Регистрация отправлена. Вход будет доступен после подтверждения руководителем.");
    } catch (err) {
      showError(err.message);
    }
  });
})();
