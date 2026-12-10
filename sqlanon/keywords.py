"""T-SQL vocabulary used to decide which words are *kept* (not anonymized).

Sources (Microsoft Learn, SQL Server 2022 / Azure SQL documentation):
  - "Reserved Keywords (Transact-SQL)"
  - "ODBC Reserved Keywords" (same page; filtered, see below)
  - "Data types (Transact-SQL)"
  - "What are the Transact-SQL functions?" and the per-category function lists
  - "Hints (Transact-SQL) - Table / Query / Join"
  - "SET Statements (Transact-SQL)"
  - "System stored procedures (Transact-SQL)" (documented procedures only)

SAFETY RULE: a missing word only causes over-anonymization (safe). A word in a
"keep" list that is also a plausible real object/column name can leak data, so:
  * words that are plausible column names (Year, Name, Status, Value, Type, Date,
    Level, Source, Target, Range, Row, ...) are NEVER in an unconditional list;
    they are kept only in a specific syntactic context (see classify.py);
  * built-in function names are kept only when directly followed by "(";
  * words directly after a "." are never treated as keywords.
"""

from __future__ import annotations


def _words(s: str) -> frozenset[str]:
    return frozenset(w.upper() for w in s.split())


# --- Reserved keywords (complete list from "Reserved Keywords (Transact-SQL)") ---
# These cannot be used as bare identifiers in T-SQL, so keeping them is safe.
RESERVED = _words(
    """
    ADD ALL ALTER AND ANY AS ASC AUTHORIZATION BACKUP BEGIN BETWEEN BREAK BROWSE
    BULK BY CASCADE CASE CHECK CHECKPOINT CLOSE CLUSTERED COALESCE COLLATE COLUMN
    COMMIT COMPUTE CONSTRAINT CONTAINS CONTAINSTABLE CONTINUE CONVERT CREATE CROSS
    CURRENT CURRENT_DATE CURRENT_TIME CURRENT_TIMESTAMP CURRENT_USER CURSOR
    DATABASE DBCC DEALLOCATE DECLARE DEFAULT DELETE DENY DESC DISK DISTINCT
    DISTRIBUTED DOUBLE DROP DUMP ELSE END ERRLVL ESCAPE EXCEPT EXEC EXECUTE EXISTS
    EXIT EXTERNAL FETCH FILE FILLFACTOR FOR FOREIGN FREETEXT FREETEXTTABLE FROM
    FULL FUNCTION GOTO GRANT GROUP HAVING HOLDLOCK IDENTITY IDENTITY_INSERT
    IDENTITYCOL IF IN INDEX INNER INSERT INTERSECT INTO IS JOIN KEY KILL LEFT LIKE
    LINENO LOAD MERGE NATIONAL NOCHECK NONCLUSTERED NOT NULL NULLIF OF OFF OFFSETS
    ON OPEN OPENDATASOURCE OPENQUERY OPENROWSET OPENXML OPTION OR ORDER OUTER OVER
    PERCENT PIVOT PLAN PRECISION PRIMARY PRINT PROC PROCEDURE PUBLIC RAISERROR
    READ READTEXT RECONFIGURE REFERENCES REPLICATION RESTORE RESTRICT RETURN
    REVERT REVOKE RIGHT ROLLBACK ROWCOUNT ROWGUIDCOL RULE SAVE SCHEMA
    SECURITYAUDIT SELECT SEMANTICKEYPHRASETABLE SEMANTICSIMILARITYDETAILSTABLE
    SEMANTICSIMILARITYTABLE SESSION_USER SET SETUSER SHUTDOWN SOME STATISTICS
    SYSTEM_USER TABLE TABLESAMPLE TEXTSIZE THEN TO TOP TRAN TRANSACTION TRIGGER
    TRUNCATE TRY_CONVERT TSEQUAL UNION UNIQUE UNPIVOT UPDATE UPDATETEXT USE USER
    VALUES VARYING VIEW WAITFOR WHEN WHERE WHILE WITH WITHIN WRITETEXT
    """
)

