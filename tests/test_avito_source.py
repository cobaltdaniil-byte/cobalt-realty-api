from app.sources.avito import (
    AvitoCard,
    AvitoSearchConfig,
    _price_value,
    _title_attributes,
    card_to_payload,
    parse_search_html,
    parse_next_search_page_url,
    import_avito_search_page,
    AvitoSourceError,
    parse_search_rss,
    parse_sitemap_index,
    select_realty_item_sitemap_url,
)


HTML_FIXTURE = """
<html><body>
<div data-marker="item" data-item-id="12345678901">
  <a href="/ufa/kvartiry/prodam/2-k-kvartira-45-m2-12345678901">
    <h3 data-marker="item-title">2-к. квартира, 45 м², 4/9 эт.</h3>
  </a>
  <span data-marker="item-price">5 700 000 ₽</span>
  <div data-marker="item-address">Уфа, Советский район</div>
  <p data-marker="item-description">Пример текста карточки для модульного теста.</p>
  <img src="https://images.avito.ru/example-photo.jpg">
</div>
</body></html>
"""


def test_parse_public_search_cards_extracts_real_source_fields():
    cards = parse_search_html(HTML_FIXTURE)
    assert len(cards) == 1
    card = cards[0]
    assert card.source_listing_id == "12345678901"
    assert card.title.startswith("2-к. квартира")
    assert card.url == "https://www.avito.ru/ufa/kvartiry/prodam/2-k-kvartira-45-m2-12345678901"
    assert card.price_text == "5 700 000 ₽"
    assert card.address == "Уфа, Советский район"
    assert card.photos == ["https://images.avito.ru/example-photo.jpg"]


def test_parse_search_html_ignores_non_listing_and_missing_identity_cards():
    html = """
    <div data-marker="item"><h3 data-marker="item-title">No ID</h3></div>
    <div data-marker="banner"><h3>Banner card</h3></div>
    """
    assert parse_search_html(html) == []


def test_price_parser_rejects_missing_or_ambiguous_values():
    assert _price_value("5 700 000 ₽") == 5700000
    assert _price_value("12 000 ₽ в месяц") == 12000
    assert _price_value("Цена договорная") is None
    assert _price_value("2-к квартира") is None


def test_title_parser_extracts_room_area_and_floor_without_guessing():
    assert _title_attributes("2-к. квартира, 45,5 м², 4/9 эт.") == (2, 45.5, 4)
    assert _title_attributes("Студия, 26 м²") == (None, 26.0, None)


def test_card_normalizes_to_existing_cobalt_listing_contract():
    card = AvitoCard(
        source_listing_id="12345678901",
        title="2-к. квартира, 45 м², 4/9 эт.",
        url="https://www.avito.ru/ufa/listing-12345678901",
        price_text="5 700 000 ₽",
        address="Уфа, Советский район",
        description="Собственник продаёт квартиру",
        seller_label="Собственник",
        photos=["https://images.avito.ru/example-photo.jpg"],
    )
    payload = card_to_payload(card, AvitoSearchConfig())
    assert payload is not None
    assert payload.source == "avito"
    assert payload.source_listing_id == "12345678901"
    assert payload.price == 5700000
    assert payload.property_type.value == "apartment"
    assert payload.deal_type.value == "sale"
    assert payload.city == "Уфа"
    assert payload.rooms == 2
    assert payload.area_total_m2 == 45.0


def test_parser_keeps_multiple_cards_separate_when_cards_contain_void_image_tags():
    html = """
    <html><body>
      <div data-marker="item" data-item-id="11111111111">
        <a href="/ufa/kvartiry/prodam/first-11111111111">
          <h3 data-marker="item-title"><span>1-к.</span> квартира, 35 м²</h3>
        </a>
        <span data-marker="item-price">4 100 000 ₽</span>
        <img src="https://images.avito.ru/first.jpg">
      </div>
      <div data-marker="item" data-item-id="22222222222">
        <a href="/ufa/kvartiry/prodam/second-22222222222">
          <h3 data-marker="item-title">2-к. квартира, 48 м²</h3>
        </a>
        <span data-marker="item-price">5 200 000 ₽</span>
        <img src="https://images.avito.ru/second.jpg">
      </div>
    </body></html>
    """
    cards = parse_search_html(html)
    assert len(cards) == 2
    assert [card.source_listing_id for card in cards] == ["11111111111", "22222222222"]
    assert [card.price_text for card in cards] == ["4 100 000 ₽", "5 200 000 ₽"]
    assert cards[0].photos == ["https://images.avito.ru/first.jpg"]
    assert cards[1].photos == ["https://images.avito.ru/second.jpg"]


