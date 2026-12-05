from __future__ import annotations
import pytest
from app.persistence import _canonical_property_key
from app.sources.yrl import MAX_YRL_BYTES, YRLFeedError, parse_yrl_feed

APARTMENT = """<?xml version="1.0" encoding="UTF-8"?>
<realty-feed xmlns="http://webmaster.yandex.ru/schemas/feed/realty/2010-06">
<offer internal-id="А-1245"><type>продажа</type><property-type>жилая</property-type><category>квартира</category>
<creation-date>2026-12-01T12:32:45+03:00</creation-date><location><country>Россия</country><locality-name>Уфа</locality-name><sub-locality-name>Советский</sub-locality-name><address>улица Ленина, 10</address><apartment>17</apartment><latitude>54.7355</latitude><longitude>55.9587</longitude></location>
<sales-agent><category>agency</category><name>Иван Петров</name><organization>Агентство Альфа</organization><phone>+79990000000</phone></sales-agent>
<price><value>60000</value><currency>RUR</currency><unit>кв. м</unit></price><area><value>45</value><unit>кв. м</unit></area><living-space><value>30</value><unit>кв. м</unit></living-space><kitchen-space><value>8</value><unit>кв. м</unit></kitchen-space><rooms>2</rooms><floor>3</floor><floors-total>9</floors-total><built-year>2005</built-year>
<image>https://img.example.test/1.jpg</image><image>https://img.example.test/2.jpg</image><image>javascript:alert(1)</image><description>Описание объекта</description><url>https://partner.example.test/listing/1245</url>
</offer></realty-feed>"""

def test_parse_namespaced_yrl_apartment_and_total_price():
    result=parse_yrl_feed(APARTMENT,"avito")
    assert result.total_offers==1 and not result.errors
    item=result.items[0]
    assert item.source_listing_id=="А-1245"
    assert item.property_type=="apartment" and item.deal_type=="sale"
    assert item.price==2_700_000 and item.currency=="RUB"
    assert item.city=="Уфа" and item.district=="Советский" and item.unit_number=="17"
    assert item.street=="улица Ленина" and item.house_number=="10"
    assert _canonical_property_key(item) is not None
    assert item.area_total_m2==45 and item.rooms==2 and item.floor==3
    assert item.photos==["https://img.example.test/1.jpg","https://img.example.test/2.jpg"]
    assert item.seller.legal_entity_name=="Агентство Альфа"
    assert item.seller.contact_fingerprint!="+79990000000"

def test_parse_yrl_land_area_and_reject_rent():
    feed="""<realty-feed>
    <offer internal-id="land-1"><type>продажа</type><category>участок</category><cadastral-number>02:55:0010101:321</cadastral-number><creation-date>2026-12-01T10:00:00+03:00</creation-date><location><country>Россия</country><locality-name>Уфа</locality-name><address>Уфа, поле</address></location><sales-agent><phone>+79990000000</phone></sales-agent><price><value>100000</value><currency>RUB</currency><unit>сотка</unit></price><lot-area><value>8</value><unit>сотка</unit></lot-area></offer>
    <offer internal-id="land-rent"><type>аренда</type><category>участок</category><creation-date>2026-12-01T10:00:00+03:00</creation-date><location><country>Россия</country><address>Уфа, поле</address></location><sales-agent><phone>+79990000000</phone></sales-agent><price><value>1000</value><currency>RUB</currency></price><lot-area><value>8</value><unit>сотка</unit></lot-area></offer>
    </realty-feed>"""
    result=parse_yrl_feed(feed,"cian")
    assert len(result.items)==1 and result.items[0].land_area_sotka==8
    assert result.items[0].cadastral_number=="02:55:0010101:321"
    assert _canonical_property_key(result.items[0]) is not None
    assert result.items[0].price==800_000
    assert result.errors[0]["index"]==1
    assert "Land plots support sale only" in result.errors[0]["error"]

def test_parse_yrl_room_uses_marketable_room_area():
    feed="""<realty-feed><offer internal-id="room-1"><type>аренда</type><category>комната</category><creation-date>2026-12-01T10:00:00+03:00</creation-date><location><country>Россия</country><locality-name>Выборг</locality-name><address>Выборг, Ленина, 2</address></location><sales-agent><category>владелец</category><phone>+79990000000</phone></sales-agent><price><value>15000</value><currency>RUR</currency><period>месяц</period></price><area><value>140</value><unit>кв. м</unit></area><room-space><value>15</value><unit>кв. м</unit></room-space><living-space><value>15</value><unit>кв. м</unit></living-space><rooms>5</rooms><rooms-offered>1</rooms-offered></offer></realty-feed>"""
    item=parse_yrl_feed(feed,"youla").items[0]
    assert item.property_type=="apartment" and item.area_total_m2==15
    assert item.attributes.apartment_type=="room"
    assert item.attributes.rent_period=="месяц"
    assert item.seller.source_seller_label=="владелец"

