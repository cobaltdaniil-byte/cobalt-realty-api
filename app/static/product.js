(() => {
  const root = document.getElementById("root");
  const path = window.location.pathname;
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  const safeUrl = (v) => {
    try {
      const u = new URL(String(v || ""), window.location.origin);
      return u.protocol === "https:" || u.protocol === "http:" ? u.href : "";
    } catch (e) { return ""; }
  };
  const money = (v, currency) => new Intl.NumberFormat("ru-RU", {
    maximumFractionDigits: 0
  }).format(Number(v || 0)) + (currency === "RUB" ? " ₽" : " " + (currency || ""));
  async function api(url, options) {
    const response = await fetch(url, Object.assign({ credentials: "same-origin" }, options || {}));
    let data = {};
    try { data = await response.json(); } catch (e) {}
    if (!response.ok) throw new Error(data.detail || "Не удалось выполнить запрос");
    return data;
  }
  const typeNames = {
    apartment: "Квартира", house: "Дом", land: "Участок", commercial: "Коммерция"
  };
  function titleOf(item) {
    const p = item.property || {};
    return item.title || [
      p.rooms ? p.rooms + "-комнатная" : "",
      typeNames[p.property_type] || "Недвижимость"
    ].filter(Boolean).join(" ");
  }
  function card(item) {
    const p = item.property || {};
    const image = safeUrl((item.photos || [])[0]);
    const address = [p.city, p.district].filter(Boolean).join(", ") || "Местоположение уточняется";
    const details = [
      p.area_total_m2 ? p.area_total_m2 + " м²" : "",
      p.rooms ? p.rooms + " комн." : "",
      p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") + " эт." : ""
    ].filter(Boolean).map(esc).join(" · ");
    return '<a class="card" href="/listing/' + encodeURIComponent(item.id) + '">' +
      '<div class="cover">' + (image ? '<img loading="lazy" src="' + esc(image) + '" alt="">' : "") + '</div>' +
      '<div class="body"><div class="price">' + money(item.price, item.currency) + '</div>' +
      '<div class="title">' + esc(titleOf(item)) + '</div><div class="muted">' + esc(address) + '</div>' +
      '<div class="spec">' + (item.deal_type === "rent" ? "Аренда" : "Продажа") +
      (details ? " · " + details : "") + '</div></div></a>';
  }
  function shell(content) { root.innerHTML = content; }
  async function catalog() {
    shell(
      '<section class="hero"><div class="wrap"><h1>Недвижимость.<br>Данные без границ.</h1>' +
      '<p>Единый каталог объектов и API, чтобы подключать недвижимость к собственным сайтам и сервисам.</p>' +
      '<form class="search" id="searchForm"><input name="city" placeholder="Город или район">' +
      '<select name="property_type"><option value="">Любой тип</option><option value="apartment">Квартиры</option>' +
      '<option value="house">Дома</option><option value="land">Участки</option><option value="commercial">Коммерция</option></select>' +
      '<select name="deal_type"><option value="">Продажа и аренда</option><option value="sale">Продажа</option><option value="rent">Аренда</option></select>' +
      '<button class="btn">Найти</button></form></div></section>' +
      '<section class="section"><div class="wrap"><div class="heading"><div><h2>Последние объявления</h2>' +
      '<div class="muted">Объекты из подключённых источников</div></div><span class="muted" id="count">Загрузка…</span></div>' +
      '<div class="grid" id="cards"><div class="empty">Загружаем каталог…</div></div></div></section>'
    );
    async function load(params) {
      const query = new URLSearchParams(params || {});
      query.set("limit", "30");
      const data = await api("/web/listings?" + query.toString());
      document.getElementById("count").textContent = data.total + " объявлений";
      document.getElementById("cards").innerHTML = data.items.length
        ? data.items.map(card).join("")
        : '<div class="empty"><b>Объявления скоро появятся</b><p class="muted">Каталог уже готов. Сейчас подключаются источники данных и первые загрузки недвижимости.</p></div>';
    }
    document.getElementById("searchForm").addEventListener("submit", (event) => {
      event.preventDefault();
      load(Object.fromEntries(new FormData(event.target).entries())).catch(showError);
    });
    try { await load({}); } catch (error) {
      document.getElementById("cards").innerHTML = '<div class="empty">Не удалось загрузить каталог. Попробуйте обновить страницу.</div>';
    }
  }
  function showError(error) {
    const node = document.getElementById("formError");
    if (node) { node.textContent = error.message; node.classList.remove("hidden"); }
    else window.alert(error.message);
  }
  async function detail(id) {
    shell('<section class="page"><div class="wrap"><div class="panel">Загрузка объявления…</div></div></section>');
    try {
      const item = await api("/web/listings/" + encodeURIComponent(id));
      const p = item.property || {};
      const image = safeUrl((item.photos || [])[0]);
      const facts = [
        ["Город", p.city], ["Тип", typeNames[p.property_type]],
        ["Площадь", p.area_total_m2 ? p.area_total_m2 + " м²" : ""],
        ["Комнаты", p.rooms], ["Этаж", p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") : ""],
        ["Год постройки", p.year_built], ["Продавец", item.seller && item.seller.display_name],
        ["Источник", item.source]
      ];
      const source = safeUrl(item.source_url);
      shell('<section class="page"><div class="wrap"><p><a href="/">← В каталог</a></p>' +
        '<div class="panel"><div class="detailgrid"><div>' +
        (image ? '<img class="detailphoto" src="' + esc(image) + '" alt="">' : '<div class="detailphoto"></div>') +
        '<h2 style="margin-top:20px">Описание</h2><p>' + esc(item.description || "Описание не указано в источнике.") + '</p></div>' +
        '<div><div class="muted">' + (item.deal_type === "rent" ? "Аренда" : "Продажа") + '</div>' +
        '<h1>' + money(item.price, item.currency) + '</h1><h2>' + esc(titleOf(item)) + '</h2>' +
        '<p class="muted">' + esc([p.city, p.district, p.street, p.house_number].filter(Boolean).join(", ")) + '</p>' +
        '<div class="detailfacts">' + facts.map((fact) =>
          '<div class="fact"><small>' + esc(fact[0]) + '</small><b>' + esc(fact[1] || "—") + '</b></div>'
        ).join("") + '</div>' +
        (source ? '<p style="margin-top:20px"><a class="btn" target="_blank" rel="noopener noreferrer" href="' + esc(source) + '">Открыть источник</a></p>' : "") +
        '<p class="notice">Контактные данные находятся на исходной площадке. Источник: ' + esc(item.source) + '</p></div></div></div></div></section>');
    } catch (error) {
      shell('<section class="page"><div class="wrap"><div class="panel"><h2>Объявление не найдено</h2><a href="/">Вернуться в каталог</a></div></div></section>');
    }
  }
  function renderAuth(signup) {
    shell('<section class="page"><div class="wrap"><div class="panel"><h1>' +
      (signup ? "Создать аккаунт" : "Вход в Cobalt Realty") +
      '</h1><p class="muted">Личный кабинет, интеграции и API-ключи.</p><form id="authForm">' +
      (signup ? '<div class="field"><label>Как к вам обращаться</label><input name="display_name" minlength="2" maxlength="100" required></div>' : "") +
      '<div class="field"><label>Email</label><input name="email" type="email" autocomplete="email" required></div>' +
      '<div class="field"><label>Пароль</label><input name="password" type="password" minlength="' + (signup ? "10" : "1") +
      '" autocomplete="' + (signup ? "new-password" : "current-password") + '" required></div>' +
      '<div id="formError" class="error hidden"></div><button class="btn" type="submit">' +
      (signup ? "Зарегистрироваться" : "Войти") + '</button></form><p class="notice">' +
      (signup ? 'Уже есть аккаунт? <a id="switchAuth" href="#">Войти</a>' :
      'Нет аккаунта? <a id="switchAuth" href="#">Зарегистрироваться</a>') + '</p></div></div></section>');
    document.getElementById("switchAuth").onclick = (event) => {
      event.preventDefault(); renderAuth(!signup);
    };
    document.getElementById("authForm").onsubmit = async (event) => {
      event.preventDefault();
      const payload = Object.fromEntries(new FormData(event.target).entries());
      try {
        await api("/api/v1/account/" + (signup ? "register" : "login"), {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
        });
        window.location.href = "/dashboard";
      } catch (error) { showError(error); }
    };
  }
  async function dashboard() {
    try {
      const me = await api("/api/v1/account/me");
      const data = await api("/api/v1/account/api-keys");
      shell('<section class="page"><div class="wrap"><div class="heading"><div><h1>Личный кабинет</h1>' +
        '<p class="muted">Здравствуйте, ' + esc(me.display_name) + '</p></div>' +
        '<button class="btn" id="logout">Выйти</button></div><div class="panel" style="max-width:none">' +
        '<div class="heading"><div><h2>API-ключи</h2><p class="muted">Отдельный ключ для каждого вашего сайта или приложения.</p></div>' +
        '</div><form id="keyForm" class="search" style="grid-template-columns:1fr auto"><input name="name" placeholder="Название подключения" minlength="2" maxlength="80" required>' +
        '<button class="btn">Создать ключ</button></form><div id="keyMessage" class="success hidden"></div>' +
        '<div id="keyList"></div><p class="notice">Полный ключ показывается только один раз. Внешний сервер отправляет его в заголовке X-API-Key или Authorization: Bearer.</p></div>' +
        '<div class="panel" style="max-width:none"><h2>Подключение</h2><p class="muted">Защищённый метод чтения объявлений:</p><code>GET /api/v1/integrations/listings</code>' +
        '<p><a href="/docs">Открыть документацию API →</a></p></div></div></section>');
      const list = document.getElementById("keyList");
      function renderKeys() {
        list.innerHTML = data.items.length ? data.items.map((key) =>
          '<div class="key"><b>' + esc(key.name) + '</b> ' +
          '<span class="badge ' + (key.active ? "" : "off") + '">' + (key.active ? "Активен" : "Отключён") + '</span>' +
          '<div class="notice">' + esc(key.prefix) + '•••• · создан ' + new Date(key.created_at).toLocaleDateString("ru-RU") +
          ' · использован ' + (key.last_used_at ? new Date(key.last_used_at).toLocaleString("ru-RU") : "ещё не использовался") + '</div>' +
          (key.active ? '<button class="btn ghost revoke" data-id="' + esc(key.id) + '" style="margin-top:9px">Отозвать</button>' : '') + '</div>'
        ).join("") : '<div class="empty"><b>API-ключей пока нет</b><p>Создайте первый ключ для подключения внешнего сайта.</p></div>';
        document.querySelectorAll(".revoke").forEach((button) => {
          button.onclick = async () => {
            if (!window.confirm("Отозвать этот ключ? Внешнее подключение перестанет работать.")) return;
            try {
              await api("/api/v1/account/api-keys/" + button.dataset.id, { method: "DELETE" });
              window.location.reload();
            } catch (error) { window.alert(error.message); }
          };
        });
      }
      renderKeys();
      document.getElementById("keyForm").onsubmit = async (event) => {
        event.preventDefault();
        const payload = Object.fromEntries(new FormData(event.target).entries());
        try {
          const created = await api("/api/v1/account/api-keys", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
          });
          const box = document.getElementById("keyMessage");
          box.innerHTML = '<b>Сохраните этот ключ. Позже его нельзя будет показать снова:</b><br><code>' +
            esc(created.api_key) + '</code> <button class="btn secondary" id="copyKey">Копировать</button>';
          box.classList.remove("hidden");
          document.getElementById("copyKey").onclick = () => navigator.clipboard.writeText(created.api_key);
          data.items.unshift(created.item); renderKeys(); event.target.reset();
        } catch (error) { window.alert(error.message); }
      };
      document.getElementById("logout").onclick = async () => {
        await api("/api/v1/account/logout", { method: "POST" }); window.location.href = "/";
      };
    } catch (error) { window.location.href = "/login"; }
  }
  async function nav() {
    try {
      await api("/api/v1/account/me");
      const link = document.getElementById("auth");
      if (link) { link.textContent = "Мой кабинет"; link.href = "/dashboard"; }
    } catch (error) {}
  }
  nav();
  if (path === "/login") renderAuth(false);
  else if (path === "/dashboard") dashboard();
  else if (path.indexOf("/listing/") === 0) detail(path.split("/").pop());
  else catalog();
})();