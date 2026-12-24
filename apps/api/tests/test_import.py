import json

import pytest
from sqlalchemy import func, select

from app.core.database import workspace_session
from app.models import CampaignLead, Lead, LeadSource

TEN_ROWS = "name,city,phone\n" + "".join(
    f"Business {chr(65 + i) * 6},Puri,{f'98765432{i:02d}' if i % 2 else ''}\n" for i in range(10)
)


def rows(n):
    return "name,city\n" + "".join(f"Shop {i},Puri\n" for i in range(n))


@pytest.fixture
def import_bytes(logged_in, campaign):
    def run(raw: bytes, status=200, **data):
        r = logged_in.post(
            "/api/v1/leads/import",
            files={"file": ("leads.csv", raw, "text/csv")},
            data={"campaign_id": campaign["id"], **data},
        )
        assert r.status_code == status, r.text
        return r.json()

    return run


@pytest.fixture
def import_csv(import_bytes):
    return lambda text, **kw: import_bytes(text.encode("utf-8"), **kw)


def count(logged_in, model):
    with workspace_session(logged_in.workspace_id) as s:
        return s.scalar(select(func.count()).select_from(model))


def test_valid_rows_import_when_one_row_is_bad(import_csv):
    r = import_csv("name,city\nHotel Example,Puri\n,Puri\n")
    assert r["created"] == 1
    assert r["errors"] == [{"row": 3, "field": "name", "message": "Name is required"}]


@pytest.mark.parametrize(
    "raw",
    [
        "\ufeffname;city\nCafé One;Puri\n".encode("utf-8"),
        "name,city\nCafé One,Puri\n".encode("cp1252"),
        "Business Name\tCity\nCafé One\tPuri\n".encode(),
    ],
)
def test_excel_files(import_bytes, raw):
    assert import_bytes(raw)["leads"][0]["name"] == "Café One"


def test_phone_damaged_by_excel_is_reported(import_csv):
    r = import_csv("name,city,phone\nHotel Example,Puri,9.19876E+11\n")
    assert r["created"] == 0 and r["errors"][0]["field"] == "phone"


def test_importing_twice_creates_no_duplicates(logged_in, import_csv):
    assert import_csv(TEN_ROWS)["created"] == 10
    second = import_csv(TEN_ROWS)
    assert (second["created"], second["merged"]) == (0, 10)
    assert count(logged_in, Lead) == 10 and count(logged_in, LeadSource) == 20
    assert count(logged_in, CampaignLead) == 10


def test_merge_fills_empty_fields_only(logged_in, import_csv):
    import_csv("name,city,phone,email\nHotel Example,Puri,9876543210,a@hotel.in\n")
    import_csv("name,city,phone,email,size\nHotel Example,Puri,9876543210,b@hotel.in,small\n")
    lead = logged_in.get("/api/v1/leads").json()[0]
    assert (lead["email"], lead["size"]) == ("a@hotel.in", "small")


def test_social_page_is_not_a_website(logged_in, import_csv):
    import_csv("name,city,website\nHotel A,Puri,facebook.com/a\nLodge B,Puri,facebook.com/a\n")
    leads = logged_in.get("/api/v1/leads").json()
    assert len(leads) == 2 and {x["website_kind"] for x in leads} == {"shared"}


def test_column_mapping(import_csv):
    mapping = json.dumps({"name": "Shop", "city": "Town"})
    assert import_csv("Shop,Town\nHotel,Puri\n", mapping=mapping)["created"] == 1


def test_preview_suggests_columns(logged_in):
    raw = b"Business Name,City,Mobile,Notes\nHotel,Puri,9876543210,x\n"
    r = logged_in.post("/api/v1/leads/import/preview", files={"file": ("a.csv", raw, "text/csv")})
    body = r.json()
    assert body["mapping"] == {"name": "Business Name", "city": "City", "phone": "Mobile"}
    assert body["total"] == 1 and body["columns"][3] == "Notes"


def test_limits(import_csv):
    assert import_csv(rows(501), status=422)["detail"] == "Maximum 500 rows"
    assert import_csv("x" * 1_000_001, status=413)["detail"] == "Maximum file size is 1 MB"


def test_name_and_city_columns_are_needed(import_csv):
    assert "name" in import_csv("foo,bar\n1,2\n", status=422)["detail"].lower()


def test_manual_entry_and_foreign_campaign(logged_in, campaign):
    body = {"campaign_id": campaign["id"], "name": "Hotel", "city": "Puri"}
    r = logged_in.post("/api/v1/leads", json=body)
    assert r.status_code == 201 and r.json()["outcome"] == "created"
    assert logged_in.get(f"/api/v1/leads/{r.json()['lead_id']}").json()["name"] == "Hotel"
    body["campaign_id"] = "00000000-0000-0000-0000-000000000000"
    assert logged_in.post("/api/v1/leads", json=body).status_code == 404


def test_flagged_duplicate_can_be_merged(logged_in, campaign, import_csv):
    r = import_csv("name,city,phone\nHotel Example,Puri,\nHotel Exampel,Puri,9876543210\n")
    assert (r["created"], r["flagged"]) == (1, 1)
    flag = logged_in.get("/api/v1/duplicates").json()[0]
    assert {flag["lead"]["name"], flag["other"]["name"]} == {"Hotel Example", "Hotel Exampel"}
    url = f"/api/v1/duplicates/{flag['id']}/resolve"
    assert logged_in.post(url, json={"action": "merge"}).status_code == 204
    leads = logged_in.get("/api/v1/leads").json()
    assert len(leads) == 1 and leads[0]["phone"] == "+919876543210"
    assert count(logged_in, LeadSource) == 2 and logged_in.get("/api/v1/duplicates").json() == []


def test_flagged_duplicate_can_be_kept(logged_in, import_csv):
    import_csv("name,city\nHotel Example,Puri\nHotel Exampel,Puri\n")
    flag = logged_in.get("/api/v1/duplicates").json()[0]
    url = f"/api/v1/duplicates/{flag['id']}/resolve"
    assert logged_in.post(url, json={"action": "keep"}).status_code == 204
    assert logged_in.get("/api/v1/duplicates").json() == [] and count(logged_in, Lead) == 2
