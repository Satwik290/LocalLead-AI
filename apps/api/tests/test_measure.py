from decimal import Decimal

import pytest

from app.modules.quality.measure import Label, level, read_labels, totals


def result(id, status, fit, opportunity):
    return {"id": id, "status": status, "fit": fit, "opportunity": opportunity, "cost_usd": "0.01",
            "seconds": 4.0, "steps": 2, "valid_steps": 2, "models": ["m"]}  # fmt: skip


def test_an_unscored_business_counts_as_a_miss():
    labels = {"1": Label("high", "high", "QUALIFIED"), "2": Label("low", "low", "NOT_QUALIFIED")}
    out = totals(labels, [result("1", "QUALIFIED", "80", "80"), result("2", None, None, None)])
    assert (out["businesses"], out["scored"], out["status_agreement"]) == (2, 1, 0.5)
    assert out["confusion"]["NOT_QUALIFIED"] == {"NO_SCORE": 1}


def test_level_boundaries():
    values = ("39.99", "40", "69.99", "70")
    assert [level(Decimal(v)) for v in values] == ["low", "medium", "medium", "high"]


def test_labels_from_excel_are_read():
    raw = "\ufeffID;Fit;Opportunity;Status\r\n1;High;low;Qualified\r\n".encode()
    assert read_labels(raw)["1"] == Label("high", "low", "QUALIFIED")


def test_a_bad_label_names_the_row():
    with pytest.raises(ValueError, match="row 2"):
        read_labels(b"id,fit,opportunity,status\n1,huge,low,QUALIFIED\n")


def test_duplicates_left_is_part_of_the_table():
    assert totals({}, [])["duplicates_left"] < 0.02
