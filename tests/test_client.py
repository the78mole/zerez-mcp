from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from zerez import ZerezClient, ZerezError
from zerez.cli import main
from zerez.client import split_keywords

GQL = "https://app-zerez-weeu-gatewaysvc-prod-01.azurewebsites.net/graphql/"
UNIT_ID = "932a36b7-2851-4b94-01a1-08df4c970ae4"

UNIT_TYPE = {
    "name": "Unit",
    "kind": "OBJECT",
    "inputFields": None,
    "enumValues": None,
    "fields": [
        {
            "name": "id",
            "type": {
                "name": None,
                "kind": "NON_NULL",
                "ofType": {"name": "UUID", "kind": "SCALAR"},
            },
        },
        {"name": "unitCode", "type": {"name": "String", "kind": "SCALAR"}},
        {"name": "ratedCurrent", "type": {"name": "Float", "kind": "SCALAR"}},
        {"name": "netFeedIn", "type": {"name": "NetFeedIn", "kind": "ENUM"}},
        {"name": "ledgerStartTransactionId", "type": {"name": "Long", "kind": "SCALAR"}},
        {"name": "unitType", "type": {"name": "UnitType", "kind": "OBJECT"}},
    ],
}

OVERVIEW_ITEM = {
    "id": UNIT_ID,
    "unitCode": "ZE-KAXY-Z16S-0001",
    "modelName": "SUN-3.6K-SG06LP1-EU-BM2",
    "validityEndDate": "1900-01-01T03:17:16.873Z",
}

CERTIFICATE = {
    "id": "c1",
    "certificateCode": "ZE-KAXY-Z16S",
    "certificateNumber": "A3 50734054 0001",
    "certificateFiles": [
        {
            "id": "f1",
            "certificateFileName": "x.pdf",
            "certificateFileStorageLocation": "api/PublicDownload/ABC",
        }
    ],
}


def _gql(data: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"data": data})


def _handler(request: httpx.Request) -> httpx.Response:
    query = json.loads(request.content)["query"]
    if "__type" in query:
        return _gql({"__type": UNIT_TYPE})
    if "unitOverview" in query:
        return _gql({"unitOverview": {"totalCount": 1, "items": [OVERVIEW_ITEM]}})
    if "unit(id" in query:
        assert "ledgerStartTransactionId" not in query
        assert "netFeedIn" in query
        return _gql(
            {"unit": {"id": UNIT_ID, "unitCode": "ZE-KAXY-Z16S-0001", "ratedCurrent": 15.7}}
        )
    if "certificates(" in query:
        return _gql({"certificates": {"totalCount": 1, "items": [CERTIFICATE]}})
    return httpx.Response(200, json={"errors": [{"message": "unknown"}]})


def _last_variables(route: respx.Route) -> dict[str, Any]:
    variables: dict[str, Any] = json.loads(route.calls.last.request.content)["variables"]
    return variables


@respx.mock
def test_get_unit_by_zerez_id() -> None:
    respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        res = c.get_unit("ze-kaxy-z16s-0001")
    assert res is not None
    assert res["overview"]["unitCode"] == "ZE-KAXY-Z16S-0001"
    assert res["overview"]["validityEndDate"] is None  # placeholder date removed
    assert res["technical"]["ratedCurrent"] == 15.7


@respx.mock
def test_search_builds_filter() -> None:
    route = respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        page = c.search_units(manufacturer="Deye", category="storage_inverter", take=5)
    assert page.total_count == 1
    v = _last_variables(route)
    assert v["take"] == 5
    assert {"certificateHolderName": {"contains": "Deye"}} in v["where"]["and"]
    assert {"category": {"eq": "STORAGE_INVERTER"}} in v["where"]["and"]


@respx.mock
def test_certificate_from_unit_code() -> None:
    route = respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        certs = c.get_certificates("ZE-KAXY-Z16S-0001")
        url = c.file_url(certs[0]["certificateFiles"][0]["certificateFileStorageLocation"])
    assert url.endswith("azurewebsites.net/api/PublicDownload/ABC")
    assert _last_variables(route)["where"] == {"certificateCode": {"eq": "ZE-KAXY-Z16S"}}


@respx.mock
def test_graphql_error_raises() -> None:
    respx.post(GQL).mock(return_value=httpx.Response(200, json={"errors": [{"message": "boom"}]}))
    with ZerezClient() as c, pytest.raises(ZerezError, match="boom"):
        c.graphql("{ x }")


