import json
import sys
import types

from wdmwg import sources


class FakeConn:
    def __init__(self):
        self.sql, self.imports = [], {}

    def execute(self, stmt, params=None):
        self.sql.append(stmt)

    def import_from_iterable(self, rows, table, import_params=None):
        self.imports.setdefault(table, []).extend(rows)

    def close(self):
        pass


def test_save_run_exasol_writes_tickets_products_and_analysis(monkeypatch):
    conn = FakeConn()
    monkeypatch.setitem(sys.modules, "pyexasol", types.SimpleNamespace(connect=lambda **kw: conn))
    data = sources.from_file("data/sample_october.json")
    products = [{"name": "Pipeline Core", "stage": "maturity", "what": "ingestion"}, {"name": ""}]
    done = sources.save_run_exasol("h:8563", "sys", "pw", "WDMWG", "2026-10", data["issues"], products, {"findings": []})
    assert done == {"tickets": len(data["issues"]), "products": 1, "analyses": 1}
    assert len(conn.imports["TICKETS"]) == len(data["issues"])
    assert conn.imports["PRODUCTS"] == [("2026-10", "Pipeline Core", "maturity", "ingestion")]
    assert json.loads(conn.imports["ANALYSES"][0][1]) == {"findings": []}
    assert any("CREATE TABLE IF NOT EXISTS PRODUCTS" in s for s in conn.sql)


def test_report_entries_accepts_object_and_list():
    from wdmwg import report
    as_object = {"entries": {"#1": "planned", "#2": "added_mid"}}
    as_list = {"entries": [{"ticket_id": "#1", "entry": "planned"}, {"ticket_id": "#2", "entry": "added_mid"}]}
    assert report._entries(as_object) == report._entries(as_list) != ""
