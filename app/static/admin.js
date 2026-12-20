(() => {
  const root = document.getElementById("adminRoot");
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  async function api(url, options) {
    const response = await fetch(url, Object.assign({ credentials: "same-origin" }, options || {}));
    let body = {};
    try { body = await response.json(); } catch (_) {}
    if (!response.ok) {
      const error = new Error(body.detail || "Ошибка запроса");
      error.status = response.status;
      throw error;
    }
    return body;
  }
  function status(id, message, good) {
    const node = document.getElementById(id);
    if (!node) return;
    node.textContent = message;
    node.className = "admin-status " + (good ? "ok" : "bad");
  }
  function formData(form) {
    return Object.fromEntries(new FormData(form).entries());
  }
  async function load() {
    try {
      const identity = await api("/api/v1/account/me");
      if (!identity.is_admin) { window.location.replace("/login"); return; }
      const data = await api("/api/v1/admin/integrations/status");
      const users = await api("/api/v1/admin/users");
      const activeUsers = users.items.filter((user) => user.is_active).length;
      root.innerHTML =
        '<div class="admin-grid">' +
          '<section class="admin-panel"><h2>Metrapi API</h2>' +
            '<p>Ключ хранится зашифрованным на сервере. В браузер он повторно не возвращается.</p>' +
            '<div class="admin-muted">' + (data.metrapi_configured ? "Ключ сохранён" : "Ключ ещё не добавлен") + '</div>' +
            '<form id="metrapiForm"><label class="admin-field">API-ключ<input name="api_key" type="password" maxlength="500" autocomplete="new-password" placeholder="' + (data.metrapi_configured ? "Уже сохранён — введите новый для замены" : "metrapi_…") + '" required></label>' +
            '<div class="admin-actions"><button class="btn" type="submit">Сохранить ключ</button><button class="btn ghost" type="button" id="testMetrapi"' + (!data.metrapi_configured ? " disabled" : "") + '>Проверить доступ</button>' +
            (data.metrapi_configured ? '<button class="btn text-btn" type="button" id="clearMetrapi">Удалить ключ</button>' : '') + '</div></form>' +
            '<div id="metrapiStatus" class="admin-status" aria-live="polite"></div></section>' +
          '<section class="admin-panel"><h2>Telegram и SOCKS5</h2>' +
            '<p>Один бот обслуживает два отдельных личных Telegram-чата. Прокси применяется только к Telegram Bot API.</p>' +
            '<div class="admin-muted">Бот: ' + (data.telegram_bot_configured ? '@' + esc(data.telegram_bot_username || "username не проверен") : "не настроен") +
            ' · SOCKS5: ' + (data.telegram_proxy.configured ? esc(data.telegram_proxy.host) + ":" + esc(data.telegram_proxy.port) : "не настроен") + '</div>' +
            '<form id="telegramForm">' +
            '<label class="admin-field">Telegram Bot Token<input name="bot_token" type="password" maxlength="500" autocomplete="new-password" placeholder="' + (data.telegram_bot_configured ? "Оставьте пустым, чтобы не менять" : "Токен от BotFather") + '"></label>' +
            '<label class="admin-field">SOCKS5 host<input name="proxy_host" maxlength="253" placeholder="' + esc(data.telegram_proxy.host || "proxy.example.com") + '"></label>' +
            '<label class="admin-field">SOCKS5 port<input name="proxy_port" type="number" min="1" max="65535" placeholder="' + esc(data.telegram_proxy.port || "1080") + '"></label>' +
            '<label class="admin-field">Логин прокси (если нужен)<input name="proxy_username" maxlength="200" autocomplete="off"></label>' +
            '<label class="admin-field">Пароль прокси<input name="proxy_password" type="password" maxlength="200" autocomplete="new-password"></label>' +
            '<div class="admin-actions"><button class="btn" type="submit">Сохранить Telegram</button><button class="btn ghost" type="button" id="testTelegram"' + (!data.telegram_bot_configured ? " disabled" : "") + '>Проверить бота и прокси</button>' +
            (data.telegram_bot_configured ? '<button class="btn text-btn" type="button" id="clearTelegramBot">Отключить бота</button>' : '') +
            (data.telegram_proxy.configured ? '<button class="btn text-btn" type="button" id="clearTelegramProxy">Отключить SOCKS5</button>' : '') + '</div></form>' +
            '<div id="telegramStatus" class="admin-status" aria-live="polite"></div></section>' +
        '</div>' +
        '<section class="admin-panel" style="margin-top:18px"><h2>Пользователи</h2><p>Лимит проекта — два активных аккаунта. У каждого отдельные поиски, уведомления и Telegram-привязка.</p>' +
          '<div id="userList" class="admin-list">' + renderUsers(users.items) + '</div>' +
          (activeUsers < 2 ? '<form id="createUserForm" class="admin-grid" style="margin-top:16px">' +
            '<label class="admin-field">Имя<input name="display_name" maxlength="100" required></label>' +
            '<label class="admin-field">E-mail<input name="email" type="email" maxlength="320" required></label>' +
            '<label class="admin-field">Пароль (не менее 10 символов)<input name="password" type="password" minlength="10" maxlength="200" required></label>' +
            '<div class="admin-actions" style="align-self:end"><button class="btn" type="submit">Создать аккаунт</button></div></form>' : '<p class="admin-muted">Оба активных пользовательских места заняты. Для замены отключите старый аккаунт.</p>') +
          '<div id="usersStatus" class="admin-status" aria-live="polite"></div></section>' +
        '<section class="admin-panel" style="margin-top:18px"><h2>Синхронизация</h2>' +
          '<div class="admin-grid">' +
            '<div><b>' + (data.worker.feed_ready ? "Ленты подключены" : "Подключение лент") + '</b><p class="admin-muted">Географических потоков готово: ' + data.worker.feed_scopes_ready + ' из ' + data.worker.feed_scopes + '.</p><p class="admin-muted">Начальная выборка завершена у ' + data.worker.initial_searches_ready + ' из ' + data.worker.active_searches + ' поисков.</p>' +
            ((data.worker.failed_searches || data.worker.failed_feed_scopes) ? '<p class="admin-status bad">Ошибок фильтров: поиски — ' + data.worker.failed_searches + ', географические ленты — ' + data.worker.failed_feed_scopes + '. Исправьте зону или фильтры и сохраните поиск заново.</p>' : '') + '</div>' +
            '<div><b>Последний цикл</b><p class="admin-muted">' + esc(data.worker.last_worker_at ? new Date(data.worker.last_worker_at).toLocaleString("ru-RU") : "Ещё не запускался") + '</p></div>' +
          '</div>' +
          (data.worker.last_error ? '<div class="admin-status bad">' + esc(data.worker.last_error) + '</div>' : '<div class="admin-status ok">Ошибок синхронизации сейчас нет.</div>') +
          '<p class="admin-muted">Worker запускается отдельной службой на VDS. Ключ Metrapi используется централизованно, лимит запросов общий для всех пользователей.</p></section>' +
        '<div class="admin-actions"><a class="btn ghost" href="/">Открыть каталог</a><a class="btn ghost" href="/dashboard">Личный кабинет</a></div>';

      const metrapiForm = document.getElementById("metrapiForm");
      metrapiForm.onsubmit = async (event) => {
        event.preventDefault();
        const field = metrapiForm.elements.namedItem("api_key");
        const apiKey = field.value.trim();
        field.value = "";
        try {
          await api("/api/v1/admin/integrations/metrapi", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ api_key: apiKey })
          });
          status("metrapiStatus", "Ключ зашифрован и сохранён. Теперь нажмите «Проверить доступ».", true);
          document.getElementById("testMetrapi").disabled = false;
        } catch (error) { status("metrapiStatus", error.message, false); }
      };
      document.getElementById("testMetrapi").onclick = async () => {
        status("metrapiStatus", "Проверяем доступ…", true);
        try {
          const result = await api("/api/v1/admin/integrations/metrapi/test", { method: "POST" });
          status("metrapiStatus", "Подключено. Проверочный ответ получен. Объявлений в тестовой странице: " + result.sample_count + (result.reported_count != null ? " · всего в выборке: " + result.reported_count : ""), true);
        } catch (error) { status("metrapiStatus", error.message, false); }
      };
      const clearMetrapi = document.getElementById("clearMetrapi");
      if (clearMetrapi) clearMetrapi.onclick = async () => {
        if (!window.confirm("Удалить сохранённый ключ Metrapi? Синхронизация остановится.")) return;
        try { await api("/api/v1/admin/integrations/metrapi", { method: "DELETE" }); await load(); }
        catch (error) { status("metrapiStatus", error.message, false); }
      };

      document.getElementById("telegramForm").onsubmit = async (event) => {
        event.preventDefault();
        const values = formData(event.target);
        if (!values.bot_token) delete values.bot_token;
        if (!values.proxy_host) { delete values.proxy_host; delete values.proxy_port; }
        if (!values.proxy_username) { delete values.proxy_username; delete values.proxy_password; }
        if (values.proxy_port) values.proxy_port = Number(values.proxy_port);
        try {
          await api("/api/v1/admin/integrations/telegram", {
            method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values)
          });
          status("telegramStatus", "Настройки Telegram сохранены. Проверьте соединение кнопкой ниже.", true);
          document.getElementById("testTelegram").disabled = false;
          event.target.reset();
        } catch (error) { status("telegramStatus", error.message, false); }
      };
      const clearBot = document.getElementById("clearTelegramBot");
      if (clearBot) clearBot.onclick = async () => {
        if (!window.confirm("Отключить Telegram-бота? Все пользователи должны будут подключить Telegram заново после настройки нового бота.")) return;
        try {
          await api("/api/v1/admin/integrations/telegram", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ clear_bot_token: true })
          });
          await load();
        } catch (error) { status("telegramStatus", error.message, false); }
      };
      const clearProxy = document.getElementById("clearTelegramProxy");
      if (clearProxy) clearProxy.onclick = async () => {
        if (!window.confirm("Отключить SOCKS5? Telegram будет использовать прямое соединение с VDS.")) return;
        try {
          await api("/api/v1/admin/integrations/telegram", {
            method: "PUT", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ clear_proxy: true })
          });
          await load();
        } catch (error) { status("telegramStatus", error.message, false); }
      };
      document.getElementById("testTelegram").onclick = async () => {
        status("telegramStatus", "Проверяем Bot API через указанный прокси…", true);
        try {
          const result = await api("/api/v1/admin/integrations/telegram/test", { method: "POST" });
          status("telegramStatus", "Telegram доступен: @" + result.bot_username + (result.proxy_enabled ? " · SOCKS5 работает" : " · прямое подключение"), true);
          await load();
        } catch (error) { status("telegramStatus", error.message, false); }
      };

      const createUserForm = document.getElementById("createUserForm");
      if (createUserForm) createUserForm.onsubmit = async (event) => {
        event.preventDefault();
        try {
          await api("/api/v1/admin/users", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(formData(event.target))
          });
          status("usersStatus", "Аккаунт создан.", true);
          await load();
        } catch (error) { status("usersStatus", error.message, false); }
      };
      document.querySelectorAll(".toggle-user").forEach((button) => {
        button.onclick = async () => {
          try {
            if (button.dataset.action === "delete") {
              if (!window.confirm("Удалить пользователя вместе с его сохранёнными поисками и Telegram-привязкой?")) return;
              await api("/api/v1/admin/users/" + encodeURIComponent(button.dataset.id), { method: "DELETE" });
            } else {
              await api("/api/v1/admin/users/" + encodeURIComponent(button.dataset.id), {
                method: "PATCH", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ is_active: button.dataset.active !== "true" })
              });
            }
            await load();
          } catch (error) { status("usersStatus", error.message, false); }
        };
      });
    } catch (error) {
      if (error.status === 401) { window.location.href = "/admin/login"; return; }
      root.innerHTML = '<section class="admin-panel"><h2>Нет доступа</h2><p>' + esc(error.message) + '</p><a href="/dashboard">Вернуться в личный кабинет</a></section>';
    }
  }

  function renderUsers(items) {
    return (items || []).map((user) =>
      '<div class="admin-user"><div><b>' + esc(user.display_name) + '</b><div class="admin-muted">' +
      esc(user.email) + ' · ' + (user.is_admin ? "Администратор" : "Пользователь") + ' · ' +
      (user.is_active ? "Активен" : "Отключён") + '</div></div>' +
      (!user.is_admin ? '<div class="admin-actions"><button class="btn ghost toggle-user" data-id="' + esc(user.id) + '" data-active="' + String(user.is_active) + '">' +
      (user.is_active ? "Отключить" : "Включить") + '</button><button class="btn text-btn toggle-user" data-action="delete" data-id="' + esc(user.id) + '">Удалить</button></div>' : '') + '</div>'
    ).join("");
  }

  load();
})();
