IF OBJECT_ID('tempdb..#Staging') IS NOT NULL DROP TABLE #Staging;
CREATE TABLE #Staging (Id INT NOT NULL PRIMARY KEY, Amount MONEY, LoadedAt DATETIME2(3));
DECLARE @Batch TABLE (BatchId INT, Label NVARCHAR(50), [Date] DATE);
SELECT o.OrderId, o.Amount
INTO #Recent
FROM dbo.Orders o
WHERE o.OrderDate > '2024-06-01';
INSERT INTO ##GlobalCache (OrderId) SELECT OrderId FROM #Recent;
INSERT INTO @Batch (BatchId, Label) VALUES (1, 'First');
SELECT r.OrderId, b.Label FROM #Recent r CROSS JOIN @Batch b;
DROP TABLE #Recent;
