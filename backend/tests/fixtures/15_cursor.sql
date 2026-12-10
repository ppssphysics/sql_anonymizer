DECLARE @Name SYSNAME;
DECLARE tbl_cursor CURSOR LOCAL FAST_FORWARD FOR
    SELECT TableName FROM admin.MaintenanceList WHERE Enabled = 1;
OPEN tbl_cursor;
FETCH NEXT FROM tbl_cursor INTO @Name;
WHILE @@FETCH_STATUS = 0
BEGIN
    PRINT @Name;
    FETCH NEXT FROM tbl_cursor INTO @Name;
END
CLOSE tbl_cursor;
DEALLOCATE tbl_cursor;
SELECT name, object_id FROM sys.objects WHERE type = 'U';
SELECT TABLE_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE COLUMN_NAME = 'CustomerId';