# --- ODBC reserved keywords, filtered ---
# Only entries that are not plausible real column/table names. Deliberately
# excluded (kept only by context, or anonymized): ACTION, DATE, DAY, DOMAIN,
# FIRST, HOUR, LAST, LANGUAGE, LEVEL, MINUTE, MONTH, NAMES, NEXT, ONLY, POSITION,
# SECOND, SECTION, SESSION, SIZE, TIME, TIMESTAMP, VALUE, YEAR, ZONE, and the
# function-like entries (AVG, COUNT, LOWER, ...) which use the "(" rule.
ODBC_SAFE = _words(
    """
    ABSOLUTE ALLOCATE ARE ASSERTION BIT_LENGTH BOTH CASCADED CHAR_LENGTH
    CHARACTER_LENGTH CORRESPONDING DEFERRABLE DEFERRED DESCRIBE DIAGNOSTICS
    DISCONNECT END-EXEC EXCEPTION IMMEDIATE INDICATOR INITIALLY INSENSITIVE
    INTERVAL ISOLATION LEADING NATURAL OCTET_LENGTH OVERLAPS SQLCA SQLCODE
    SQLERROR SQLSTATE SQLWARNING TIMEZONE_HOUR TIMEZONE_MINUTE TRAILING WHENEVER
    """
)

# --- Contextual keywords kept unconditionally (very unlikely as real names) ---
CONTEXT_KEYWORDS = _words(
    """
    APPLY USING CATCH THROW TRY RETURNS READONLY OUTPUT OUT MATCHED UNBOUNDED PRECEDING
    FOLLOWING NOCOUNT XACT_ABORT ANSI_NULLS ANSI_PADDING ANSI_WARNINGS ARITHABORT
    ARITHIGNORE CONCAT_NULL_YIELDS_NULL NUMERIC_ROUNDABORT QUOTED_IDENTIFIER
    DATEFIRST DATEFORMAT DEADLOCK_PRIORITY LOCK_TIMEOUT IMPLICIT_TRANSACTIONS
    SHOWPLAN_ALL SHOWPLAN_TEXT SHOWPLAN_XML NOEXEC PARSEONLY FMTONLY FORCEPLAN
    ANSI_DEFAULTS ANSI_NULL_DFLT_ON ANSI_NULL_DFLT_OFF CURSOR_CLOSE_ON_COMMIT
    FIPS_FLAGGER REMOTE_PROC_TRANSACTIONS QUERY_GOVERNOR_COST_LIMIT
    COMMITTED UNCOMMITTED REPEATABLE SERIALIZABLE
    SCHEMABINDING ENCRYPTION NATIVE_COMPILATION VIEW_METADATA
    FAST_FORWARD FORWARD_ONLY READ_ONLY SCROLL_LOCKS TYPE_WARNING KEYSET
    INSTEAD NONCLUSTERED COLUMNSTORE INCLUDE PERSISTED ROWGUIDCOL SPARSE
    SYNONYM SEQUENCE
    PAD_INDEX SORT_IN_TEMPDB IGNORE_DUP_KEY STATISTICS_NORECOMPUTE
    STATISTICS_INCREMENTAL DROP_EXISTING ALLOW_ROW_LOCKS ALLOW_PAGE_LOCKS
    DATA_COMPRESSION OPTIMIZE_FOR_SEQUENTIAL_KEY XML_COMPRESSION
    CONCAT_WS STRING_AGG
    """
)

# --- Pseudo-columns (lexed as WORD starting with $) ---
PSEUDO_COLUMNS = _words("$ACTION $IDENTITY $ROWGUID $PARTITION $NODE_ID $EDGE_ID $FROM_ID $TO_ID")

# --- Data types ---
# Unambiguous type names: kept wherever they appear (bare).
DATA_TYPES = _words(
    """
    BIGINT INT INTEGER SMALLINT TINYINT BIT DECIMAL NUMERIC SMALLMONEY FLOAT REAL
    DATETIME DATETIME2 DATETIMEOFFSET SMALLDATETIME VARCHAR NVARCHAR NCHAR NTEXT
    VARBINARY UNIQUEIDENTIFIER SQL_VARIANT HIERARCHYID GEOGRAPHY GEOMETRY SYSNAME
    ROWVERSION DEC
    """
)
# Type names that are also plausible column names: kept only in a type position.
AMBIGUOUS_TYPES = _words("DATE TIME TEXT IMAGE MONEY TIMESTAMP XML BINARY CHAR CHARACTER JSON VECTOR")

