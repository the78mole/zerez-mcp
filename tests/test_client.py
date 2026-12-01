import json

import httpx
import pytest
import respx

from zerez import ZerezClient, ZerezError
from zerez.cli import main

GQL = "https://app-zerez-weeu-gatewaysvc-prod-01.azurewebsites.net/graphql/"

UNIT_TYPE = {
    "name": "Unit", "kind": "OBJECT", "inputFields": None, "enumValues": None,
    "fields": [
        {"name": "id", "type": {"name": None, "kind": "NON_NULL", "ofType": {"name": "UUID", "kind": "SCALAR"}}},
        {"name": "unitCode", "type": {"name": "String", "kind": "SCALAR"}},
        {"name": "ratedCurrent", "type": {"name": "Float", "kind": "SCALAR"}},
        {"name": "netFeedIn", "type": {"name": "NetFeedIn", "kind": "ENUM"}},
        {"name": "ledgerStartTransactionId", "type": {"name": "Long", "kind": "SCALAR"}},
        {"name": "unitType", "type": {"name": "UnitType", "kind": "OBJECT"}},
    ],
}

OVERVIEW_ITEM = {
    "id": "932a36b7-2851-4b94-01a1-08df4c970ae4", "unitCode": "ZE-KAXY-Z16S-0001",
    "modelName": "SUN-3.6K-SG06LP1-EU-BM2", "validityEndDate": "1900-01-01T03:17:16.873Z",
}


def _handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    q = body["query"]
    if "__type" in q:
        return httpx.Response(200, json={"data": {"__type": UNIT_TYPE}})
    if "unitOverview" in q:
        return httpx.Response(200, json={"data": {"unitOverview": {"totalCount": 1, "items": [OVERVIEW_ITEM]}}})
    if "unit(id" in q:
        assert "ledgerStartTransactionId" not in q
        assert "netFeedIn" in q
        return httpx.Response(200, json={"data": {"unit": {"id": OVERVIEW_ITEM["id"], "unitCode": "ZE-KAXY-Z16S-0001", "ratedCurrent": 15.7}}})
    if "certificates(" in q:
        return httpx.Response(200, json={"data": {"certificates": {"totalCount": 1, "items": [{
            "id": "c1", "certificateCode": "ZE-KAXY-Z16S", "certificateNumber": "A3 50734054 0001",
            "certificateFiles": [{"id": "f1", "certificateFileName": "x.pdf",
                                  "certificateFileStorageLocation": "api/PublicDownload/ABC"}]}]}}})
    return httpx.Response(200, json={"errors": [{"message": "unknown"}]})


@respx.mock
def test_get_unit_by_zerez_id():
    respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        res = c.get_unit("ze-kaxy-z16s-0001")
    assert res["overview"]["unitCode"] == "ZE-KAXY-Z16S-0001"
    assert res["overview"]["validityEndDate"] is None  # Platzhalterdatum entfernt
    assert res["technical"]["ratedCurrent"] == 15.7


@respx.mock
def test_search_builds_filter():
    route = respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        page = c.search_units(manufacturer="Deye", category="storage_inverter", take=5)
    assert page.total_count == 1
    v = json.loads(route.calls.last.request.content)["variables"]
    assert v["take"] == 5
    assert {"certificateHolderName": {"contains": "Deye"}} in v["where"]["and"]
    assert {"category": {"eq": "STORAGE_INVERTER"}} in v["where"]["and"]


@respx.mock
def test_certificate_from_unit_code():
    route = respx.post(GQL).mock(side_effect=_handler)
    with ZerezClient() as c:
        certs = c.get_certificates("ZE-KAXY-Z16S-0001")
        assert c.file_url(certs[0]["certificateFiles"][0]["certificateFileStorageLocation"]).endswith(
            "azurewebsites.net/api/PublicDownload/ABC")
    v = json.loads(route.calls.last.request.content)["variables"]
    assert v["where"] == {"certificateCode": {"eq": "ZE-KAXY-Z16S"}}


@respx.mock
def test_graphql_error_raises():
    respx.post(GQL).mock(return_value=httpx.Response(200, json={"errors": [{"message": "boom"}]}))
    with ZerezClient() as c, pytest.raises(ZerezError, match="boom"):
        c.graphql("{ x }")


@respx.mock
def test_cli_search_json(capsys):
    respx.post(GQL).mock(side_effect=_handler)
    assert main(["search", "SUN", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["items"][0]["unitCode"] == "ZE-KAXY-Z16S-0001"


@pytest.mark.live
def test_live_unit():
    with ZerezClient() as c:
        res = c.get_unit("ZE-KAXY-Z16S-0001")
    assert res and res["technical"]["modelName"]
