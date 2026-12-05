from app.sources.avito import (
    AvitoCard,
    AvitoSearchConfig,
    _price_value,
    _title_attributes,
    card_to_payload,
    parse_search_html,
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