# --- Built-in functions: kept ONLY when directly followed by "(" ---
BUILTIN_FUNCTIONS = _words(
    """
    AVG CHECKSUM_AGG COUNT COUNT_BIG GROUPING GROUPING_ID MAX MIN STDEV STDEVP
    STRING_AGG SUM VAR VARP APPROX_COUNT_DISTINCT APPROX_PERCENTILE_CONT
    APPROX_PERCENTILE_DISC
    CUME_DIST FIRST_VALUE LAG LAST_VALUE LEAD PERCENTILE_CONT PERCENTILE_DISC
    PERCENT_RANK RANK DENSE_RANK NTILE ROW_NUMBER
    CAST CONVERT PARSE TRY_CAST TRY_CONVERT TRY_PARSE
    DATEADD DATEDIFF DATEDIFF_BIG DATEFROMPARTS DATENAME DATEPART
    DATETIME2FROMPARTS DATETIMEFROMPARTS DATETIMEOFFSETFROMPARTS DATE_BUCKET
    DATETRUNC DAY EOMONTH GETDATE GETUTCDATE ISDATE MONTH SMALLDATETIMEFROMPARTS
    SWITCHOFFSET SYSDATETIME SYSDATETIMEOFFSET SYSUTCDATETIME TIMEFROMPARTS
    TODATETIMEOFFSET YEAR
    ABS ACOS ASIN ATAN ATN2 CEILING COS COT DEGREES EXP FLOOR LOG LOG10 PI POWER
    RADIANS RAND ROUND SIGN SIN SQRT SQUARE TAN GREATEST LEAST
    ASCII CHAR CHARINDEX CONCAT CONCAT_WS DIFFERENCE FORMAT LEFT LEN LOWER LTRIM
    NCHAR PATINDEX QUOTENAME REPLACE REPLICATE REVERSE RIGHT RTRIM SOUNDEX SPACE
    STR STRING_ESCAPE STRING_SPLIT STUFF SUBSTRING TRANSLATE TRIM UNICODE UPPER
    CHOOSE IIF ISNULL COALESCE NULLIF
    BINARY_CHECKSUM CHECKSUM HASHBYTES COMPRESS DECOMPRESS CONNECTIONPROPERTY
    CONTEXT_INFO CURRENT_REQUEST_ID CURRENT_TRANSACTION_ID ERROR_LINE
    ERROR_MESSAGE ERROR_NUMBER ERROR_PROCEDURE ERROR_SEVERITY ERROR_STATE
    FORMATMESSAGE GETANSINULL HOST_ID HOST_NAME ISNUMERIC MIN_ACTIVE_ROWVERSION
    NEWID NEWSEQUENTIALID ROWCOUNT_BIG SESSION_CONTEXT XACT_STATE SCOPE_IDENTITY
    IDENT_CURRENT IDENT_INCR IDENT_SEED IDENTITY
    OBJECT_ID OBJECT_NAME OBJECT_SCHEMA_NAME OBJECTPROPERTY OBJECTPROPERTYEX
    OBJECT_DEFINITION DB_ID DB_NAME SCHEMA_ID SCHEMA_NAME COL_LENGTH COL_NAME
    COLUMNPROPERTY DATABASEPROPERTYEX TYPE_ID TYPE_NAME TYPEPROPERTY INDEX_COL
    INDEXPROPERTY INDEXKEY_PROPERTY FILE_ID FILE_NAME FILEGROUP_ID FILEGROUP_NAME
    SERVERPROPERTY SUSER_ID SUSER_NAME SUSER_SID SUSER_SNAME USER_ID USER_NAME
    ORIGINAL_LOGIN IS_MEMBER IS_ROLEMEMBER IS_SRVROLEMEMBER HAS_PERMS_BY_NAME
    APP_NAME APPLOCK_MODE APPLOCK_TEST STATS_DATE PARSENAME DATALENGTH
    COLLATIONPROPERTY SQL_VARIANT_PROPERTY GENERATE_SERIES CRYPT_GEN_RANDOM
    ISJSON JSON_VALUE JSON_QUERY JSON_MODIFY JSON_OBJECT JSON_ARRAY
    JSON_PATH_EXISTS JSON_OBJECTAGG JSON_ARRAYAGG OPENJSON
    CUBE ROLLUP UPDATE COLUMNS_UPDATED TRIGGER_NESTLEVEL EVENTDATA
    FREETEXTTABLE CONTAINSTABLE CONTAINS FREETEXT OPENQUERY OPENROWSET
    OPENDATASOURCE OPENXML
    """
)