def test_yrl_parser_returns_per_offer_errors_and_rejects_unsafe_xml():
    invalid_offer = APARTMENT.split("<offer", 1)[1].split("</offer>", 1)[0]
    invalid_offer = '<offer' + invalid_offer.replace('internal-id="А-1245"', 'internal-id=""') + '</offer>'
    combined_feed = APARTMENT.replace("</realty-feed>", invalid_offer + "</realty-feed>")
    result=parse_yrl_feed(combined_feed,"avito")
    assert result.total_offers==2 and len(result.items)==1 and result.errors[0]["index"]==1
    with pytest.raises(YRLFeedError,match="DTD and entity"):
        parse_yrl_feed('<!DOCTYPE x [<!ENTITY x "boom">]><realty-feed/>',"avito")
    with pytest.raises(YRLFeedError,match="root element"):
        parse_yrl_feed("<root/>","avito")
    with pytest.raises(YRLFeedError,match="not an allowed"):
        parse_yrl_feed("<realty-feed/>","internal")

def test_yrl_parser_enforces_payload_and_offer_bounds():
    with pytest.raises(YRLFeedError,match="5 MiB"):
        parse_yrl_feed(" "*(MAX_YRL_BYTES+1),"avito")
    with pytest.raises(YRLFeedError,match="100-offer"):
        parse_yrl_feed("<realty-feed>"+"<offer/>"*101+"</realty-feed>","avito")



def test_yrl_address_with_city_and_district_prefix_splits_street_and_house():
    feed = APARTMENT.replace(
        "<address>улица Ленина, 10</address>",
        "<address>Уфа, Советский район, улица Ленина, д. 10</address>",
    )
    item = parse_yrl_feed(feed, "cian").items[0]
    assert item.street == "улица Ленина"
    assert item.house_number == "10"
    assert _canonical_property_key(item) is not None


def test_yrl_ambiguous_address_is_not_used_for_cross_source_merge():
    feed = APARTMENT.replace(
        "<address>улица Ленина, 10</address>",
        "<address>Уфа, Советский район, 10</address>",
    )
    feed = feed.replace("<latitude>54.7355</latitude>", "")
    feed = feed.replace("<longitude>55.9587</longitude>", "")
    item = parse_yrl_feed(feed, "cian").items[0]
    assert item.address_raw == "Уфа, Советский район, 10"
    assert item.street is None
    assert item.house_number is None
    assert _canonical_property_key(item) is None



def test_yrl_parser_requires_location_address_or_complete_coordinates():
    no_location = APARTMENT.replace(
        "<address>улица Ленина, 10</address>", ""
    ).replace("<latitude>54.7355</latitude>", "").replace(
        "<longitude>55.9587</longitude>", ""
    )
    result = parse_yrl_feed(no_location, "avito")
    assert result.items == []
    assert "location requires address or both latitude and longitude" in result.errors[0]["error"]

    partial_coordinates = APARTMENT.replace("<longitude>55.9587</longitude>", "")
    result = parse_yrl_feed(partial_coordinates, "avito")
    assert result.items == []
    assert "latitude and longitude must be provided together" in result.errors[0]["error"]


def test_yrl_parser_requires_creation_date_and_sales_agent_phone():
    no_date = APARTMENT.replace(
        "<creation-date>2026-12-01T12:32:45+03:00</creation-date>", ""
    )
    result = parse_yrl_feed(no_date, "avito")
    assert result.items == []
    assert "creation-date is required" in result.errors[0]["error"]

    no_phone = APARTMENT.replace("<phone>+79990000000</phone>", "")
    result = parse_yrl_feed(no_phone, "avito")
    assert result.items == []
    assert "sales-agent/phone is required" in result.errors[0]["error"]



def test_parse_yrl_room_can_use_living_space_without_area_element():
    feed="""<realty-feed><offer internal-id="room-living-only">
      <type>аренда</type><category>комната</category>
      <creation-date>2026-12-01T10:00:00+03:00</creation-date>
      <location><country>Россия</country><locality-name>Выборг</locality-name><address>Выборг, Ленина, 2</address></location>
      <sales-agent><category>владелец</category><phone>+79990000000</phone></sales-agent>
      <price><value>15000</value><currency>RUB</currency><period>месяц</period></price>
      <living-space><value>15</value><unit>кв. м</unit></living-space>
    </offer></realty-feed>"""
    result = parse_yrl_feed(feed, "youla")
    assert result.errors == []
    assert len(result.items) == 1
    assert result.items[0].area_total_m2 == 15
    assert result.items[0].attributes.apartment_type == "room"
