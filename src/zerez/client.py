"""Client library for the public ZEREZ backend (GraphQL).

The frontend at https://www.zerez.net/units-and-certificates talks to a HotChocolate GraphQL
gateway. Read queries need no authentication. Some fields (for example the matrix parameters)
are only visible to authorised roles and come back as ``null`` for anonymous clients.

The library has no CLI code in it, so it can back an MCP server directly.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any

import httpx

from . import queries

JSON = dict[str, Any]

DEFAULT_BASE_URL = "https://app-zerez-weeu-gatewaysvc-prod-01.azurewebsites.net"
GRAPHQL_PATH = "/graphql/"

# ZE-XXXX-XXXX-0001 is a unit, ZE-XXXX-XXXX a certificate.
UNIT_CODE_RE = re.compile(r"^ZE-[A-Z0-9]{4}-[A-Z0-9]{4}-\d{4}$", re.IGNORECASE)
CERT_CODE_RE = re.compile(r"^ZE-[A-Z0-9]{4}-[A-Z0-9]{4}$", re.IGNORECASE)
UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)

# Placeholder date the backend returns instead of null.
NULL_DATE_PREFIX = "1900-01-01"

# Internal unit fields (audit, ledger, access grants) that are of no interest to users.
_UNIT_FIELD_EXCLUDE = re.compile(
    r"^(ledger.*|grantAccess.*|has.*Grants|createdBy|modifiedBy|tenantId|"
    r"unitTypeId|manufacturerId|replacedByUnitId)$"
)

_UNSAFE_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')

CATEGORIES = [
    "INVERTER",
    "STORAGE_INVERTER",
    "ASYNCHRONOUS_GENERATOR",
    "SYNCHRONOUS_GENERATOR",
    "FUEL_CELL",
    "UNDERVOLTAGE_PROTECTION",
    "PAV_E_MONITORING",
    "VOLTAGE_REGULATOR",
    "PROTECTIVE_DEVICE_INTERMEDIATE",
    "EZA_CONTROLLER",
    "OTHER",
]
PRIMARY_ENERGY_SOURCES = [
    "WIND",
    "PV",
    "PV_WITH_STORAGE",
    "OTHER_FUELS",
    "STORAGE",
    "WATER",
    "BIOGAS",
    "OTHER",
    "NOT_APPLICABLE",
]


class ZerezError(Exception):
    """Error while talking to the ZEREZ backend."""

    def __init__(self, message: str, errors: list[JSON] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


@dataclass
class Page:
    """One page of a paginated result."""

    total_count: int
    items: list[JSON]
    skip: int
    take: int


def clean_dates(obj: Any) -> Any:
    """Recursively replace the 1900-01-01 placeholder date with ``None``."""
    if isinstance(obj, dict):
        return {k: clean_dates(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_dates(v) for v in obj]
    if isinstance(obj, str) and obj.startswith(NULL_DATE_PREFIX):
        return None
    return obj


def _unwrap(t: JSON) -> tuple[str | None, str | None, bool]:
    """Return (name, kind, is_list) of the innermost GraphQL type."""
    is_list = False
    while t and t.get("name") is None:
        if t.get("kind") == "LIST":
            is_list = True
        t = t.get("ofType") or {}
    return t.get("name"), t.get("kind"), is_list


def split_keywords(text: str | Sequence[str] | None) -> list[str]:
    """Split search text into keywords at whitespace, dropping empty ones."""
    if not text:
        return []
    parts = [text] if isinstance(text, str) else list(text)
    return [term for part in parts for term in part.split()]


def _keyword_condition(term: str) -> JSON:
    """Filter matching one keyword in any of the searchable text fields."""
    return {
        "or": [
            {"modelName": {"contains": term}},
            {"certificateHolderName": {"contains": term}},
            {"unitCode": {"contains": term.upper()}},
            {"certificateNumber": {"contains": term}},
        ]
    }


class ZerezClient:
    """Synchronous client for the ZEREZ GraphQL backend."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        token: str | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "zerez-client",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = http or httpx.Client(timeout=timeout, headers=headers, follow_redirects=True)
        self._type_cache: dict[str, JSON] = {}

    # -- Lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> ZerezClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- Low level ---------------------------------------------------------
    def graphql(
        self, query: str, variables: JSON | None = None, *, allow_partial: bool = False
    ) -> JSON:
        """Run any GraphQL query and return its ``data``.

        GraphQL errors raise ``ZerezError`` unless ``allow_partial`` is set and the response
        still carries data.
        """
        try:
            resp = self._http.post(
                self.base_url + GRAPHQL_PATH,
                json={"query": query, "variables": variables or {}},
            )
        except httpx.HTTPError as e:
            raise ZerezError(f"connection error: {e}") from e
        content_type = resp.headers.get("content-type", "")
        if resp.status_code >= 400 and "application/json" not in content_type:
            raise ZerezError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        payload: JSON = resp.json()
        errors: list[JSON] = payload.get("errors") or []
        data: JSON | None = payload.get("data")
        if errors and not (allow_partial and data):
            msgs = "; ".join(
                (e.get("extensions") or {}).get("message") or e.get("message", "?") for e in errors
            )
            raise ZerezError(f"GraphQL error: {msgs}", errors)
        return data or {}

    # -- Schema ------------------------------------------------------------
    def type_info(self, name: str) -> JSON:
        """Introspect a GraphQL type (fields, enum values, input fields)."""
        if name not in self._type_cache:
            t: JSON | None = self.graphql(queries.TYPE_FIELDS, {"name": name}).get("__type")
            if not t:
                raise ZerezError(f"type {name!r} does not exist in the schema")
            self._type_cache[name] = t
        return self._type_cache[name]

    def _unit_scalar_fields(self) -> list[str]:
        fields = []
        for f in self.type_info("Unit")["fields"] or []:
            _, kind, _ = _unwrap(f["type"])
            if kind in ("SCALAR", "ENUM") and not _UNIT_FIELD_EXCLUDE.match(f["name"]):
                fields.append(f["name"])
        return fields

    # -- Units -------------------------------------------------------------
    def search_units(
        self,
        *,
        text: str | Sequence[str] | None = None,
        unit_code: str | None = None,
        model: str | None = None,
        manufacturer: str | None = None,
        certificate_number: str | None = None,
        certificate_id: str | None = None,
        category: str | None = None,
        primary_energy: str | None = None,
        norm: str | None = None,
        status: str | None = None,
        min_power: float | None = None,
        max_power: float | None = None,
        where: JSON | None = None,
        order: list[JSON] | None = None,
        skip: int = 0,
        take: int = 20,
    ) -> Page:
        """Search the unit overview (the table on zerez.net).

        All text filters are substring matches (``contains``) except ``unit_code``, which is an
        exact match for a unit ZEREZ ID and a prefix match otherwise (e.g. a certificate code).
        ``text`` is split into keywords at whitespace (a list of keywords works as well). Each
        keyword must appear in the model, manufacturer, ZEREZ ID or certificate number; all
        keywords must match (AND). Matching is case-insensitive.
        Power values are in kW.
        """
        conds: list[JSON] = []
        conds.extend(_keyword_condition(term) for term in split_keywords(text))
        if unit_code:
            code = unit_code.strip().upper()
            op = "eq" if UNIT_CODE_RE.match(code) else "startsWith"
            conds.append({"unitCode": {op: code}})
        if model:
            conds.append({"modelName": {"contains": model}})
        if manufacturer:
            conds.append({"certificateHolderName": {"contains": manufacturer}})
        if certificate_number:
            conds.append({"certificateNumber": {"contains": certificate_number}})
        if certificate_id:
            conds.append({"certificateId": {"eq": certificate_id}})
        if category:
            conds.append({"category": {"eq": category.upper()}})
        if primary_energy:
            conds.append({"primaryEnergySource": {"eq": primary_energy.upper()}})
        if norm:
            conds.append({"certificateNormIssueDateDescriptions": {"contains": norm}})
        if status:
            conds.append({"certificateValidityStatusName": {"contains": status}})
        if min_power is not None:
            conds.append({"maxActivePower": {"gte": min_power}})
        if max_power is not None:
            conds.append({"maxActivePower": {"lte": max_power}})
        if where:
            conds.append(where)
        flt = {"and": conds} if len(conds) > 1 else (conds[0] if conds else None)
        data = self.graphql(
            queries.UNIT_OVERVIEW,
            {
                "skip": skip,
                "take": take,
                "where": flt,
                "order": order or [{"modifiedAt": "DESC"}],
            },
        )
        seg: JSON = data.get("unitOverview") or {}
        return Page(seg.get("totalCount", 0), clean_dates(seg.get("items") or []), skip, take)

    def get_unit_overview(self, zerez_id: str) -> JSON | None:
        """Overview record of a unit by its ZEREZ ID (ZE-XXXX-XXXX-NNNN)."""
        page = self.search_units(where={"unitCode": {"eq": zerez_id.strip().upper()}}, take=1)
        return page.items[0] if page.items else None

    def get_unit_details(self, unit_id: str) -> JSON | None:
        """All publicly visible technical data of a unit, by UUID."""
        fields = "\n".join(self._unit_scalar_fields()) + queries.UNIT_NESTED_FIELDS
        q = queries.UNIT_DETAIL_TEMPLATE.format(fields=fields)
        data = self.graphql(q, {"id": unit_id}, allow_partial=True)
        unit: JSON | None = clean_dates(data.get("unit"))
        return unit

    def get_unit(self, ident: str) -> JSON | None:
        """Unit by ZEREZ ID or UUID: overview and technical data combined."""
        ident = ident.strip()
        if UUID_RE.match(ident):
            details = self.get_unit_details(ident)
            if not details:
                return None
            overview = self.get_unit_overview(details["unitCode"]) or {}
        else:
            found = self.get_unit_overview(ident)
            if not found:
                return None
            overview = found
            details = self.get_unit_details(overview["id"]) or {}
        return {"overview": overview, "technical": details}

    # -- Certificates ------------------------------------------------------
    def search_certificates(
        self,
        where: JSON | None = None,
        *,
        skip: int = 0,
        take: int = 20,
        order: list[JSON] | None = None,
    ) -> Page:
        """Search certificates with a raw ``CertificateFilterInput``."""
        data = self.graphql(
            queries.CERTIFICATES,
            {
                "where": where,
                "skip": skip,
                "take": take,
                "order": order or [{"revision": "DESC"}],
            },
        )
        seg: JSON = data.get("certificates") or {}
        return Page(seg.get("totalCount", 0), clean_dates(seg.get("items") or []), skip, take)

    def get_certificates(self, ident: str) -> list[JSON]:
        """Certificate(s) by certificate code (ZE-XXXX-XXXX), unit ZEREZ ID, certificate number
        or UUID. Several revisions may match."""
        ident = ident.strip()
        where: JSON
        if UUID_RE.match(ident):
            where = {"id": {"eq": ident}}
        elif UNIT_CODE_RE.match(ident):
            where = {"certificateCode": {"eq": ident.upper().rsplit("-", 1)[0]}}
        elif CERT_CODE_RE.match(ident):
            where = {"certificateCode": {"eq": ident.upper()}}
        else:
            where = {"certificateNumber": {"eq": ident}}
        return self.search_certificates(where, take=50).items

    def get_certificate_chain(self, certificate_id: str) -> list[JSON]:
        """Revision and extension chain of a certificate."""
        data = self.graphql(queries.CERTIFICATE_CHAIN, {"certificateId": certificate_id})
        chain: list[JSON] = clean_dates(data.get("completeCertificateChainInfo") or [])
        return chain

    def list_norms(self, take: int = 200) -> list[JSON]:
        """Grid codes (norm and issue date) known to the register."""
        data = self.graphql(queries.CERTIFICATE_NORMS, {"take": take, "skip": 0})
        norms: list[JSON] = clean_dates(
            (data.get("certificateNormIssueDates") or {}).get("items") or []
        )
        return norms

    # -- Files -------------------------------------------------------------
    def file_url(self, storage_location: str) -> str:
        """Absolute download URL of a certificate document.

        ``certificateFileStorageLocation`` is a signed, short-lived path
        (``api/PublicDownload/...``) relative to the gateway.
        """
        if storage_location.startswith("http"):
            return storage_location
        return f"{self.base_url}/{storage_location.lstrip('/')}"

    def download_file(self, storage_location: str, target: Path) -> Path:
        """Download one document to ``target``."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        url = self.file_url(storage_location)
        with self._http.stream("GET", url, headers={"Accept": "*/*"}) as r:
            if r.status_code >= 400:
                raise ZerezError(f"download failed: HTTP {r.status_code}")
            with open(target, "wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
        return target

    def download_certificate_files(self, ident: str, out_dir: Path) -> list[Path]:
        """Download all documents of the certificates matching ``ident``."""
        paths: list[Path] = []
        used: set[str] = set()
        for cert in self.get_certificates(ident):
            for f in cert.get("certificateFiles") or []:
                loc = f.get("certificateFileStorageLocation")
                if not loc:
                    continue
                name = self._file_name(f, used)
                paths.append(self.download_file(loc, Path(out_dir) / name))
        return paths

    @staticmethod
    def _file_name(f: JSON, used: set[str]) -> str:
        """Unique file name. ZEREZ often gives every document of a certificate the same name,
        so the document type is appended."""
        name: str = f.get("certificateFileName") or f"{f.get('id')}.pdf"
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, "pdf"
        ftype = ((f.get("certificateFileType") or {}).get("certificateFileTypeName") or "").strip()
        if ftype:
            stem = f"{stem} - {ftype}"
        stem = _UNSAFE_FILENAME_CHARS.sub("_", stem)
        candidate, n = f"{stem}.{ext}", 2
        while candidate.lower() in used:
            candidate, n = f"{stem} ({n}).{ext}", n + 1
        used.add(candidate.lower())
        return candidate
