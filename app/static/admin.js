(() => {
  const root = document.getElementById("adminRoot");
  const number = (value) => new Intl.NumberFormat("ru-RU").format(Number(value || 0));
  const bytes = (value) => {
    let size = Math.max(0, Number(value || 0));
    if (size < 1024) return number(size) + " Б";
    const units = ["КБ", "МБ", "ГБ", "ТБ"];
    let unit = -1;
    do { size /= 1024; unit += 1; } while (size >= 1024 && unit < units.length - 1);
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(size) + " " + units[unit];
  };
  const money = (value, currency) => value == null ? "—" : new Intl.NumberFormat("ru-RU", {
    maximumFractionDigits: 0
  }).format(Number(value)) + " " + (currency === "RUB" ? "₽" : (currency || ""));
  const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  const dateTime = (value) => {
    if (!value) return "—";
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? "—" : new Intl.DateTimeFormat("ru-RU", {
      day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
      timeZone: "Europe/Berlin"
    }).format(parsed);
  };
  const safeUrl = (value) => {
    try {
      const url = new URL(value);
      return ["http:", "https:"].includes(url.protocol) ? url.href : "";
    } catch (_) { return ""; }
  };
  async function api(url, options) {
    const response = await fetch(url, Object.assign({
      credentials: "same-origin",
      headers: { "Accept": "application/json" }
    }, options || {}));
    let body = {};
    try { body = await response.json(); } catch (_) {}
    if (!response.ok) {
      const error = new Error(body.detail || "Не удалось выполнить запрос.");
      error.status = response.status;
      throw error;
    }
    return body;
  }
  function status(id, message, good) {
    const node = document.getElementById(id);
    if (!node) return;
    node.textContent = message;
    node.className = "cr-status-line " + (good ? "ok" : "bad");
  }
  function formData(form) {
    return Object.fromEntries(new FormData(form).entries());
  }
  function renderSourceBars(items) {
    const rows = items || [];
    const max = Math.max(1, ...rows.map((item) => Number(item.count || 0)));
    if (!rows.length) return '<div class="cr-empty">Источники пока не передали объявления.</div>';
    return rows.map((item) => '<div class="cr-source-row"><div class="cr-source-name">' +
      esc(item.source) + '</div><div class="cr-bar"><span style="width:' +
      Math.max(2, Math.round(Number(item.count || 0) / max * 100)) + '%"></span></div><div class="cr-source-count">' +
      number(item.count) + '</div></div>').join("");
  }
  function renderTypes(items) {
    const labels = { apartment: "Квартиры", house: "Дома", land: "Земельные участки", commercial: "Коммерция" };
    const rows = items || [];
    if (!rows.length) return '<div class="cr-empty">Пока нет данных по типам недвижимости.</div>';
    return rows.map((item) => '<div class="cr-health-row"><div><div class="cr-health-name">' +
      esc(labels[item.type] || item.type) + '</div><div class="cr-health-detail">Уникальные объекты</div></div><strong class="cr-price">' +
      number(item.count) + '</strong></div>').join("");
  }
  function renderRecent(items) {
    const rows = items || [];
    if (!rows.length) return '<div class="cr-empty">Объявлений пока нет. После подключения Metrapi здесь появятся первые поступления.</div>';
    return '<div class="cr-table-wrap"><table class="cr-table"><thead><tr><th>Объявление</th><th>Источник</th><th>Локация</th><th>Цена</th><th>Добавлено</th></tr></thead><tbody>' +
      rows.map((item) => {
        const url = safeUrl(item.source_url);
        const title = esc(item.title || "Без заголовка");
        const titleHtml = url
          ? '<a class="cr-table-title" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + title + '</a>'
          : '<div class="cr-table-title">' + title + '</div>';
        return '<tr><td>' + titleHtml + '<div class="cr-table-sub">' +
          esc(item.property_type || "Недвижимость") + ' · ' + esc(item.status || "unknown") + '</div></td>' +
          '<td><span class="cr-source-tag">' + esc(item.source) + '</span></td>' +
          '<td>' + esc([item.city, item.district].filter(Boolean).join(" · ") || "—") + '</td>' +
          '<td class="cr-price">' + money(item.price, item.currency) + '</td>' +
          '<td>' + dateTime(item.first_seen_at) + '</td></tr>';
      }).join("") + '</tbody></table></div>';
  }
  function renderUsers(items, activeCount) {
    const rows = items || [];
    if (!rows.length) return '<div class="cr-empty">Пользователей пока нет.</div>';
    return rows.map((user) => {
      const initial = esc((user.display_name || user.email || "U").slice(0, 1).toUpperCase());
      const role = user.is_admin ? "Администратор" : "Пользователь";
      const actions = user.is_admin ? '<span class="cr-status">Основной доступ</span>' :
        '<div class="cr-user-actions"><button class="cr-btn secondary small toggle-user" data-id="' + esc(user.id) +
        '" data-active="' + String(user.is_active) + '">' + (user.is_active ? "Отключить" : "Активировать") +
        '</button><button class="cr-btn danger small toggle-user" data-action="delete" data-id="' + esc(user.id) + '">Удалить</button></div>';
      return '<div class="cr-user-row"><div class="cr-user-avatar">' + initial + '</div><div class="cr-user-main">' +
        '<div class="cr-user-title">' + esc(user.display_name) + '</div><div class="cr-user-email">' +
        esc(user.email) + ' · ' + role + '</div></div><div class="cr-status ' +
        (user.is_active ? "" : "bad") + '">' + (user.is_active ? "Активен" : "Отключён") +
        '</div>' + actions + '</div>';
    }).join("");
  }
  function renderDashboard(data, users) {
    const overview = data.overview || {};
    const worker = data.worker || {};
    const storage = data.storage || {};
    const activeCount = (users.items || []).filter((user) => user.is_active).length;
    const typeLabels = { apartment: "квартиры", house: "дома", land: "земля", commercial: "коммерция" };
    const types = (overview.property_types || []).map((item) =>
      number(item.count) + " " + (typeLabels[item.type] || item.type)
    ).join(" · ") || "Данных пока нет";
    const workerOk = Boolean(worker.last_worker_at && !worker.last_error &&
      worker.failed_feed_scopes === 0 && worker.failed_searches === 0);
    const metrics = [
      { label: "Объявлений в базе", value: number(overview.total_listings), note: number(overview.active_listings) + " активных / в резерве", icon: "▤" },
      { label: "Новые сегодня", value: number(overview.new_listings_today), note: "Впервые попали в базу сегодня", icon: "↗" },
      { label: "Пользователи", value: number(overview.total_users), note: number(overview.active_users) + " активных · +" + number(overview.new_users_today) + " сегодня", icon: "♙" },
      { label: "Уникальные объекты", value: number(overview.total_properties), note: number(overview.total_sellers) + " профилей продавцов", icon: "⌂" }
    ];
    root.innerHTML =
      '<section class="cr-hero" id="overview"><div class="cr-hero-tag">PROPERTY INTELLIGENCE · OPERATIONS</div>' +
        '<h1>Добро пожаловать в Cobalt Realty</h1><p>Единый центр управления рынком недвижимости, поступлениями с площадок, пользователями и интеграциями.</p>' +
        '<div class="cr-hero-foot"><span class="cr-hero-line"></span><span>ПАНЕЛЬ СОБСТВЕННИКА</span><span>·</span><span>Обновлено ' + dateTime(new Date().toISOString()) + '</span></div></section>' +
      '<section class="cr-section"><div class="cr-section-head"><div><div class="cr-section-kicker">КЛЮЧЕВЫЕ ПОКАЗАТЕЛИ</div><h2 class="cr-section-title">Состояние платформы</h2></div><div class="cr-section-note">Часовой пояс: Europe / Berlin</div></div>' +
        '<div class="cr-kpis">' + metrics.map((item) => '<article class="cr-kpi"><div class="cr-kpi-top"><span>' + item.label +
        '</span><span class="cr-kpi-icon">' + item.icon + '</span></div><div class="cr-kpi-value">' + item.value +
        '</div><div class="cr-kpi-foot">' + item.note + '</div></article>').join("") + '</div></section>' +
      '<section class="cr-section"><div class="cr-section-head"><div><div class="cr-section-kicker">LIVE MONITORING</div><h2 class="cr-section-title">Источники и работоспособность</h2></div></div>' +
        '<div class="cr-overview-grid"><article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Объявления по площадкам</div><div class="cr-card-sub">Полный объём сохранённых объявлений</div></div><span class="cr-pill">' + number(overview.total_listings) + ' всего</span></div><div class="cr-card-body">' +
        renderSourceBars(overview.source_breakdown) + '<div style="border-top:1px solid var(--line2);margin-top:16px;padding-top:13px"><div class="cr-section-kicker" style="margin-bottom:7px">НОВЫЕ СЕГОДНЯ</div>' +
        renderSourceBars(overview.source_new_today) + '</div></div></article>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Состояние систем</div><div class="cr-card-sub">Подключения и фоновые процессы</div></div><span class="cr-status ' + (workerOk ? "" : "bad") + '">' + (workerOk ? "Стабильно" : "Проверить") + '</span></div><div class="cr-card-body"><div class="cr-health-list">' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Metrapi API</div><div class="cr-health-detail">Ключ интеграции</div></div><span class="cr-status ' + (data.metrapi_configured ? "" : "bad") + '">' + (data.metrapi_configured ? "Подключён" : "Не настроен") + '</span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Telegram Bot</div><div class="cr-health-detail">' + esc(data.telegram_bot_username ? "@" + data.telegram_bot_username : "Уведомления") + '</div></div><span class="cr-status ' + (data.telegram_bot_configured ? "" : "bad") + '">' + (data.telegram_bot_configured ? "Подключён" : "Не настроен") + '</span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Фоновая синхронизация</div><div class="cr-health-detail">Последний проход: ' + dateTime(worker.last_worker_at) + '</div></div><span class="cr-status ' + (workerOk ? "" : "bad") + '">' + (workerOk ? "Работает" : "Проверить") + '</span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Ленты Metrapi</div><div class="cr-health-detail">' + number(worker.feed_scopes_ready) + " из " + number(worker.feed_scopes) + ' готовы</div></div><span class="cr-status ' + (worker.failed_feed_scopes ? "bad" : "") + '">' + (worker.failed_feed_scopes ? number(worker.failed_feed_scopes) + " ошибок" : "OK") + '</span></div>' +
        '</div>' + (worker.last_error ? '<div class="cr-status-line bad">' + esc(worker.last_error) + '</div>' : '') + '</div></article></div></section>' +
      '<section class="cr-section" id="catalog"><div class="cr-section-head"><div><div class="cr-section-kicker">INVENTORY DATABASE</div><h2 class="cr-section-title">Последние поступления</h2></div><div class="cr-section-note">' + types + '</div></div>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Свежие объявления</div><div class="cr-card-sub">Сортировка по моменту первого появления в базе</div></div><span class="cr-pill">12 последних записей</span></div>' +
        renderRecent(overview.recent_listings) + '</article>' +
        '<div class="cr-overview-grid" style="margin-top:14px"><article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Структура каталога</div><div class="cr-card-sub">Уникальные объекты после объединения дублей</div></div></div><div class="cr-card-body">' +
        renderTypes(overview.property_types) + '</div></article>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Показатели базы</div><div class="cr-card-sub">Основные сущности и сервисы</div></div></div><div class="cr-card-body"><div class="cr-health-list">' +
        '<div class="cr-health-row"><span class="cr-health-name">Сохранённые поиски</span><strong class="cr-price">' + number(overview.saved_searches) + '</strong></div>' +
        '<div class="cr-health-row"><span class="cr-health-name">Продавцы</span><strong class="cr-price">' + number(overview.total_sellers) + '</strong></div>' +
        '<div class="cr-health-row"><span class="cr-health-name">Telegram-подписки</span><strong class="cr-price">' + number(overview.telegram_users) + '</strong></div>' +
        '<div class="cr-health-row"><span class="cr-health-name">Активные API-ключи</span><strong class="cr-price">' + number(overview.active_api_keys) + '</strong></div>' +
        '</div></div></article></div></section>' +
      '<section class="cr-section" id="storage"><div class="cr-section-head"><div><div class="cr-section-kicker">DISK & DATABASE USAGE</div><h2 class="cr-section-title">Использование хранилища</h2></div><div class="cr-section-note">Живые показатели VDS</div></div>' +
        '<div class="cr-kpis">' +
        '<article class="cr-kpi"><div class="cr-kpi-top"><span>База PostgreSQL</span><span class="cr-kpi-icon">▤</span></div><div class="cr-kpi-value">' + bytes(storage.database && storage.database.bytes) + '</div><div class="cr-kpi-foot">' + esc(storage.database && storage.database.engine || "База данных") + ' · индексы включены</div></article>' +
        '<article class="cr-kpi"><div class="cr-kpi-top"><span>Фотокэш WebP</span><span class="cr-kpi-icon">▧</span></div><div class="cr-kpi-value">' + bytes(storage.image_cache && storage.image_cache.bytes) + '</div><div class="cr-kpi-foot">' + number(storage.image_cache && storage.image_cache.files) + ' файлов из лимита ' + bytes(storage.image_cache && storage.image_cache.max_bytes) + '</div></article>' +
        '<article class="cr-kpi"><div class="cr-kpi-top"><span>Свободно на диске</span><span class="cr-kpi-icon">▣</span></div><div class="cr-kpi-value">' + bytes(storage.disk && storage.disk.free_bytes) + '</div><div class="cr-kpi-foot">Занято ' + number(storage.disk && storage.disk.used_percent) + '% из ' + bytes(storage.disk && storage.disk.total_bytes) + '</div></article>' +
        '<article class="cr-kpi"><div class="cr-kpi-top"><span>Ссылки на фото</span><span class="cr-kpi-icon">↗</span></div><div class="cr-kpi-value">' + number(storage.photo_links && storage.photo_links.count) + '</div><div class="cr-kpi-foot">' + number(storage.photo_links && storage.photo_links.listings_with_photos) + ' объявлений · в БД только URL</div></article>' +
        '</div>' +
        '<div class="cr-overview-grid" style="margin-top:14px"><article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Файловый кэш изображений</div><div class="cr-card-sub">Сжатые WebP · оригиналы остаются у исходных площадок</div></div><span class="cr-pill">' + number(storage.image_cache && storage.image_cache.ttl_seconds ? Math.round(storage.image_cache.ttl_seconds / 86400) : 7) + ' дней хранения</span></div><div class="cr-card-body"><div class="cr-health-list">' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Лимит папки</div><div class="cr-health-detail">' + bytes(storage.image_cache && storage.image_cache.max_bytes) + '</div></div><strong class="cr-price">' + (storage.image_cache && storage.image_cache.max_bytes ? Math.min(100, Math.round(Number(storage.image_cache.bytes || 0) / Number(storage.image_cache.max_bytes) * 100)) : 0) + '%</strong></div>' +
        '<div class="cr-bar"><span style="width:' + (storage.image_cache && storage.image_cache.max_bytes ? Math.min(100, Math.round(Number(storage.image_cache.bytes || 0) / Number(storage.image_cache.max_bytes) * 100)) : 0) + '%"></span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Таблица source_listings</div><div class="cr-health-detail">Вместе с индексами</div></div><strong class="cr-price">' + bytes(storage.database && storage.database.source_listings_bytes) + '</strong></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Формат выдачи</div><div class="cr-health-detail">До 1600 px, WebP, quality 78</div></div><span class="cr-status">Оптимизация включена</span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Оригиналы</div><div class="cr-health-detail">Не копируются на сервер и не загружаются в БД</div></div><span class="cr-status">Только ссылка</span></div>' +
        '</div><div class="cr-card-sub" style="margin-top:13px">Папка: ' + esc(storage.image_cache && storage.image_cache.directory || "/var/lib/cobalt-realty/photo-cache") + '</div></div></article>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Диск сервера</div><div class="cr-card-sub">Файловая система VDS</div></div><span class="cr-pill">' + number(storage.disk && storage.disk.used_percent) + '% занято</span></div><div class="cr-card-body"><div class="cr-health-list">' +
        '<div class="cr-health-row"><span class="cr-health-name">Объём</span><strong class="cr-price">' + bytes(storage.disk && storage.disk.total_bytes) + '</strong></div>' +
        '<div class="cr-health-row"><span class="cr-health-name">Использовано</span><strong class="cr-price">' + bytes(storage.disk && storage.disk.used_bytes) + '</strong></div>' +
        '<div class="cr-health-row"><span class="cr-health-name">Свободно</span><strong class="cr-price">' + bytes(storage.disk && storage.disk.free_bytes) + '</strong></div>' +
        '</div><div class="cr-card-sub" style="margin-top:13px">Путь измерения: ' + esc(storage.disk && storage.disk.mount_path || "/") + '</div></div></article></div></section>' +
       '<section class="cr-section" id="users"><div class="cr-section-head"><div><div class="cr-section-kicker">ACCESS MANAGEMENT</div><h2 class="cr-section-title">Пользователи и доступ</h2></div><div class="cr-section-note">' + number(activeCount) + ' активных аккаунта</div></div>' +
        '<div class="cr-users-grid"><article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Учётные записи</div><div class="cr-card-sub">Отдельные роли и права доступа</div></div><span class="cr-pill">' + number(overview.admin_users) + ' администратор(а)</span></div><div class="cr-card-body">' +
        renderUsers(users.items, activeCount) + '</div></article>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Создать пользователя</div><div class="cr-card-sub">Обычный аккаунт без прав администратора</div></div></div><div class="cr-card-body">' +
        (activeCount < 2 ? '<form id="createUserForm"><label class="cr-field">ИМЯ<input name="display_name" maxlength="100" placeholder="Имя пользователя" required></label><label class="cr-field">EMAIL<input name="email" type="email" maxlength="320" placeholder="user@example.com" required></label><label class="cr-field">ПАРОЛЬ<input name="password" type="password" minlength="10" maxlength="200" placeholder="Не менее 10 символов" required></label><button class="cr-btn" type="submit">＋ Создать пользователя</button></form>' :
        '<div class="cr-empty">Достигнут лимит в два активных аккаунта. Отключите существующего пользователя для замены.</div>') +
        '<div id="usersStatus" class="cr-status-line"></div></div></article></div></section>' +
      '<section class="cr-section" id="integrations"><div class="cr-section-head"><div><div class="cr-section-kicker">CONNECTIVITY & AUTOMATION</div><h2 class="cr-section-title">Интеграции и настройки</h2></div></div>' +
        '<div class="cr-settings-grid"><article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Metrapi API</div><div class="cr-card-sub">Источник объявлений и изменений рынка</div></div><span class="cr-status ' + (data.metrapi_configured ? "" : "bad") + '">' + (data.metrapi_configured ? "Настроен" : "Не настроен") + '</span></div><div class="cr-card-body"><p class="cr-card-sub">Ключ хранится на сервере в зашифрованном виде и никогда не возвращается в браузер.</p><form id="metrapiForm"><label class="cr-field">API-КЛЮЧ<input name="api_key" type="password" maxlength="500" autocomplete="new-password" placeholder="' + (data.metrapi_configured ? "Сохранён — введите новый для замены" : "Вставьте ключ Metrapi") + '" required></label><div class="cr-actions"><button class="cr-btn" type="submit">Сохранить ключ</button><button class="cr-btn secondary" type="button" id="testMetrapi"' + (!data.metrapi_configured ? " disabled" : "") + '>Проверить соединение</button>' + (data.metrapi_configured ? '<button class="cr-btn danger" type="button" id="clearMetrapi">Удалить ключ</button>' : '') + '</div></form><div id="metrapiStatus" class="cr-status-line"></div></div></article>' +
        '<article class="cr-card"><div class="cr-card-head"><div><div class="cr-card-title">Telegram и SOCKS5</div><div class="cr-card-sub">Бот и прокси для уведомлений</div></div><span class="cr-status ' + (data.telegram_bot_configured ? "" : "bad") + '">' + (data.telegram_bot_configured ? "Настроен" : "Не настроен") + '</span></div><div class="cr-card-body"><p class="cr-card-sub">Бот: ' + esc(data.telegram_bot_username ? "@" + data.telegram_bot_username : "не подключён") + ' · SOCKS5: ' + (data.telegram_proxy.configured ? esc(data.telegram_proxy.host) + ":" + esc(data.telegram_proxy.port) : "не настроен") + '</p><form id="telegramForm"><label class="cr-field">BOT TOKEN<input name="bot_token" type="password" maxlength="500" autocomplete="new-password" placeholder="' + (data.telegram_bot_configured ? "Оставьте пустым, чтобы не менять" : "Токен от BotFather") + '"></label><label class="cr-field">SOCKS5 HOST<input name="proxy_host" maxlength="253" placeholder="' + esc(data.telegram_proxy.host || "proxy.example.com") + '"></label><label class="cr-field">SOCKS5 PORT<input name="proxy_port" type="number" min="1" max="65535" placeholder="' + esc(data.telegram_proxy.port || "1080") + '"></label><label class="cr-field">ЛОГИН ПРОКСИ<input name="proxy_username" maxlength="200" autocomplete="off"></label><label class="cr-field">ПАРОЛЬ ПРОКСИ<input name="proxy_password" type="password" maxlength="200" autocomplete="new-password"></label><div class="cr-actions"><button class="cr-btn" type="submit">Сохранить настройки</button><button class="cr-btn secondary" type="button" id="testTelegram"' + (!data.telegram_bot_configured ? " disabled" : "") + '>Проверить бота</button>' + (data.telegram_bot_configured ? '<button class="cr-btn danger" type="button" id="clearTelegramBot">Отключить бота</button>' : '') + (data.telegram_proxy.configured ? '<button class="cr-btn danger" type="button" id="clearTelegramProxy">Отключить SOCKS5</button>' : '') + '</div></form><div id="telegramStatus" class="cr-status-line"></div></div></article></div></section>' +
      '<section class="cr-section" id="system"><div class="cr-section-head"><div><div class="cr-section-kicker">PLATFORM OPERATIONS</div><h2 class="cr-section-title">Система и диагностика</h2></div></div><article class="cr-card"><div class="cr-card-body"><div class="cr-health-list">' +
        '<div class="cr-health-row"><div><div class="cr-health-name">API и база PostgreSQL</div><div class="cr-health-detail">Проверка соединения возвращает ready / database ok</div></div><span class="cr-status">Подключено</span></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Географические ленты</div><div class="cr-health-detail">' + number(worker.feed_scopes_ready) + ' готово из ' + number(worker.feed_scopes) + '</div></div><strong class="cr-price">' + number(worker.failed_feed_scopes) + ' ошибок</strong></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Начальная выборка поисков</div><div class="cr-health-detail">' + number(worker.initial_searches_ready) + ' из ' + number(worker.active_searches) + '</div></div><strong class="cr-price">' + number(worker.failed_searches) + ' ошибок</strong></div>' +
        '<div class="cr-health-row"><div><div class="cr-health-name">Последний цикл worker</div><div class="cr-health-detail">' + dateTime(worker.last_worker_at) + '</div></div><span class="cr-status ' + (workerOk ? "" : "bad") + '">' + (workerOk ? "OK" : "Проверить") + '</span></div>' +
        '</div>' + (worker.last_error ? '<div class="cr-status-line bad">Последняя ошибка: ' + esc(worker.last_error) + '</div>' : '<div class="cr-status-line ok">Последняя ошибка не зарегистрирована.</div>') +
        '<p class="cr-card-sub">Синхронизация выполняется отдельной службой на VDS. Запросы Metrapi ограничиваются общим лимитом API-ключа.</p></div></article></section>' +
      '<footer class="cr-footer"><span>COBALT REALTY · PRIVATE CONTROL ROOM</span><span>Все показатели обновляются по запросу · Europe / Berlin</span></footer>';

    const sidebarName = document.getElementById("sidebarAdminName");
    const avatar = document.getElementById("sidebarAvatar");
    if (sidebarName) sidebarName.textContent = identityName(users.items);
    if (avatar) avatar.textContent = identityName(users.items).slice(0, 1).toUpperCase();
    const server = document.getElementById("sidebarServerStatus");
    if (server) server.textContent = workerOk ? "ВСЕ СИСТЕМЫ В НОРМЕ" : "ТРЕБУЕТСЯ ПРОВЕРКА";
    const today = document.getElementById("todayLabel");
    if (today) today.textContent = new Intl.DateTimeFormat("ru-RU", {
      weekday: "short", day: "numeric", month: "short", timeZone: "Europe/Berlin"
    }).format(new Date());
    bindForms(data, users);
  }
  function identityName(users) {
    const admin = (users || []).find((user) => user.is_admin);
    return admin ? admin.display_name : "Администратор";
  }
  function bindForms(data, users) {
    const metrapiForm = document.getElementById("metrapiForm");
    if (metrapiForm) metrapiForm.onsubmit = async (event) => {
      event.preventDefault();
      const field = metrapiForm.elements.namedItem("api_key");
      const apiKey = field.value.trim();
      field.value = "";
      try {
        await api("/api/v1/admin/integrations/metrapi", {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ api_key: apiKey })
        });
        status("metrapiStatus", "Ключ зашифрован и сохранён. Проверьте соединение.", true);
        const test = document.getElementById("testMetrapi");
        if (test) test.disabled = false;
      } catch (error) { status("metrapiStatus", error.message, false); }
    };
    const testMetrapi = document.getElementById("testMetrapi");
    if (testMetrapi) testMetrapi.onclick = async () => {
      status("metrapiStatus", "Проверяем соединение с Metrapi…", true);
      try {
        const result = await api("/api/v1/admin/integrations/metrapi/test", { method: "POST" });
        status("metrapiStatus", "Соединение подтверждено. Получено объявлений в тестовом ответе: " + number(result.sample_count), true);
      } catch (error) { status("metrapiStatus", error.message, false); }
    };
    const clearMetrapi = document.getElementById("clearMetrapi");
    if (clearMetrapi) clearMetrapi.onclick = async () => {
      if (!window.confirm("Удалить сохранённый ключ Metrapi? Синхронизация объявлений остановится.")) return;
      try { await api("/api/v1/admin/integrations/metrapi", { method: "DELETE" }); await load(); }
      catch (error) { status("metrapiStatus", error.message, false); }
    };
    const telegramForm = document.getElementById("telegramForm");
    if (telegramForm) telegramForm.onsubmit = async (event) => {
      event.preventDefault();
      const values = formData(telegramForm);
      if (!values.bot_token) delete values.bot_token;
      if (!values.proxy_host) { delete values.proxy_host; delete values.proxy_port; }
      if (!values.proxy_username) { delete values.proxy_username; delete values.proxy_password; }
      if (values.proxy_port) values.proxy_port = Number(values.proxy_port);
      try {
        await api("/api/v1/admin/integrations/telegram", {
          method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values)
        });
        status("telegramStatus", "Настройки Telegram сохранены.", true);
        telegramForm.reset();
        const test = document.getElementById("testTelegram");
        if (test) test.disabled = false;
      } catch (error) { status("telegramStatus", error.message, false); }
    };
    const testTelegram = document.getElementById("testTelegram");
    if (testTelegram) testTelegram.onclick = async () => {
      status("telegramStatus", "Проверяем Bot API и прокси…", true);
      try {
        const result = await api("/api/v1/admin/integrations/telegram/test", { method: "POST" });
        status("telegramStatus", "Telegram доступен: @" + result.bot_username + (result.proxy_enabled ? " · SOCKS5 работает" : " · прямое подключение"), true);
      } catch (error) { status("telegramStatus", error.message, false); }
    };
    const clearBot = document.getElementById("clearTelegramBot");
    if (clearBot) clearBot.onclick = async () => {
      if (!window.confirm("Отключить Telegram-бота? Уведомления пользователей прекратятся.")) return;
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
      if (!window.confirm("Отключить SOCKS5 и перевести Telegram на прямое соединение?")) return;
      try {
        await api("/api/v1/admin/integrations/telegram", {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ clear_proxy: true })
        });
        await load();
      } catch (error) { status("telegramStatus", error.message, false); }
    };
    const createUserForm = document.getElementById("createUserForm");
    if (createUserForm) createUserForm.onsubmit = async (event) => {
      event.preventDefault();
      try {
        await api("/api/v1/admin/users", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(formData(createUserForm))
        });
        status("usersStatus", "Пользователь создан. Он получит обычную роль без доступа к админке.", true);
        await load();
      } catch (error) { status("usersStatus", error.message, false); }
    };
    root.querySelectorAll(".toggle-user").forEach((button) => {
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
  }
  async function load() {
    try {
      const identity = await api("/api/v1/account/me");
      if (!identity.is_admin) { window.location.replace("/login"); return; }
      const [data, users] = await Promise.all([
        api("/api/v1/admin/integrations/status"),
        api("/api/v1/admin/users")
      ]);
      renderDashboard(data, users);
    } catch (error) {
      if (error.status === 401) { window.location.replace("/admin/login"); return; }
      if (error.status === 403) { window.location.replace("/login"); return; }
      root.innerHTML = '<section class="cr-card"><div class="cr-card-body"><div class="cr-section-kicker">CONTROL ROOM</div><h2 class="cr-section-title">Не удалось загрузить панель</h2><p class="cr-card-sub">' +
        esc(error.message) + '</p><button class="cr-btn" id="retryLoad">Повторить</button></div></section>';
      const retry = document.getElementById("retryLoad");
      if (retry) retry.onclick = load;
    }
  }
  document.querySelectorAll(".logout-action").forEach((logoutBtn) => {
    logoutBtn.onclick = async () => {
      logoutBtn.disabled = true;
      try {
        await api("/api/v1/account/logout", { method: "POST" });
      } catch (_) {}
      window.location.replace("/admin/login");
    };
  });
  const refreshBtn = document.getElementById("refreshBtn");
  if (refreshBtn) refreshBtn.onclick = async () => {
    refreshBtn.disabled = true;
    refreshBtn.textContent = "Обновление…";
    await load();
    refreshBtn.disabled = false;
    refreshBtn.textContent = "↻ Обновить";
  };
  document.querySelectorAll(".cr-nav a").forEach((link) => {
    link.addEventListener("click", () => {
      document.querySelectorAll(".cr-nav a").forEach((item) => item.classList.remove("active"));
      link.classList.add("active");
    });
  });
  load();
})();
