import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

from fixtures import types
from fixtures.auth import USER_ADMIN_EMAIL, USER_ADMIN_PASSWORD
from fixtures.logs import Logs
from fixtures.querier import (
    RequestType,
    build_aggregation,
    build_group_by_field,
    build_raw_query,
    build_scalar_query,
    get_rows,
    get_scalar_table_data,
    make_query_request,
)

# Logs KeyNotFound fallback: a key absent from field metadata is not a validation error.
# Filters run against synthesized attribute columns OR the body JSON path; group-by and
# aggregation over unknown keys multiIf over the attribute maps first, then the body
# JSON path (only the body branch is exercisable here: inserting a log attribute also
# seeds its key metadata, so an attribute-held key is never unknown in this env).


def test_logs_filter_unknown_key_matches_body(
    signoz: types.SigNoz,
    create_user_admin: None,  # pylint: disable=unused-argument
    get_token: Callable[[str, str], str],
    insert_logs: Callable[[list[Logs]], None],
) -> None:
    """An unknown key present only in the body JSON still matches via the body fallback,
    and the response carries a "not found" warning so typos still surface."""
    now = datetime.now(tz=UTC)
    insert_logs(
        [
            Logs(
                timestamp=now - timedelta(seconds=i + 1),
                resources={"service.name": "unknown-key-filter-svc"},
                attributes={"http.method": "GET"},
                body=json.dumps({"unknownstatus": "alpha" if i < 2 else "beta"}),
            )
            for i in range(3)
        ]
        + [
            Logs(
                timestamp=now - timedelta(seconds=i + 4),
                resources={"service.name": "unknown-key-filter-svc"},
                attributes={"http.method": "GET"},
                body=f"plain text log {i}",
            )
            for i in range(2)
        ]
    )
    token = get_token(USER_ADMIN_EMAIL, USER_ADMIN_PASSWORD)
    start_ms = int((now - timedelta(minutes=5)).timestamp() * 1000)
    end_ms = int(now.timestamp() * 1000)

    for expression, expected in [
        ('service.name = "unknown-key-filter-svc"', 5),  # control: all logs visible
        ('service.name = "unknown-key-filter-svc" AND unknownstatus = "alpha"', 2),  # body path matches
        ('service.name = "unknown-key-filter-svc" AND totally.unknown.key = "x"', 0),  # term filters, doesn't vanish
    ]:
        response = make_query_request(
            signoz,
            token,
            start_ms=start_ms,
            end_ms=end_ms,
            request_type=RequestType.RAW,
            queries=[build_raw_query("A", "logs", limit=100, filter_expression=expression)],
        )
        assert response.status_code == HTTPStatus.OK, f"{expression}: {response.text}"
        assert len(get_rows(response)) == expected, f"{expression}: expected {expected} rows"

    response = make_query_request(
        signoz,
        token,
        start_ms=start_ms,
        end_ms=end_ms,
        request_type=RequestType.RAW,
        queries=[build_raw_query("A", "logs", limit=100, filter_expression='unknownstatus = "alpha"')],
    )
    assert response.status_code == HTTPStatus.OK
    warning = (response.json().get("data") or {}).get("warning") or {}
    messages = [w.get("message", "") for w in (warning.get("warnings") or [])]
    assert any("unknownstatus" in m and "not found" in m for m in messages), f"expected a key-not-found warning, got warnings={messages}"


def test_logs_filter_unknown_resource_key_filters(
    signoz: types.SigNoz,
    create_user_admin: None,  # pylint: disable=unused-argument
    get_token: Callable[[str, str], str],
    insert_logs: Callable[[list[Logs]], None],
) -> None:
    """A resource-qualified unknown key must FILTER (0 rows), not be dropped: the
    resource-fingerprint sub-query skips keys absent from metadata, so the synthesized
    condition stays in the main query. A regression here returns every log."""
    now = datetime.now(tz=UTC)
    insert_logs(
        [
            Logs(
                timestamp=now - timedelta(seconds=i + 1),
                resources={"service.name": "res-filter-logs-svc"},
                attributes={"http.method": "GET"},
                body=f"resource filter log {i}",
            )
            for i in range(3)
        ]
    )
    token = get_token(USER_ADMIN_EMAIL, USER_ADMIN_PASSWORD)
    start_ms = int((now - timedelta(minutes=5)).timestamp() * 1000)
    end_ms = int(now.timestamp() * 1000)

    for expression, expected in [
        ('service.name = "res-filter-logs-svc"', 3),  # control: logs visible without the unknown term
        ('service.name = "res-filter-logs-svc" AND resource.absent.key = "x"', 0),  # term filters, doesn't vanish
        ("resource.absent.numeric.key = 3", 0),  # numeric operand coerced, not a ClickHouse type error
    ]:
        response = make_query_request(
            signoz,
            token,
            start_ms=start_ms,
            end_ms=end_ms,
            request_type=RequestType.RAW,
            queries=[build_raw_query("A", "logs", limit=100, filter_expression=expression)],
        )
        assert response.status_code == HTTPStatus.OK, f"{expression}: {response.text}"
        assert len(get_rows(response)) == expected, f"{expression}: expected {expected} rows"


def test_logs_group_by_unknown_key_body_values(
    signoz: types.SigNoz,
    create_user_admin: None,  # pylint: disable=unused-argument
    get_token: Callable[[str, str], str],
    insert_logs: Callable[[list[Logs]], None],
) -> None:
    """Grouping by an unknown key falls back through attributes to the body JSON path:
    logs carrying the key in the body group by its value, the rest land in the NULL
    bucket."""
    now = datetime.now(tz=UTC)
    insert_logs(
        [
            Logs(
                timestamp=now - timedelta(seconds=i + 1),
                resources={"service.name": "groupby-unknown-logs-svc"},
                attributes={"http.method": "GET"},
                body=json.dumps({"unknowngroup": "alpha" if i < 2 else "beta"}),
            )
            for i in range(3)
        ]
        + [
            Logs(
                timestamp=now - timedelta(seconds=i + 4),
                resources={"service.name": "groupby-unknown-logs-svc"},
                attributes={"http.method": "GET"},
                body=f"plain text log {i}",
            )
            for i in range(2)
        ]
    )
    token = get_token(USER_ADMIN_EMAIL, USER_ADMIN_PASSWORD)

    response = make_query_request(
        signoz,
        token,
        start_ms=int((now - timedelta(minutes=5)).timestamp() * 1000),
        end_ms=int(now.timestamp() * 1000),
        request_type=RequestType.SCALAR,
        queries=[
            build_scalar_query(
                "A",
                "logs",
                [build_aggregation("count()")],
                group_by=[build_group_by_field("unknowngroup", field_data_type="", field_context="")],
                filter_expression='service.name = "groupby-unknown-logs-svc"',
            )
        ],
    )
    assert response.status_code == HTTPStatus.OK, response.text

    data = get_scalar_table_data(response.json())
    counts = {row[0]: row[-1] for row in data}
    assert counts.get("alpha") == 2, f"expected 2 logs in the alpha bucket, got {data}"
    assert counts.get("beta") == 1, f"expected 1 log in the beta bucket, got {data}"
    null_buckets = {k: v for k, v in counts.items() if k not in ("alpha", "beta")}
    assert sum(null_buckets.values()) == 2, f"expected 2 logs in the NULL bucket, got {data}"