# XML data type methods, kept when written as  col.value(  etc.
XML_METHODS = _words("value query nodes exist modify")

# Functions whose first argument is a date part.
DATEPART_FUNCTIONS = _words("DATEADD DATEDIFF DATEDIFF_BIG DATEPART DATENAME DATETRUNC DATE_BUCKET")
DATEPART_NAMES = _words(
    """
    YEAR YY YYYY QUARTER QQ Q MONTH MM M DAYOFYEAR DY Y DAY DD D WEEK WK WW
    WEEKDAY DW W HOUR HH MINUTE MI N SECOND SS S MILLISECOND MS MICROSECOND MCS
    NANOSECOND NS TZOFFSET TZ ISO_WEEK ISOWK ISOWW
    """
)

# --- Hints ---
# Table hints that are unambiguous: kept anywhere.
TABLE_HINTS = _words(
    """
    NOLOCK READUNCOMMITTED UPDLOCK ROWLOCK PAGLOCK TABLOCK TABLOCKX HOLDLOCK
    READPAST XLOCK NOWAIT REPEATABLEREAD READCOMMITTED READCOMMITTEDLOCK
    FORCESEEK FORCESCAN NOEXPAND KEEPIDENTITY KEEPDEFAULTS IGNORE_CONSTRAINTS
    IGNORE_TRIGGERS SPATIAL_WINDOW_MAX_CELLS
    """
)
# Query hint words that are unambiguous: kept anywhere.
QUERY_HINTS = _words(
    """
    RECOMPILE MAXDOP KEEPFIXED MAXRECURSION QUERYTRACEON
    IGNORE_NONCLUSTERED_COLUMNSTORE_INDEX NO_PERFORMANCE_SPOOL MAX_GRANT_PERCENT
    MIN_GRANT_PERCENT PARAMETERIZATION
    """
)
# Hint words that are plausible names: kept only inside OPTION(...) / WITH(...).
CONTEXT_HINTS = _words(
    """
    OPTIMIZE UNKNOWN FORCE HASH LOOP CONCAT FAST KEEP EXPAND VIEWS ROBUST SIMPLE
    FORCED LABEL HINT SNAPSHOT SERIALIZABLE ONLINE PAGE ROW NONE RESUMABLE
    MAX_DURATION WAIT_AT_LOW_PRIORITY ABORT_AFTER_WAIT SELF BLOCKERS
    FORCESEEK INDEX
    """
)
# Hint names accepted inside USE HINT('...'): such string literals are kept.
USE_HINT_NAMES = _words(
    """
    ASSUME_JOIN_PREDICATE_DEPENDS_ON_FILTERS ASSUME_MIN_SELECTIVITY_FOR_FILTER_ESTIMATES
    ASSUME_FULL_INDEPENDENCE_FOR_FILTER_ESTIMATES ASSUME_PARTIAL_CORRELATION_FOR_FILTER_ESTIMATES
    DISABLE_BATCH_MODE_ADAPTIVE_JOINS DISABLE_BATCH_MODE_MEMORY_GRANT_FEEDBACK
    DISABLE_DEFERRED_COMPILATION_TV DISABLE_INTERLEAVED_EXECUTION_TVF
    DISABLE_OPTIMIZED_NESTED_LOOP DISABLE_OPTIMIZER_ROWGOAL
    DISABLE_PARAMETER_SNIFFING DISABLE_ROW_MODE_MEMORY_GRANT_FEEDBACK
    DISABLE_TSQL_SCALAR_UDF_INLINING DISALLOW_BATCH_MODE
    ENABLE_HIST_AMENDMENT_FOR_ASC_KEYS ENABLE_QUERY_OPTIMIZER_HOTFIXES
    FORCE_DEFAULT_CARDINALITY_ESTIMATION FORCE_LEGACY_CARDINALITY_ESTIMATION
    QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_100 QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_110
    QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_120 QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_130
    QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_140 QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_150
    QUERY_OPTIMIZER_COMPATIBILITY_LEVEL_160 QUERY_PLAN_PROFILE
    """
)

