import json

import pytest
from conftest import FIXTURES, load

from sqlanon import (
    AnonymizeOptions,
    Mapping,
    MappingError,
    PlaceholderCollisionError,
    SqlLexError,
    anonymize,
    deanonymize,
)


def anon(sql, **kw):
    return anonymize(sql, options=AnonymizeOptions(**kw) if kw else None)


def ph(res, original):
    for e in res.mapping.entries:
        if e.original == original:
            return e.placeholder
    raise AssertionError(f"{original!r} not in mapping")


def originals(res):
    return {e.original for e in res.mapping.entries}


def test_basic_categories():
    res = anon("SELECT o.Amount AS Total FROM SalesDB.Sales.Orders o")
    assert res.anonymized_sql == (
        "SELECT a_0001.col_0001 AS col_0002 FROM db_0001.sch_0001.obj_0001 a_0001"
    )
    assert res.mapping.by_placeholder("obj_0001").kinds == ["object"]


def test_specific_kinds():
    sql = (
        "CREATE VIEW rpt.vActive AS SELECT 1 AS x;\n"
        "CREATE PROCEDURE dbo.pLoad AS EXEC dbo.pOther;\n"
        "CREATE FUNCTION dbo.fCalc() RETURNS INT AS BEGIN RETURN 1 END;\n"
        "INSERT INTO dbo.Target (c1) SELECT dbo.fCalc() FROM dbo.Source;\n"
        "WITH cteA AS (SELECT 1 AS y) SELECT y FROM cteA;"
    )
    res = anon(sql)
    assert ph(res, "vActive").startswith("vw_")
    assert ph(res, "pLoad").startswith("proc_")
    assert ph(res, "pOther").startswith("proc_")
    assert ph(res, "fCalc").startswith("fn_")
    assert ph(res, "Target").startswith("tbl_")
    assert ph(res, "Source").startswith("obj_")
    assert ph(res, "cteA").startswith("cte_")
    assert ph(res, "rpt").startswith("sch_")


def test_variables_and_temp_tables():
    res = anon("DECLARE @Id INT; SELECT * INTO #Stage FROM ##Glob; DECLARE @t TABLE (a INT);")
    assert ph(res, "@Id") == "@v_0001"
    assert ph(res, "#Stage") == "#tmp_0001"
    assert ph(res, "##Glob") == "##gtmp_0001"
    assert ph(res, "@t") == "@v_0002"
    assert res.mapping.by_placeholder("@v_0002").kinds == ["table_variable"]


def test_case_and_quote_insensitive_single_placeholder():
    res = anon('SELECT * FROM Orders JOIN orders ON 1=1 JOIN [Orders] ON 1=1 JOIN "ORDERS" ON 1=1')
    entries = [e for e in res.mapping.entries if e.original.lower() == "orders"]
    assert len(entries) == 1
    assert entries[0].variants == ["Orders", "orders", "ORDERS"]
    # case variants are encoded in the prefix letter case so the round trip is exact
    assert res.anonymized_sql == (
        'SELECT * FROM obj_0001 JOIN OBJ_0001 ON 1=1 JOIN [obj_0001] ON 1=1 JOIN "oBj_0001" ON 1=1'
    )


def test_quoting_style_preserved():
    res = anon("SELECT [Order Details].[Unit Price], Qty FROM [Order Details]")
    assert res.anonymized_sql == "SELECT [obj_0001].[col_0001], col_0002 FROM [obj_0001]"
    e = res.mapping.by_placeholder("obj_0001")
    assert e.original == "Order Details" and e.original_token == "[Order Details]"
    assert e.needs_brackets and e.always_bracketed


def test_table_and_column_with_same_name_share_placeholder():
    res = anon("SELECT Customer FROM Customer")
    assert res.anonymized_sql == "SELECT col_0001 FROM col_0001"
    assert res.mapping.entries[0].kinds == ["column", "object"]


def test_string_literals():
    res = anon("SELECT 'EMEA', N'Zürich', 'EMEA', 'it''s', '', ',' FROM t")
    assert res.anonymized_sql == "SELECT 'str_0001', N'str_0002', 'str_0001', 'str_0003', '', ',' FROM obj_0001"
    assert res.mapping.by_placeholder("str_0003").original == "it''s"
    assert res.mapping.by_placeholder("str_0002").n_prefix


