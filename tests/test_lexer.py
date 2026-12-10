import pytest

from sqlanon.lexer import SqlLexError, TokenType, tokenize


def types(sql):
    return [(t.type, t.text) for t in tokenize(sql) if not t.is_trivia]


def test_lossless_on_fixtures(fixture_sql):
    assert "".join(t.text for t in tokenize(fixture_sql)) == fixture_sql


def test_strings_with_escapes_and_unicode_prefix():
    toks = types("SELECT 'it''s', N'Zürich', n'x'")
    assert (TokenType.STRING, "'it''s'") in toks
    assert (TokenType.STRING, "N'Zürich'") in toks
    assert (TokenType.STRING, "n'x'") in toks


def test_multiline_string():
    toks = types("SELECT 'a\nb\r\nc'")
    assert toks[1] == (TokenType.STRING, "'a\nb\r\nc'")


def test_bracket_and_quoted_identifiers():
    toks = types('SELECT [Order Details], [a]]b], [Date], "x""y", [a.b]')
    idents = [t for t in toks if t[0] in (TokenType.BRACKET_IDENT, TokenType.QUOTED_IDENT)]
    assert [t[1] for t in idents] == ["[Order Details]", "[a]]b]", "[Date]", '"x""y"', "[a.b]"]


def test_nested_block_comment():
    toks = tokenize("SELECT /* a /* b */ c */ 1")
    comments = [t.text for t in toks if t.type == TokenType.BLOCK_COMMENT]
    assert comments == ["/* a /* b */ c */"]


def test_comment_markers_inside_strings_and_brackets():
    toks = types("SELECT '-- no', '/* no */', [/* no */], [-- no]")
    assert not any(t[0] in (TokenType.LINE_COMMENT, TokenType.BLOCK_COMMENT) for t in toks)


def test_numbers():
    toks = types("SELECT 1, 1.5, .5, 1.5e10, 2E-3, 0x1F, 0x, $12.50, $-3")
    nums = [t[1] for t in toks if t[0] == TokenType.NUMBER]
    assert nums == ["1", "1.5", ".5", "1.5e10", "2E-3", "0x1F", "0x", "$12.50", "$-3"]


def test_variables_temp_tables_system_variables():
    toks = types("SELECT @x, @@ROWCOUNT, #t, ##g FROM @tbl")
    assert (TokenType.VARIABLE, "@x") in toks
    assert (TokenType.SYSTEM_VARIABLE, "@@ROWCOUNT") in toks
    assert (TokenType.TEMP_TABLE, "#t") in toks
    assert (TokenType.TEMP_TABLE, "##g") in toks
    assert (TokenType.VARIABLE, "@tbl") in toks


def test_operators():
    toks = types("a<>b AND c!=d AND e>=f AND x::y AND @i+=1")
    ops = [t[1] for t in toks if t[0] == TokenType.OPERATOR]
    assert ops == ["<>", "!=", ">=", "::", "+="]


def test_batch_separator():
    toks = types("SELECT 1\nGO\nSELECT 2\n  go 5\nSELECT GO\nGOTO x")
    seps = [t[1] for t in toks if t[0] == TokenType.BATCH_SEP]
    assert seps == ["GO", "go 5"]
    assert (TokenType.WORD, "GO") in toks  # not alone on its line
    assert (TokenType.WORD, "GOTO") in toks


def test_sqlcmd_lines():
    toks = types(":setvar Db SalesDB\nSELECT 1\n:r .\\x.sql")
    assert [t[1] for t in toks if t[0] == TokenType.SQLCMD] == [":setvar Db SalesDB", ":r .\\x.sql"]


def test_pseudo_columns_are_words():
    assert (TokenType.WORD, "$action") in types("OUTPUT $action")


def test_positions():
    toks = tokenize("SELECT\n  x")
    x = [t for t in toks if t.text == "x"][0]
    assert (x.line, x.col) == (2, 3)


@pytest.mark.parametrize(
    "sql, what, line, col",
    [
        ("SELECT 'abc", "string", 1, 8),
        ("SELECT\n  [abc", "bracketed identifier", 2, 3),
        ('SELECT "abc', "quoted identifier", 1, 8),
        ("SELECT /* a /* b */", "block comment", 1, 8),
    ],
)
def test_unterminated(sql, what, line, col):
    with pytest.raises(SqlLexError) as exc:
        tokenize(sql)
    assert what in str(exc.value)
    assert (exc.value.line, exc.value.col) == (line, col)
    assert "abc" not in str(exc.value)  # never echo SQL content
