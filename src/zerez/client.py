"""Client-Bibliothek für das öffentliche ZEREZ-Backend (GraphQL).

Das Frontend https://www.zerez.net/units-and-certificates spricht ein
HotChocolate-GraphQL-Gateway an. Für lesende Abfragen ist keine
Anmeldung nötig. Einige Felder (z. B. Matrixparameter) sind nur für
berechtigte Rollen sichtbar und kommen anonym als ``null`` zurück.

Die Bibliothek ist bewusst frei von CLI-Code, damit sie später direkt als
Grundlage für einen MCP-Server dienen kann.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from . import queries

DEFAULT_BASE_URL = "https://app-zerez-weeu-gatewaysvc-prod-01.azurewebsites.net"
GRAPHQL_PATH = "/graphql/"

# ZE-XXXX-XXXX-0001 = Einheit, ZE-XXXX-XXXX = Zertifikat
UNIT_CODE_RE = re.compile(r"^ZE-[A-Z0-9]{4}-[A-Z0-9]{4}-\d{4}$", re.I)
CERT_CODE_RE = re.compile(r"^ZE-[A-Z0-9]{4}-[A-Z0-9]{4}$", re.I)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

# Platzhalterdatum, das das Backend statt null liefert.
NULL_DATE_PREFIX = "1900-01-01"

# Diese Felder der Einheit sind intern (Audit/Ledger/Rechte) und für Nutzer
# nicht interessant.
_UNIT_FIELD_EXCLUDE = re.compile(
    r"^(ledger.*|grantAccess.*|has.*Grants|createdBy|modifiedBy|tenantId|"
    r"unitTypeId|manufacturerId|replacedByUnitId)$"
)

CATEGORIES = [
    "INVERTER", "STORAGE_INVERTER", "ASYNCHRONOUS_GENERATOR", "SYNCHRONOUS_GENERATOR",
    "FUEL_CELL", "UNDERVOLTAGE_PROTECTION", "PAV_E_MONITORING", "VOLTAGE_REGULATOR",
    "PROTECTIVE_DEVICE_INTERMEDIATE", "EZA_CONTROLLER", "OTHER",
]
PRIMARY_ENERGY_SOURCES = [
    "WIND", "PV", "PV_WITH_STORAGE", "OTHER_FUELS", "STORAGE", "WATER", "BIOGAS",
    "OTHER", "NOT_APPLICABLE",
]


class ZerezError(Exception):
    """Fehler bei der Kommunikation mit dem ZEREZ-Backend."""

    def __init__(self, message: str, errors: list[dict] | None = None):
        super().__init__(message)
        self.errors = errors or []


@dataclass
class Page:
    total_count: int
    items: list[dict[str, Any]]
    skip: int
    take: int


def clean_dates(obj: Any) -> Any:
    """Ersetzt das Platzhalterdatum 1900-01-01 rekursiv durch ``None``."""
    if isinstance(obj, dict):
        return {k: clean_dates(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_dates(v) for v in obj]
    if isinstance(obj, str) and obj.startswith(NULL_DATE_PREFIX):
        return None
    return obj


def _unwrap(t: dict) -> tuple[str | None, str | None, bool]:
    """Gibt (Name, Kind, ist_Liste) des innersten Typs zurück."""
    is_list = False
    while t and t.get("name") is None:
        if t.get("kind") == "LIST":
            is_list = True
        t = t.get("ofType") or {}
    return t.get("name"), t.get("kind"), is_list


class ZerezClient:
    """Synchroner Client für das ZEREZ-GraphQL-Backend."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        token: str | None = None,
        http: httpx.Client | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "zerez-client/0.1",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = http or httpx.Client(timeout=timeout, headers=headers, follow_redirects=True)
        self._type_cache: dict[str, dict] = {}

    # -- Lebenszyklus -----------------------------------------------------
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "ZerezClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- Low level --------------------------------------------------------
    def graphql(self, query: str, variables: dict | None = None, *, allow_partial: bool = False) -> dict:
        """Führt eine beliebige GraphQL-Abfrage aus und gibt ``data`` zurück.

        Bei GraphQL-Fehlern wird ``ZerezError`` geworfen, außer
        ``allow_partial`` ist gesetzt und es gibt Teildaten.
        """
        try:
            resp = self._http.post(
                self.base_url + GRAPHQL_PATH,
                json={"query": query, "variables": variables or {}},
            )
        except httpx.HTTPError as e:
            raise ZerezError(f"Verbindungsfehler: {e}") from e
        if resp.status_code >= 400 and "application/json" not in resp.headers.get("content-type", ""):
            raise ZerezError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        payload = resp.json()
        errors = payload.get("errors") or []
        data = payload.get("data")
        if errors and not (allow_partial and data):
            msgs = "; ".join(
                (e.get("extensions") or {}).get("message") or e.get("message", "?") for e in errors
            )
            raise ZerezError(f"GraphQL-Fehler: {msgs}", errors)
        return data or {}

    # -- Schema -----------------------------------------------------------
    def type_info(self, name: str) -> dict:
        """Introspection eines GraphQL-Typs (Felder, Enum-Werte, Input-Felder)."""
        if name not in self._type_cache:
            t = self.graphql(queries.TYPE_FIELDS, {"name": name}).get("__type")
            if not t:
                raise ZerezError(f"Typ {name!r} existiert nicht im Schema")
            self._type_cache[name] = t
        return self._type_cache[name]

    def _unit_scalar_fields(self) -> list[str]:
        fields = []
        for f in self.type_info("Unit")["fields"] or []:
            _, kind, _ = _unwrap(f["type"])
            if kind in ("SCALAR", "ENUM") and not _UNIT_FIELD_EXCLUDE.match(f["name"]):
                fields.append(f["name"])
        return fields

    # -- Einheiten --------------------------------------------------------
    def search_units(
        self,
        *,
        text: str | None = None,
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
        where: dict | None = None,
        order: list[dict] | None = None,
        skip: int = 0,
        take: int = 20,
    ) -> Page:
        """Durchsucht die Einheitenübersicht (wie die Tabelle auf zerez.net).

        Alle Textfilter sind Teilstring-Suchen (``contains``), außer
        ``unit_code`` (exakt, oder Präfix bei Zertifikatscode).
        ``text`` sucht gleichzeitig in Modell, Hersteller, ZEREZ-ID und
        Zertifikatsnummer.
        """
        conds: list[dict] = []
        if text:
            conds.append({"or": [
                {"modelName": {"contains": text}},
                {"certificateHolderName": {"contains": text}},
                {"unitCode": {"contains": text.upper()}},
                {"certificateNumber": {"contains": text}},
            ]})
        if unit_code:
            code = unit_code.strip().upper()
            conds.append({"unitCode": {"eq": code} if UNIT_CODE_RE.match(code) else {"startsWith": code}})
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
        data = self.graphql(queries.UNIT_OVERVIEW, {
            "skip": skip, "take": take, "where": flt,
            "order": order or [{"modifiedAt": "DESC"}],
        })
        seg = data.get("unitOverview") or {}
        return Page(seg.get("totalCount", 0), clean_dates(seg.get("items") or []), skip, take)

    def get_unit_overview(self, zerez_id: str) -> dict | None:
        """Übersichtsdatensatz einer Einheit über ihre ZEREZ-ID (ZE-XXXX-XXXX-NNNN)."""
        page = self.search_units(where={"unitCode": {"eq": zerez_id.strip().upper()}}, take=1)
        return page.items[0] if page.items else None

    def get_unit_details(self, unit_id: str) -> dict | None:
        """Alle öffentlich sichtbaren technischen Daten einer Einheit (per UUID)."""
        fields = "\n".join(self._unit_scalar_fields()) + queries.UNIT_NESTED_FIELDS
        q = queries.UNIT_DETAIL_TEMPLATE.format(fields=fields)
        data = self.graphql(q, {"id": unit_id}, allow_partial=True)
        return clean_dates(data.get("unit"))

    def get_unit(self, ident: str) -> dict | None:
        """Einheit über ZEREZ-ID oder UUID: Übersicht + technische Daten zusammengeführt."""
        ident = ident.strip()
        if UUID_RE.match(ident):
            details = self.get_unit_details(ident)
            if not details:
                return None
            overview = self.get_unit_overview(details["unitCode"]) or {}
        else:
            overview = self.get_unit_overview(ident)
            if not overview:
                return None
            details = self.get_unit_details(overview["id"]) or {}
        return {"overview": overview, "technical": details}

    # -- Zertifikate ------------------------------------------------------
    def search_certificates(
        self, where: dict | None = None, *, skip: int = 0, take: int = 20,
        order: list[dict] | None = None,
    ) -> Page:
        data = self.graphql(queries.CERTIFICATES, {
            "where": where, "skip": skip, "take": take,
            "order": order or [{"revision": "DESC"}],
        })
        seg = data.get("certificates") or {}
        return Page(seg.get("totalCount", 0), clean_dates(seg.get("items") or []), skip, take)

    def get_certificates(self, ident: str) -> list[dict]:
        """Zertifikat(e) über Zertifikatscode (ZE-XXXX-XXXX), ZEREZ-ID einer
        Einheit, Zertifikatsnummer oder UUID. Mehrere Revisionen möglich."""
        ident = ident.strip()
        if UUID_RE.match(ident):
            where = {"id": {"eq": ident}}
        elif UNIT_CODE_RE.match(ident):
            where = {"certificateCode": {"eq": ident.upper().rsplit("-", 1)[0]}}
        elif CERT_CODE_RE.match(ident):
            where = {"certificateCode": {"eq": ident.upper()}}
        else:
            where = {"certificateNumber": {"eq": ident}}
        return self.search_certificates(where, take=50).items

    def get_certificate_chain(self, certificate_id: str) -> list[dict]:
        """Revisions-/Erweiterungskette eines Zertifikats."""
        data = self.graphql(queries.CERTIFICATE_CHAIN, {"certificateId": certificate_id})
        return clean_dates(data.get("completeCertificateChainInfo") or [])

    def list_norms(self, take: int = 200) -> list[dict]:
        data = self.graphql(queries.CERTIFICATE_NORMS, {"take": take, "skip": 0})
        return clean_dates((data.get("certificateNormIssueDates") or {}).get("items") or [])

    # -- Dateien ----------------------------------------------------------
    def file_url(self, storage_location: str) -> str:
        """Absolute Download-URL eines Nachweisdokuments.

        ``certificateFileStorageLocation`` ist ein signierter, kurzlebiger
        Pfad (``api/PublicDownload/...``) relativ zum Gateway.
        """
        if storage_location.startswith("http"):
            return storage_location
        return f"{self.base_url}/{storage_location.lstrip('/')}"

    def download_file(self, storage_location: str, target: Path) -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._http.stream("GET", self.file_url(storage_location), headers={"Accept": "*/*"}) as r:
            if r.status_code >= 400:
                raise ZerezError(f"Download fehlgeschlagen: HTTP {r.status_code}")
            with open(target, "wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
        return target

    def download_certificate_files(self, ident: str, out_dir: Path) -> list[Path]:
        """Lädt alle Nachweisdokumente der zum Bezeichner passenden Zertifikate."""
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
    def _file_name(f: dict, used: set[str]) -> str:
        """Eindeutiger Dateiname: ZEREZ vergibt oft denselben Namen für alle
        Dokumente eines Zertifikats, daher wird der Dokumenttyp angehängt."""
        name = f.get("certificateFileName") or f"{f.get('id')}.pdf"
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, "pdf"
        ftype = ((f.get("certificateFileType") or {}).get("certificateFileTypeName") or "").strip()
        if ftype:
            stem = f"{stem} - {ftype}"
        stem = re.sub(r"[\\/:*?\"<>|]", "_", stem)
        candidate, n = f"{stem}.{ext}", 2
        while candidate.lower() in used:
            candidate, n = f"{stem} ({n}).{ext}", n + 1
        used.add(candidate.lower())
        return candidate
