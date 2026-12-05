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
    if (!response.ok) {
      const error = new Error(data.detail || "Не удалось выполнить запрос");
      error.status = response.status;
      throw error;
    }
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
    const seller = item.seller || null;
    const sellerType = seller && seller.seller_type ? seller.seller_type : "unknown";
    const sellerIsConfirmed = Boolean(seller && seller.seller_type === "private_owner" && !seller.needs_review);
    const sellerLabels = {
      private_owner: sellerIsConfirmed ? "Собственник подтверждён" : "Тип продавца уточняется",
      agent: "Агент",
      agency: "Агентство",
      developer: "Застройщик",
      unknown: "Тип продавца уточняется"
    };
    const photoCount = (item.photos || []).map(safeUrl).filter(Boolean).length;
    const badges = [
      '<span class="listing-badge ' + (sellerIsConfirmed ? "seller-confirmed" : "seller-neutral") + '">' +
        esc(sellerLabels[sellerType] || sellerLabels.unknown) + '</span>',
      photoCount > 1 ? '<span class="listing-badge photo-count-badge">' + photoCount + ' фото</span>' : ""
    ].filter(Boolean).join("");
    const address = [p.city, p.district].filter(Boolean).join(", ") || "Местоположение уточняется";
    const details = [
      p.area_total_m2 ? p.area_total_m2 + " м²" : "",
      p.rooms ? p.rooms + " комн." : "",
      p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") + " эт." : ""
    ].filter(Boolean).map(esc).join(" · ");
    return '<a class="card" href="/listing/' + encodeURIComponent(item.id) + '">' +
      '<div class="cover">' + (image ? '<img loading="lazy" src="' + esc(image) + '" alt="">' : "") +
      (badges ? '<div class="card-badges">' + badges + '</div>' : "") + '</div>' +
      '<div class="body"><div class="price">' + money(item.price, item.currency) + '</div>' +
      '<div class="title">' + esc(titleOf(item)) + '</div><div class="muted">' + esc(address) + '</div>' +
      '<div class="spec">' + (item.deal_type === "rent" ? "Аренда" : "Продажа") +
      (details ? " · " + details : "") + '</div></div></a>';
  }
  function shell(content) { root.innerHTML = content; }
  async function catalog() {
    shell(
      '<section class="hero"><div class="wrap"><h1>Недвижимость.<br>Данные без границ.</h1>' +
      '<p>Поиск по объектам с прозрачными источниками, ценами и данными о продавцах.</p>' +
      '<form class="filter-box" id="searchForm">' +
      '<div class="filter-grid">' +
      '<label class="filter-field">Город или район<input name="city" maxlength="120" placeholder="Например, Уфа"></label>' +
      '<label class="filter-field">Тип недвижимости<select name="property_type"><option value="">Любой тип</option><option value="apartment">Квартиры</option><option value="house">Дома</option><option value="land">Участки</option><option value="commercial">Коммерция</option></select></label>' +
      '<label class="filter-field">Тип сделки<select name="deal_type"><option value="">Продажа и аренда</option><option value="sale">Продажа</option><option value="rent">Аренда</option></select></label>' +
      '<label class="filter-field">Сортировка<select name="sort_by"><option value="recent">Сначала новые</option><option value="price_asc">Сначала дешевле</option><option value="price_desc">Сначала дороже</option></select></label>' +
      '<label class="filter-field">Цена от, ₽<input name="min_price" type="number" min="1" step="1" inputmode="numeric" placeholder="Без минимума"></label>' +
      '<label class="filter-field">Цена до, ₽<input name="max_price" type="number" min="1" step="1" inputmode="numeric" placeholder="Без максимума"></label>' +
      '</div>' +
      '<details class="advanced-filter-group"><summary>Площадь, комнаты и район</summary><div class="filter-grid advanced-filter-grid">' +
      '<label class="filter-field">Район<input name="district" maxlength="120" placeholder="Например, Центр"></label>' +
      '<label class="filter-field">Комнаты<select name="rooms"><option value="">Любое количество</option><option value="1">1 комната</option><option value="2">2 комнаты</option><option value="3">3 комнаты</option><option value="4">4 комнаты</option><option value="5">5 и более</option></select></label>' +
      '<label class="filter-field">Площадь от, м²<input name="min_area" type="number" min="1" step="0.1" inputmode="decimal" placeholder="От"></label>' +
      '<label class="filter-field">Площадь до, м²<input name="max_area" type="number" min="1" step="0.1" inputmode="decimal" placeholder="До"></label>' +
      '</div></details>' +
      '<div class="filter-bottom"><label class="toggle"><input name="private_owner_only" type="checkbox" value="true"><span>Только подтверждённые частные собственники</span></label>' +
      '<div class="filter-actions"><button class="btn" type="submit">Найти объекты</button><button class="btn ghost" type="button" id="saveSearch">Сохранить поиск</button><button class="btn text-btn" type="button" id="resetSearch">Сбросить</button></div></div>' +
      '<div id="searchMessage" class="notice hidden" aria-live="polite"></div></form></div></section>' +
      '<section class="section"><div class="wrap"><div class="heading"><div><h2>Каталог недвижимости</h2>' +
      '<div class="muted">Реальные объявления из подключённых источников</div></div><span class="muted" id="count">Загрузка…</span></div>' +
      '<div class="grid" id="cards"><div class="empty">Загружаем каталог…</div></div>' +
      '<div class="load-more-wrap"><button class="btn ghost hidden" id="loadMore" type="button">Показать ещё</button></div></div></section>'
    );

    const form = document.getElementById("searchForm");
    const cards = document.getElementById("cards");
    const count = document.getElementById("count");
    const loadMore = document.getElementById("loadMore");
    const searchMessage = document.getElementById("searchMessage");
    const allowedKeys = ["city", "district", "property_type", "deal_type", "min_price", "max_price", "min_area", "max_area", "rooms", "private_owner_only", "sort_by"];
    let activeFilters = {};
    let loaded = 0;
    let total = 0;
    const pageSize = 30;

    function readForm() {
      const result = {};
      for (const [key, value] of new FormData(form).entries()) {
        if (key === "private_owner_only") {
          result[key] = "true";
        } else if (String(value).trim() !== "") {
          result[key] = String(value).trim();
        }
      }
      return result;
    }

    function fillForm(params) {
      allowedKeys.forEach((key) => {
        const control = form.elements.namedItem(key);
        if (!control) return;
        if (key === "private_owner_only") {
          control.checked = params.get(key) === "true";
        } else {
          control.value = params.get(key) || "";
        }
      });
      updateDealOptions();
    }

    function updateDealOptions() {
      const type = form.elements.namedItem("property_type").value;
      const rent = form.elements.namedItem("deal_type").querySelector('option[value="rent"]');
      rent.disabled = type === "land";
      if (type === "land" && form.elements.namedItem("deal_type").value === "rent") {
        form.elements.namedItem("deal_type").value = "sale";
      }
    }

    function currentUrl(filters) {
      const query = new URLSearchParams(filters);
      return query.toString() ? "/?" + query.toString() : "/";
    }

    function showSearchMessage(message, isError) {
      searchMessage.textContent = message;
      searchMessage.classList.remove("hidden");
      searchMessage.classList.toggle("error", Boolean(isError));
      searchMessage.classList.toggle("notice", !isError);
    }

    async function load(filters, append) {
      activeFilters = Object.assign({}, filters || {});
      const query = new URLSearchParams(activeFilters);
      query.set("limit", String(pageSize));
      query.set("offset", String(append ? loaded : 0));
      const data = await api("/web/listings?" + query.toString());
      total = data.total;
      const html = data.items.map(card).join("");
      if (append) cards.insertAdjacentHTML("beforeend", html);
      else cards.innerHTML = html || '<div class="empty"><b>По этому запросу пока нет объявлений</b><p class="muted">Каталог показывает только реальные записи. Новые объекты появятся после подключения разрешённых источников данных.</p></div>';
      loaded = append ? loaded + data.items.length : data.items.length;
      count.textContent = total ? "Показано " + loaded + " из " + total : "0 объявлений";
      loadMore.classList.toggle("hidden", loaded >= total);
    }

    function setUrl(filters, replace) {
      const url = currentUrl(filters);
      if (replace) history.replaceState({}, "", url);
      else history.pushState({}, "", url);
    }

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const filters = readForm();
      searchMessage.classList.add("hidden");
      loaded = 0;
      setUrl(filters, false);
      load(filters, false).catch(showError);
    });

    form.elements.namedItem("property_type").addEventListener("change", updateDealOptions);
    document.getElementById("resetSearch").addEventListener("click", () => {
      form.reset();
      updateDealOptions();
      const filters = readForm();
      setUrl(filters, false);
      searchMessage.classList.add("hidden");
      loaded = 0;
      load(filters, false).catch(showError);
    });

    document.getElementById("saveSearch").addEventListener("click", async () => {
      activeFilters = readForm();
      const name = window.prompt("Как назвать этот поиск?");
      if (name === null) return;
      if (name.trim().length < 2) {
        showSearchMessage("Название должно содержать хотя бы два символа.", true);
        return;
      }
      try {
        await api("/api/v1/account/saved-searches", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: name.trim(), filters: activeFilters })
        });
        showSearchMessage("Поиск сохранён в личном кабинете.");
      } catch (error) {
        if (error.status === 401) {
          searchMessage.innerHTML = 'Чтобы сохранить поиск, <a href="/login">войдите в аккаунт</a>. После входа вернитесь к этому запросу.';
          searchMessage.classList.remove("hidden");
          searchMessage.classList.add("notice");
        } else {
          showSearchMessage(error.message, true);
        }
      }
    });

    loadMore.addEventListener("click", () => {
      load(activeFilters, true).catch(showError);
    });

    window.addEventListener("popstate", () => {
      const params = new URLSearchParams(window.location.search);
      fillForm(params);
      loaded = 0;
      load(Object.fromEntries(params.entries()), false).catch(showError);
    });

    const initial = new URLSearchParams(window.location.search);
    fillForm(initial);
    const filters = {};
    allowedKeys.forEach((key) => {
      if (initial.has(key)) filters[key] = initial.get(key);
    });
    activeFilters = filters;
    load(filters, false).catch(() => {
      cards.innerHTML = '<div class="empty">Не удалось загрузить каталог. Попробуйте обновить страницу.</div>';
    });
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
      const photos = (item.photos || []).map(safeUrl).filter(Boolean);
      const seller = item.seller || null;
      const sellerTypeNames = {
        private_owner: "Частный собственник",
        agent: "Агент",
        agency: "Агентство",
        developer: "Застройщик",
        unknown: "Не определён"
      };
      const sellerType = seller && seller.seller_type ? seller.seller_type : "unknown";
      const sellerIsConfirmed = Boolean(seller && seller.seller_type === "private_owner" && !seller.needs_review);
      const sellerStatus = sellerIsConfirmed
        ? (seller.is_manually_reviewed ? "Проверено модератором" : "Подтверждённый частный собственник")
        : (seller && seller.needs_review ? "Требуется проверка" : "Тип продавца уточняется");
      const sellerName = seller && (seller.legal_entity_name || seller.display_name)
        ? (seller.legal_entity_name || seller.display_name)
        : "Имя не указано в источнике";
      const facts = [
        ["Город", p.city], ["Район", p.district],
        ["Тип", typeNames[p.property_type]], ["Площадь", p.area_total_m2 ? p.area_total_m2 + " м²" : ""],
        ["Жилая площадь", p.area_living_m2 ? p.area_living_m2 + " м²" : ""],
        ["Площадь кухни", p.area_kitchen_m2 ? p.area_kitchen_m2 + " м²" : ""],
        ["Комнаты", p.rooms], ["Этаж", p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") : ""],
        ["Год постройки", p.year_built], ["Участок", p.land_area_sotka ? p.land_area_sotka + " сот." : ""],
        ["Улица", [p.street, p.house_number].filter(Boolean).join(", ")],
        ["Кадастровый номер", p.cadastral_number]
      ].filter((fact) => fact[1] !== null && fact[1] !== undefined && fact[1] !== "");
      const source = safeUrl(item.source_url);
      const photoGallery = photos.length
        ? '<div class="detail-gallery"><div class="gallery-main"><img id="detailMainPhoto" class="detailphoto" src="' + esc(photos[0]) + '" alt="Фотография объекта" loading="eager"><span class="photo-counter" id="photoCounter">1 / ' + photos.length + '</span></div>' +
          (photos.length > 1 ? '<div class="photo-thumbs" aria-label="Фотографии объекта">' + photos.map((photo, index) =>
            '<button type="button" class="photo-thumb ' + (index === 0 ? "active" : "") + '" data-photo-index="' + index + '" aria-label="Показать фото ' + (index + 1) + '"><img src="' + esc(photo) + '" alt="" loading="lazy"></button>'
          ).join("") + '</div>' : "") + '</div>'
        : '<div class="detailphoto no-photo">Фотографии не указаны в источнике</div>';
      const sellerHtml = seller
        ? '<section class="seller-card"><div class="seller-heading"><h3>Продавец</h3><span class="seller-pill ' + (sellerIsConfirmed ? "verified" : "pending") + '">' + esc(sellerStatus) + '</span></div>' +
          '<div class="seller-name">' + esc(sellerName) + '</div>' +
          '<div class="seller-meta">Тип: ' + esc(sellerTypeNames[sellerType] || sellerTypeNames.unknown) + '</div>' +
          (seller.is_manually_reviewed ? '<div class="seller-meta">Решение проверено модератором</div>' : "") +
          '</section>'
        : '<section class="seller-card"><h3>Продавец</h3><p class="muted">Информация о продавце не указана в источнике.</p></section>';
      const history = (item.price_history || []).slice().sort((a,b) =>
        new Date(a.observed_at).getTime() - new Date(b.observed_at).getTime()
      );
      const historyHtml = history.length > 1
        ? '<section class="history-card"><h3>История цены</h3>' + history.slice(-6).map((entry) =>
          '<div class="history-row"><span>' + esc(new Date(entry.observed_at).toLocaleDateString("ru-RU")) + '</span><b>' +
          money(entry.price, entry.currency) + '</b></div>'
        ).join("") + '</section>'
        : "";
      const detailsHtml = '<div class="detailfacts">' + facts.map((fact) =>
        '<div class="fact"><small>' + esc(fact[0]) + '</small><b>' + esc(fact[1]) + '</b></div>'
      ).join("") + '</div>';
      shell('<section class="page"><div class="wrap"><p><a href="/">← В каталог</a></p>' +
        '<div class="panel detail-panel"><div class="detailgrid"><div>' +
        photoGallery +
        '<h2 style="margin-top:24px">Описание</h2><p class="description-text">' + esc(item.description || "Описание не указано в источнике.") + '</p>' +
        '</div><div><div class="muted">' + (item.deal_type === "rent" ? "Аренда" : "Продажа") + '</div>' +
        '<h1>' + money(item.price, item.currency) + '</h1><h2 class="listing-detail-title">' + esc(titleOf(item)) + '</h2>' +
        '<p class="muted">' + esc([p.city, p.district, p.street, p.house_number].filter(Boolean).join(", ")) + '</p>' +
        detailsHtml + sellerHtml + historyHtml +
        (source ? '<p style="margin-top:20px"><a class="btn" target="_blank" rel="noopener noreferrer" href="' + esc(source) + '">Открыть источник</a></p>' : "") +
        '<p class="notice">Контактные данные находятся на исходной площадке. Источник: ' + esc(item.source) + '</p>' +
        '<p class="notice">Информация о продавце отображается по данным классификации; неподтверждённый статус не означает, что продавец является собственником.</p>' +
        '</div></div></div></div></section>');
      const mainPhoto = document.getElementById("detailMainPhoto");
      const counter = document.getElementById("photoCounter");
      document.querySelectorAll(".photo-thumb").forEach((button) => {
        button.addEventListener("click", () => {
          const index = Number(button.dataset.photoIndex);
          if (!Number.isInteger(index) || !photos[index] || !mainPhoto) return;
          mainPhoto.src = photos[index];
          if (counter) counter.textContent = (index + 1) + " / " + photos.length;
          document.querySelectorAll(".photo-thumb").forEach((node) => node.classList.toggle("active", node === button));
        });
      });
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
      const searches = await api("/api/v1/account/saved-searches");
      shell('<section class="page"><div class="wrap"><div class="heading"><div><h1>Личный кабинет</h1>' +
        '<p class="muted">Здравствуйте, ' + esc(me.display_name) + '</p></div>' +
        '<button class="btn" id="logout">Выйти</button></div>' +
        '<div class="panel" style="max-width:none"><div class="heading"><div><h2>Сохранённые поиски</h2><p class="muted">Ваши фильтры доступны после входа с любого устройства.</p></div></div>' +
        '<div id="savedSearchList"></div></div>' +
        '<div class="panel" style="max-width:none"><div class="heading"><div><h2>API-ключи</h2><p class="muted">Отдельный ключ для каждого вашего сайта или приложения.</p></div>' +
        '</div><form id="keyForm" class="search" style="grid-template-columns:1fr auto"><input name="name" placeholder="Название подключения" minlength="2" maxlength="80" required>' +
        '<button class="btn">Создать ключ</button></form><div id="keyMessage" class="success hidden"></div>' +
        '<div id="keyList"></div><p class="notice">Полный ключ показывается только один раз. Внешний сервер отправляет его в заголовке X-API-Key или Authorization: Bearer.</p></div>' +
        '<div class="panel" style="max-width:none"><h2>Подключение</h2><p class="muted">Защищённый метод чтения объявлений:</p><code>GET /api/v1/integrations/listings</code>' +
        '<p><a href="/docs">Открыть документацию API →</a></p></div></div></section>');

      const savedList = document.getElementById("savedSearchList");
      function searchUrl(filters) {
        const query = new URLSearchParams();
        Object.entries(filters || {}).forEach(([key, value]) => {
          if (value !== null && value !== undefined && value !== "" && value !== false) {
            query.set(key, String(value));
          }
        });
        return query.toString() ? "/?" + query.toString() : "/";
      }
      function renderSavedSearches() {
        savedList.innerHTML = searches.items.length ? searches.items.map((item) =>
          '<div class="saved-search"><div><b>' + esc(item.name) + '</b><div class="notice">Сохранён ' +
          new Date(item.created_at).toLocaleDateString("ru-RU") + '</div></div><div class="saved-actions">' +
          '<a class="btn ghost" href="' + esc(searchUrl(item.filters)) + '">Открыть</a>' +
          '<button class="btn text-btn delete-saved-search" data-id="' + esc(item.id) + '" type="button">Удалить</button></div></div>'
        ).join("") : '<div class="empty"><b>Сохранённых поисков пока нет</b><p class="muted">Настройте фильтры в каталоге и нажмите «Сохранить поиск».</p><a class="btn" href="/">Открыть каталог</a></div>';
        document.querySelectorAll(".delete-saved-search").forEach((button) => {
          button.onclick = async () => {
            if (!window.confirm("Удалить сохранённый поиск?")) return;
            try {
              await api("/api/v1/account/saved-searches/" + button.dataset.id, { method: "DELETE" });
              searches.items = searches.items.filter((item) => item.id !== button.dataset.id);
              renderSavedSearches();
            } catch (error) { window.alert(error.message); }
          };
        });
      }
      renderSavedSearches();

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

  async function moderation() {
    async function showLogin(message) {
      shell('<section class="page"><div class="wrap moderation-wrap"><div class="panel">' +
        '<h1>Модерация продавцов</h1><p class="muted">Вход для администратора Cobalt Realty. Ключ проверяется сервером и не сохраняется в браузере.</p>' +
        (message ? '<div class="error" role="alert">' + esc(message) + '</div>' : '') +
        '<form id="moderatorLogin"><label class="filter-field">Ключ администратора<input name="admin_key" type="password" autocomplete="current-password" maxlength="1024" required></label>' +
        '<button class="btn" type="submit" style="margin-top:14px">Войти в модерацию</button></form></div></div></section>');
      document.getElementById("moderatorLogin").onsubmit = async (event) => {
        event.preventDefault();
        const field = event.target.elements.namedItem("admin_key");
        const adminKey = field.value;
        field.value = "";
        try {
          await api("/api/v1/moderation/session", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ admin_key: adminKey })
          });
          await loadQueue();
        } catch (error) {
          showLogin(error.message);
        }
      };
    }

    async function loadQueue() {
      shell('<section class="page"><div class="wrap moderation-wrap"><div class="panel">Загрузка очереди модерации…</div></div></section>');
      try {
        await api("/api/v1/moderation/session");
        const data = await api("/api/v1/moderation/sellers?limit=100");
        shell('<section class="page"><div class="wrap moderation-wrap"><div class="heading">' +
          '<div><h1>Модерация продавцов</h1><p class="muted">Ручные решения сохраняются в истории и имеют приоритет над автоматической классификацией.</p></div>' +
          '<button class="btn ghost" id="moderatorLogout" type="button">Завершить сессию</button></div>' +
          '<div class="moderation-summary"><b>' + data.total + '</b><span>продавцов ожидают проверки</span></div>' +
          '<div class="moderation-list" id="moderationList">' +
          (data.items.length ? data.items.map((item) => {
            const seller = item.seller || {};
            const displayName = seller.legal_entity_name || seller.display_name || "Имя не указано";
            const reasons = (seller.reasons || []).map((reason) => '<li>' + esc(reason) + '</li>').join("");
            const activity = [
              item.unique_properties_30d + " уникальных объектов за 30 дней",
              item.unique_addresses_30d + " адресов",
              item.unique_regions_30d + " регионов"
            ].join(" · ");
            const typeOptions = [
              ["private_owner", "Частный собственник"],
              ["agent", "Агент"],
              ["agency", "Агентство"],
              ["developer", "Застройщик"],
              ["unknown", "Не определён"]
            ].map(([value,label]) =>
              '<option value="' + value + '"' + (seller.seller_type === value ? " selected" : "") + '>' + label + '</option>'
            ).join("");
            return '<article class="review-card" data-seller-id="' + esc(seller.id) + '">' +
              '<div class="review-card-head"><div><h2>' + esc(displayName) + '</h2><p class="muted">' +
              esc(seller.source || "Источник не указан") + (seller.source_account_id ? " · аккаунт " + esc(seller.source_account_id) : "") +
              '</p></div><span class="seller-pill pending">Требуется проверка</span></div>' +
              '<div class="review-metrics"><span>Автоклассификация: <b>' + esc(seller.seller_type || "unknown") + '</b></span>' +
              '<span>Уверенность: <b>' + Math.round(Number(seller.confidence || 0) * 100) + '%</b></span>' +
              '<span>' + esc(activity) + '</span></div>' +
              (reasons ? '<div class="review-reasons"><b>Основания классификации</b><ul>' + reasons + '</ul></div>' : "") +
              '<form class="review-form" data-id="' + esc(seller.id) + '">' +
              '<label class="filter-field">Решение<select name="seller_type">' + typeOptions + '</select></label>' +
              '<label class="filter-field">Кто проверил<input name="reviewed_by" value="Администратор Cobalt Realty" minlength="1" maxlength="160" required></label>' +
              '<label class="filter-field review-note">Комментарий<textarea name="note" rows="2" maxlength="1000" placeholder="Кратко укажите, на чём основано решение"></textarea></label>' +
              '<button class="btn" type="submit">Сохранить решение</button><span class="notice review-status" aria-live="polite"></span>' +
              '</form></article>';
          }).join("") : '<div class="empty"><b>Очередь пуста</b><p class="muted">Сейчас нет продавцов, ожидающих ручной проверки.</p></div>') +
          '</div></div></section>');
        document.getElementById("moderatorLogout").onclick = async () => {
          try { await api("/api/v1/moderation/session", { method: "DELETE" }); } catch (error) {}
          showLogin("");
        };
        document.querySelectorAll(".review-form").forEach((form) => {
          form.onsubmit = async (event) => {
            event.preventDefault();
            const button = form.querySelector('button[type="submit"]');
            const status = form.querySelector(".review-status");
            const payload = Object.fromEntries(new FormData(form).entries());
            button.disabled = true;
            status.textContent = "Сохраняем…";
            try {
              await api("/api/v1/moderation/sellers/" + encodeURIComponent(form.dataset.id), {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
              });
              status.textContent = "Решение сохранено";
              await loadQueue();
            } catch (error) {
              status.textContent = error.message;
              button.disabled = false;
            }
          };
        });
      } catch (error) {
        if (error.status === 401) showLogin("Сессия истекла. Войдите снова.");
        else showLogin(error.message);
      }
    }

    try {
      await api("/api/v1/moderation/session");
      await loadQueue();
    } catch (error) {
      showLogin(error.status === 401 ? "" : error.message);
    }
  }

  async function propertyModeration() {
    async function showLogin(message) {
      shell('<section class="page"><div class="wrap moderation-wrap"><div class="panel">' +
        '<h1>Модерация дублей объектов</h1><p class="muted">Доступ только администратору Cobalt Realty. Перед объединением выберите объект, который останется основным.</p>' +
        (message ? '<div class="error" role="alert">' + esc(message) + '</div>' : '') +
        '<form id="propertyModeratorLogin"><label class="filter-field">Ключ администратора<input name="admin_key" type="password" autocomplete="current-password" maxlength="1024" required></label>' +
        '<button class="btn" type="submit" style="margin-top:14px">Войти в модерацию</button></form></div></div></section>');
      document.getElementById("propertyModeratorLogin").onsubmit = async (event) => {
        event.preventDefault();
        const field = event.target.elements.namedItem("admin_key");
        const adminKey = field.value;
        field.value = "";
        try {
          await api("/api/v1/moderation/session", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ admin_key: adminKey })
          });
          await loadQueue();
        } catch (error) {
          showLogin(error.message);
        }
      };
    }

    async function loadQueue() {
      shell('<section class="page"><div class="wrap property-merge-wrap"><div class="panel">Загрузка кандидатов на объединение…</div></div></section>');
      try {
        await api("/api/v1/moderation/session");
        const [data, history] = await Promise.all([
          api("/api/v1/moderation/properties/merge-candidates?limit=50"),
          api("/api/v1/moderation/properties/merge-history?limit=10")
        ]);
        const pairs = (data.items || []).map((pair, pairIndex) => {
          const radioName = "canonical_side_" + pairIndex;
          const renderSide = (property, side, isDefault) => {
            const address = [
              property.city, property.district, property.street, property.house_number
            ].filter(Boolean).join(", ") || "Адрес не указан";
            const details = [
              ["Тип", typeNames[property.property_type] || property.property_type || "—"],
              ["Адрес", address],
              ["Помещение", property.unit_number || "—"],
              ["Кадастровый номер", property.cadastral_number || "—"],
              ["Площадь", property.area_total_m2 == null ? "—" : property.area_total_m2 + " м²"],
              ["Комнаты", property.rooms == null ? "—" : property.rooms],
              ["Этаж", property.floor == null ? "—" : property.floor],
              ["Объявлений", property.listing_count || 0]
            ];
            return '<div class="merge-side"><h3>' + (side === "left" ? "Объект A" : "Объект B") + '</h3>' +
              '<div class="merge-facts">' + details.map(([label,value]) =>
                '<div class="merge-fact"><span>' + esc(label) + '</span><b>' + esc(value) + '</b></div>'
              ).join("") + '</div>' +
              '<label class="merge-choice"><input type="radio" name="' + radioName + '" value="' + side + '"' +
              (isDefault ? " checked" : "") + '> Оставить этот объект основным</label></div>';
          };
          return '<article class="review-card"><div class="review-card-head"><div><h2>Проверка возможного дубля</h2>' +
            '<p class="merge-match">' + (pair.match_type === "cadastral_number" ? "Совпадает кадастровый номер" : "Совпадают адрес и номер помещения") + '</p></div>' +
            '<span class="seller-pill pending">Требуется решение</span></div>' +
            '<form class="property-merge-form merge-form" data-left-id="' + esc(pair.left.id) + '" data-right-id="' + esc(pair.right.id) + '" data-radio-name="' + radioName + '">' +
            '<div class="merge-pair">' + renderSide(pair.left, "left", true) + renderSide(pair.right, "right", false) + '</div>' +
            '<label class="filter-field">Кто проверил<input name="reviewed_by" value="Администратор Cobalt Realty" minlength="2" maxlength="160" required></label>' +
            '<label class="filter-field merge-note">Комментарий<textarea name="note" rows="2" maxlength="1000" placeholder="Почему это один и тот же объект?"></textarea></label>' +
            '<button class="btn" type="submit">Объединить выбранные записи</button><span class="merge-status" aria-live="polite"></span>' +
            '</form></article>';
        }).join("");

        const historyRows = (history.items || []).map((item) =>
          '<div class="merge-history-row"><div><b>' + esc(item.reviewed_by) + '</b> · ' +
          esc(item.moved_listing_count) + ' объявлений перенесено</div><div class="muted">' +
          esc(item.canonical_property_id) + ' ← ' + esc(item.duplicate_property_id) + '</div></div>'
        ).join("");

        shell('<section class="page"><div class="wrap property-merge-wrap">' +
          '<div class="heading"><div><h1>Дубли объектов</h1><p class="muted">Сравните кандидатов и вручную выберите запись, которая останется основной. Исходная запись сохранится в истории.</p></div>' +
          '<div class="filter-actions"><a class="btn ghost" href="/moderation">Модерация продавцов</a><button class="btn ghost" id="propertyModeratorLogout" type="button">Завершить сессию</button></div></div>' +
          '<div class="moderation-summary"><b>' + esc(data.total || 0) + '</b><span>пар возможных дублей найдено</span></div>' +
          '<div class="moderation-list">' + (pairs || '<div class="empty"><b>Подходящих дублей пока нет</b><p class="muted">В очередь попадают только записи с надёжным совпадением адреса и номера помещения или кадастрового номера.</p></div>') + '</div>' +
          '<section class="merge-history"><h2>История объединений</h2>' +
          (historyRows || '<p class="muted">Объединений пока не выполнялось.</p>') + '</section>' +
          '</div></section>');

        document.getElementById("propertyModeratorLogout").onclick = async () => {
          try { await api("/api/v1/moderation/session", { method: "DELETE" }); } catch (error) {}
          showLogin("");
        };
        document.querySelectorAll(".property-merge-form").forEach((form) => {
          form.onsubmit = async (event) => {
            event.preventDefault();
            const payload = Object.fromEntries(new FormData(form).entries());
            const leftId = form.dataset.leftId;
            const rightId = form.dataset.rightId;
            const selected = form.querySelector('input[name="' + form.dataset.radioName + '"]:checked');
            if (!selected) return;
            const canonicalId = selected.value === "right" ? rightId : leftId;
            const duplicateId = selected.value === "right" ? leftId : rightId;
            if (!window.confirm("Объединить объявления в выбранный основной объект? Исходная запись останется в журнале аудита.")) return;
            const button = form.querySelector('button[type="submit"]');
            const status = form.querySelector(".merge-status");
            button.disabled = true;
            status.textContent = "Объединяем…";
            try {
              await api("/api/v1/moderation/properties/merge", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  canonical_property_id: canonicalId,
                  duplicate_property_id: duplicateId,
                  reviewed_by: payload.reviewed_by,
                  note: payload.note || null
                })
              });
              status.textContent = "Объект объединён, история сохранена.";
              await loadQueue();
            } catch (error) {
              status.textContent = error.message;
              button.disabled = false;
            }
          };
        });
      } catch (error) {
        if (error.status === 401) showLogin("Сессия истекла. Войдите снова.");
        else showLogin(error.message);
      }
    }

    try {
      await api("/api/v1/moderation/session");
      await loadQueue();
    } catch (error) {
      showLogin(error.status === 401 ? "" : error.message);
    }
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
  else if (path === "/moderation") moderation();
  else if (path === "/moderation/properties") propertyModeration();
  else if (path.indexOf("/listing/") === 0) detail(path.split("/").pop());
  else catalog();
})();