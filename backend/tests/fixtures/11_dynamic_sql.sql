DECLARE @sql NVARCHAR(MAX) = N'SELECT CustomerName FROM dbo.Customers WHERE CustomerId = @id';
DECLARE @id INT = 5;
EXEC sp_executesql N'SELECT CustomerName FROM dbo.Customers WHERE CustomerId = @id', N'@id INT', @id = 5;
EXEC sp_executesql @sql, N'@id INT', @id = @id;
EXEC dbo.usp_LogAccess @UserName = 'jdoe', @Reason = N'audit';
EXECUTE @rc = Reporting.usp_Refresh;
