"""Command line interface for the ZEREZ register.

The user-facing output and help texts are German, matching the labels on zerez.net.

Examples::

    zerez search Multiplus 5000
    zerez search --manufacturer SMA --category INVERTER --take 50
    zerez unit ZE-KAXY-Z16S-0001
    zerez cert ZE-KAXY-Z16S
    zerez download ZE-KAXY-Z16S -o ./pdf
    zerez query '{ unitOverview(take: 1) { totalCount } }'
    zerez schema Unit
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .client import (
    CATEGORIES,
    DEFAULT_BASE_URL,
    JSON,
    PRIMARY_ENERGY_SOURCES,
    ZerezClient,
    ZerezError,
)

# German output labels, as on zerez.net.
LABELS = {
    "unitCode": "ZEREZ ID",
    "modelName": "Typ / Modell",
    "modelNumber": "Modellnummer",
    "category": "Kategorie",
    "primaryEnergySource": "Primärenergie",
    "certificateHolderName": "Hersteller",
    "certificateNumber": "Zertifikatsnummer",
    "certificateTypeName": "Nachweisdokument",
    "certificateValidityStatusName": "Zertifikatstatus",
    "certificateNormIssueDateDescriptions": "Norm",
    "certificateIssueDate": "Ausstellungsdatum",
    "validityStartDate": "Gültig ab",
    "validityEndDate": "Gültig bis",
    "isVerified": "Verifiziert",
    "withTG8Rev25Conformity": "TG8 Rev. 25 konform",
    "maxActivePower": "Max. Wirkleistung [kW]",
    "maxApparentPower": "Max. Scheinleistung [kVA]",
    "ratedActivePower": "Bemessungswirkleistung",
    "ratedApparentPower": "Bemessungsscheinleistung",
    "ratedVoltage": "Bemessungsspannung [V]",
    "ratedCurrent": "Bemessungsstrom [A]",
    "createdAt": "Erstellt",
    "modifiedAt": "Geändert",
}

SEARCH_COLS = [
    "unitCode",
    "modelName",
    "certificateHolderName",
    "category",
    "primaryEnergySource",
    "maxActivePower",
    "ratedVoltage",
    "certificateValidityStatusName",
]

MAX_COL_WIDTH = 45


def _fmt(v: Any) -> str:
    if v is None:
        return "–"  # noqa: RUF001 - typographic dash for missing values, as on zerez.net
    if isinstance(v, bool):
        return "ja" if v else "nein"
    if isinstance(v, str) and len(v) >= 19 and v[4] == "-" and v[10] == "T":
        return v[:10]  # ISO timestamp -> date
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _print_json(obj: Any) -> None:
    json.dump(obj, sys.stdout, ensure_ascii=False, indent=2, default=str)
    sys.stdout.write("\n")


def _print_table(rows: Sequence[JSON], cols: Sequence[str]) -> None:
    head = [LABELS.get(c, c) for c in cols]
    data = [[_fmt(r.get(c)) for c in cols] for r in rows]
    widths = [
        min(max([len(h), *(len(d[i]) for d in data)]), MAX_COL_WIDTH) for i, h in enumerate(head)
    ]

    def line(vals: Sequence[str]) -> str:
        return "  ".join(v[:w].ljust(w) for v, w in zip(vals, widths, strict=True))

    print(line(head))
    print("  ".join("-" * w for w in widths))
    for d in data:
        print(line(d))


def _print_kv(d: JSON, indent: int = 0, skip_none: bool = True) -> None:
    pad = " " * indent
    width = max((len(LABELS.get(k, k)) for k in d), default=0)
    for k, v in d.items():
        if v is None and skip_none:
            continue
        label = LABELS.get(k, k)
        if isinstance(v, dict):
            print(f"{pad}{label}:")
            _print_kv(v, indent + 2, skip_none)
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            print(f"{pad}{label}:")
            for item in v:
                _print_kv(item, indent + 4, skip_none)
                print()
        else:
            print(f"{pad}{label.ljust(width)}  {_fmt(v)}")


def cmd_search(c: ZerezClient, a: argparse.Namespace) -> int:
    page = c.search_units(
        text=a.text,
        unit_code=a.code,
        model=a.model,
        manufacturer=a.manufacturer,
        certificate_number=a.certificate,
        category=a.category,
        primary_energy=a.energy,
        norm=a.norm,
        status=a.status,
        min_power=a.min_power,
        max_power=a.max_power,
        where=json.loads(a.where) if a.where else None,
        order=[{a.sort: "DESC" if a.desc else "ASC"}] if a.sort else None,
        skip=a.skip,
        take=a.take,
    )
    if a.json:
        _print_json(
            {
                "totalCount": page.total_count,
                "skip": page.skip,
                "take": page.take,
                "items": page.items,
            }
        )
        return 0
    _print_table(page.items, SEARCH_COLS)
    first = page.skip + 1 if page.items else 0
    last = page.skip + len(page.items)
    print(f"\n{first}–{last} von {page.total_count}", file=sys.stderr)  # noqa: RUF001 - German range dash, as on zerez.net
    return 0


def cmd_unit(c: ZerezClient, a: argparse.Namespace) -> int:
    res = c.get_unit(a.ident)
    if not res:
        print(f"Keine Einheit zu {a.ident!r} gefunden.", file=sys.stderr)
        return 1
    if a.json:
        _print_json(res)
        return 0
    print("== Übersicht ==")
    _print_kv({k: v for k, v in res["overview"].items() if not k.endswith("Id") and k != "id"})
    print("\n== Technische Daten ==")
    _print_kv(res["technical"] or {}, skip_none=not a.all)
    return 0


def cmd_cert(c: ZerezClient, a: argparse.Namespace) -> int:
    certs = c.get_certificates(a.ident)
    if not certs:
        print(f"Kein Zertifikat zu {a.ident!r} gefunden.", file=sys.stderr)
        return 1
    if a.chain:
        for cert in certs:
            cert["chain"] = c.get_certificate_chain(cert["id"])
    for cert in certs:
        for f in cert.get("certificateFiles") or []:
            loc = f.pop("certificateFileStorageLocation", None)
            if loc:
                f["downloadUrl"] = c.file_url(loc)
    if a.json:
        _print_json(certs)
        return 0
    for cert in certs:
        print(f"== Zertifikat {cert.get('certificateNumber')} (Rev. {cert.get('revision')}) ==")
        _print_kv(cert)
        print()
    print("Hinweis: Download-Links sind signiert und nur kurz gültig.", file=sys.stderr)
    return 0


def cmd_download(c: ZerezClient, a: argparse.Namespace) -> int:
    paths = c.download_certificate_files(a.ident, Path(a.output))
    if not paths:
        print("Keine Dokumente gefunden.", file=sys.stderr)
        return 1
    for p in paths:
        print(p)
    return 0


def cmd_norms(c: ZerezClient, a: argparse.Namespace) -> int:
    norms = c.list_norms()
    if a.json:
        _print_json(norms)
    else:
        for n in sorted(norms, key=lambda n: n.get("certificateNormIssueDateDescription") or ""):
            print(n.get("certificateNormIssueDateDescription"))
    return 0


def cmd_query(c: ZerezClient, a: argparse.Namespace) -> int:
    q = Path(a.query[1:]).read_text() if a.query.startswith("@") else a.query
    _print_json(c.graphql(q, json.loads(a.vars) if a.vars else None, allow_partial=True))
    return 0


def cmd_schema(c: ZerezClient, a: argparse.Namespace) -> int:
    t = c.type_info(a.type)
    if a.json:
        _print_json(t)
        return 0
    print(f"{t['name']} ({t['kind']})")
    for f in t.get("fields") or []:
        tt, suffix = f["type"], ""
        while tt and tt.get("name") is None:
            suffix = "[]" if tt.get("kind") == "LIST" else suffix
            tt = tt.get("ofType") or {}
        print(f"  {f['name']}: {tt.get('name')}{suffix}")
    for f in t.get("inputFields") or []:
        print(f"  {f['name']}")
    for e in t.get("enumValues") or []:
        print(f"  {e['name']}")
    return 0


Command = Callable[[ZerezClient, argparse.Namespace], int]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="zerez", description="Abfragen an das ZEREZ-Register (zerez.net)"
    )
    p.add_argument(
        "--base-url", default=DEFAULT_BASE_URL, help="GraphQL-Gateway (Standard: Produktion)"
    )
    p.add_argument("--json", action="store_true", help="Ausgabe als JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="Einheiten suchen (Übersichtstabelle)")
    s.add_argument(
        "text",
        nargs="*",
        help="Suchbegriffe, alle müssen passen (UND): Modell, Hersteller, ZEREZ-ID, "
        "Zertifikatsnummer, z. B. 'Multiplus 5000'",
    )
    s.add_argument("--code", help="ZEREZ-ID der Einheit oder Präfix (z. B. Zertifikatscode)")
    s.add_argument("--model", help="Typ/Modell enthält …")
    s.add_argument("--manufacturer", "-m", help="Hersteller enthält …")
    s.add_argument("--certificate", help="Zertifikatsnummer enthält …")
    s.add_argument("--category", type=str.upper, choices=CATEGORIES)
    s.add_argument("--energy", type=str.upper, choices=PRIMARY_ENERGY_SOURCES, help="Primärenergie")
    s.add_argument("--norm", help="Norm enthält … (z. B. 4105)")
    s.add_argument("--status", help="Zertifikatstatus enthält … (z. B. Valid)")
    s.add_argument("--min-power", type=float, help="max. Wirkleistung ≥ Wert [kW]")
    s.add_argument("--max-power", type=float, help="max. Wirkleistung ≤ Wert [kW]")
    s.add_argument("--where", help="Zusätzlicher Filter als JSON (UnitOverviewFilterInput)")
    s.add_argument("--sort", help="Sortierfeld (Standard: modifiedAt absteigend)")
    s.add_argument("--desc", action="store_true", help="absteigend sortieren")
    s.add_argument("--skip", type=int, default=0)
    s.add_argument("--take", type=int, default=20)
    s.set_defaults(func=cmd_search)

    u = sub.add_parser("unit", help="Einheit mit technischen Daten (ZEREZ-ID oder UUID)")
    u.add_argument("ident")
    u.add_argument("--all", action="store_true", help="auch leere Felder anzeigen")
    u.set_defaults(func=cmd_unit)

    ce = sub.add_parser("cert", help="Zertifikat (Zertifikatscode, ZEREZ-ID, Nummer oder UUID)")
    ce.add_argument("ident")
    ce.add_argument("--chain", action="store_true", help="Revisionskette mit ausgeben")
    ce.set_defaults(func=cmd_cert)

    d = sub.add_parser("download", help="Nachweisdokumente (PDF) herunterladen")
    d.add_argument("ident")
    d.add_argument("-o", "--output", default=".", help="Zielverzeichnis")
    d.set_defaults(func=cmd_download)

    n = sub.add_parser("norms", help="Bekannte Normen auflisten")
    n.set_defaults(func=cmd_norms)

    q = sub.add_parser("query", help="Rohe GraphQL-Abfrage ausführen")
    q.add_argument("query", help="GraphQL-Dokument oder @datei.graphql")
    q.add_argument("--vars", help="Variablen als JSON")
    q.set_defaults(func=cmd_query)

    sc = sub.add_parser("schema", help="Schema-Typ per Introspection anzeigen")
    sc.add_argument("type", help="z. B. Unit, UnitOverview, Certificate, UnitOverviewFilterInput")
    sc.set_defaults(func=cmd_schema)
    m = sub.add_parser("mcp", help="MCP-Server über stdio starten (benötigt zerez-client[mcp])")
    m.set_defaults(func=None)
    return p


def run_mcp() -> int:
    """Start the MCP server on stdio; the optional dependency may be missing."""
    try:
        from .mcp_server import main as mcp_main
    except ImportError:
        print(
            "Fehler: Der MCP-Server braucht das Extra 'mcp': uv tool install 'zerez-client[mcp]'",
            file=sys.stderr,
        )
        return 2
    mcp_main()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # Accept --json anywhere, also after the subcommand.
    args_in = list(sys.argv[1:] if argv is None else argv)
    want_json = "--json" in args_in
    args = build_parser().parse_args([x for x in args_in if x != "--json"])
    args.json = want_json
    if args.cmd == "mcp":
        return run_mcp()
    func: Command = args.func
    try:
        with ZerezClient(base_url=args.base_url) as c:
            return func(c, args)
    except ZerezError as e:
        print(f"Fehler: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
