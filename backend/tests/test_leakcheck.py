from sqlanon import anonymize, check_leaks


def test_clean_output_passes():
    res = anonymize("SELECT CustomerName FROM dbo.Customers WHERE Region = 'EMEA'")
    assert res.leak_report.ok


def test_exact_identifier_leak_detected():
    res = anonymize("SELECT CustomerName FROM dbo.Customers")
    tampered = res.anonymized_sql + " -- x\nSELECT customername"
    rep = check_leaks(tampered, res.mapping)
    assert not rep.ok
    assert any(f.original == "CustomerName" and f.line == 2 for f in rep.findings)


def test_substring_leak_detected():
    res = anonymize("SELECT CustomerName FROM dbo.Customers")
    rep = check_leaks(res.anonymized_sql + " AS [xx_CustomersBackup]", res.mapping)
    assert not rep.ok and rep.findings[0].reason == "substring"


def test_string_leak_detected():
    res = anonymize("SELECT 1 FROM t WHERE r = 'EMEA'")
    rep = check_leaks(res.anonymized_sql.replace("'str_0001'", "'EMEA'"), res.mapping)
    assert not rep.ok


def test_short_string_does_not_false_positive_on_n_prefix():
    res = anonymize("SELECT 1 FROM t WHERE a = 'N' AND b = N'Y'")
    assert res.leak_report.ok


def test_keyword_spelled_like_mapped_name_is_not_a_leak():
    # [Date] is a column (anonymized), DATE in CAST is a type (kept)
    res = anonymize("SELECT [Date], CAST(x AS DATE) FROM t")
    assert res.leak_report.ok
    assert "AS DATE" in res.anonymized_sql


def test_keyword_used_in_a_non_keyword_position_is_flagged():
    res = anonymize("SELECT [Year] FROM t")
    rep = check_leaks("SELECT Year FROM obj_0001", res.mapping)  # bare Year as a column
    assert not rep.ok


def test_summary_is_log_safe():
    res = anonymize("SELECT Secret FROM t")
    rep = check_leaks("SELECT Secret", res.mapping)
    assert "Secret" not in rep.summary()
