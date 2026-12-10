/* Monthly customer revenue report
   Author: data team -- used by the finance dashboard */
CREATE OR ALTER PROCEDURE Reporting.usp_MonthlyRevenue
    @Region NVARCHAR(50) = N'Zürich',
    @FromDate DATE
AS
BEGIN
    SET NOCOUNT ON;

    IF OBJECT_ID('tempdb..#Revenue') IS NOT NULL DROP TABLE #Revenue;

    -- Aggregate paid orders per customer and month
    WITH PaidOrders AS (
        SELECT o.OrderId, o.CustomerId, o.OrderDate, od.Quantity * od.UnitPrice AS LineTotal
        FROM SalesDB.dbo.Orders o WITH (NOLOCK)
        INNER JOIN dbo.[Order Details] AS od ON od.OrderId = o.OrderId
        WHERE o.Status = 'Paid' AND o.OrderDate >= @FromDate
    )
    SELECT c.CustomerId,
           c.CustomerName,
           YEAR(p.OrderDate) AS [Year],
           MONTH(p.OrderDate) AS [Month],
           SUM(p.LineTotal) AS Revenue,
           ROW_NUMBER() OVER (PARTITION BY YEAR(p.OrderDate) ORDER BY SUM(p.LineTotal) DESC) AS RankInYear
    INTO #Revenue
    FROM PaidOrders p
    JOIN Sales.Customers c ON c.CustomerId = p.CustomerId
    WHERE c.Region = @Region AND c.Segment <> 'Internal' -- exclude test accounts
    GROUP BY c.CustomerId, c.CustomerName, YEAR(p.OrderDate), MONTH(p.OrderDate);

    SELECT r.CustomerName, r.[Year], r.[Month], r.Revenue,
           ISNULL(t.TargetAmount, 0) AS Target,
           CASE WHEN r.Revenue >= t.TargetAmount THEN 'On track' ELSE 'Below target' END AS Status
    FROM #Revenue r
    LEFT JOIN Finance.RevenueTargets t ON t.CustomerId = r.CustomerId AND t.[Year] = r.[Year]
    WHERE r.RankInYear <= 10
    ORDER BY r.[Year], r.Revenue DESC
    OPTION (RECOMPILE);
END;
