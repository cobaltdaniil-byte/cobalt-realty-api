"""Explainable seller classification rules. Conservative defaults protect owner filters."""
from __future__ import annotations

import re
from collections.abc import Iterable

from app.schemas import (
    ClassificationEvidence,
    EvidenceKind,
    SellerClassificationRequest,
    SellerClassificationResult,
    SellerType,
)

VERSION = "seller-rules-0.1.3"

_LABELS: dict[SellerType, tuple[str, ...]] = {
    SellerType.AGENCY: (
        "агентство недвижимости", "агентство", "компания недвижимости",
        "agency", "real estate agency", "realty agency", "realty company", "риэлти",
    ),
    SellerType.DEVELOPER: ("застройщик", "от застройщика", "девелопер", "developer", "builder"),
    SellerType.AGENT: (
        "агент", "agent", "риелтор", "риэлтор", "realtor", "realt", "rieltor", "realty",
        "real estate agent", "представитель агентства", "частный маклер",
    ),
    SellerType.PRIVATE_OWNER: (
        "собственник", "частное лицо", "от собственника", "владелец",
        "private", "private owner", "private_owner", "owner", "individual", "person",
    ),
}
_AGENCY_PHRASES = (
    "агентство недвижимости", "агентство", "риелторское агентство", "агентская компания",
    "real estate agency", "realty agency", "realty company", "риэлти",
)
_AGENT_PHRASES = (
    "услуги агента", "услуги риелтора", "услуги риэлтора", "комиссия агентства",
    "комиссия риелтора", "подбор недвижимости", "сопровождение сделки",
    "агент по недвижимости", "риелтор", "риэлтор", "частный маклер",
    "realtor", "realt", "rieltor", "realty", "real estate agent", "риелт", "риэлт",
)
_DEVELOPER_PHRASES = ("от застройщика", "застройщик", "девелопер", "строительная компания")
_PRIVATE_PHRASES = (
    "я собственник", "собственник", "от собственника", "продаю свою квартиру", "сдаю свою квартиру",
)
_NEGATED_AGENT_PATTERNS = (
    r"без\s+(?:риелтор\w*|риэлтор\w*|агент\w*|посредник\w*)",
    r"(?:риелтор\w*|риэлтор\w*|агент\w*|посредник\w*)\s+не\s+нуж\w*",
    r"(?:риелтор\w*|риэлтор\w*|агент\w*|посредник\w*)\s+не\s+беспоко\w*",
)