RSS_FIXTURE = """
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <item>
      <title><![CDATA[2-к. квартира, 45 м², 4/9 эт.]]></title>
      <link>https://www.avito.ru/ufa/kvartiry/prodam/2-k-kvartira-45-m2-12345678901</link>
      <guid>12345678901</guid>
      <description><![CDATA[<p>Цена: 5 700 000 ₽</p><p>Уфа, Советский район</p><p>Продаётся квартира</p><img src="https://images.avito.ru/rss-photo.jpg">]]></description>
      <address>Уфа, Советский район</address>
      <author>Частное лицо</author>
      <enclosure url="https://images.avito.ru/rss-photo.jpg" type="image/jpeg"/>
    </item>
  </channel>
</rss>
"""


def test_parse_rss_feed_maps_real_listing_fields_without_guessing():
    cards = parse_search_rss(RSS_FIXTURE)
    assert len(cards) == 1
    card = cards[0]
    assert card.source_listing_id == "12345678901"
    assert card.title == "2-к. квартира, 45 м², 4/9 эт."
    assert card.url.endswith("12345678901")
    assert card.price_text == "5 700 000 ₽"
    assert card.address == "Уфа, Советский район"
    assert card.seller_label == "Частное лицо"
    assert card.photos == ["https://images.avito.ru/rss-photo.jpg"]
    payload = card_to_payload(card, AvitoSearchConfig(), "avito-public-rss-0.1")
    assert payload is not None
    assert payload.source == "avito"
    assert payload.price == 5700000
    assert payload.attributes.model_dump()["source_parser"] == "avito-public-rss-0.1"


def test_parse_rss_feed_ignores_non_avito_links_and_entries_without_stable_ids():
    xml = """
    <rss><channel>
      <item><title>Other site</title><link>https://example.com/12345678901</link><guid>12345678901</guid></item>
      <item><title>No ID</title><link>https://www.avito.ru/ufa/flat</link><guid>text-guid</guid></item>
    </channel></rss>
    """
    assert parse_search_rss(xml) == []


def test_parse_rss_feed_rejects_malformed_xml():
    from app.sources.avito import AvitoSourceError
    import pytest
    with pytest.raises(AvitoSourceError) as error:
        parse_search_rss("<rss><channel>")
    assert error.value.kind == "invalid_feed"


def test_parse_avito_sitemap_index_reports_realty_shards_without_fetching_them():
    xml = """
    <?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://www.avito.ru/sitemap/site/item_kvartiry_24_0.xml.gz</loc></sitemap>
      <sitemap><loc>https://www.avito.ru/sitemap/site/item_doma_i_dachi_25_0.xml.gz</loc></sitemap>
      <sitemap><loc>https://www.avito.ru/sitemap/site/item_electronics_21_0.xml.gz</loc></sitemap>
      <sitemap><loc>https://www.avito.ru/sitemap/site/canonical_serp_kvartiry_24_0_0.xml.gz</loc></sitemap>
      <sitemap><loc>https://example.com/foreign.xml</loc></sitemap>
    </sitemapindex>
    """
    result = parse_sitemap_index(xml)
    assert result["sitemap_count"] == 4
    assert result["realty_named_sitemap_count"] == 3
    assert result["realty_item_sitemap_count"] == 2
    assert result["realty_canonical_serp_sitemap_count"] == 1
    assert result["realty_other_sitemap_count"] == 0
    assert result["rejected_external_count"] == 1
    assert len(result["realty_item_urls"]) == 2
    assert len(result["realty_serp_urls"]) == 1
    assert all("avito.ru" in url for url in result["realty_item_samples"] + result["realty_serp_samples"])


