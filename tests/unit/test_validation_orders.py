from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from datapulse.validation.files import validate_orders_json
from datapulse.validation.orders import validate_order, validate_orders

ORDER: dict[str, Any] = {
    "order_id": "O000001",
    "customer_id": "C00001",
    "order_ts": "2026-01-01T10:00:00Z",
    "status": "paid",
    "currency": "USD",
    "updated_at": "2026-01-01T10:05:00Z",
    "items": [{"line_no": 1, "product_id": 3, "quantity": 2, "unit_price": 9.99}],
}


def with_(path: str, value: object) -> dict[str, Any]:
    order = copy.deepcopy(ORDER)
    if path.startswith("items."):
        order["items"][0][path.removeprefix("items.")] = value
    else:
        order[path] = value
    return order


def test_valid_order_is_typed() -> None:
    report = validate_orders({"orders": [ORDER]})
    [row] = report.valid
    assert row["order_ts"].tzinfo is not None
    assert row["items"] == ORDER["items"]
    assert row["_extra"] == {}
    assert not report.quarantined


@pytest.mark.parametrize(
    ("path", "value", "rule"),
    [
        ("order_id", None, "not_null:order_id"),
        ("order_id", "X1", "format:order_id"),
        ("customer_id", None, "not_null:customer_id"),
        ("customer_id", "", "not_null:customer_id"),
        ("customer_id", 5, "format:customer_id"),
        ("order_ts", "2026-01-01", "type:order_ts"),
        ("order_ts", "2026-01-01T10:00:00", "type:order_ts"),
        ("updated_at", None, "not_null:updated_at"),
        ("status", "lost", "accepted_values:status"),
        ("status", None, "not_null:status"),
        ("currency", "usd", "format:currency"),
        ("currency", "COP", "accepted_values:currency"),
        ("items", "x", "type:items"),
        ("items", [], "not_empty:items"),
        ("items", ["x"], "type:items"),
        ("items.quantity", "two", "type:items.quantity"),
        ("items.quantity", True, "type:items.quantity"),
        ("items.quantity", 0, "range:items.quantity"),
        ("items.quantity", -1, "range:items.quantity"),
        ("items.product_id", "3", "type:items.product_id"),
        ("items.product_id", 0, "range:items.product_id"),
        ("items.unit_price", "9.99", "type:items.unit_price"),
        ("items.unit_price", float("nan"), "type:items.unit_price"),
        ("items.unit_price", -0.01, "range:items.unit_price"),
        ("items.line_no", 1.5, "type:items.line_no"),
        # Lo que dbt no podría convertir a int o numeric(12, 2) bloquearía todos los modelos.
        ("items.line_no", 2**31, "type:items.line_no"),
        ("items.product_id", 2**31, "type:items.product_id"),
        ("items.quantity", 2**31, "type:items.quantity"),
        ("items.unit_price", 1e10, "range:items.unit_price"),
        ("items.unit_price", float("inf"), "range:items.unit_price"),
        # «$» también casa antes de un salto de línea final.
        ("order_id", "O000001\n", "format:order_id"),
        ("customer_id", "C00001\n", "format:customer_id"),
        ("currency", "USD\n", "format:currency"),
    ],
)
def test_each_rule(path: str, value: object, rule: str) -> None:
    assert [e.rule for e in validate_order(with_(path, value))] == [rule]


def test_a_rule_counts_once_per_order() -> None:
    order = copy.deepcopy(ORDER)
    order["items"] = [
        dict(ORDER["items"][0], quantity="x"),
        dict(ORDER["items"][0], line_no=2, quantity="y"),
    ]
    assert [e.rule for e in validate_order(order)] == ["type:items.quantity"]


def test_report_counts_duplicates_and_quarantine() -> None:
    bad = with_("items.quantity", "two")
    report = validate_orders({"orders": [ORDER, ORDER, bad, "not-an-object"]}, max_error_rate=1)
    assert report.duplicates_dropped == 1
    assert report.failures("type:items.quantity") == 1
    assert report.failures("type:order") == 1
    assert [q.record_key for q in report.quarantined] == ["O000001", None]
    assert report.quarantined[1].payload == {"value": "not-an-object"}


def test_unknown_fields_go_to_extra_with_warning() -> None:
    report = validate_orders({"orders": [ORDER | {"channel": "web"}]})
    assert report.valid[0]["_extra"] == {"channel": "web"}
    [warn] = [r for r in report.results if r.rule == "schema_change:added_fields"]
    assert warn.details == {"fields": ["channel"]}


@pytest.mark.parametrize("document", [[], {"rows": []}, {"orders": "x"}, None])
def test_document_without_orders_list_is_rejected(document: object) -> None:
    report = validate_orders(document)
    assert report.rejected


def test_error_budget() -> None:
    report = validate_orders({"orders": [ORDER, with_("currency", "x")]}, max_error_rate=0.4)
    assert report.rejected


def test_repeated_line_numbers_are_quarantined() -> None:
    order = copy.deepcopy(ORDER)
    order["items"] = [ORDER["items"][0], dict(ORDER["items"][0], product_id=4)]
    assert [e.rule for e in validate_order(order)] == ["duplicate:items.line_no"]


def test_line_amount_must_fit_the_model() -> None:
    order = with_("items.quantity", 1_000)
    order["items"][0]["unit_price"] = 9_999_999_999
    assert [e.rule for e in validate_order(order)] == ["range:items.unit_price"]


def test_quarantined_key_is_always_text() -> None:
    report = validate_orders({"orders": [with_("order_id", 231), with_("order_id", {"a": 1})]})
    assert [q.record_key for q in report.quarantined] == ["231", "{'a': 1}"]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"orders": [' + b"9" * 5000 + b"]}",  # Python limita los dígitos de un entero
        b'{"orders": [{"x": NaN}]}',
        b'{"orders": [{"x": 1e999}]}',
        b'{"orders": [{"x": "a\\u0000b"}]}',
        b'{"orders": [{"x": "\\ud800"}]}',
    ],
    ids=["entero-enorme", "nan", "infinito", "nul", "sustituto-suelto"],
)
def test_json_that_postgres_cannot_store_is_rejected(raw: bytes) -> None:
    assert "JSON ilegible" in str(validate_orders_json(raw).rejected_reason)


def test_escaped_text_that_only_looks_like_nul_is_accepted() -> None:
    order = ORDER | {"note": "\\u0000 y \U0001f600"}
    report = validate_orders_json(json.dumps({"orders": [order]}).encode())
    assert report.valid[0]["_extra"] == {"note": order["note"]}