# Words kept inside a FOR XML / FOR JSON clause.
FOR_XML_WORDS = _words(
    """
    XML JSON PATH RAW AUTO EXPLICIT TYPE ROOT ELEMENTS XSINIL ABSENT BINARY BASE64
    XMLDATA XMLSCHEMA INCLUDE_NULL_VALUES WITHOUT_ARRAY_WRAPPER
    """
)

# Cursor options (kept when following CURSOR or another cursor option).
CURSOR_OPTIONS = _words(
    "LOCAL GLOBAL FORWARD_ONLY SCROLL STATIC KEYSET DYNAMIC FAST_FORWARD READ_ONLY "
    "SCROLL_LOCKS OPTIMISTIC TYPE_WARNING INSENSITIVE"
)

# word -> tuples of immediately preceding (upper-cased) significant words that
# make it a keyword. Each tuple is matched against the words right before it.
PRECEDED_BY: dict[str, tuple[tuple[str, ...], ...]] = {
    "LEVEL": (("ISOLATION",),),
    "IO": (("STATISTICS",),),
    "TIME": (("STATISTICS",), ("AT",), ("WAITFOR",)),
    "PROFILE": (("STATISTICS",),),
    "XML": (("STATISTICS",), ("FOR",)),
    "JSON": (("FOR",),),
    "TARGET": (("MATCHED", "BY"),),
    "SOURCE": (("MATCHED", "BY"),),
    "FIRST": (("FETCH",),),
    "NEXT": (("FETCH",),),
    "LAST": (("FETCH",),),
    "PRIOR": (("FETCH",),),
    "RELATIVE": (("FETCH",),),
    "TYPE": (("CREATE",), ("ALTER",), ("DROP",)),
    "LANGUAGE": (("SET",),),
    "ZONE": (("AT", "TIME"),),
    "TIES": (("WITH",),),
    "SETS": (("GROUPING",),),
    "ROLLUP": (("WITH",),),
    "CUBE": (("WITH",),),
    "SYSTEM": (("TABLESAMPLE",),),
    "DELAY": (("WAITFOR",),),
    "CALLER": (("EXECUTE", "AS"), ("EXEC", "AS")),
    "OWNER": (("EXECUTE", "AS"), ("EXEC", "AS")),
    "SELF": (("EXECUTE", "AS"), ("EXEC", "AS")),
    "ACTION": (("NO",),),
    "INPUT": (("NULL",),),
    "PARTITION": (("SWITCH",),),
    "ONLY": (("ROWS",), ("ROW",)),
    "ROW": (("CURRENT",),),
    "NULLS": (("IGNORE",), ("RESPECT",)),
    "NO": (("DELETE",), ("UPDATE",)),
    "NAME": (("WITH", "MARK"),),
    "LOGIN": (("EXECUTE", "AS"), ("EXEC", "AS")),
}

# word -> set of following (upper-cased) significant words that make it a keyword.
FOLLOWED_BY: dict[str, frozenset[str]] = {
    "NEXT": frozenset({"VALUE"}),
    "HASH": frozenset({"JOIN"}),
    "LOOP": frozenset({"JOIN"}),
    "REMOTE": frozenset({"JOIN"}),
    "PARTITION": frozenset({"BY", "SCHEME", "FUNCTION"}),
    "RANGE": frozenset({"BETWEEN", "UNBOUNDED", "CURRENT"}),
    "ROWS": frozenset({"BETWEEN", "UNBOUNDED", "CURRENT", "ONLY"}),
    "AT": frozenset({"TIME"}),
    "AFTER": frozenset({"INSERT", "UPDATE", "DELETE"}),
    "IGNORE": frozenset({"NULLS"}),
    "RESPECT": frozenset({"NULLS"}),
    "SWITCH": frozenset({"PARTITION", "TO"}),
    "GROUPING": frozenset({"SETS"}),
    "SCROLL": frozenset({"CURSOR"}),
    "INSENSITIVE": frozenset({"CURSOR"}),
    "MARK": frozenset({"NAME"}),
}

