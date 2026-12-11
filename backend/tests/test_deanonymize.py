"""De-anonymization against hand-written 'AI outputs'."""

import pytest
from conftest import load

from sqlanon import anonymize, deanonymize


@pytest.fixture(scope="module")
def simple():
    # 01: a_0001=c, col_0001=CustomerId, col_0002=CustomerName, a_0002=o, col_0003=OrderId,
    #     col_0004=OrderCount, col_0005=TotalAmount, col_0006=Revenue, obj_0001=Customers,
    #     obj_0002=Orders, col_0007=OrderDate, str_0001='2024-01-01'
    res = anonymize(load("01_simple_select.sql"))
    assert res.mapping.by_placeholder("obj_0002").original == "Orders"
    return res


@pytest.fixture(scope="module")
def multipart():
    # 02: obj_0001=[Order Details], db_0001=SalesDB, a_0001=od, col_0001=[Date]
    res = anonymize(load("02_multipart_names.sql"))
    assert res.mapping.by_placeholder("obj_0001").original == "Order Details"
    return res


def test_reformatted(simple):
    ai = (
        "SELECT a_0001.col_0001,\n  a_0001.col_0002,\n  COUNT(a_0002.col_0003) AS col_0004,\n"
        "  SUM(a_0002.col_0005) AS col_0006\nFROM dbo.obj_0001 AS a_0001\n"
        "JOIN dbo.obj_0002 AS a_0002\n  ON a_0002.col_0001 = a_0001.col_0001\n"
        "WHERE a_0002.col_0007 >= 'str_0001'\nGROUP BY a_0001.col_0001, a_0001.col_0002\n"
        "HAVING SUM(a_0002.col_0005) > 1000\nORDER BY col_0006 DESC;"
    )
    res = deanonymize(ai, simple.mapping)
    assert res.restored_sql == (
        "SELECT c.CustomerId,\n  c.CustomerName,\n  COUNT(o.OrderId) AS OrderCount,\n"
        "  SUM(o.TotalAmount) AS Revenue\nFROM dbo.Customers AS c\n"
        "JOIN dbo.Orders AS o\n  ON o.CustomerId = c.CustomerId\n"
        "WHERE o.OrderDate >= '2024-01-01'\nGROUP BY c.CustomerId, c.CustomerName\n"
        "HAVING SUM(o.TotalAmount) > 1000\nORDER BY Revenue DESC;"
    )
    assert not res.report.near_misses and not res.report.unknown_identifiers
    assert not res.report.unused_placeholders


def test_uppercase_placeholders(simple):
    res = deanonymize("SELECT A_0001.COL_0002 FROM DBO.OBJ_0001 A_0001 WHERE 'STR_0001' < GETDATE()",
                      simple.mapping)
    assert res.restored_sql == "SELECT c.CustomerName FROM DBO.Customers c WHERE '2024-01-01' < GETDATE()"
    assert not res.report.near_misses


def test_dropped_brackets_are_restored(multipart):
    ai = "SELECT a_0001.col_0001, a_0001.col_0002 FROM db_0001.dbo.obj_0001 AS a_0001"
    res = deanonymize(ai, multipart.mapping)
    # [Order Details] needs brackets; [Date] was always bracketed; SalesDB was also written bare
    assert res.restored_sql == "SELECT od.[Date], od.Quantity FROM SalesDB.dbo.[Order Details] AS od"


def test_quoting_choice_of_ai_kept_when_not_needed(simple):
    res = deanonymize("SELECT [col_0002] FROM [dbo].[obj_0001]", simple.mapping)
    assert res.restored_sql == "SELECT [CustomerName] FROM [dbo].[Customers]"


def test_new_cte_and_new_aliases(simple):
    ai = (
        "WITH recent AS (\n  SELECT ord.col_0001, ord.col_0005 FROM dbo.obj_0002 ord\n"
        "  WHERE ord.col_0007 >= 'str_0001'\n)\n"
        "SELECT cu.col_0001, SUM(r.col_0005) AS col_0006\n"
        "FROM dbo.obj_0001 cu JOIN recent r ON r.col_0001 = cu.col_0001\nGROUP BY cu.col_0001;"
    )
    res = deanonymize(ai, simple.mapping)
    assert "FROM dbo.Orders ord" in res.restored_sql
    assert "SUM(r.TotalAmount) AS Revenue" in res.restored_sql
    assert res.report.unknown_identifiers == ["recent", "ord", "cu", "r"]
    assert {"a_0001", "a_0002", "col_0002"} <= set(res.report.unused_placeholders)
    assert not res.report.near_misses


def test_deleted_redundant_join(multipart):
    ai = (
        "SELECT a_0001.[col_0001], a_0001.col_0002\nFROM [db_0001].[dbo].[obj_0001] AS a_0001\n"
        "WHERE a_0001.[col_0001] > DATEADD(day, -30, GETDATE());"
    )
    res = deanonymize(ai, multipart.mapping)
    assert res.restored_sql.startswith("SELECT od.[Date], od.Quantity\nFROM [SalesDB].[dbo].[Order Details] AS od")
    unused = set(res.report.unused_placeholders)
    assert {"obj_0002", "obj_0004", "a_0003", "str_0001"} <= unused  # Products, Stock, s, 'Bikes'