def test_numbers_kept_by_default_and_optional():
    assert "42" in anon("SELECT 42 FROM t").anonymized_sql
    res = anon("SELECT 42, CAST(x AS DECIMAL(18,2)) FROM t", anonymize_numbers=True)
    assert "num_0001" in res.anonymized_sql
    assert "DECIMAL(18,2)" in res.anonymized_sql  # type precision is not data


def test_keywords_types_hints_builtins_kept():
    sql = (
        "SELECT TOP (5) ISNULL(a, 0), DATEADD(day, 1, GETDATE()), CAST(b AS NVARCHAR(MAX)) "
        "FROM t WITH (NOLOCK) WHERE c IS NOT NULL OPTION (RECOMPILE, MAXDOP 1)"
    )
    out = anon(sql).anonymized_sql
    for word in ("TOP", "ISNULL(", "DATEADD(day", "GETDATE()", "CAST(", "AS NVARCHAR(MAX)",
                 "WITH (NOLOCK)", "IS NOT NULL", "OPTION (RECOMPILE, MAXDOP 1)"):
        assert word in out


def test_builtin_names_used_as_columns_are_anonymized():
    res = anonymize(load("13_builtin_named_columns.sql"))
    for name in ("Year", "Month", "Name", "Type", "Status", "Value", "Date", "Level",
                 "Source", "Target", "Range", "Row"):
        assert name in originals(res), name
    out = res.anonymized_sql
    assert "YEAR(" in out and "MONTH(" in out and "DATEPART(year" in out
    assert "CAST(col_0006 AS DATE)" in out and "CONVERT(TIME," in out


def test_bracketed_keyword_is_identifier():
    res = anon("SELECT [Date], [User], [Select] FROM t")
    assert {"Date", "User", "Select"} <= originals(res)


def test_system_objects_and_allowlist_kept():
    res = anon(
        "SELECT name FROM sys.objects; SELECT * FROM INFORMATION_SCHEMA.TABLES; "
        "SELECT * FROM master.dbo.x; EXEC sp_executesql @s; SELECT @@ROWCOUNT"
    )
    out = res.anonymized_sql
    for kept in ("sys.objects", "INFORMATION_SCHEMA.TABLES", "master.dbo.", "sp_executesql", "@@ROWCOUNT"):
        assert kept in out
    assert "name" in originals(res)  # columns of system views are still anonymized


def test_extra_allowlist():
    res = anon("SELECT a FROM Common.Lookup", allowlist=("dbo", "Common"))
    assert "Common.obj_0001" in res.anonymized_sql


def test_keep_aliases_option():
    res = anon("SELECT o.Id FROM dbo.Orders o", anonymize_aliases=False)
    assert res.anonymized_sql == "SELECT o.col_0001 FROM dbo.obj_0001 o"
    assert any(k.word == "o" and "alias" in k.reason for k in res.kept_words)


def test_dynamic_sql_is_one_string_literal():
    res = anonymize(load("11_dynamic_sql.sql"))
    assert "EXEC sp_executesql N'str_0001', N'str_0002', @v_0002 = 5;" in res.anonymized_sql
    assert "dbo.Customers" not in res.anonymized_sql


def test_sqlcmd_arguments_anonymized():
    res = anonymize(load("12_batches.sql"))
    assert res.anonymized_sql.startswith(":setvar obj_0001 obj_0002\nUSE [obj_0002];")
    assert "$(obj_0001)" in res.anonymized_sql
    assert "GO 2" in res.anonymized_sql


def test_utf16_fixture_decoding():
    from sqlanon import decode_sql_bytes

    d = decode_sql_bytes((FIXTURES / "14_utf16le_bom.sql").read_bytes())
    assert d.encoding == "UTF-16 LE (BOM)"
    res = anonymize(d.text)
    assert {"Straße", "Größe", "Lager", "Zürich"} <= originals(res)
    assert res.mapping.newline == "crlf"


