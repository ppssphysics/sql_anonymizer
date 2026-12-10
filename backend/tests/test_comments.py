from conftest import load

from sqlanon import strip_comments


def test_line_and_block_comments_removed():
    assert strip_comments("SELECT 1 -- c\nFROM t /* x */\n") == "SELECT 1\nFROM t\n"


def test_block_comment_between_tokens_becomes_space():
    assert strip_comments("SELECT/*x*/col FROM t") == "SELECT col FROM t"
    assert strip_comments("SELECT a/*x*/,b") == "SELECT a,b"
    # would otherwise form a line comment
    assert strip_comments("SELECT 1-/**/-1") == "SELECT 1- -1"
    # would otherwise join two strings into one
    assert strip_comments("SELECT 'a'/**/'b'") == "SELECT 'a' 'b'"


def test_nested_block_comment():
    assert strip_comments("SELECT /* a /* b */ c */ 1") == "SELECT  1"


def test_markers_inside_strings_and_brackets_kept():
    sql = "SELECT '-- x', '/* y */', [/* z */] FROM t"
    assert strip_comments(sql) == sql


def test_trailing_whitespace_and_blank_lines():
    sql = "SELECT 1   \n\n\n\n\nFROM t  \n\nWHERE 1=1"
    assert strip_comments(sql) == "SELECT 1\n\nFROM t\n\nWHERE 1=1"


def test_whitespace_inside_strings_untouched():
    sql = "SELECT 'a   \n\n\n\n\nb'"
    assert strip_comments(sql) == sql


def test_comment_at_eof_without_newline():
    assert strip_comments("SELECT 1\n-- end") == "SELECT 1\n"


def test_hints_are_not_comments():
    sql = "SELECT * FROM t WITH (NOLOCK) OPTION (RECOMPILE)"
    assert strip_comments(sql) == sql


def test_fixture_03_has_no_comments_left():
    out = strip_comments(load("03_comments.sql"))
    assert "inline" not in out and "nested" not in out and "end of file" not in out
    assert "'not -- a comment'" in out
    assert "[weird /* bracket */ name]" in out


def test_idempotent(fixture_sql):
    once = strip_comments(fixture_sql)
    assert strip_comments(once) == once


def test_crlf_preserved():
    assert strip_comments("SELECT 1 -- c\r\nFROM t\r\n") == "SELECT 1\r\nFROM t\r\n"


def test_whitespace_around_removed_comment_is_trimmed_at_line_end():
    assert strip_comments("SELECT a /*c*/\t\nFROM t /*d*/ ") == "SELECT a\nFROM t"
