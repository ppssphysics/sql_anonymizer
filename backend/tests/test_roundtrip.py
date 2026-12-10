"""Core invariant: deanonymize(anonymize(sql)) == strip_comments(sql), with no leaks."""

import pytest

from sqlanon import AnonymizeOptions, anonymize, deanonymize, strip_comments


@pytest.mark.parametrize(
    "options",
    [
        AnonymizeOptions(),
        AnonymizeOptions(anonymize_numbers=True),
        AnonymizeOptions(anonymize_aliases=False),
    ],
    ids=["default", "numbers", "keep-aliases"],
)
def test_roundtrip(fixture_sql, options):
    stripped = strip_comments(fixture_sql)
    res = anonymize(fixture_sql, options=options)
    assert res.stripped_sql == stripped
    back = deanonymize(res.anonymized_sql, res.mapping)
    assert back.restored_sql == stripped
    assert res.leak_report.ok, res.leak_report.findings
    assert not back.report.near_misses
    assert not back.report.unused_placeholders


def test_roundtrip_through_json(fixture_sql):
    from sqlanon import Mapping

    res = anonymize(fixture_sql)
    mapping = Mapping.from_json(res.mapping.to_json())
    assert deanonymize(res.anonymized_sql, mapping).restored_sql == strip_comments(fixture_sql)


def test_roundtrip_with_case_variants():
    sql = "SELECT Orders.Id, ORDERS.id, orders.ID, [Orders].[Id] FROM dbo.Orders, dbo.oRdErS"
    res = anonymize(sql)
    assert deanonymize(res.anonymized_sql, res.mapping).restored_sql == sql
    # still a single placeholder for all spellings
    assert len([e for e in res.mapping.entries if e.original.lower() == "orders"]) == 1


def test_roundtrip_crlf():
    sql = "SELECT a\r\nFROM t -- x\r\nWHERE b = 'q'\r\n"
    res = anonymize(sql)
    assert res.mapping.newline == "crlf"
    assert deanonymize(res.anonymized_sql, res.mapping).restored_sql == strip_comments(sql)
    # AI answers with LF: original CRLF style is restored
    lf = res.anonymized_sql.replace("\r\n", "\n")
    assert deanonymize(lf, res.mapping).restored_sql == strip_comments(sql)


def test_cli_roundtrip(tmp_path):
    from conftest import FIXTURES

    from sqlanon.__main__ import main

    src = FIXTURES / "05_stored_procedure.sql"
    anon, mp, out = tmp_path / "a.sql", tmp_path / "m.json", tmp_path / "r.sql"
    assert main(["anonymize", str(src), "--out", str(anon), "--mapping", str(mp)]) == 0
    assert "usp_ProcessOrders" not in anon.read_text()
    assert main(["deanonymize", str(anon), "--mapping", str(mp), "--out", str(out)]) == 0
    assert out.read_text() == strip_comments(src.read_text())
    assert main(["anonymize", str(FIXTURES / "collision.sql.txt"), "--mapping", str(mp)]) == 1