def test_mangled_placeholders_are_near_misses(simple):
    ai = "SELECT col0002, COL_0001x, tbl_001 FROM dbo.obj_0001 WHERE x = 'str_01' AND y LIKE 'str_0001%'"
    res = deanonymize(ai, simple.mapping)
    near = [loc.text for loc in res.report.near_misses]
    assert near == ["col0002", "COL_0001x", "tbl_001", "'str_01'", "'str_0001%'"]
    assert "col0002" in res.restored_sql  # left untouched
    assert res.report.has_warnings
    # an AI alias such as t1 or v2 is not a near miss
    assert not deanonymize("SELECT t1.a FROM x t1, y v2", simple.mapping).report.near_misses


def test_ai_comments_flagged_kept_and_restored(simple):
    """Issue #2: placeholders the AI mentions in its comments are restored too."""
    ai = "-- index on col_0001 helps\nSELECT col_0001 /* key of obj_0001 */ FROM dbo.obj_0001"
    res = deanonymize(ai, simple.mapping)
    assert res.restored_sql == ("-- index on CustomerId helps\n"
                                "SELECT CustomerId /* key of Customers */ FROM dbo.Customers")
    assert len(res.report.ai_comments) == 2
    assert res.report.restored_count == 4  # two in code, two in comments
    assert res.report.warnings == []


def test_comment_restores_strings_brackets_case_and_multiline(simple, multipart):
    ai = "/* filters on 'str_0001'\n   and on obj_0002, OBJ_0002 */ SELECT 1"
    assert deanonymize(ai, simple.mapping).restored_sql == (
        "/* filters on '2024-01-01'\n   and on Orders, Orders */ SELECT 1")  # same spelling rule as in code
    ai = "-- [obj_0001] has col_0001 per db_0001\nSELECT 1"
    assert deanonymize(ai, multipart.mapping).restored_sql == (
        "-- [Order Details] has Date per SalesDB\nSELECT 1")
    # nested block comment stays one comment
    ai = "/* outer /* col_0002 */ obj_0001 */ SELECT 1"
    assert deanonymize(ai, simple.mapping).restored_sql == "/* outer /* CustomerName */ Customers */ SELECT 1"


def test_comment_only_whole_placeholders_and_near_misses_located(simple):
    ai = "SELECT 1\n/* see col_00011, xcol_0001, col_0001x\n   and tbl_001 or obj_0099 */"
    res = deanonymize(ai, simple.mapping)
    assert res.restored_sql == ai  # nothing is an exact placeholder of this mapping
    assert [(n.line, n.col, n.text) for n in res.report.near_misses] == [
        (2, 8, "col_00011"), (3, 8, "tbl_001"), (3, 19, "obj_0099")]


def test_comment_left_unchanged_when_a_value_would_break_it():
    res = anonymize("SELECT a FROM t WHERE b = 'x */ DROP TABLE y' AND c = 'line1\nline2'")
    breaker = next(e for e in res.mapping.entries if e.original.startswith("x */")).placeholder
    newline = next(e for e in res.mapping.entries if e.original.startswith("line1")).placeholder
    for ai in (f"/* value {breaker} */ SELECT 1", f"-- value {newline}\nSELECT 1"):
        out = deanonymize(ai, res.mapping)
        assert out.restored_sql == ai
        assert any("would break the comment" in w for w in out.report.warnings)
        assert "DROP" not in " ".join(out.report.warnings)  # warnings never echo values
    # the same values in code are still restored
    assert "x */ DROP TABLE y" in deanonymize(f"SELECT '{breaker}'", res.mapping).restored_sql


def test_strings_restored_exactly_with_n_prefix():
    res = anonymize(load("04_strings.sql"))
    zurich = next(e for e in res.mapping.entries if e.original == "Zürich")
    premium = next(e for e in res.mapping.entries if e.original == "Premium")
    ai = f"SELECT 1 WHERE City = '{zurich.placeholder}' AND S IN ('{premium.placeholder}', N'{premium.placeholder}')"
    out = deanonymize(ai, res.mapping).restored_sql
    # the AI dropped the N on a non-ASCII literal: it is put back
    assert "City = N'Zürich'" in out
    assert "IN ('Premium', N'Premium')" in out
    escaped = next(e for e in res.mapping.entries if "Brien" in e.original)
    assert deanonymize(f"SELECT '{escaped.placeholder}'", res.mapping).restored_sql == "SELECT 'O''Brien''s account'"


def test_variables_and_temp_tables_restored():
    res = anonymize("DECLARE @CustomerId INT; SELECT * INTO #Work FROM t WHERE id = @CustomerId")
    ai = "DECLARE @V_0001 INT; SELECT * INTO #tmp_0001 FROM obj_0001 t2 WHERE col_0001 = @v_0001;"
    out = deanonymize(ai, res.mapping).restored_sql
    assert out == "DECLARE @CustomerId INT; SELECT * INTO #Work FROM t t2 WHERE id = @CustomerId;"


def test_placeholder_kind_mismatch_is_flagged():
    res = anonymize("SELECT a FROM t WHERE b = 'x1'")
    rep = deanonymize("SELECT str_0001, 'col_0001' FROM obj_0001", res.mapping).report
    assert len(rep.near_misses) == 2 and len(rep.warnings) == 2


def test_reserved_word_name_gets_brackets():
    res = anonymize("SELECT [Select], [Order] FROM [Table]")
    out = deanonymize("SELECT col_0001, col_0002 FROM obj_0001", res.mapping).restored_sql
    assert out == "SELECT [Select], [Order] FROM [Table]"


def test_double_quoted_original_restored_bare_when_ai_drops_quotes():
    res = anonymize('SELECT "Amount" FROM "Orders"')
    assert deanonymize("SELECT col_0001 FROM obj_0001", res.mapping).restored_sql == "SELECT Amount FROM Orders"