@respx.mock
def test_cli_search_json(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(side_effect=_handler)
    assert main(["search", "SUN", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["items"][0]["unitCode"] == "ZE-KAXY-Z16S-0001"


def test_file_names_are_unique() -> None:
    used: set[str] = set()

    def file(ftype: str) -> dict[str, Any]:
        return {
            "certificateFileName": "A3 1_extsigned.pdf",
            "certificateFileType": {"certificateFileTypeName": ftype},
        }

    names = [
        ZerezClient._file_name(file(t), used)
        for t in ("Cover Sheet", "Perturbations Test Report", "Cover Sheet")
    ]
    assert names == [
        "A3 1_extsigned - Cover Sheet.pdf",
        "A3 1_extsigned - Perturbations Test Report.pdf",
        "A3 1_extsigned - Cover Sheet (2).pdf",
    ]


@respx.mock
def test_download_writes_all_files(tmp_path: Path) -> None:
    files = [
        {
            "id": key,
            "certificateFileName": "x.pdf",
            "certificateFileStorageLocation": f"api/PublicDownload/{key}",
            "certificateFileType": {"certificateFileTypeName": ftype},
        }
        for key, ftype in (("A", "Cover Sheet"), ("B", "Test Report"))
    ]
    cert = {"id": "c1", "certificateFiles": files}
    respx.post(GQL).mock(return_value=_gql({"certificates": {"totalCount": 1, "items": [cert]}}))
    respx.get(url__regex=r".*/api/PublicDownload/.*").mock(
        return_value=httpx.Response(200, content=b"%PDF-")
    )
    with ZerezClient() as c:
        paths = c.download_certificate_files("ZE-KAXY-Z16S", tmp_path)
    assert len({p.name for p in paths}) == 2
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.live
def test_live_unit() -> None:
    with ZerezClient() as c:
        res = c.get_unit("ZE-KAXY-Z16S-0001")
    assert res is not None
    assert res["technical"]["modelName"]


@respx.mock
def test_cli_unit_text(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(side_effect=_handler)
    assert main(["unit", "ZE-KAXY-Z16S-0001"]) == 0
    out = capsys.readouterr().out
    assert "== Technische Daten ==" in out
    assert "Bemessungsstrom [A]" in out


@respx.mock
def test_cli_cert_hides_storage_location(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(side_effect=_handler)
    assert main(["cert", "ZE-KAXY-Z16S", "--json"]) == 0
    certs = json.loads(capsys.readouterr().out)
    f = certs[0]["certificateFiles"][0]
    assert "certificateFileStorageLocation" not in f
    assert f["downloadUrl"].endswith("/api/PublicDownload/ABC")


@respx.mock
def test_cli_search_table(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(side_effect=_handler)
    assert main(["search", "-m", "Deye"]) == 0
    captured = capsys.readouterr()
    assert "ZEREZ ID" in captured.out
    assert "von 1" in captured.err


@respx.mock
def test_cli_unknown_unit(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(return_value=_gql({"unitOverview": {"totalCount": 0, "items": []}}))
    assert main(["unit", "ZE-0000-0000-0001"]) == 1
    assert "Keine Einheit" in capsys.readouterr().err


@respx.mock
def test_cli_error_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    respx.post(GQL).mock(return_value=httpx.Response(200, json={"errors": [{"message": "boom"}]}))
    assert main(["norms"]) == 2
    assert "boom" in capsys.readouterr().err


@respx.mock
def test_search_keywords_are_anded() -> None:
    route = respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        c.search_units(text="Multiplus  5000")
    conds = _last_variables(route)["where"]["and"]
    assert len(conds) == 2
    assert {"modelName": {"contains": "Multiplus"}} in conds[0]["or"]
    assert {"modelName": {"contains": "5000"}} in conds[1]["or"]


@respx.mock
def test_cli_search_several_keywords() -> None:
    route = respx.post(GQL).mock(side_effect=_handler)
    assert main(["search", "Multiplus", "5000", "--json"]) == 0
    assert len(_last_variables(route)["where"]["and"]) == 2


def test_split_keywords() -> None:
    assert split_keywords(None) == []
    assert split_keywords("  a b ") == ["a", "b"]
    assert split_keywords(["a b", "c"]) == ["a", "b", "c"]
