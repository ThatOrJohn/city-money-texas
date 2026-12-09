"""CKAN DataStore client (used for Houston): paging, errors, quoting."""

import pytest

from core import ckan


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, bodies):
        self.bodies, self.calls = list(bodies), []

    def get(self, url, params, headers=None, timeout=None):
        self.calls.append((url, dict(params)))
        return FakeResponse(self.bodies.pop(0))


def ok(records):
    return {"success": True, "result": {"records": records}}


def test_fetch_sql_pages_until_short_page():
    session = FakeSession([ok([{"a": 1}, {"a": 2}]), ok([{"a": 3}])])
    rows = ckan.fetch_sql("data.example.gov", 'SELECT x FROM "abc-1"', order_by="x",
                          session=session, page_size=2)
    assert rows == [{"a": 1}, {"a": 2}, {"a": 3}]
    url, params = session.calls[1]
    assert url == "https://data.example.gov/api/3/action/datastore_search_sql"
    assert params["sql"] == 'SELECT * FROM (SELECT x FROM "abc-1") q ORDER BY x LIMIT 2 OFFSET 2'


def test_errors_are_raised():
    session = FakeSession([{"success": False, "error": {"message": "Not authorized to call function coalesce"}}])
    with pytest.raises(ckan.CkanError, match="coalesce"):
        ckan.sql("data.example.gov", "SELECT 1", session=session)


def test_resource_table_quotes_ids_only():
    assert ckan.resource_table("371cca67-de22-4207-b5af-31cb3d567f04") == '"371cca67-de22-4207-b5af-31cb3d567f04"'
    with pytest.raises(ValueError):
        ckan.resource_table('x"; DROP TABLE y; --')
