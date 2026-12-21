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
  function priceLabel(item) {
    const base = money(item.price, item.currency);
    const parts = [item.price_unit, item.price_period].filter((value) => value && String(value).trim());
    return base + (parts.length ? " · " + parts.join(" · ") : "");
  }
  function titleOf(item) {
    const p = item.property || {};
    return item.title || [
      p.rooms ? p.rooms + "-комнатная" : "",
      typeNames[p.property_type] || "Недвижимость"
    ].filter(Boolean).join(" ");
  }
  function isGovSuitable(item) {
    const property = item && item.property ? item.property : {};
    const buildYear = Number(property.year_built);
    const rooms = Number(property.rooms);
    return item && item.deal_type === "sale" &&
      property.property_type === "apartment" &&
      Number.isInteger(rooms) && rooms === 1 &&
      Number.isInteger(buildYear) && buildYear > 2000;
  }

  function photoUrl(item, index) {
    if (!item || !item.id || !Array.isArray(item.photos) || !item.photos[index]) return "";
    return "/media/listings/" + encodeURIComponent(item.id) + "/" + index;
  }

  function addressLabel(property) {
    const p = property || {};
    const city = String(p.city || p.region || "").trim();
    const directAddress = [p.street, p.house_number].filter(Boolean).join(", ").trim();
    const normalize = (value) => String(value || "").toLocaleLowerCase("ru-RU")
      .replace(/ё/g, "е")
      .replace(/^\s*(?:г\.?\s*|город\s+)/, "")
      .replace(/^\s*(?:республика|респ\.?\s+)/, "")
      .replace(/\s+/g, " ").trim();
    const cityKey = normalize(city);
    const regionKey = normalize(p.region);
    const rawParts = String(p.address_raw || "").split(",").map((part) => part.trim()).filter(Boolean)
      .filter((part) => normalize(part) !== cityKey && normalize(part) !== regionKey);
    const streetLine = directAddress || rawParts.join(", ") || String(p.district || "").trim();
    return [city, streetLine].filter(Boolean).join(", ") || "Адрес не указан";
  }

  function card(item) {
    const p = item.property || {};
    const govSuitable = isGovSuitable(item);
    const image = photoUrl(item, 0);
    const seller = item.seller || null;
    const sellerType = seller && seller.seller_type ? seller.seller_type : "unknown";
    const sellerLabels = {
      private_owner: "Собственник",
      agent: "Агент",
      agency: "Агентство",
      developer: "Застройщик",
      unknown: "Тип не определён"
    };
    const sellerLabel = seller ? (sellerLabels[sellerType] || "Тип не определён") : "";
    const sellerName = seller ? (seller.legal_entity_name || seller.display_name || "") : "";
    const sellerIsConfirmed = Boolean(seller && seller.seller_type === "private_owner" && !seller.needs_review);
    const photoCount = (item.photos || []).filter((photo) => safeUrl(photo)).length;
    const sourceCount = Number(item.sources_count || 0);
    const transaction = item.deal_type === "rent" ? "Аренда" : "Продажа";
    const address = addressLabel(p);
    const specs = [
      p.rooms ? p.rooms + "-комн." : "",
      p.area_total_m2 ? p.area_total_m2 + " м²" : "",
      p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") + " этаж" : "",
      p.year_built ? "Дом " + p.year_built + " г." : ""
    ].filter(Boolean);
    const published = item.source_published_at
      ? new Date(item.source_published_at).toLocaleDateString("ru-RU")
      : "";
    const sourceLabel = String(item.source || "Источник").toUpperCase();
    const badges = [
      sellerLabel ? '<span class="listing-badge ' + (sellerIsConfirmed ? "seller-confirmed" : "seller-neutral") + '">' + esc(sellerLabel) + '</span>' : "",
      govSuitable ? '<span class="gov-eligibility-card-note">Подходит под ГОС</span>' : "",
      photoCount > 1 ? '<span class="listing-badge photo-count-badge">' + photoCount + ' фото</span>' : ""
    ].filter(Boolean).join("");
    return '<a class="listing-card luxury-listing-card" href="/listing/' + encodeURIComponent(item.id) + '">' +
      '<div class="listing-card-media">' +
        (image ? '<img loading="lazy" src="' + esc(image) + '" alt="Фотография объекта">' : '<div class="listing-card-placeholder"><span>Нет фотографии</span><small>COBALT REALTY</small></div>') +
        (badges ? '<div class="card-badges">' + badges + '</div>' : "") +
        (sourceCount > 1 ? '<span class="listing-source-count">' + sourceCount + ' площадки</span>' : "") +
      '</div>' +
      '<div class="listing-card-content">' +
        '<div class="listing-card-meta"><span>' + transaction + '</span><span>' + esc(sourceLabel) + (published ? ' · ' + esc(published) : '') + '</span></div>' +
        '<div class="listing-card-price">' + esc(priceLabel(item)) + '</div>' +
        '<div class="listing-card-title">' + esc(titleOf(item)) + '</div>' +
        (specs.length ? '<div class="listing-card-specs">' + specs.map((part) => '<span>' + esc(part) + '</span>').join('<i>·</i>') + '</div>' : "") +
        '<div class="listing-card-address">' + esc(address) + '</div>' +
        (seller ? '<div class="listing-card-seller"><b>' + esc(sellerName || "Имя не указано в данных источника") + '</b><span>' + esc(sellerLabel) + '</span></div>' : '<div class="listing-card-seller"><span>Данные продавца не переданы источником</span></div>') +
        '<div class="listing-card-footer"><span>' + esc(sourceLabel) + '</span><span class="listing-card-open">Подробнее <b>›</b></span></div>' +
      '</div></a>';
  }
  function locationMap(property) {
    const rawLat = property && property.latitude;
    const rawLon = property && property.longitude;
    const latitude = Number(rawLat);
    const longitude = Number(rawLon);
    const hasCoordinates = rawLat !== null && rawLat !== undefined && String(rawLat).trim() !== "" &&
      rawLon !== null && rawLon !== undefined && String(rawLon).trim() !== "" &&
      Number.isFinite(latitude) && Number.isFinite(longitude) &&
      latitude >= -90 && latitude <= 90 && longitude >= -180 && longitude <= 180;
    const address = [property && (property.city || property.region), property && property.district,
      [property && property.street, property && property.house_number].filter(Boolean).join(", ")]
      .filter(Boolean).join(", ");
    if (!hasCoordinates) {
      return '<section class="location-card"><h3>Местоположение</h3>' +
        (address ? '<p class="muted">' + esc(address) + '</p>' : '') +
        '<p class="muted">Источник не передал координаты. Мы не определяем точку по одному только тексту адреса.</p></section>';
    }

    // Round the public marker to an approximate area rather than exposing exact
    // source coordinates for a residential property.
    const mapLat = Number(latitude.toFixed(3));
    const mapLon = Number(longitude.toFixed(3));
    const delta = 0.008;
    const bbox = [
      (mapLon - delta).toFixed(5),
      (mapLat - delta).toFixed(5),
      (mapLon + delta).toFixed(5),
      (mapLat + delta).toFixed(5)
    ].join(",");
    const marker = mapLat.toFixed(3) + "," + mapLon.toFixed(3);
    const embedUrl = "https://www.openstreetmap.org/export/embed.html?bbox=" +
      encodeURIComponent(bbox) + "&layer=mapnik&marker=" + encodeURIComponent(marker);
    const mapUrl = "https://www.openstreetmap.org/#map=15/" + marker;

    return '<section class="location-card"><div class="location-heading"><div><h3>Местоположение</h3>' +
      '<p class="muted">' + esc(address || "Расположение по координатам источника") + '</p></div>' +
      '<span class="location-approx">Примерно</span></div>' +
      '<iframe class="location-map" title="Примерное расположение объекта на карте" loading="lazy" src="' +
      esc(embedUrl) + '"></iframe>' +
      '<div class="location-footer"><span>Положение округлено до примерной области</span>' +
      '<a href="' + esc(mapUrl) + '" target="_blank" rel="noopener noreferrer">Открыть карту</a>' +
      '<a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener noreferrer">Сообщить об ошибке</a>' +
      '<span>© OpenStreetMap contributors</span></div></section>';
  }

  function shell(content) { root.innerHTML = content; }
  async function catalog() {
    const returnTo = window.location.pathname + window.location.search;
    try {
      await api("/api/v1/account/me");
    } catch (error) {
      if (error.status !== 401) {
        shell('<section class="page"><div class="wrap"><div class="panel"><h2>Каталог временно недоступен</h2><p class="muted">Не удалось проверить вход в аккаунт. Обновите страницу чуть позже.</p></div></div></section>');
        return;
      }
      const next = encodeURIComponent(returnTo);
      shell('<section class="hero hero-luxury"><div class="wrap"><div class="hero-top"><div class="hero-copy"><div class="hero-eyebrow">COBALT REALTY · PRIVATE ACCESS</div>' +
        '<h1>Каталог недвижимости —<br><em>для зарегистрированных.</em></h1>' +
        '<p>Объявления, цены, фотографии и подробности объектов доступны после входа. Создайте бесплатный аккаунт, чтобы открыть каталог, сохранять персональные поиски и получать новые предложения.</p>' +
        '<div class="hero-points"><span>Единый каталог источников</span><span>Персональные ленты</span><span>Уведомления о новых объектах</span></div></div>' +
        '<div class="hero-visual" aria-hidden="true"><div class="hero-orbit hero-orbit-a"></div><div class="hero-orbit hero-orbit-b"></div>' +
        '<div class="hero-visual-card"><div class="hero-visual-top"><span>COBALT REALTY</span><span class="hero-live"><i></i> PRIVATE</span></div>' +
        '<div class="hero-visual-line"></div><div class="hero-visual-metric">01 <span>Личный доступ к каталогу</span></div>' +
        '<div class="hero-visual-bottom"><span>COBALT</span><span>REALTY COLLECTION</span></div></div></div></div>' +
        '<div class="filter-box" style="max-width:560px;margin-top:24px"><h2>Откройте полный каталог</h2><p class="muted">Регистрация занимает пару минут. Телефон не требуется.</p>' +
        '<div class="filter-actions"><a class="btn" href="/register?next=' + next + '">Создать аккаунт</a><a class="btn ghost" href="/login?next=' + next + '">Уже есть аккаунт · Войти</a></div></div></div></section>');
      return;
    }
    shell(
      '<section class="hero hero-luxury"><div class="wrap">' +
      '<div class="catalog-intro"><div class="hero-eyebrow"><span class="hero-eyebrow-dot"></span> COBALT REALTY · КАТАЛОГ НЕДВИЖИМОСТИ</div>' +
      '<h1>Найдите недвижимость</h1>' +
      '<p>Квартиры, дома, земельные участки и коммерческие объекты. Сравнивайте предложения из разных источников в одном каталоге.</p></div>' +
      '<p class="hero-search-label">Подберите объект по параметрам</p>' +
      '<form class="filter-box" id="searchForm">' +
      '<div class="filter-grid">' +
      '<label class="filter-field">Город / населённый пункт<select name="city" id="citySelect"><option value="">Все города</option></select></label>' +
      '<label class="filter-field">Регион<select name="region" id="regionSelect"><option value="">Все регионы</option></select></label>' +
      '<label class="filter-field">Тип недвижимости<select name="property_type"><option value="">Любой тип</option><option value="apartment">Квартиры</option><option value="house">Дома</option><option value="land">Участки</option><option value="commercial">Коммерция</option></select></label>' +
      '<label class="filter-field">Тип сделки<select name="deal_type"><option value="">Продажа и аренда</option><option value="sale">Продажа</option><option value="rent">Аренда</option></select></label>' +
      '<label class="filter-field">Сортировка<select name="sort_by"><option value="recent">Сначала новые</option><option value="price_asc">Сначала дешевле</option><option value="price_desc">Сначала дороже</option></select></label>' +
      '<label class="filter-field">Цена от, ₽<input name="min_price" type="number" min="1" step="1" inputmode="numeric" placeholder="Без минимума"></label>' +
      '<label class="filter-field">Цена до, ₽<input name="max_price" type="number" min="1" step="1" inputmode="numeric" placeholder="Без максимума"></label>' +
      '</div>' +
      '<details class="advanced-filter-group"><summary>Основные параметры объекта</summary><div class="filter-grid advanced-filter-grid">' +
      '<label class="filter-field">Район<input name="district" list="districtOptions" maxlength="120" placeholder="Например, Центр"><datalist id="districtOptions"></datalist></label>' +
      '<label class="filter-field">Метро / МЦД<input name="metro" list="metroOptions" maxlength="120" placeholder="Станция метро"><datalist id="metroOptions"></datalist></label>' +
      '<label class="filter-field">Микрорайон<input name="microdistrict" list="microdistrictOptions" maxlength="120" placeholder="Микрорайон"><datalist id="microdistrictOptions"></datalist></label>' +
      '<label class="filter-field">Комнаты<select name="rooms"><option value="">Любое количество</option><option value="1">1 комната</option><option value="2">2 комнаты</option><option value="3">3 комнаты</option><option value="4">4 комнаты</option><option value="5">5 комнат</option></select></label>' +
      '<label class="filter-field">Площадь от, м²<input name="min_area" type="number" min="1" step="0.1" inputmode="decimal" placeholder="От"></label>' +
      '<label class="filter-field">Площадь до, м²<input name="max_area" type="number" min="1" step="0.1" inputmode="decimal" placeholder="До"></label>' +
      '<label class="filter-field">Этаж от<input name="floor_min" type="number" min="0" max="300" step="1"></label>' +
      '<label class="filter-field">Этаж до<input name="floor_max" type="number" min="0" max="300" step="1"></label>' +
      '<label class="filter-field">Этажей в доме от<input name="floors_min" type="number" min="1" max="300" step="1"></label>' +
      '<label class="filter-field">Этажей в доме до<input name="floors_max" type="number" min="1" max="300" step="1"></label>' +
      '<label class="filter-field">Год постройки от<input name="build_year_min" type="number" min="1600" max="2100" step="1"></label>' +
      '<label class="filter-field">Год постройки до<input name="build_year_max" type="number" min="1600" max="2100" step="1"></label>' +
      '</div></details>' +
      '<details class="advanced-filter-group"><summary>Участки, коммерция и условия</summary><div class="filter-grid advanced-filter-grid">' +
      '<label class="filter-field">Площадь участка от, соток<input name="land_area_min" type="number" min="0.1" step="0.1"></label>' +
      '<label class="filter-field">Площадь участка до, соток<input name="land_area_max" type="number" min="0.1" step="0.1"></label>' +
      '<label class="filter-field">Статус земли<select name="land_status" id="landStatusSelect"><option value="">Любой</option></select></label>' +
      '<label class="filter-field">Назначение коммерции<select name="commercial_type"><option value="">Любое</option><option value="office">Офис</option><option value="retail">Торговля</option><option value="free_purpose">Свободное назначение</option><option value="warehouse">Склад</option><option value="manufacturing">Производство</option><option value="catering">Общепит</option><option value="hotel">Гостиница</option><option value="auto_repair">Автосервис</option><option value="building">Здание</option><option value="land">Коммерческая земля</option></select></label>' +
      '<label class="filter-field">Срок аренды<select name="rent_period"><option value="">Любой</option><option value="long">Долгосрочная</option></select></label>' +
      '</div></details>' +
      '<details class="advanced-filter-group"><summary>Источник и продавец</summary><div class="filter-grid advanced-filter-grid">' +
      '<label class="filter-field">Площадка<select name="source"><option value="">Все площадки</option><option value="avito">Avito</option><option value="cian">ЦИАН</option><option value="domclick">Домклик</option><option value="yandex">Яндекс Недвижимость</option><option value="youla">Юла</option><option value="farpost">FarPost</option><option value="move">Move.ru</option><option value="sob">sob.ru</option></select></label>' +
      '<label class="filter-field">Тип продавца<select name="seller_type"><option value="">Любой продавец</option><option value="private">Собственник</option><option value="agency">Агентство</option><option value="developer">Застройщик</option></select></label>' +
      '<label class="filter-field">Публикация за<select name="published_days"><option value="">За всё время</option><option value="1">Последние 24 часа</option><option value="3">3 дня</option><option value="7">7 дней</option><option value="14">14 дней</option><option value="30">30 дней</option><option value="90">90 дней</option></select></label>' +
      '</div></details>' +
      '<div class="filter-bottom"><label class="toggle"><input name="with_photo" type="checkbox" value="true"><span>Только с фотографиями</span></label>' +
      '<label class="toggle"><input name="private_owner_only" type="checkbox" value="true"><span>Только подтверждённые частные собственники</span></label>' +
      '<div class="filter-actions"><button class="btn" type="submit">Найти объекты</button><button class="btn ghost" type="button" id="saveSearch">Сохранить поиск</button><button class="btn text-btn" type="button" id="resetSearch">Сбросить</button></div></div>' +
      '<div id="searchMessage" class="notice hidden" aria-live="polite"></div></form></div></section>' +
      '<section class="section"><div class="wrap"><div class="heading"><div><h2>Объявления о недвижимости</h2>' +
      '<div class="muted">Фотографии, цены и характеристики объектов из разных площадок</div></div><span class="muted" id="count">Загрузка…</span></div>' +
      '<div class="grid" id="cards"><div class="empty">Загружаем каталог…</div></div>' +
      '<div class="load-more-wrap"><button class="btn ghost hidden" id="loadMore" type="button">Показать ещё</button></div></div></section>'
    );

    const form = document.getElementById("searchForm");
    const cards = document.getElementById("cards");
    const count = document.getElementById("count");
    const loadMore = document.getElementById("loadMore");
    const searchMessage = document.getElementById("searchMessage");
    const allowedKeys = ["city", "region", "district", "metro", "microdistrict", "property_type", "deal_type", "min_price", "max_price", "min_area", "max_area", "rooms", "floor_min", "floor_max", "floors_min", "floors_max", "build_year_min", "build_year_max", "land_area_min", "land_area_max", "published_days", "source", "seller_type", "with_photo", "land_status", "commercial_type", "rent_period", "private_owner_only", "sort_by"];
    const regionSelect = form.elements.namedItem("region");
    const citySelect = form.elements.namedItem("city");
    let locationDirectory = { regions: [], cities: [] };
    try {
      locationDirectory = await api("/api/v1/catalog/locations");
      locationDirectory.cities = (locationDirectory.cities || []).map((city, index) => ({
        ...city,
        key: String(index)
      }));
      locationDirectory.regions = locationDirectory.regions || [];
    } catch (error) {
      // The dropdowns remain usable with their default "all" options.
    }

    function locationKey(value) {
      return String(value || "").toLocaleLowerCase("ru-RU")
        .replace(/ё/g, "е")
        .replace(/^\s*(республика|респ\.?)\s+/i, "")
        .replace(/\s+/g, " ")
        .trim();
    }

    regionSelect.innerHTML = '<option value="">Все регионы</option>' +
      locationDirectory.regions.map((region) =>
        '<option value="' + esc(region.value) + '">' + esc(region.value) + '</option>'
      ).join("");

    function updateCityOptions() {
      const previous = citySelect.value;
      const selectedRegion = regionSelect.value;
      const cities = locationDirectory.cities.filter((city) =>
        !selectedRegion || locationKey(city.region) === locationKey(selectedRegion)
      );
      const groups = new Map();
      cities.forEach((city) => {
        if (!groups.has(city.region)) groups.set(city.region, []);
        groups.get(city.region).push(city);
      });
      let options = '<option value="">Все города</option>';
      for (const [region, entries] of groups) {
        options += '<optgroup label="' + esc(region) + '">' + entries.map((city) =>
          '<option value="' + esc(city.key) + '">' + esc(city.value) + '</option>'
        ).join("") + '</optgroup>';
      }
      citySelect.innerHTML = options;
      citySelect.value = cities.some((city) => city.key === previous) ? previous : "";
    }

    let activeFilters = {};
    let loaded = 0;
    let total = 0;
    const pageSize = 30;

    function readForm() {
      const result = {};
      for (const [key, value] of new FormData(form).entries()) {
        if (key === "private_owner_only" || key === "with_photo") {
          result[key] = "true";
        } else if (key === "city") {
          const selected = locationDirectory.cities.find((city) => city.key === String(value));
          if (selected) {
            result.city = selected.value;
            result.region = regionSelect.value || selected.region;
          }
        } else if (String(value).trim() !== "") {
          result[key] = String(value).trim();
        }
      }
      return result;
    }

    function fillForm(params) {
      const requestedRegion = params.get("region") || "";
      const regionMatch = locationDirectory.regions.find((region) =>
        locationKey(region.value) === locationKey(requestedRegion)
      );
      regionSelect.value = regionMatch ? regionMatch.value : "";
      updateCityOptions();
      allowedKeys.forEach((key) => {
        const control = form.elements.namedItem(key);
        if (!control || key === "city" || key === "region") return;
        if (key === "private_owner_only" || key === "with_photo") {
          control.checked = params.get(key) === "true";
        } else {
          control.value = params.get(key) || "";
        }
      });
      const requestedCity = params.get("city") || "";
      const cityMatch = locationDirectory.cities.find((city) =>
        locationKey(city.value) === locationKey(requestedCity) &&
        (!requestedRegion || locationKey(city.region) === locationKey(regionSelect.value))
      );
      citySelect.value = cityMatch ? cityMatch.key : "";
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


    let facetRequestSequence = 0;
    async function updateLocalFacets() {
      const sequence = ++facetRequestSequence;
      const params = new URLSearchParams();
      const selectedCity = locationDirectory.cities.find((city) => city.key === citySelect.value);
      const locality = selectedCity ? selectedCity.value : "";
      const dealType = form.elements.namedItem("deal_type").value;
      if (locality) params.set("locality", locality);
      if (dealType) params.set("deal_type", dealType);
      const query = params.toString();
      const endpoint = "/api/v1/catalog/facets" + (query ? "?" + query : "");
      try {
        const response = await api(endpoint);
        if (sequence !== facetRequestSequence) return;
        const facets = response.items || {};
        function fillDatalist(id, values) {
          const list = document.getElementById(id);
          if (!list) return;
          list.innerHTML = (values || []).map((row) => {
            const value = typeof row === "string" ? row : row.value;
            return value ? '<option value="' + esc(value) + '"></option>' : "";
          }).join("");
        }
        fillDatalist("districtOptions", facets.districts);
        fillDatalist("metroOptions", facets.metros);
        fillDatalist("microdistrictOptions", facets.microdistricts);
        const land = document.getElementById("landStatusSelect");
        if (land) {
          const previous = land.value;
          land.innerHTML = '<option value="">Любой</option>' + (facets.land_statuses || []).map((row) => {
            const value = typeof row === "string" ? row : row.value;
            return value ? '<option value="' + esc(value) + '">' + esc(value) + '</option>' : "";
          }).join("");
          land.value = previous;
        }
      } catch (error) {
        // Facets are convenience suggestions; manual text filters remain available.
      }
    }

    regionSelect.addEventListener("change", () => {
      updateCityOptions();
      updateLocalFacets();
    });
    citySelect.addEventListener("change", () => {
      const selected = locationDirectory.cities.find((city) => city.key === citySelect.value);
      if (selected) {
        regionSelect.value = selected.region;
        updateCityOptions();
        citySelect.value = selected.key;
      }
      updateLocalFacets();
    });
    form.elements.namedItem("deal_type").addEventListener("change", updateLocalFacets);
    updateCityOptions();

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

    function askForSearchName() {
      return new Promise((resolve) => {
        const overlay = document.createElement("div");
        overlay.className = "luxury-modal-backdrop";
        overlay.innerHTML = '<div class="luxury-modal" role="dialog" aria-modal="true" aria-labelledby="saveFeedTitle">' +
          '<div class="auth-kicker">YOUR PROPERTY WATCHLIST</div><h2 id="saveFeedTitle">Сохранить персональную ленту</h2>' +
          '<p>Мы будем отслеживать новые объявления по этим параметрам и присылать подходящие объекты в Telegram.</p>' +
          '<form id="saveFeedForm"><label>Название ленты<input name="name" maxlength="80" minlength="2" required placeholder="Например, Дома в Уфе до 15 млн"></label>' +
          '<div class="luxury-modal-actions"><button type="button" class="btn ghost" id="cancelSaveFeed">Отмена</button><button type="submit" class="btn">Сохранить ленту</button></div></form></div>';
        document.body.appendChild(overlay);
        const input = overlay.querySelector('input[name="name"]');
        const finish = (value) => { overlay.remove(); resolve(value); };
        overlay.querySelector("#cancelSaveFeed").onclick = () => finish(null);
        overlay.addEventListener("click", (event) => { if (event.target === overlay) finish(null); });
        overlay.querySelector("#saveFeedForm").onsubmit = (event) => {
          event.preventDefault();
          finish(input.value.trim());
        };
        input.focus();
      });
    }


    async function load(filters, append) {
      activeFilters = Object.assign({}, filters || {});
      const query = new URLSearchParams(activeFilters);
      query.set("limit", String(pageSize));
      query.set("offset", String(append ? loaded : 0));
      const data = await api("/web/listings?" + query.toString());
      total = data.total;
      const population = data.catalog_population;
      const loadingHistory = population && population.status === "pending";
      const errorHistory = population && population.status === "error";
      const html = data.items.map(card).join("");
      if (append) cards.insertAdjacentHTML("beforeend", html);
      else {
        const emptyTitle = loadingHistory
          ? "Загружаем объявления по направлению: " + esc(population.location)
          : "По этому запросу пока нет объявлений";
        const emptyCopy = loadingHistory
          ? "Запущен фоновый импорт исторических объявлений по всей выбранной географии: квартиры, дома, земля и коммерческая недвижимость, продажа и аренда. Список появится по мере загрузки страниц."
          : errorHistory
            ? "Источник временно ограничил загрузку: " + esc(population.last_error || "ошибка фильтра Metrapi") + ". Фоновая загрузка повторится автоматически после паузы."
            : "В нашей базе пока нет объектов с такими параметрами. Новые публикации и изменения поступают через фоновое обновление каждые 3 минуты.";
        cards.innerHTML = html || '<div class="empty"><b>' + emptyTitle + '</b><p class="muted">' + emptyCopy + '</p></div>';
      }
      loaded = append ? loaded + data.items.length : data.items.length;
      const catalogPending = data.catalog_population && data.catalog_population.status === "pending";
      count.textContent = total
        ? "Показано " + loaded + " из " + total + (catalogPending ? " · Загружаем историю: " + data.catalog_population.location : "")
        : (errorHistory ? "Загрузка приостановлена: " + data.catalog_population.last_error : (catalogPending ? "Начата загрузка истории по " + data.catalog_population.location : "0 объявлений"));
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
      updateCityOptions();
      updateDealOptions();
      const filters = readForm();
      setUrl(filters, false);
      searchMessage.classList.add("hidden");
      loaded = 0;
      load(filters, false).catch(showError);
    });

    document.getElementById("saveSearch").addEventListener("click", async () => {
      activeFilters = readForm();
      const name = await askForSearchName();
      if (name === null) return;
      if (name.trim().length < 2) {
        showSearchMessage("Название должно содержать хотя бы два символа.", true);
        return;
      }
      if (!activeFilters.city && !activeFilters.region) {
        showSearchMessage("Укажите населённый пункт или регион, чтобы сохранить ленту и включить автоматический мониторинг.", true);
        return;
      }
      try {
        await api("/api/v1/account/saved-searches", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: name.trim(), filters: activeFilters })
        });
        showSearchMessage("Лента сохранена. Начальная загрузка объявлений запущена; новые объекты будут отслеживаться автоматически. Подключить Telegram можно в личном кабинете.", false);
      } catch (error) {
        if (error.status === 401) {
          const returnUrl = currentUrl(activeFilters);
          searchMessage.innerHTML = 'Чтобы сохранить ленту, <a href="/register?next=' + encodeURIComponent(returnUrl) + '">создайте аккаунт</a> или <a href="/login?next=' + encodeURIComponent(returnUrl) + '">войдите</a>. Фильтры сохранятся.';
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
    updateLocalFacets();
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
      const govSuitable = isGovSuitable(item);
      const govSuitabilityHtml = govSuitable
        ? '<span class="gov-eligibility-detail">Подходит под ГОС</span>'
        : "";
      const photos = (item.photos || []).map((photo, index) => photoUrl(item, index)).filter(Boolean);
      const seller = item.seller || null;
      const sellerTypeNames = {
        private_owner: "Частник",
        agent: "Агент",
        agency: "Агентство",
        developer: "Застройщик",
        unknown: "Тип не определён"
      };
      const sellerType = seller && seller.seller_type ? seller.seller_type : "unknown";
      const sellerIsConfirmed = Boolean(seller && seller.seller_type === "private_owner" && !seller.needs_review);
      const sellerLabel = seller ? (sellerTypeNames[sellerType] || "Не определён") : "";
      const sellerStatus = sellerLabel;
      const sellerName = seller && (seller.legal_entity_name || seller.display_name)
        ? (seller.legal_entity_name || seller.display_name)
        : "Имя не указано в данных источника";
      const facts = [
        ["Город", p.city], ["Район", p.district],
        ["Тип", typeNames[p.property_type]], ["Площадь", p.area_total_m2 ? p.area_total_m2 + " м²" : ""],
        ["Жилая площадь", p.area_living_m2 ? p.area_living_m2 + " м²" : ""],
        ["Площадь кухни", p.area_kitchen_m2 ? p.area_kitchen_m2 + " м²" : ""],
        ["Комнаты", p.rooms], ["Этаж", p.floor ? p.floor + (p.floors_total ? "/" + p.floors_total : "") : ""],
        ["Год постройки", p.year_built], ["Участок", p.land_area_sotka ? p.land_area_sotka + " сот." : ""],
        ["Улица", [p.street, p.house_number].filter(Boolean).join(", ")],
        ["Кадастровый номер", p.cadastral_number],
        ["Опубликовано на площадке", item.source_published_at ? new Date(item.source_published_at).toLocaleDateString("ru-RU") : null],
        ["Появилось в ленте Metrapi", item.metrapi_event_at ? new Date(item.metrapi_event_at).toLocaleString("ru-RU") : null],
        ["Площадка подтверждала", item.source_last_seen ? new Date(item.source_last_seen).toLocaleString("ru-RU") : null]
      ].filter((fact) => fact[1] !== null && fact[1] !== undefined && fact[1] !== "");
      const attributeNames = {
        apartment_type: "Тип квартиры", building_type: "Тип дома", new_build: "Новостройка",
        renovation: "Ремонт", house_material: "Материал дома", heating: "Отопление",
        communications: "Коммуникации", land_category: "Категория земли",
        permitted_use: "Разрешённое использование", land_status: "Статус участка",
        commercial_type: "Назначение коммерции", commercial_types: "Назначение коммерции",
        commercial_purpose: "Тип коммерческого объекта",
        ceiling_height: "Высота потолков, м", ceiling_height_m: "Высота потолков, м",
        description_source: "Источник описания", source_description: "Источник описания",
        rentable: "Возможность сдачи в аренду", is_rentable: "Возможность сдачи в аренду",
        chute: "Мусоропровод", has_chute: "Мусоропровод",
        locality_type: "Тип населённого пункта",
        update_at: "Дата обновления", updated_at: "Дата обновления",
        railway: "Железнодорожное сообщение", railway_station: "Железнодорожная станция",
        price_unit: "Единица цены",
        price_period: "Период цены", price_per_sqm: "Расчётная цена за м²",
        price_per_sqm_period: "Период цены за м²", price_per_sotka: "Цена за сотку",
        src_price_sqm: "Ставка за м² по площадке", src_price_sqm_period: "Период ставки за м²",
        area_text: "Площадь по объявлению", lease_type: "Тип аренды", deposit: "Залог",
        commission: "Комиссия", parking: "Парковка", bathroom: "Санузел",
        balcony: "Балкон", sale_type: "Тип продажи", microdistrict: "Микрорайон",
        metro: "Метро", metro_minutes: "До метро, мин", metro_mode: "Как добраться",
        condition: "Состояние", house_type: "Тип строения", build_status: "Тип жилья",
        land_area: "Площадь участка", price_per_sqm: "Цена за м²"
      };
      const attributeValueNames = {
        build_status: {
          new: "Новостройка",
          secondary: "Вторичное жильё",
          primary: "Новостройка",
          resale: "Вторичное жильё"
        },
        description_source: {
          feed: "Поисковая выдача",
          card: "Карточка объявления"
        },
        sale_type: {
          free: "Свободная продажа",
          alt: "Альтернатива",
          none: "Не указано"
        },
        metro_mode: {
          walk: "Пешком",
          transport: "На транспорте"
        },
        rent_period: {
          long: "Длительная аренда"
        }
      };
      const hiddenAttributeKeys = new Set([
        "metrapi_group_id", "group_id", "group_spread_m", "source", "source_id",
        "url", "event", "event_seq", "event_at", "first_seen", "last_seen",
        "city", "city_name", "locality", "region", "district", "address",
        "address_alt", "lat", "lon", "area_total", "area_living", "area_kitchen",
        "rooms", "floor", "floors_total", "build_year", "title", "description",
        "published_at", "deal_type", "realty_type", "price", "price_unit", "price_period",
        "seller_type", "seller_type_name", "seller_type_title", "seller_category", "seller_role",
        "seller_name", "seller_company",
        "phone", "phones", "phone_redirect", "phone_ads_count", "phone_checked_at",
        "photos", "price_history", "sources"
      ]);
      Object.entries(p.attributes || {}).forEach(([key, value]) => {
        if (hiddenAttributeKeys.has(key) || value === null || value === undefined || value === "") return;
        const localizeValue = (entry) => {
          if (typeof entry !== "string") return String(entry);
          const normalized = entry.trim().toLowerCase();
          return (attributeValueNames[key] || {})[normalized] || entry;
        };
        let rendered = Array.isArray(value) ? value.map(localizeValue).join(", ") :
          (typeof value === "object" ? "" : localizeValue(value));
        if (!rendered) return;
        if (typeof value === "boolean" || ["rentable", "is_rentable", "chute", "has_chute"].includes(key)) {
          const truthy = value === true || ["true", "1", "yes", "да"].includes(String(value).toLowerCase());
          const falsy = value === false || ["false", "0", "no", "нет"].includes(String(value).toLowerCase());
          if (truthy || falsy) rendered = truthy ? "Да" : "Нет";
        }
        if (["update_at", "updated_at"].includes(key)) {
          const timestamp = new Date(value);
          if (!Number.isNaN(timestamp.getTime())) rendered = timestamp.toLocaleString("ru-RU");
        }
        const label = attributeNames[key] ||
          (/^[\u0400-\u04FF0-9\s-]+$/.test(key) ? key.replace(/_/g, " ") : "Дополнительная характеристика");
        facts.push([label, rendered]);
      });
      const source = safeUrl(item.source_url);
      const photoGallery = photos.length
        ? '<div class="detail-gallery"><div class="gallery-main"><img id="detailMainPhoto" class="detailphoto" src="' + esc(photos[0]) + '" alt="Фотография объекта" loading="eager"><span class="photo-counter" id="photoCounter">1 / ' + photos.length + '</span></div>' +
          (photos.length > 1 ? '<div class="photo-thumbs" aria-label="Фотографии объекта">' + photos.map((photo, index) =>
            '<button type="button" class="photo-thumb ' + (index === 0 ? "active" : "") + '" data-photo-index="' + index + '" aria-label="Показать фото ' + (index + 1) + '"><img src="' + esc(photo) + '" alt="" loading="lazy"></button>'
          ).join("") + '</div>' : "") + '</div>'
        : '<div class="detailphoto no-photo">Фотографии не указаны в источнике</div>';
      const sellerStatusHtml = sellerStatus
        ? '<span class="seller-pill ' + (sellerIsConfirmed ? "verified" : "pending") + '">' + esc(sellerStatus) + '</span>'
        : "";
      const sellerHtml = seller
        ? '<section class="seller-card"><div class="seller-heading"><h3>Продавец</h3>' + sellerStatusHtml + '</div>' +
          '<div class="seller-name">' + esc(sellerName) + '</div>' +
          (sellerLabel ? '<div class="seller-meta">Тип: ' + esc(sellerLabel) + '</div>' : "") +
          (seller.is_manually_reviewed ? '<div class="seller-meta">Решение проверено модератором</div>' : "") +
          '</section>'
        : '<section class="seller-card"><h3>Продавец</h3><p class="muted">Информация о продавце не указана в источнике.</p></section>';
      const history = (item.price_history || []).slice().sort((a,b) =>
        new Date(a.observed_at).getTime() - new Date(b.observed_at).getTime()
      );
      const historyHtml = history.length > 1
        ? '<section class="history-card"><h3>История цены</h3>' + history.slice(-10).map((entry) =>
          '<div class="history-row"><span>' + esc(new Date(entry.observed_at).toLocaleDateString("ru-RU")) + '</span><b>' +
          money(entry.price, entry.currency) + '</b></div>'
        ).join("") + '</section>'
        : "";
      const sourceRows = Array.isArray(item.sources) ? item.sources : [];
      const sourcesHtml = sourceRows.length
        ? '<section class="history-card"><h3>Публикации на площадках (' + sourceRows.length + ')</h3>' +
          sourceRows.map((entry) => {
            const href = safeUrl(entry.source_url);
            const statusName = entry.status === "active" ? "Активно" : entry.status === "withdrawn" ? "Снято" : esc(entry.status || "Статус неизвестен");
            const dates = [
              entry.source_published_at ? "публикация " + new Date(entry.source_published_at).toLocaleDateString("ru-RU") : "",
              entry.metrapi_event_at ? "лента Metrapi " + new Date(entry.metrapi_event_at).toLocaleDateString("ru-RU") : ""
            ].filter(Boolean).join(" · ");
            return '<div class="history-row"><span><b>' + esc(entry.source || "Источник") + '</b><small class="muted" style="display:block">' + statusName + '</small>' +
              (dates ? '<small class="muted" style="display:block">' + esc(dates) + '</small>' : '') + '</span>' +
              '<span><b>' + priceLabel(entry) + '</b>' +
              (href ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" style="display:block">Открыть объявление →</a>' : '') + '</span></div>';
          }).join("") + '</section>'
        : "";
      const detailsHtml = '<div class="detailfacts">' + facts.map((fact) =>
        '<div class="fact"><small>' + esc(fact[0]) + '</small><b>' + esc(fact[1]) + '</b></div>'
      ).join("") + '</div>';
      const locationHtml = locationMap(p);
      const detailAddress = addressLabel(p);
      const detailTransaction = item.deal_type === "rent" ? "Аренда" : "Продажа";
      const detailPublished = item.source_published_at
        ? " · опубликовано " + new Date(item.source_published_at).toLocaleDateString("ru-RU")
        : "";
      const detailSource = String(item.source || "Источник").toUpperCase();
      const sourceAction = source
        ? '<a class="btn source-cta" target="_blank" rel="noopener noreferrer" href="' + esc(source) + '">Перейти к объявлению <span aria-hidden="true">↗</span></a>'
        : '<p class="notice">Ссылка на исходное объявление не передана площадкой.</p>';
      shell('<section class="page listing-detail-page"><div class="wrap">' +
        '<nav class="breadcrumbs"><a href="/">Каталог</a><span>›</span><span>' + esc(typeNames[p.property_type] || "Недвижимость") + '</span><span>›</span><span>' + esc(p.city || p.region || "Объявление") + '</span></nav>' +
        '<header class="listing-detail-header"><div><div class="listing-detail-meta"><span>' + detailTransaction + '</span><span>Источник: ' + esc(detailSource) + '</span>' + (detailPublished ? '<span>' + esc(detailPublished.replace(" · ", "")) + '</span>' : '') + '</div>' +
        '<h1 class="listing-detail-heading">' + esc(titleOf(item)) + '</h1>' +
        (detailAddress ? '<p class="listing-detail-address">' + esc(detailAddress) + '</p>' : '') +
        '</div>' + govSuitabilityHtml + '</header>' +
        '<div class="detailgrid avito-detail-grid"><div class="detail-main-column">' +
        photoGallery +
        '<section class="detail-section"><h2>Характеристики</h2>' + detailsHtml + '</section>' +
        '<section class="detail-section"><h2>Описание</h2><p class="description-text">' + esc(item.description || "Описание не указано в источнике.") + '</p></section>' +
        locationHtml + sourcesHtml + historyHtml +
        '<div class="detail-source-note">Источник данных — ' + esc(detailSource) + '. Контактные данные и условия сделки уточняйте на исходной площадке.</div>' +
        '<p class="notice">Информация о продавце отображается по данным классификации; неподтверждённый статус не означает, что продавец является собственником.</p>' +
        '</div><aside class="detail-aside">' +
        '<section class="listing-price-card"><div class="price-card-kicker">Цена в объявлении</div><div class="listing-detail-price">' + esc(priceLabel(item)) + '</div>' +
        (detailAddress ? '<div class="price-card-address">' + esc(detailAddress) + '</div>' : '') +
        sourceAction +
        '<p class="price-card-hint">Откроется оригинальная публикация на площадке-источнике.</p></section>' +
        sellerHtml +
        '</aside></div></div></section>');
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
      if (error.status === 401) {
        const next = window.location.pathname + window.location.search;
        window.location.replace("/login?next=" + encodeURIComponent(next));
        return;
      }
      shell('<section class="page"><div class="wrap"><div class="panel"><h2>Объявление не найдено</h2><a href="/">Вернуться в каталог</a></div></div></section>');
    }
  }

  function renderAuth(isAdmin) {
    const returnTo = new URLSearchParams(window.location.search).get("next") || "";
    const safeReturnTo = returnTo.startsWith("/") && !returnTo.startsWith("//") && !returnTo.startsWith("/admin") ? returnTo : "";
    const registerHref = "/register" + (safeReturnTo ? "?next=" + encodeURIComponent(safeReturnTo) : "");
    const title = isAdmin ? "Вход администратора" : "Вход пользователя";
    const intro = isAdmin
      ? "Закрытая панель управления Cobalt Realty. Доступ только для администратора."
      : "Личный кабинет пользователя: сохранённые поиски, объявления и уведомления.";
    const switchLink = isAdmin
      ? '<a href="/login">Войти как пользователь</a>'
      : '<a href="' + registerHref + '">Создать аккаунт</a>';
    const credentialField = isAdmin
      ? '<div class="field"><label>Логин администратора</label><input name="login" type="text" autocomplete="username" maxlength="320" placeholder="Логин или имя учётной записи" required></div>'
      : '<div class="field"><label>E-mail</label><input name="email" type="email" autocomplete="username" maxlength="320" required></div>';
    shell('<section class="page"><div class="wrap"><div class="panel"><h1>' + title +
      '</h1><p class="muted">' + intro + '</p><form id="authForm">' +
      credentialField +
      '<div class="field"><label>Пароль</label><input name="password" type="password" autocomplete="current-password" required></div>' +
      '<div id="formError" class="error hidden"></div><button class="btn" type="submit">' +
      (isAdmin ? "Войти в админ-панель" : "Войти в личный кабинет") +
      '</button></form><p class="notice">' + switchLink +
      '</p><p class="muted">' + (isAdmin ? "Доступ к закрытой панели." : "Новый аккаунт открывает личные ленты, сохранённый поиск и уведомления.") + '</p></div></div></section>');
    document.getElementById("authForm").onsubmit = async (event) => {
      event.preventDefault();
      const formData = new FormData(event.target);
      const payload = isAdmin
        ? { login: formData.get("login"), password: formData.get("password") }
        : Object.fromEntries(formData.entries());
      try {
        await api(isAdmin ? "/api/v1/admin/login" : "/api/v1/account/login", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
        });
        const safeNext = safeReturnTo || (isAdmin ? "/admin" : "/dashboard");
        window.location.href = safeNext;
      } catch (error) { showError(error); }
    };
  }

  function renderRegister() {
    shell('<section class="page auth-page"><div class="wrap"><div class="panel auth-panel"><div class="auth-kicker">COBALT REALTY · PRIVATE ACCESS</div>' +
      '<h1>Создайте аккаунт</h1><p class="muted">Сохраняйте персональные ленты недвижимости и получайте новые подходящие объявления в Telegram.</p>' +
      '<form id="registerForm"><div class="field"><label>Ваше имя</label><input name="display_name" autocomplete="name" minlength="2" maxlength="100" required placeholder="Как к вам обращаться"></div>' +
      '<div class="field"><label>E-mail</label><input name="email" type="email" autocomplete="email" maxlength="320" required placeholder="name@example.com"></div>' +
      '<div class="field"><label>Пароль</label><input name="password" type="password" autocomplete="new-password" minlength="10" maxlength="200" required placeholder="Не менее 10 символов"></div>' +
      '<div class="field"><label>Повторите пароль</label><input name="password_confirm" type="password" autocomplete="new-password" minlength="10" maxlength="200" required placeholder="Повторите пароль"></div>' +
      '<div id="formError" class="error hidden" role="alert"></div><button class="btn auth-submit" type="submit">Создать личный аккаунт</button></form>' +
      '<p class="notice">Уже есть аккаунт? <a href="/login">Войти</a></p></div></div></section>');
    document.getElementById("registerForm").onsubmit = async (event) => {
      event.preventDefault();
      const formData = new FormData(event.target);
      const password = String(formData.get("password") || "");
      if (password !== String(formData.get("password_confirm") || "")) {
        showError(new Error("Пароли не совпадают."));
        return;
      }
      const payload = {
        display_name: formData.get("display_name"),
        email: formData.get("email"),
        password,
      };
      const submit = event.target.querySelector('button[type="submit"]');
      submit.disabled = true;
      try {
        await api("/api/v1/account/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        const requested = new URLSearchParams(window.location.search).get("next") || "";
        const safeNext = requested.startsWith("/") && !requested.startsWith("//") && !requested.startsWith("/admin")
          ? requested : "/dashboard";
        window.location.href = safeNext;
      } catch (error) {
        showError(error);
        submit.disabled = false;
      }
    };
  }
  async function dashboard() {
    try {
      const me = await api("/api/v1/account/me");
      if (me.is_admin) { window.location.replace("/admin"); return; }
      const data = await api("/api/v1/account/api-keys");
      const searches = await api("/api/v1/account/saved-searches");
      shell('<section class="page"><div class="wrap"><div class="heading"><div><h1>Личный кабинет</h1>' +
        '<p class="muted">Здравствуйте, ' + esc(me.display_name) + '</p>' + (me.is_admin ? '<p><a href="/admin">Открыть администрирование →</a></p>' : '') + '</div>' +
        '<button class="btn" id="logout">Выйти</button></div>' +
        '<div class="panel" style="max-width:none"><div class="heading"><div><h2>Сохранённые поиски</h2><p class="muted">Ваши фильтры доступны после входа с любого устройства.</p></div></div>' +
        '<div id="savedSearchList"></div></div>' +
        '<div class="panel" style="max-width:none"><div class="heading"><div><h2>Telegram-уведомления</h2><p class="muted">Подключите личный Telegram. Новые объявления и изменения цены будут приходить по вашим сохранённым поискам.</p></div></div><div id="telegramPanel"><p class="notice">Проверяем подключение…</p></div></div>' +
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

      async function renderTelegramPanel() {
        const panel = document.getElementById("telegramPanel");
        try {
          const telegram = await api("/api/v1/account/telegram");
          panel.innerHTML = telegram.linked
            ? '<p class="success">Telegram подключён' + (telegram.username ? ' · @' + esc(telegram.username) : '') + '</p><button class="btn ghost" id="refreshTelegram" type="button">Обновить статус</button><button class="btn text-btn" id="unlinkTelegram" type="button">Отключить Telegram</button>'
            : '<p class="muted">Telegram пока не подключён.</p><button class="btn" id="connectTelegram" type="button">Подключить Telegram</button><div id="telegramLinkMessage" class="notice hidden"></div>';
          const connect = document.getElementById("connectTelegram");
          if (connect) connect.onclick = async () => {
            connect.disabled = true;
            try {
              const result = await api("/api/v1/account/telegram/link", { method: "POST" });
              const target = document.getElementById("telegramLinkMessage");
              target.innerHTML = '<a class="btn" href="' + esc(result.url) + '" target="_blank" rel="noopener noreferrer">Открыть Telegram и нажать Start</a><p class="notice">Ссылка действует 20 минут. После нажатия Start обновите статус на этой странице.</p>';
              target.classList.remove("hidden");
            } catch (error) { window.alert(error.message); }
            finally { connect.disabled = false; }
          };
          const refresh = document.getElementById("refreshTelegram");
          if (refresh) refresh.onclick = renderTelegramPanel;
          const unlink = document.getElementById("unlinkTelegram");
          if (unlink) unlink.onclick = async () => {
            if (!window.confirm("Отключить Telegram для этого аккаунта?")) return;
            await api("/api/v1/account/telegram", { method: "DELETE" });
            await renderTelegramPanel();
          };
        } catch (error) {
          panel.innerHTML = '<p class="notice">Не удалось проверить Telegram: ' + esc(error.message) + '</p>';
        }
      }
      renderTelegramPanel();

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

  async function partnerFeeds() {
    const sourceLabels = {avito:"Avito",cian:"Циан",domclick:"Домклик",yandex:"Яндекс",yandex_realty:"Яндекс Недвижимость",youla:"Юла"};
    const statusLabels = {not_run:"Ещё не запускалась",running:"Выполняется",succeeded:"Успешно",partial:"Частично",failed:"Ошибка"};
    async function showLogin(message) {
      shell('<section class="page"><div class="wrap moderation-wrap"><div class="panel"><h1>Партнёрские ленты</h1><p class="muted">Управление загрузкой объявлений, которые партнёр вправе передавать Cobalt Realty.</p>' +
        (message ? '<div class="error" role="alert">' + esc(message) + '</div>' : '') +
        '<form id="feedModeratorLogin"><label class="filter-field">Ключ администратора<input name="admin_key" type="password" autocomplete="current-password" maxlength="1024" required></label><button class="btn" type="submit" style="margin-top:14px">Войти в модерацию</button></form></div></div></section>');
      document.getElementById("feedModeratorLogin").onsubmit = async (e) => {
        e.preventDefault(); const field=e.target.elements.namedItem("admin_key"); const key=field.value; field.value="";
        try { await api("/api/v1/moderation/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({admin_key:key})}); await loadFeeds(); }
        catch(error){showLogin(error.message);}
      };
    }
    async function loadFeeds() {
      shell('<section class="page"><div class="wrap partner-feed-wrap"><div class="panel">Загрузка реестра лент…</div></div></section>');
      try {
        await api("/api/v1/moderation/session");
        const data=await api("/api/v1/moderation/feeds?limit=100");
        const dateText=(v)=>{if(!v)return "—";const d=new Date(v);return Number.isNaN(d.getTime())?"—":d.toLocaleString("ru-RU")};
        const summary=(r)=>!r?'<span class="muted">Запусков пока не было</span>':'<div class="feed-stats"><span>Всего: <b>'+esc(r.total_items)+'</b></span><span>Новых: <b>'+esc(r.created_count)+'</b></span><span>Обновлено: <b>'+esc(r.updated_count)+'</b></span><span>Отклонено: <b>'+esc(r.rejected_count)+'</b></span></div>';
        const errors=(items)=>(items||[]).length?'<ul class="feed-history-errors">'+items.slice(0,5).map(x=>'<li>Строка '+esc(Number(x.index)+1)+' · '+esc(x.source||"")+': '+esc(x.error||"Ошибка")+'</li>').join("")+'</ul>':"";
        const cards=(data.items||[]).map(feed=>{
          const st=feed.last_status||"not_run";
          const chips=(feed.source_keys||[]).map(k=>'<span class="feed-chip">'+esc(sourceLabels[k]||k)+'</span>').join("");
          const yrlOptions=(feed.source_keys||[]).map(k=>'<option value="'+esc(k)+'">'+esc(sourceLabels[k]||k)+'</option>').join("");
          const r=feed.latest_run;
          return '<article class="feed-card" data-feed-id="'+esc(feed.id)+'"><div class="feed-head"><div><h2>'+esc(feed.name)+'</h2><div class="feed-meta">'+esc(feed.partner_name)+' · основание: '+esc(feed.authorization_reference)+'</div></div><span class="feed-status '+esc(st)+'">'+esc(statusLabels[st]||st)+'</span></div>' +
            '<div class="feed-chips">'+chips+'</div><div class="feed-stats"><span>Последний запуск: <b>'+esc(dateText(feed.last_run_at))+'</b></span><span>Успешная загрузка: <b>'+esc(dateText(feed.last_success_at))+'</b></span><span>Состояние: <b>'+(feed.is_active?"Включена":"Отключена")+'</b></span></div>' +
            (feed.last_error?'<div class="notice">'+esc(feed.last_error)+'</div>':"")+
            '<div class="feed-actions"><button class="btn ghost feed-toggle" type="button" data-active="'+(feed.is_active?"true":"false")+'">'+(feed.is_active?"Отключить ленту":"Включить ленту")+'</button><button class="btn ghost feed-history-button" type="button">История запусков</button></div>' +
            '<form class="feed-import" data-feed-id="'+esc(feed.id)+'"><label class="filter-field">JSON с нормализованными объявлениями<textarea name="payload" required spellcheck="false" placeholder=\'{"items":[{"source":"avito","source_listing_id":"partner-123", ...}]}\'></textarea></label>' +
            '<div class="feed-hint">До 100 объявлений за один запуск. Каждое объявление должно содержать source_listing_id и соответствовать схеме ListingCreateRequest. Данные отправляются только после нажатия кнопки.</div><button class="btn" type="submit"'+(feed.is_active?"":" disabled")+'>Загрузить партию</button><div class="feed-run-result" aria-live="polite">'+summary(r)+errors(r&&r.errors)+'</div></form>' +
            '<form class=\"feed-yrl-import\" data-feed-id=\"'+esc(feed.id)+'\"><div class=\"feed-create-grid\"><label class=\"filter-field\">Площадка<select name=\"source\">'+yrlOptions+'</select></label>' +
            '<label class=\"filter-field\">Файл YRL/XML<input type=\"file\" name=\"xml_file\" accept=\".xml,text/xml,application/xml\" required></label></div>' +
            '<div class=\"feed-hint\">Загрузите файл, полученный непосредственно от партнёра. До 5 МиБ и 100 объявлений; файл не скачивается с портала автоматически. Сначала будет предпросмотр без записи в каталог.</div>' +
            '<button class=\"btn\" type=\"submit\"'+(feed.is_active?"":" disabled")+'">Предварительно проверить YRL</button><div class=\"feed-run-result\" aria-live=\"polite\"></div></form>' +
            '<div class=\"feed-history hidden\"></div></article>';
        }).join("");
        const options=Object.entries(sourceLabels).map(([k,v])=>'<label class="feed-source"><input type="checkbox" name="source_keys" value="'+esc(k)+'"> '+esc(v)+'</label>').join("");
        shell('<section class="page"><div class="wrap partner-feed-wrap"><div class="heading"><div><h1>Партнёрские ленты</h1><p class="muted">Управляйте разрешёнными источниками и загрузкой объявлений.</p></div><div class="filter-actions"><a class="btn ghost" href="/moderation">Продавцы</a><a class="btn ghost" href="/moderation/properties">Дубли объектов</a><button class="btn ghost" id="feedModeratorLogout" type="button">Завершить сессию</button></div></div>' +
          '<div class="panel feed-create"><h2>Подключить партнёра</h2><p class="feed-hint">Сначала вручную проверьте договор и права на передачу, обработку и показ объявлений. Номер основания лишь фиксируется в журнале и сам по себе не подтверждает права.</p><form id="partnerFeedCreate"><div class="feed-create-grid">' +
          '<label class="filter-field">Название ленты<input name="name" minlength="3" maxlength="120" required placeholder="Например, Агентство Альфа — Уфа"></label><label class="filter-field">Партнёр<input name="partner_name" minlength="2" maxlength="160" required placeholder="Название партнёра"></label><label class="filter-field">Номер договора / ссылка на основание<input name="authorization_reference" minlength="8" maxlength="300" required placeholder="contract-2026-001"></label></div>' +
          '<div class="filter-field">Разрешённые источники</div><div class="feed-sources">'+options+'</div><button class="btn" type="submit">Зарегистрировать ленту</button><span class="merge-status" id="feedCreateStatus" aria-live="polite"></span></form></div>' +
          '<div class="heading"><div><h2>Зарегистрированные ленты</h2><p class="muted">Каждая партия проходит проверку и получает отдельную запись в истории.</p></div><span class="muted">'+esc(data.total||0)+' шт.</span></div><div class="feed-list">'+(cards||'<div class="empty"><b>Партнёрских лент пока нет</b><p class="muted">Создайте запись выше после проверки прав и получения согласованного формата данных.</p></div>')+'</div></div></section>');
        document.getElementById("feedModeratorLogout").onclick=async()=>{try{await api("/api/v1/moderation/session",{method:"DELETE"})}catch(e){}showLogin("")};
        document.getElementById("partnerFeedCreate").onsubmit=async(e)=>{
          e.preventDefault();const form=e.target;const values=new FormData(form);const payload=Object.fromEntries(values.entries());payload.source_keys=values.getAll("source_keys");
          const status=document.getElementById("feedCreateStatus");if(!payload.source_keys.length){status.textContent="Выберите хотя бы один источник.";return}
          const button=form.querySelector('button[type="submit"]');button.disabled=true;status.textContent="Сохраняем…";
          try{await api("/api/v1/moderation/feeds",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});await loadFeeds()}
          catch(error){status.textContent=error.message;button.disabled=false}
        };
        document.querySelectorAll(".feed-toggle").forEach(button=>button.onclick=async()=>{
          const feedId=button.closest(".feed-card").dataset.feedId;button.disabled=true;
          try{await api("/api/v1/moderation/feeds/"+encodeURIComponent(feedId),{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({is_active:button.dataset.active!=="true"})});await loadFeeds()}
          catch(error){window.alert(error.message);button.disabled=false}
        });
        document.querySelectorAll(".feed-import").forEach(form=>form.onsubmit=async(e)=>{
          e.preventDefault();const field=form.elements.namedItem("payload");const out=form.querySelector(".feed-run-result");const button=form.querySelector('button[type="submit"]');let parsed;
          try{parsed=JSON.parse(field.value.trim());if(Array.isArray(parsed))parsed={items:parsed};if(!parsed||!Array.isArray(parsed.items)||parsed.items.length<1||parsed.items.length>100)throw new Error("Нужен массив items от 1 до 100 объявлений.")}
          catch(error){out.textContent=error instanceof SyntaxError?"Некорректный JSON.":error.message;return}
          button.disabled=true;out.textContent="Проверяем и загружаем партию…";
          try{const result=await api("/api/v1/moderation/feeds/"+encodeURIComponent(form.dataset.feedId)+"/runs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({items:parsed.items})});out.innerHTML=summary(result.run)+errors(result.run.errors);await loadFeeds()}
          catch(error){out.textContent=error.message;button.disabled=false}
        });
        document.querySelectorAll(".feed-yrl-import").forEach(form=>form.onsubmit=async(e)=>{
          e.preventDefault();
          const fileInput=form.elements.namedItem("xml_file");
          const file=fileInput.files&&fileInput.files[0];
          const sourceInput=form.elements.namedItem("source");
          const source=sourceInput.value;
          const out=form.querySelector(".feed-run-result");
          const previewButton=form.querySelector("button[type=submit]");
          const invalidatePreview=()=>{
            const confirmButton=out.querySelector(".yrl-confirm-import");
            if(confirmButton){
              confirmButton.remove();
              out.insertAdjacentHTML("beforeend",'<div class="notice">Файл или площадка изменились. Проверьте файл заново.</div>');
            }
          };
          fileInput.addEventListener("change",invalidatePreview);
          sourceInput.addEventListener("change",invalidatePreview);
          if(!file){out.textContent="Выберите XML-файл партнёра.";return}
          if(file.size>5*1024*1024){out.textContent="Файл превышает лимит 5 МиБ.";return}
          previewButton.disabled=true;
          out.textContent="Проверяем файл без записи в каталог…";
          try{
            const xml=await file.text();
            const preview=await api("/api/v1/moderation/feeds/"+encodeURIComponent(form.dataset.feedId)+"/runs/yrl/preview",{
              method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source,xml})
            });
            const currentFile=fileInput.files&&fileInput.files[0];
            if(currentFile!==file || sourceInput.value!==source){
              out.textContent="Файл или площадка изменились во время проверки. Запустите предпросмотр заново.";
              return;
            }
            const rows=(preview.items||[]).map(item=>{
              const address=[item.city,item.street,item.house_number,item.unit_number].filter(Boolean).join(", ");
              const details=[item.area_total_m2?item.area_total_m2+" м²":"",item.rooms?item.rooms+" комн.":""].filter(Boolean).join(" · ");
              return '<div class="feed-history-row"><b>'+esc(item.property_type)+'</b> · '+esc(address||"Адрес не распознан")+'<br>'+esc(money(item.price,item.currency))+(details?" · "+esc(details):"")+(item.photo_count?" · "+esc(item.photo_count)+" фото":"")+'</div>';
            }).join("");
            const rowErrors=(preview.errors||[]).slice(0,8).map(item=>'<li>Строка '+esc(Number(item.index)+1)+': '+esc(item.error||"Ошибка проверки")+'</li>').join("");
            out.innerHTML='<div class="feed-stats"><span>В файле: <b>'+esc(preview.total_offers)+'</b></span><span>Корректных: <b>'+esc(preview.valid_count)+'</b></span><span>Отклонено: <b>'+esc(preview.rejected_count)+'</b></span></div>'+(rows?'<div class="feed-history">'+rows+'</div>':"")+(rowErrors?'<ul class="feed-history-errors">'+rowErrors+'</ul>':"")+(preview.valid_count?'<p class="feed-hint">Предпросмотр ничего не записал. Импорт будет выполнен только после отдельного подтверждения.</p>':'<div class="notice">Нет корректных объявлений для импорта.</div>');
            if(preview.valid_count>0){
              const confirmButton=document.createElement("button");
              confirmButton.type="button";confirmButton.className="btn yrl-confirm-import";
              confirmButton.textContent="Подтвердить импорт "+preview.valid_count+" объявлений";
              confirmButton.onclick=async()=>{
                const currentFile=fileInput.files&&fileInput.files[0];
                if(currentFile!==file || sourceInput.value!==source){
                  invalidatePreview();
                  return;
                }
                confirmButton.disabled=true;previewButton.disabled=true;
                try{
                  const result=await api("/api/v1/moderation/feeds/"+encodeURIComponent(form.dataset.feedId)+"/runs/yrl",{
                    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source,xml})
                  });
                  out.innerHTML=summary(result.run)+errors(result.run.errors);
                  await loadFeeds();
                }catch(error){out.textContent=error.message;confirmButton.disabled=false;previewButton.disabled=false}
              };
              out.appendChild(confirmButton);
            }
          }catch(error){out.textContent=error.message}
          finally{previewButton.disabled=false}
        });
        document.querySelectorAll(".feed-history-button").forEach(button=>button.onclick=async()=>{
          const card=button.closest(".feed-card");const box=card.querySelector(".feed-history");if(!box.classList.contains("hidden")){box.classList.add("hidden");return}
          button.disabled=true;
          try{const result=await api("/api/v1/moderation/feeds/"+encodeURIComponent(card.dataset.feedId)+"/runs?limit=20");box.innerHTML=result.items.map(r=>'<div class="feed-history-row"><b>'+esc(statusLabels[r.status]||r.status)+'</b> · '+esc(dateText(r.started_at))+summary(r)+errors(r.errors)+'</div>').join("")||'<p class="muted">Запусков пока нет.</p>';box.classList.remove("hidden")}
          catch(error){box.textContent=error.message;box.classList.remove("hidden")}finally{button.disabled=false}
        });
      } catch(error) {if(error.status===401)showLogin("Сессия истекла. Войдите снова.");else showLogin(error.message)}
    }
    try{await api("/api/v1/moderation/session");await loadFeeds()}catch(error){showLogin(error.status===401?"":error.message)}
  }

  async function nav() {
    const link = document.getElementById("auth");
    const registerLink = document.getElementById("registerNav");
    try {
      const me = await api("/api/v1/account/me");
      if (link && me.is_admin) {
        link.style.display = "none";
        if (registerLink) registerLink.style.display = "none";
      } else if (link) {
        link.textContent = "Мой кабинет";
        link.href = "/dashboard";
        if (registerLink) registerLink.style.display = "none";
      }
    } catch (error) {
      // Visitors see only ordinary account sign-in and registration.
    }
  }
  nav();
  if (path === "/admin/login") renderAuth(true);
  else if (path === "/login") renderAuth(false);
  else if (path === "/register") renderRegister();
  else if (path === "/dashboard") dashboard();
  else if (path === "/moderation") moderation();
  else if (path === "/moderation/properties") propertyModeration();
  else if (path === "/moderation/feeds") partnerFeeds();
  else if (path.indexOf("/listing/") === 0) detail(path.split("/").pop());
  else catalog();
})();