def test_kept_words_listed():
    res = anon("SELECT SUM(x) FROM dbo.t WITH (NOLOCK)")
    words = {k.word: k.reason for k in res.kept_words}
    assert words["SUM"] == "builtin" and words["NOLOCK"] == "hint" and words["dbo"] == "allowlist"


def test_stats():
    res = anon("-- comment\nSELECT a, b FROM t")
    assert res.stats.original_chars > res.stats.stripped_chars
    assert res.stats.placeholders_by_prefix == {"col": 2, "obj": 1}


@pytest.mark.parametrize("token", ["tbl_0001", "[col_12]", "@v_0003", "#tmp_0001", "'str_0009'", "A_0001"])
def test_collision_guard(token):
    with pytest.raises(PlaceholderCollisionError) as exc:
        anon(f"SELECT x FROM {token}")
    assert exc.value.line == 1


def test_collision_fixture():
    with pytest.raises(PlaceholderCollisionError):
        anonymize((FIXTURES / "collision.sql.txt").read_text())


def test_lex_error_propagates():
    with pytest.raises(SqlLexError):
        anon("SELECT 'unterminated")


def test_existing_mapping_shares_placeholders():
    first = anon("SELECT CustomerId FROM dbo.Customers")
    second = anonymize("SELECT c.CustomerId, c.Email FROM dbo.Customers c",
                       existing_mapping=first.mapping)
    assert ph(second, "Customers") == ph(first, "Customers")
    assert ph(second, "CustomerId") == ph(first, "CustomerId")
    assert ph(second, "Email") == "col_0002"
    # the original mapping is not mutated
    assert "Email" not in originals(first)
    # the shared mapping restores both scripts
    assert deanonymize(first.anonymized_sql, second.mapping).restored_sql == first.stripped_sql
    assert deanonymize(second.anonymized_sql, second.mapping).restored_sql == second.stripped_sql


def test_mapping_json_schema():
    res = anon("SELECT [Order Details].Qty FROM [Order Details] WHERE x = N'é'")
    data = json.loads(res.mapping.to_json())
    assert data["format"] == "sqlanon-mapping" and data["version"] == 1 and data["dialect"] == "tsql"
    assert len(data["source_sha256"]) == 64
    assert data["options"]["allowlist"][0] == "dbo"
    entry = data["entries"][0]
    assert set(entry) >= {"placeholder", "original", "original_token", "kinds", "needs_brackets", "occurrences"}
    assert res.mapping.filename().startswith("mapping_" + res.mapping.job_id[:8] + "_")


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d.update(format="other"), "format"),
        (lambda d: d.update(version=2), "version"),
        (lambda d: d.pop("entries"), "entries"),
        (lambda d: d["entries"][0].update(placeholder="bogus"), "placeholder"),
        (lambda d: d["entries"][0].update(occurrences="3"), "occurrences"),
        (lambda d: d["entries"][0].update(extra=1), "unknown field"),
        (lambda d: d["entries"].append(dict(d["entries"][0])), "Duplicate"),
    ],
)
def test_mapping_validation(mutate, message):
    data = json.loads(anon("SELECT a FROM t").mapping.to_json())
    mutate(data)
    with pytest.raises(MappingError, match=message):
        Mapping.from_json(json.dumps(data))


def test_mapping_invalid_json():
    with pytest.raises(MappingError, match="not valid JSON"):
        Mapping.from_json("{nope")


def test_glued_hex_literal_and_identifier_is_refused():
    from sqlanon import AdjacentTokenError

    # "0x1F" + "col_0001" would lex as the hex literal 0x1FC followed by "ol_0001"
    with pytest.raises(AdjacentTokenError) as exc:
        anon("SELECT 0x1FSecret FROM t")
    assert (exc.value.line, exc.value.col) == (1, 8)
    assert "Secret" not in str(exc.value)


def test_glued_numbers_are_not_anonymized():
    res = anon("SELECT x FROM t WHERE a = 1 AND b = $3", anonymize_numbers=True)
    assert "num_0001" in res.anonymized_sql
    res = anon("SELECT 1x", anonymize_numbers=True)  # "1 AS x" written without a space
    assert res.anonymized_sql == "SELECT 1col_0001"
