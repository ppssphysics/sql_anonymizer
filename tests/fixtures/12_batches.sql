:setvar TargetDb SalesDB
USE [SalesDB];
GO
CREATE VIEW rpt.vw_ActiveCustomers
AS
SELECT CustomerId, CustomerName FROM dbo.Customers WHERE IsActive = 1;
GO
CREATE FUNCTION dbo.fnFullName (@First NVARCHAR(50), @Last NVARCHAR(50))
RETURNS NVARCHAR(101)
AS
BEGIN
    RETURN CONCAT(@First, ' ', @Last);
END
GO
CREATE NONCLUSTERED INDEX IX_Customers_Name ON dbo.Customers (CustomerName) INCLUDE (CustomerId);
GO 2
SELECT * FROM $(TargetDb).dbo.Customers;
