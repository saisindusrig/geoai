"""Allowlisted Official Standards Lookup, SSRF Guard, PII Sanitizer & Offline Cache."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import re
import socket
from typing import Any, Callable, Literal
from urllib.parse import parse_qsl, urljoin, urlsplit
from uuid import uuid4

import httpx
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import ReferenceSourceRecord
from app.domain.assistant_drafts import LocalAdoptionStatus, StandardsAccessRights
from app.services.governance.code_registry import REGISTERED_CODES
from app.services.governance.models import StrictModel

OFFICIAL_STANDARDS_DOMAINS: frozenset[str] = frozenset(
    {
        "bis.gov.in",
        "services.bis.gov.in",
        "cpwd.gov.in",
        "irc.nic.in",
        "aisc.org",
        "concrete.org",
        "asce.org",
        "standards.cencenelec.eu",
        "codes.iccsafe.org",
        "ashrae.org",
        "nfpa.org",
        "buildingsmart.org",
        "iso.org",
        "fhwa.dot.gov",
        "publications.usace.army.mil",
        "bsigroup.com",
        "tiaonline.org",
        "iec.ch",
    }
)

_FORBIDDEN_PRIVATE_KEYS: frozenset[str] = frozenset(
    {
        "project_id",
        "projectid",
        "user_id",
        "userid",
        "actor_id",
        "actorid",
        "owner_user_id",
        "coordinates",
        "coord",
        "coords",
        "lat",
        "lng",
        "lon",
        "latitude",
        "longitude",
        "boundary",
        "boundary_geojson",
        "alignment_geojson",
        "site_data",
        "sitedata",
        "site_profile",
        "site_analysis",
        "drawing",
        "drawing_data",
        "document_json",
        "model_revision_id",
        "prompt",
        "user_prompt",
        "messages",
        "email",
        "phone",
        "mobile",
        "address",
        "token",
        "secret",
        "password",
        "authorization",
        "api_key",
    }
)

_FORBIDDEN_EXECUTABLE_KEYS: frozenset[str] = frozenset(
    {
        "exec",
        "eval",
        "python",
        "python_code",
        "executable",
        "executable_rule",
        "executable_rules",
        "rule_expr",
        "lambda",
        "script",
        "ast",
        "formula_fn",
        "code_snippet",
    }
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_COORD_PAIR_RE = re.compile(r"(?<!\d)[-+]?\d{1,3}\.\d{3,}\s*[,;\s]\s*[-+]?\d{1,3}\.\d{3,}(?!\d)")
_PRIVATE_INLINE_TOKEN_RE = re.compile(
    r"\b(?:project_id|projectId|user_id|userId|actor_id|owner_user_id|boundary_geojson|document_json|site_profile|drawing_data|api_key|bearer\s+[A-Za-z0-9._-]+)\b\s*[:=]?",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

RecordStatusLiteral = Literal["ACTIVE", "SUPERSEDED", "EXPIRED", "REVOKED", "UNAVAILABLE"]

_CODE_PUBLISHER_REGISTRY: dict[str, dict[str, str]] = {
    "IS_800_2007": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-800-2007"},
    "IS_2062_2011": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-2062-2011"},
    "IS_808_1989": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-808-1989"},
    "SP_6_1_1964": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/sp-6-1-1964"},
    "IS_1161_2014": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-1161-2014"},
    "IS_4923_1997": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-4923-1997"},
    "IS_801_1975": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-801-1975"},
    "IS_875_PART_1_3_2015": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-875-2015"},
    "IS_1893_PART_1_2016": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-1893-2016"},
    "IS_1367_3757_4000": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-1367-3757-4000"},
    "IS_813_816_9595": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-813-816-9595"},
    "IS_11384_2022": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-11384-2022"},
    "IS_456_2000": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-456-2000"},
    "IS_13920_2016": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-13920-2016"},
    "IS_6403_1981": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-6403-1981"},
    "IS_883_2016": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-883-2016"},
    "IS_6512_1984": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-6512-1984"},
    "IS_3370_2021": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-3370-2021"},
    "IS_4651_2014": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/is-4651-2014"},
    "NBC_INDIA_2016": {"domain": "bis.gov.in", "publisher": "Bureau of Indian Standards", "url": "https://bis.gov.in/standards/nbc-2016"},
    "IRC_73_2023": {"domain": "irc.nic.in", "publisher": "Indian Roads Congress", "url": "https://irc.nic.in/standards/irc-73-2023"},
    "IRC_6_2017": {"domain": "irc.nic.in", "publisher": "Indian Roads Congress", "url": "https://irc.nic.in/standards/irc-6-2017"},
    "IRC_SP_114_2018": {"domain": "irc.nic.in", "publisher": "Indian Roads Congress", "url": "https://irc.nic.in/standards/irc-sp-114-2018"},
    "AISC_360_22": {"domain": "aisc.org", "publisher": "American Institute of Steel Construction", "url": "https://aisc.org/standards/aisc-360-22"},
    "ACI_318_19": {"domain": "concrete.org", "publisher": "American Concrete Institute", "url": "https://concrete.org/standards/aci-318-19"},
    "ASCE_7_22": {"domain": "asce.org", "publisher": "American Society of Civil Engineers", "url": "https://asce.org/standards/asce-7-22"},
    "IBC_2024": {"domain": "codes.iccsafe.org", "publisher": "International Code Council", "url": "https://codes.iccsafe.org/content/IBC2024"},
    "IPC_2024": {"domain": "codes.iccsafe.org", "publisher": "International Code Council", "url": "https://codes.iccsafe.org/content/IPC2024"},
    "ASHRAE_90_1_2022": {"domain": "ashrae.org", "publisher": "ASHRAE", "url": "https://ashrae.org/standards/ashrae-90-1-2022"},
    "ASHRAE_62_1_2022": {"domain": "ashrae.org", "publisher": "ASHRAE", "url": "https://ashrae.org/standards/ashrae-62-1-2022"},
    "ASHRAE_HANDBOOK_FUNDAMENTALS": {"domain": "ashrae.org", "publisher": "ASHRAE", "url": "https://ashrae.org/standards/handbook-fundamentals"},
    "NFPA_13_2022": {"domain": "nfpa.org", "publisher": "National Fire Protection Association", "url": "https://nfpa.org/codes-and-standards/nfpa-13"},
    "NFPA_70_NEC_2023": {"domain": "nfpa.org", "publisher": "National Fire Protection Association", "url": "https://nfpa.org/codes-and-standards/nfpa-70"},
    "EN_17037_DAYLIGHT": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-17037"},
    "EN_1992_1_1": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-1992-1-1"},
    "EN_1993_1_1": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-1993-1-1"},
    "EN_1995_1_1": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-1995-1-1"},
    "EN_1997_1_EC7": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-1997-1"},
    "EN_1998_1": {"domain": "standards.cencenelec.eu", "publisher": "CEN-CENELEC", "url": "https://standards.cencenelec.eu/en-1998-1"},
    "EN_1992_4_CIDECT_ISO_14346": {"domain": "iso.org", "publisher": "ISO / CEN-CENELEC", "url": "https://iso.org/standard/iso-14346"},
    "IEC_60909_2016": {"domain": "iec.ch", "publisher": "International Electrotechnical Commission", "url": "https://iec.ch/standards/iec-60909-0"},
    "IEC_61400_1_2019": {"domain": "iec.ch", "publisher": "International Electrotechnical Commission", "url": "https://iec.ch/standards/iec-61400-1"},
    "TIA_222_H": {"domain": "tiaonline.org", "publisher": "Telecommunications Industry Association", "url": "https://tiaonline.org/standards/tia-222-h"},
    "FHWA_NHI_GEOTECH": {"domain": "fhwa.dot.gov", "publisher": "Federal Highway Administration", "url": "https://fhwa.dot.gov/engineering/geotech"},
    "USACE_EM_1110_2_2200": {"domain": "publications.usace.army.mil", "publisher": "U.S. Army Corps of Engineers", "url": "https://publications.usace.army.mil/em-1110-2-2200"},
    "BS_6349_2013": {"domain": "bsigroup.com", "publisher": "British Standards Institution", "url": "https://bsigroup.com/standards/bs-6349"},
    "AASHTO_GREEN_BOOK_2018": {"domain": "fhwa.dot.gov", "publisher": "AASHTO / FHWA", "url": "https://fhwa.dot.gov/design/aashto-green-book"},
    "AASHTO_LRFD_BRIDGE_9": {"domain": "fhwa.dot.gov", "publisher": "AASHTO / FHWA", "url": "https://fhwa.dot.gov/bridge/aashto-lrfd"},
    "AREMA_2023": {"domain": "fhwa.dot.gov", "publisher": "AREMA / FRA Reference", "url": "https://fhwa.dot.gov/rail/arema-reference"},
    "IEEE_1584_2018": {"domain": "iec.ch", "publisher": "IEEE / IEC Joint Reference", "url": "https://iec.ch/standards/ieee-1584"},
    "AWWA_D110_2013": {"domain": "concrete.org", "publisher": "AWWA / ACI Reference", "url": "https://concrete.org/standards/awwa-d110"},
}


class StandardsLookupSecurityError(ValueError):
    """Raised when a standards URL violates the HTTPS allowlist or SSRF guard."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class StandardsSanitizationError(ValueError):
    """Raised when an outbound lookup query contains PII or private project content."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class StandardsNetworkError(RuntimeError):
    """Raised when an allowlisted remote standards fetch fails due to transport/upstream error."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def canonical_payload_sha256(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def strip_executable_rules(value: Any) -> Any:
    """Recursively strip any keys that could represent executable calculation rules."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).strip().lower() in _FORBIDDEN_EXECUTABLE_KEYS:
                continue
            cleaned[str(k)] = strip_executable_rules(v)
        return cleaned
    if isinstance(value, list):
        return [strip_executable_rules(item) for item in value]
    return value


def _contains_pii_or_private_content(text: str) -> str | None:
    if not text:
        return None
    if any(ord(ch) < 32 and ch not in ("\t",) for ch in text):
        return "CONTROL_CHARACTERS_FORBIDDEN"
    if _EMAIL_RE.search(text):
        return "PII_EMAIL_FORBIDDEN"
    if _PHONE_RE.search(text):
        return "PII_PHONE_FORBIDDEN"
    if _COORD_PAIR_RE.search(text):
        return "PRIVATE_COORDINATES_FORBIDDEN"
    if _PRIVATE_INLINE_TOKEN_RE.search(text):
        return "PRIVATE_PROJECT_CONTENT_FORBIDDEN"
    return None


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _is_allowlisted_standards_host(host: str) -> bool:
    """Permit exact allowlisted domains and their exact canonical ``www.`` alias."""
    return host in OFFICIAL_STANDARDS_DOMAINS or (
        host.startswith("www.") and host[4:] in OFFICIAL_STANDARDS_DOMAINS
    )


def validate_official_standards_url(url: str) -> str:
    """Validate that ``url`` is HTTPS-only and targets an exact allowlisted official domain."""
    raw = (url or "").strip()
    if not raw:
        raise StandardsLookupSecurityError("INVALID_URL", "Standards source URL must not be empty.")
    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise StandardsLookupSecurityError("INVALID_URL", f"Malformed standards URL: {exc}") from exc

    if parsed.scheme.lower() != "https":
        raise StandardsLookupSecurityError(
            "HTTPS_REQUIRED",
            f"Non-HTTPS standards URL scheme '{parsed.scheme}' is rejected.",
        )
    if parsed.username or parsed.password:
        raise StandardsLookupSecurityError(
            "URL_USERINFO_FORBIDDEN",
            "Userinfo credentials in standards URLs are forbidden.",
        )
    if parsed.port not in (None, 443):
        raise StandardsLookupSecurityError(
            "NON_STANDARD_PORT_FORBIDDEN",
            f"Port {parsed.port} is forbidden for standards lookup.",
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise StandardsLookupSecurityError("MISSING_HOST", "Standards URL is missing a hostname.")

    # Reject raw IP literals (including loopback/private/metadata IPs) immediately.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise StandardsLookupSecurityError(
            "SSRF_IP_LITERAL_BLOCKED",
            f"Raw IP address host '{host}' is blocked by SSRF guard.",
        )

    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise StandardsLookupSecurityError(
            "SSRF_INTERNAL_HOST_BLOCKED",
            f"Internal host '{host}' is blocked by SSRF guard.",
        )

    if not _is_allowlisted_standards_host(host):
        raise StandardsLookupSecurityError(
            "DOMAIN_NOT_ALLOWLISTED",
            f"Domain '{host}' is not in the official standards domain allowlist.",
        )

    for qk, qv in parse_qsl(parsed.query, keep_blank_values=True):
        if qk.strip().lower() in _FORBIDDEN_PRIVATE_KEYS:
            raise StandardsSanitizationError(
                "PRIVATE_QUERY_PARAM_FORBIDDEN",
                f"Private query parameter '{qk}' is forbidden in outbound standards URLs.",
            )
        reason = _contains_pii_or_private_content(qv)
        if reason:
            raise StandardsSanitizationError(reason, f"Query parameter '{qk}' contains forbidden private/PII content.")

    return raw


def assert_resolved_host_is_public(
    hostname: str,
    *,
    resolver: Callable[..., list[Any]] | None = None,
) -> list[str]:
    """Resolve ``hostname`` and verify every returned IP is public (SSRF DNS rebinding guard)."""
    fn = resolver or socket.getaddrinfo
    try:
        infos = fn(hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise StandardsNetworkError(f"DNS resolution failed for '{hostname}': {exc}") from exc

    ips: list[str] = []
    for info in infos:
        sockaddr = info[4] if len(info) >= 5 else None
        if not sockaddr:
            continue
        ip_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if _is_forbidden_ip(ip_obj):
            raise StandardsLookupSecurityError(
                "SSRF_PRIVATE_IP_BLOCKED",
                f"Resolved IP '{ip_str}' for '{hostname}' is private, loopback, or reserved.",
            )
        ips.append(ip_str)

    if not ips:
        raise StandardsNetworkError(f"No valid public IP addresses resolved for '{hostname}'.")
    return ips


class StandardLookupQuery(StrictModel):
    """Strictly sanitized outbound standards lookup query (zero project/user/site/drawing data)."""

    code_id: str | None = Field(default=None, max_length=96)
    subject: str | None = Field(default=None, max_length=160)
    jurisdiction: str | None = Field(default=None, max_length=32)
    product_id: str | None = Field(default=None, max_length=96)
    edition: str | None = Field(default=None, max_length=64)
    source_url: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def _validate_public_only(self) -> "StandardLookupQuery":
        for field_name in ("code_id", "subject", "jurisdiction", "product_id", "edition"):
            val = getattr(self, field_name)
            if val is None:
                continue
            cleaned = val.strip()
            setattr(self, field_name, cleaned or None)
            if cleaned:
                reason = _contains_pii_or_private_content(cleaned)
                if reason:
                    raise StandardsSanitizationError(
                        reason,
                        f"Field '{field_name}' contains PII or private project content ({reason}).",
                    )

        if self.source_url is not None:
            s_url = self.source_url.strip()
            self.source_url = validate_official_standards_url(s_url) if s_url else None

        if not any((self.code_id, self.subject, self.product_id, self.source_url)):
            raise ValueError("Provide at least one of code_id, subject, product_id, or source_url.")
        return self


def strip_private_content_for_lookup(raw: dict[str, Any]) -> tuple[StandardLookupQuery, list[str]]:
    """Strip forbidden private/PII keys from an arbitrary dict and validate a StandardLookupQuery."""
    stripped_keys: list[str] = []
    public_raw: dict[str, Any] = {}
    allowed_keys = set(StandardLookupQuery.model_fields.keys())
    for k, v in (raw or {}).items():
        if k in allowed_keys and str(k).lower() not in _FORBIDDEN_PRIVATE_KEYS:
            public_raw[k] = v
        else:
            stripped_keys.append(str(k))
    query = StandardLookupQuery.model_validate(public_raw)
    return query, sorted(stripped_keys)


def build_outbound_query_params(query: StandardLookupQuery) -> dict[str, str]:
    """Build sanitized public-only outbound search parameters."""
    params: dict[str, str] = {}
    if query.code_id:
        params["code_id"] = query.code_id
    if query.subject:
        params["subject"] = query.subject
    if query.jurisdiction:
        params["jurisdiction"] = query.jurisdiction.upper()
    if query.product_id:
        params["product_id"] = query.product_id
    if query.edition:
        params["edition"] = query.edition
    return params


class StandardsLookupResult(StrictModel):
    """Structured metadata returned by standards lookup (never executable calculation rules)."""

    record_id: str | None = None
    source_key: str
    publisher: str
    domain: str
    source_url: str
    jurisdiction: str
    standard_name: str
    edition: str | None = None
    amendment: str = ""
    effective_date: str | None = None
    local_adoption_status: LocalAdoptionStatus = "UNKNOWN"
    access_rights: StandardsAccessRights = "UNAVAILABLE"
    status: RecordStatusLiteral = "UNAVAILABLE"
    content_sha256: str | None = None
    superseded_by_id: str | None = None
    from_cache: bool = False
    offline_fallback: bool = False
    unresolved_question: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    executable_rules_emitted: Literal[False] = False


def _resolve_source_key_and_target(query: StandardLookupQuery) -> tuple[str, dict[str, str]]:
    if query.code_id:
        key = query.code_id.strip()
        if key in _CODE_PUBLISHER_REGISTRY:
            info = dict(_CODE_PUBLISHER_REGISTRY[key])
            reg = REGISTERED_CODES.get(key)
            if reg is not None:
                info.setdefault("standard_name", reg.standard)
                info.setdefault("jurisdiction", reg.jurisdiction)
                info.setdefault("edition", reg.edition)
            return key, info
        # Match by standard name case-insensitively
        norm = key.lower()
        for cid, reg in REGISTERED_CODES.items():
            if reg.code_id.lower() == norm or reg.standard.lower() == norm:
                info = dict(_CODE_PUBLISHER_REGISTRY.get(cid, {"domain": "iso.org", "publisher": "Official Standards Body", "url": f"https://iso.org/standard/{cid.lower()}"}))
                info["standard_name"] = reg.standard
                info["jurisdiction"] = reg.jurisdiction
                info["edition"] = reg.edition
                return cid, info

    if query.source_url:
        validated = validate_official_standards_url(query.source_url)
        host = (urlsplit(validated).hostname or "").lower().rstrip(".")
        key = (query.code_id or query.product_id or re.sub(r"[^A-Za-z0-9_.-]+", "_", urlsplit(validated).path.strip("/")) or host)[:96]
        return key, {
            "domain": host,
            "publisher": host,
            "url": validated,
            "standard_name": query.subject or query.code_id or query.product_id or key,
            "jurisdiction": (query.jurisdiction or "INTL").upper(),
            "edition": query.edition or "latest",
        }

    key_base = query.code_id or query.product_id or query.subject or "UNKNOWN"
    norm_key = re.sub(r"[^A-Za-z0-9_]+", "_", key_base.strip().upper()).strip("_")[:96] or "UNKNOWN"
    jur = (query.jurisdiction or "INTL").upper()
    default_domain = {
        "IN": "bis.gov.in",
        "US": "asce.org",
        "EU": "standards.cencenelec.eu",
        "UK": "bsigroup.com",
    }.get(jur, "iso.org")
    return norm_key, {
        "domain": default_domain,
        "publisher": default_domain,
        "url": f"https://{default_domain}/standards/{norm_key.lower()}",
        "standard_name": query.subject or query.code_id or query.product_id or norm_key,
        "jurisdiction": jur,
        "edition": query.edition or "latest",
    }


def _verify_cached_record_integrity(row: ReferenceSourceRecord) -> bool:
    sha = (row.content_sha256 or "").strip().lower()
    if not _SHA256_HEX_RE.fullmatch(sha):
        return False
    payload = row.payload_json if isinstance(row.payload_json, dict) else {}
    if "raw_sha256" in payload:
        if str(payload["raw_sha256"]).strip().lower() != sha:
            return False
        if "canonical_payload" in payload and "canonical_sha256" in payload:
            return canonical_payload_sha256(payload["canonical_payload"]) == str(payload["canonical_sha256"]).strip().lower()
        return True
    if "canonical_payload" in payload:
        return canonical_payload_sha256(payload["canonical_payload"]) == sha
    return True


def seed_or_upsert_reference_source_record(
    db: Session,
    *,
    source_key: str,
    publisher: str,
    domain: str,
    source_url: str,
    jurisdiction: str,
    standard_name: str,
    edition: str,
    amendment: str = "",
    effective_date: str | None = None,
    local_adoption_status: LocalAdoptionStatus = "ADOPTED",
    access_rights: StandardsAccessRights = "PUBLIC_OPEN",
    status: RecordStatusLiteral = "ACTIVE",
    payload_json: dict[str, Any] | None = None,
    content_sha256: str | None = None,
    retrieved_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> ReferenceSourceRecord:
    """Persist an official reference source record, superseding prior active editions without deleting them."""
    validated_url = validate_official_standards_url(source_url)
    host = (urlsplit(validated_url).hostname or domain).strip().lower().rstrip(".")
    if not _is_allowlisted_standards_host(host):
        raise StandardsLookupSecurityError("DOMAIN_NOT_ALLOWLISTED", f"Domain '{host}' is not allowlisted.")

    clean_payload = strip_executable_rules(dict(payload_json or {}))
    if not content_sha256:
        if "canonical_payload" in clean_payload:
            canonical = clean_payload["canonical_payload"]
        else:
            canonical = {
                "source_key": source_key,
                "standard_name": standard_name,
                "edition": edition,
                "amendment": amendment,
                "jurisdiction": jurisdiction,
                "source_url": validated_url,
                "payload": dict(clean_payload),
            }
            clean_payload["canonical_payload"] = canonical
        resolved_sha = canonical_payload_sha256(canonical)
    else:
        resolved_sha = content_sha256.strip().lower()
        if not _SHA256_HEX_RE.fullmatch(resolved_sha):
            raise ValueError("content_sha256 must be a valid 64-char hex digest.")

    existing = (
        db.query(ReferenceSourceRecord)
        .filter(
            ReferenceSourceRecord.source_key == source_key,
            ReferenceSourceRecord.edition == edition,
            ReferenceSourceRecord.content_sha256 == resolved_sha,
        )
        .first()
    )
    now = _utcnow()
    eff_retrieved = _ensure_utc(retrieved_at) or now
    eff_expires = _ensure_utc(expires_at)

    if existing is not None:
        existing.publisher = publisher[:160]
        existing.domain = host[:160]
        existing.source_url = validated_url
        existing.jurisdiction = jurisdiction[:32]
        existing.standard_name = standard_name[:160]
        existing.amendment = (amendment or "")[:128]
        existing.effective_date = effective_date
        existing.local_adoption_status = local_adoption_status
        existing.access_rights = access_rights
        existing.status = status
        existing.payload_json = clean_payload
        existing.retrieved_at = eff_retrieved
        existing.expires_at = eff_expires
        existing.updated_at = now
        db.flush()
        return existing

    prior_actives = (
        db.query(ReferenceSourceRecord)
        .filter(
            ReferenceSourceRecord.source_key == source_key,
            ReferenceSourceRecord.status == "ACTIVE",
        )
        .all()
    )
    new_id = f"refsrc-{uuid4().hex[:16]}"
    row = ReferenceSourceRecord(
        id=new_id,
        source_key=source_key[:96],
        publisher=publisher[:160],
        domain=host[:160],
        source_url=validated_url,
        jurisdiction=jurisdiction[:32],
        standard_name=standard_name[:160],
        edition=edition[:64],
        amendment=(amendment or "")[:128],
        effective_date=effective_date,
        local_adoption_status=local_adoption_status,
        access_rights=access_rights,
        status=status,
        content_sha256=resolved_sha,
        superseded_by_id=None,
        payload_json=clean_payload,
        retrieved_at=eff_retrieved,
        expires_at=eff_expires,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    if status == "ACTIVE":
        for old in prior_actives:
            old.status = "SUPERSEDED"
            old.superseded_by_id = new_id
            old.updated_at = now
        db.flush()
    return row


def _fetch_official_https(
    url: str,
    params: dict[str, str],
    *,
    resolver: Callable[..., list[Any]] | None = None,
    transport: httpx.BaseTransport | None = None,
    max_redirects: int = 3,
    max_bytes: int = 1_048_576,
) -> dict[str, Any]:
    current_url = validate_official_standards_url(url)
    current_params: dict[str, str] | None = dict(params)
    with httpx.Client(follow_redirects=False, timeout=10.0, transport=transport) as client:
        for _ in range(max_redirects + 1):
            host = (urlsplit(current_url).hostname or "").lower().rstrip(".")
            assert_resolved_host_is_public(host, resolver=resolver)
            try:
                resp = client.get(current_url, params=current_params)
            except httpx.HTTPError as exc:
                raise StandardsNetworkError(f"Standards fetch failed for '{current_url}': {exc}") from exc

            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise StandardsNetworkError(f"Redirect response {resp.status_code} missing Location header.")
                next_url = urljoin(current_url, location)
                try:
                    current_url = validate_official_standards_url(next_url)
                except (StandardsLookupSecurityError, StandardsSanitizationError) as exc:
                    raise StandardsLookupSecurityError(
                        "SSRF_REDIRECT_BLOCKED",
                        f"Redirect to '{next_url}' blocked by allowlist/SSRF guard: {exc}",
                    ) from exc
                current_params = None
                continue

            if resp.status_code >= 400:
                raise StandardsNetworkError(f"Upstream standards endpoint returned HTTP {resp.status_code}.")

            raw_bytes = resp.content[: max_bytes + 1]
            if len(raw_bytes) > max_bytes:
                raise StandardsNetworkError("Upstream standards response exceeded maximum allowed size.")

            raw_sha = hashlib.sha256(raw_bytes).hexdigest()
            parsed_json: dict[str, Any] = {}
            content_type = (resp.headers.get("content-type") or "").lower()
            if "json" in content_type or raw_bytes.lstrip().startswith(b"{"):
                try:
                    decoded = json.loads(raw_bytes.decode("utf-8"))
                    if isinstance(decoded, dict):
                        parsed_json = strip_executable_rules(decoded)
                except Exception:
                    parsed_json = {}
            return {
                "final_url": current_url,
                "domain": host,
                "raw_sha256": raw_sha,
                "body_bytes": len(raw_bytes),
                "data": parsed_json,
            }

    raise StandardsLookupSecurityError("SSRF_REDIRECT_LIMIT_EXCEEDED", "Exceeded maximum allowed redirects.")


def _record_to_result(
    row: ReferenceSourceRecord,
    *,
    from_cache: bool,
    offline_fallback: bool,
    unresolved_question: str | None = None,
    now_utc: datetime,
) -> StandardsLookupResult:
    integrity_ok = _verify_cached_record_integrity(row)
    expires_at = _ensure_utc(row.expires_at)
    is_expired = (
        (expires_at is not None and expires_at <= now_utc)
        or row.access_rights in ("EXPIRED", "REVOKED")
        or row.status in ("EXPIRED", "REVOKED")
    )

    eff_access: StandardsAccessRights = row.access_rights  # type: ignore[assignment]
    eff_status: RecordStatusLiteral = row.status  # type: ignore[assignment]
    eff_question = unresolved_question

    if not integrity_ok:
        eff_access = "UNAVAILABLE"
        eff_status = "UNAVAILABLE"
        eff_question = (
            f"Cached official record for '{row.standard_name}' failed SHA-256 integrity verification; "
            "re-fetch from official publisher before relying on it."
        )
    elif is_expired:
        if eff_access not in ("EXPIRED", "REVOKED"):
            eff_access = "EXPIRED"
        if eff_status not in ("EXPIRED", "REVOKED"):
            eff_status = "EXPIRED"
        if not eff_question:
            eff_question = (
                f"Access or validity for '{row.standard_name}' ({row.edition}) has expired; "
                "confirm active edition or renew publisher access."
            )
    elif row.access_rights == "UNAVAILABLE" or row.status == "UNAVAILABLE":
        if not eff_question:
            eff_question = (
                f"Official source for '{row.standard_name}' is currently unavailable; "
                "retained cached metadata requires verification."
            )

    clean_meta = strip_executable_rules(dict(row.payload_json or {}))
    return StandardsLookupResult(
        record_id=row.id,
        source_key=row.source_key,
        publisher=row.publisher,
        domain=row.domain,
        source_url=row.source_url,
        jurisdiction=row.jurisdiction,
        standard_name=row.standard_name,
        edition=row.edition,
        amendment=row.amendment,
        effective_date=row.effective_date,
        local_adoption_status=row.local_adoption_status,  # type: ignore[arg-type]
        access_rights=eff_access,
        status=eff_status,
        content_sha256=row.content_sha256 if integrity_ok else None,
        superseded_by_id=row.superseded_by_id,
        from_cache=from_cache,
        offline_fallback=offline_fallback,
        unresolved_question=eff_question,
        metadata=clean_meta,
        executable_rules_emitted=False,
    )


def lookup_standard(
    db: Session,
    query: StandardLookupQuery | dict[str, Any],
    *,
    offline_only: bool | None = None,
    cache_ttl_seconds: int | None = None,
    now_utc: datetime | None = None,
    fetcher: Callable[[str, dict[str, str]], dict[str, Any]] | None = None,
    resolver: Callable[..., list[Any]] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> StandardsLookupResult:
    """Perform offline-first, allowlisted, PII-sanitized official standard lookup."""
    validated_query = query if isinstance(query, StandardLookupQuery) else StandardLookupQuery.model_validate(query)
    outbound_params = build_outbound_query_params(validated_query)
    source_key, target = _resolve_source_key_and_target(validated_query)
    target_url = validate_official_standards_url(validated_query.source_url or target["url"])

    now = _ensure_utc(now_utc) or _utcnow()
    eff_offline = bool(settings.STANDARDS_OFFLINE_ONLY) if offline_only is None else bool(offline_only)
    eff_ttl = max(
        0,
        int(getattr(settings, "STANDARDS_CACHE_TTL_SECONDS", 86400) if cache_ttl_seconds is None else cache_ttl_seconds),
    )

    cached_rows = (
        db.query(ReferenceSourceRecord)
        .filter(ReferenceSourceRecord.source_key == source_key)
        .order_by(ReferenceSourceRecord.retrieved_at.desc(), ReferenceSourceRecord.created_at.desc())
        .all()
    )
    cached_row = next((r for r in cached_rows if r.status == "ACTIVE"), cached_rows[0] if cached_rows else None)

    if cached_row is not None:
        retrieved_at = _ensure_utc(cached_row.retrieved_at) or now
        ttl_valid = (now - retrieved_at) <= timedelta(seconds=eff_ttl)
        expires_at = _ensure_utc(cached_row.expires_at)
        not_expired = (expires_at is None or expires_at > now) and cached_row.access_rights in ("PUBLIC_OPEN", "LICENSED_ACTIVE") and cached_row.status == "ACTIVE"
        integrity_ok = _verify_cached_record_integrity(cached_row)
    else:
        ttl_valid = False
        not_expired = False
        integrity_ok = False

    if eff_offline:
        if cached_row is not None:
            question = None
            if not ttl_valid:
                question = (
                    f"Standards lookup is running offline and cached record for '{cached_row.standard_name}' "
                    f"({cached_row.edition}) exceeded cache TTL; confirm whether a newer edition applies."
                )
            return _record_to_result(
                cached_row,
                from_cache=True,
                offline_fallback=True,
                unresolved_question=question,
                now_utc=now,
            )
        return StandardsLookupResult(
            record_id=None,
            source_key=source_key,
            publisher=target["publisher"],
            domain=target["domain"],
            source_url=target_url,
            jurisdiction=target["jurisdiction"],
            standard_name=target["standard_name"],
            edition=validated_query.edition or target.get("edition"),
            amendment="",
            effective_date=None,
            local_adoption_status="UNKNOWN",
            access_rights="UNAVAILABLE",
            status="UNAVAILABLE",
            content_sha256=None,
            from_cache=False,
            offline_fallback=True,
            unresolved_question=(
                f"Standards lookup is offline and no cached official record exists for '{target['standard_name']}'."
            ),
            metadata={},
            executable_rules_emitted=False,
        )

    if cached_row is not None and ttl_valid and not_expired and integrity_ok:
        return _record_to_result(
            cached_row,
            from_cache=True,
            offline_fallback=False,
            unresolved_question=None,
            now_utc=now,
        )

    # Attempt outbound allowlisted HTTPS fetch
    try:
        if fetcher is not None:
            # Even when an injected fetcher is used in tests, enforce URL + DNS SSRF guard first!
            checked_url = validate_official_standards_url(target_url)
            host = (urlsplit(checked_url).hostname or "").lower().rstrip(".")
            if resolver is not None:
                assert_resolved_host_is_public(host, resolver=resolver)
            fetched = fetcher(checked_url, outbound_params)
            if isinstance(fetched, dict) and fetched.get("final_url"):
                validate_official_standards_url(str(fetched["final_url"]))
        else:
            fetched = _fetch_official_https(
                target_url,
                outbound_params,
                resolver=resolver,
                transport=transport,
            )
    except (StandardsLookupSecurityError, StandardsSanitizationError):
        # Security / SSRF / PII violations must ALWAYS fail closed, never degrade to fallback.
        raise
    except Exception as exc:
        if cached_row is not None:
            return _record_to_result(
                cached_row,
                from_cache=True,
                offline_fallback=True,
                unresolved_question=(
                    f"Live lookup from '{target['domain']}' failed ({exc}); "
                    f"using cached '{cached_row.standard_name}' ({cached_row.edition}) for provisional review."
                ),
                now_utc=now,
            )
        return StandardsLookupResult(
            record_id=None,
            source_key=source_key,
            publisher=target["publisher"],
            domain=target["domain"],
            source_url=target_url,
            jurisdiction=target["jurisdiction"],
            standard_name=target["standard_name"],
            edition=validated_query.edition or target.get("edition"),
            amendment="",
            effective_date=None,
            local_adoption_status="UNKNOWN",
            access_rights="UNAVAILABLE",
            status="UNAVAILABLE",
            content_sha256=None,
            from_cache=False,
            offline_fallback=True,
            unresolved_question=(
                f"Official standard source '{target_url}' is currently unreachable ({exc}) and no cached copy exists."
            ),
            metadata={},
            executable_rules_emitted=False,
        )

    fetched_dict = strip_executable_rules(dict(fetched or {}))
    data = strip_executable_rules(dict(fetched_dict.get("data") or fetched_dict))
    final_url = validate_official_standards_url(str(fetched_dict.get("final_url") or target_url))
    final_host = (urlsplit(final_url).hostname or target["domain"]).lower().rstrip(".")

    edition = str(data.get("edition") or validated_query.edition or target.get("edition") or "latest")[:64]
    amendment = str(data.get("amendment") or "")[:128]
    effective_date = str(data["effective_date"])[:32] if data.get("effective_date") else None
    publisher = str(data.get("publisher") or target["publisher"])[:160]
    standard_name = str(data.get("standard_name") or target["standard_name"])[:160]
    jurisdiction = str(data.get("jurisdiction") or target["jurisdiction"])[:32]
    local_adoption = str(data.get("local_adoption_status") or "ADOPTED")
    if local_adoption not in ("ADOPTED", "NOT_ADOPTED", "PENDING", "TRANSITION", "INAPPLICABLE", "UNKNOWN"):
        local_adoption = "UNKNOWN"
    access_rights = str(data.get("access_rights") or "PUBLIC_OPEN")
    if access_rights not in ("PUBLIC_OPEN", "LICENSED_ACTIVE", "EXPIRED", "REVOKED", "UNAVAILABLE"):
        access_rights = "UNAVAILABLE"
    rec_status: RecordStatusLiteral = "EXPIRED" if access_rights in ("EXPIRED", "REVOKED") else ("UNAVAILABLE" if access_rights == "UNAVAILABLE" else "ACTIVE")

    expires_at_val: datetime | None = None
    if data.get("expires_at"):
        try:
            expires_at_val = _ensure_utc(datetime.fromisoformat(str(data["expires_at"])))
        except ValueError:
            expires_at_val = None

    raw_sha = str(fetched_dict.get("raw_sha256") or data.get("content_sha256") or "").strip().lower()
    payload_store = {
        "canonical_payload": data,
        "retrieved_via": final_url,
    }
    if _SHA256_HEX_RE.fullmatch(raw_sha) and "raw_sha256" in fetched_dict:
        payload_store["raw_sha256"] = raw_sha
        payload_store["canonical_sha256"] = canonical_payload_sha256(data)
        sha_to_save = raw_sha
    else:
        payload_store["canonical_payload"] = data
        sha_to_save = canonical_payload_sha256(data)

    saved = seed_or_upsert_reference_source_record(
        db,
        source_key=source_key,
        publisher=publisher,
        domain=final_host,
        source_url=final_url,
        jurisdiction=jurisdiction,
        standard_name=standard_name,
        edition=edition,
        amendment=amendment,
        effective_date=effective_date,
        local_adoption_status=local_adoption,  # type: ignore[arg-type]
        access_rights=access_rights,  # type: ignore[arg-type]
        status=rec_status,
        payload_json=payload_store,
        content_sha256=sha_to_save,
        retrieved_at=now,
        expires_at=expires_at_val,
    )
    db.commit()
    db.refresh(saved)
    return _record_to_result(
        saved,
        from_cache=False,
        offline_fallback=False,
        unresolved_question=None,
        now_utc=now,
    )