def test_parse_avito_sitemap_index_rejects_urlset_and_malformed_xml():
    import pytest
    from app.sources.avito import AvitoSourceError

    with pytest.raises(AvitoSourceError) as wrong_type:
        parse_sitemap_index("<urlset/>")
    assert wrong_type.value.kind == "unexpected_sitemap_type"

    with pytest.raises(AvitoSourceError) as malformed:
        parse_sitemap_index("<sitemapindex>")
    assert malformed.value.kind == "invalid_sitemap"


def test_select_realty_item_sitemap_prefers_housing_item_map():
    urls = [
        "https://www.avito.ru/sitemap/site/item_dlya_doma_i_dachi_2_0.xml.gz",
        "https://www.avito.ru/sitemap/site/item_doma_dachi_kottedzhi_25_0.xml.gz",
        "https://www.avito.ru/sitemap/site/item_electronics_21_0.xml.gz",
    ]
    assert select_realty_item_sitemap_url(urls) == urls[1]
    assert select_realty_item_sitemap_url([]) is None



def _avito_page_with_listing(listing_id: str, next_page: str | None = None) -> str:
    next_link = f'<a href="{next_page}">Следующая</a>' if next_page else ""
    return f"""
    <html><body>
      <div data-marker="item" data-item-id="{listing_id}">
        <a href="/ufa/kvartiry/prodam/flat-{listing_id}">
          <h3 data-marker="item-title">2-к квартира, 45 м²</h3>
        </a>
        <span data-marker="item-price">5 700 000 ₽</span>
      </div>
      {next_link}
    </body></html>
    """


def test_parse_next_search_page_url_accepts_only_same_search_path_and_forward_page():
    html = """
    <a href="?p=1">Previous</a>
    <a href="?p=3">Page 3</a>
    <a href="https://example.com/ufa/kvartiry/prodam?p=4">External</a>
    <a href="/ufa/kvartiry/arenda?p=5">Other search</a>
    """
    assert parse_next_search_page_url(
        html,
        "https://www.avito.ru/ufa/kvartiry/prodam?p=2",
    ) == "https://www.avito.ru/ufa/kvartiry/prodam?p=3"


def test_import_avito_search_page_follows_bounded_pagination(monkeypatch):
    first_url = "https://www.avito.ru/ufa/kvartiry/prodam"
    second_url = first_url + "?p=2"
    documents = {
        first_url: _avito_page_with_listing("12345678901", "?p=2"),
        second_url: _avito_page_with_listing("12345678902"),
    }
    fetched = []

    def fetch(url: str, timeout: int) -> str:
        fetched.append(url)
        return documents[url]

    monkeypatch.setattr("app.sources.avito._fetch_html", fetch)
    monkeypatch.setattr("app.sources.avito.card_to_payload", lambda *args: None)
    monkeypatch.setattr("app.sources.avito.time.sleep", lambda _seconds: None)

    result = import_avito_search_page(
        None,
        AvitoSearchConfig(search_url=first_url, max_pages=5, page_delay_seconds=0),
    )

    assert fetched == [first_url, second_url]
    assert result["status"] == "ok"
    assert result["pages_requested"] == 2
    assert result["found"] == 2
    assert result["skipped"] == 2


def test_import_avito_search_page_keeps_first_page_when_next_page_is_blocked(monkeypatch):
    first_url = "https://www.avito.ru/ufa/kvartiry/prodam"
    second_url = first_url + "?p=2"
    fetched = []

    def fetch(url: str, timeout: int) -> str:
        fetched.append(url)
        if url == second_url:
            raise AvitoSourceError("blocked", "Avito returned HTTP 429", 429)
        return _avito_page_with_listing("12345678901", "?p=2")

    monkeypatch.setattr("app.sources.avito._fetch_html", fetch)
    monkeypatch.setattr("app.sources.avito.card_to_payload", lambda *args: None)
    monkeypatch.setattr("app.sources.avito.time.sleep", lambda _seconds: None)

    result = import_avito_search_page(
        None,
        AvitoSearchConfig(search_url=first_url, max_pages=5, page_delay_seconds=0),
    )

    assert fetched == [first_url, second_url]
    assert result["status"] == "partial"
    assert result["pages_requested"] == 1
    assert result["found"] == 1
    assert result["stop_reason"] == "blocked"
    assert result["failed_url"] == second_url