def _norm(value: str | None) -> str:
    if not value:
        return ""
    value = value.casefold().replace("ё", "е")
    value = re.sub(r"[^\w\s-]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _matches_any(text: str, phrases: Iterable[str]) -> list[str]:
    return [phrase for phrase in phrases if _norm(phrase) in text]


def _explicit_label(label: str | None) -> SellerType | None:
    normalized = _norm(label)
    if not normalized:
        return None
    for seller_type in (SellerType.AGENCY, SellerType.DEVELOPER, SellerType.AGENT, SellerType.PRIVATE_OWNER):
        if any(_norm(candidate) == normalized for candidate in _LABELS[seller_type]):
            return seller_type
    return None


def classify_seller(request: SellerClassificationRequest) -> SellerClassificationResult:
    """Classify seller with retained evidence, conflicts and conservative owner filtering.

    Activity must be calculated using unique canonical property objects per source account
    over a rolling 30-day window, after cross-source duplicate reconciliation.
    """
    evidence: list[ClassificationEvidence] = []
    reasons: list[str] = []
    label_type = _explicit_label(request.source_seller_label)

    profile = _norm(request.profile_name)
    legal_name = _norm(request.legal_entity_name)
    description = _norm(request.description)
    identity_text = " ".join(x for x in (profile, legal_name) if x)
    full_text = " ".join(x for x in (profile, legal_name, description) if x)

    negated_agent_text = any(re.search(pattern, full_text) for pattern in _NEGATED_AGENT_PATTERNS)
    agency_hits = _matches_any(identity_text, _AGENCY_PHRASES)
    if not agency_hits:
        agency_hits = _matches_any(description, _AGENCY_PHRASES)
    agent_hits = _matches_any(identity_text, _AGENT_PHRASES)
    if not agent_hits and not negated_agent_text:
        agent_hits = _matches_any(description, _AGENT_PHRASES)
    developer_hits = _matches_any(identity_text, _DEVELOPER_PHRASES)
    if not developer_hits:
        developer_hits = _matches_any(description, _DEVELOPER_PHRASES)
    private_hits = _matches_any(description, _PRIVATE_PHRASES)

    if label_type:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.SOURCE_LABEL,
            detail=f"Исходная площадка указала тип продавца: {request.source_seller_label}",
        ))
        reasons.append("Учтена явная категория продавца, переданная исходной площадкой.")
    if request.legal_entity_name:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.COMPANY_IDENTITY,
            detail=f"Указано юридическое/организационное наименование: {request.legal_entity_name}",
        ))
    if agency_hits:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.PROFILE_TEXT,
            detail="Найдены признаки агентства недвижимости: " + ", ".join(agency_hits),
        ))
    if agent_hits:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.PROFILE_TEXT,
            detail="Найдены признаки посреднической деятельности: " + ", ".join(agent_hits),
        ))
    if developer_hits:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.PROFILE_TEXT,
            detail="Найдены признаки застройщика: " + ", ".join(developer_hits),
        ))
    if private_hits:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.DESCRIPTION_TEXT,
            detail="Найдены формулировки о собственнике: " + ", ".join(private_hits),
        ))

    activity = request.activity
    count = activity.unique_properties_30d
    multi_region = activity.unique_regions_30d >= 2
    if count:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.ACTIVITY_VOLUME,
            detail=f"За 30 дней обнаружено {count} уникальных объектов после устранения дублей.",
        ))
    if multi_region:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.MULTI_LOCATION_ACTIVITY,
            detail=f"Объекты обнаружены минимум в {activity.unique_regions_30d} регионах за 30 дней.",
        ))

    # Contradictory owner label + independent professional signal => never confirmed private.
    conflict = False
    independent_professional = (
        SellerType.AGENCY if agency_hits else
        SellerType.DEVELOPER if developer_hits else
        SellerType.AGENT if agent_hits or count >= 18 else None
    )

    if label_type == SellerType.PRIVATE_OWNER and independent_professional is not None:
        seller_type = independent_professional
        confidence = 0.82 if count >= 18 and not (agency_hits or developer_hits or agent_hits) else 0.86
        conflict = True
    elif label_type == SellerType.AGENCY or agency_hits:
        seller_type, confidence = SellerType.AGENCY, 0.99 if label_type else 0.88
    elif label_type == SellerType.DEVELOPER or developer_hits:
        seller_type, confidence = SellerType.DEVELOPER, 0.99 if label_type else 0.88
    elif label_type == SellerType.AGENT:
        seller_type, confidence = SellerType.AGENT, 0.99
    elif agent_hits:
        seller_type, confidence = SellerType.AGENT, 0.88
    elif label_type == SellerType.PRIVATE_OWNER:
        seller_type, confidence = SellerType.PRIVATE_OWNER, 0.94
    elif count >= 18:
        seller_type, confidence = SellerType.AGENT, 0.92
        reasons.append("Сильный сигнал профессиональной активности: 18 или более уникальных объектов за 30 дней.")
    elif count >= 8 and multi_region:
        seller_type, confidence = SellerType.AGENT, 0.86
        reasons.append("Высокая активность в нескольких регионах: вероятен профессиональный посредник.")
    elif count >= 5 and multi_region:
        seller_type, confidence = SellerType.UNKNOWN, 0.55
        reasons.append("Есть признаки посреднической деятельности, но автоматической классификации недостаточно.")
    elif private_hits and count <= 3:
        seller_type, confidence = SellerType.PRIVATE_OWNER, 0.80
    else:
        seller_type, confidence = SellerType.UNKNOWN, 0.0
        reasons.append("Недостаточно надёжных признаков для определения типа продавца.")

    if conflict:
        evidence.append(ClassificationEvidence(
            kind=EvidenceKind.CONFLICT,
            detail="Площадка указала собственника, но независимые признаки указывают на профессионального участника рынка.",
        ))
        reasons.append("Конфликт источника и независимых признаков: статус частника требует проверки.")

    needs_review = seller_type == SellerType.UNKNOWN or conflict or (
        seller_type == SellerType.AGENT and count < 18 and label_type is None and not agent_hits
    )
    if not reasons:
        reasons.append({
            SellerType.PRIVATE_OWNER: "Есть подтверждение частного собственника по данным источника или описания.",
            SellerType.AGENT: "Продавец определён как индивидуальный агент.",
            SellerType.AGENCY: "Продавец определён как агентство недвижимости.",
            SellerType.DEVELOPER: "Продавец определён как застройщик.",
            SellerType.UNKNOWN: "Тип продавца пока не установлен.",
        }[seller_type])

    return SellerClassificationResult(
        seller_type=seller_type,
        confidence=confidence,
        needs_review=needs_review,
        exclude_from_private_only_filter=(seller_type != SellerType.PRIVATE_OWNER or needs_review),
        reasons=reasons,
        evidence=evidence,
        classifier_version=VERSION,
    )