# words kept when preceded by a number, a variable or ")" (OFFSET n ROWS, FETCH NEXT n ROW ONLY)
AFTER_COUNT_WORDS = _words("ROWS ROW")
# words kept when followed by a number, a variable or "(" (OFFSET 10 ROWS)
BEFORE_COUNT_WORDS = _words("OFFSET")
# VALUE is a keyword in "NEXT VALUE FOR".

# --- System objects ---
SYSTEM_SCHEMAS = frozenset({"sys", "information_schema"})
# Documented system stored procedures / extended procedures (kept as names).
SYSTEM_PROCEDURES = frozenset(
    p.lower()
    for p in """
    sp_executesql sp_execute sp_prepare sp_prepexec sp_unprepare sp_describe_first_result_set
    sp_describe_undeclared_parameters sp_help sp_helptext sp_helpindex sp_helpconstraint
    sp_helpdb sp_helpfile sp_helprole sp_helpuser sp_who sp_who2 sp_lock sp_rename
    sp_addextendedproperty sp_updateextendedproperty sp_dropextendedproperty
    sp_getapplock sp_releaseapplock sp_set_session_context sp_refreshview
    sp_refreshsqlmodule sp_recompile sp_updatestats sp_spaceused sp_configure
    sp_columns sp_tables sp_stored_procedures sp_pkeys sp_fkeys sp_statistics
    sp_xml_preparedocument sp_xml_removedocument sp_procoption sp_depends
    sp_autostats sp_createstats sp_settriggerorder sp_send_dbmail sp_start_job
    sp_add_job sp_add_jobstep sp_add_jobschedule sp_delete_job sp_help_job
    sp_query_store_force_plan sp_query_store_unforce_plan sp_query_store_remove_plan
    sp_query_store_remove_query sp_query_store_reset_exec_stats sp_query_store_flush_db
    sp_create_plan_guide sp_control_plan_guide sp_addmessage sp_dropmessage
    sp_readerrorlog sp_cycle_errorlog sp_monitor sp_server_info sp_sequence_get_range
    sp_bindsession sp_getbindtoken sp_reset_connection sp_invoke_external_rest_endpoint
    sp_describe_parameter_encryption sp_estimate_data_compression_savings
    xp_cmdshell xp_fixeddrives xp_readerrorlog xp_logininfo xp_msver xp_dirtree
    """.split()
)

# Database names that may appear as the first part of sys.* references.
DEFAULT_ALLOWLIST = ("dbo", "sys", "INFORMATION_SCHEMA", "master", "tempdb", "msdb")

# SQLCMD directive arguments that are keywords.
SQLCMD_KEYWORDS = frozenset({"error", "exit", "ignore", "on", "off"})


def known_vocabulary() -> frozenset[str]:
    """Every word that the anonymizer may keep for keyword reasons (upper case).

    Used by the leak check and the de-anonymization report so that keywords are
    not mistaken for leaked names or unknown identifiers.
    """
    return (
        RESERVED
        | ODBC_SAFE
        | CONTEXT_KEYWORDS
        | PSEUDO_COLUMNS
        | DATA_TYPES
        | AMBIGUOUS_TYPES
        | BUILTIN_FUNCTIONS
        | DATEPART_NAMES
        | TABLE_HINTS
        | QUERY_HINTS
        | CONTEXT_HINTS
        | FOR_XML_WORDS
        | CURSOR_OPTIONS
        | frozenset(PRECEDED_BY)
        | frozenset(FOLLOWED_BY)
        | AFTER_COUNT_WORDS
        | BEFORE_COUNT_WORDS
        | XML_METHODS
        | frozenset({"VALUE", "INSERTED", "DELETED", "GO", "OR", "OF", "DATABASE_DEFAULT", "CATALOG_DEFAULT"})
    )


KNOWN_VOCABULARY = known_vocabulary()
