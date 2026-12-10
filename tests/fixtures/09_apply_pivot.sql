SELECT c.CustomerId, x.LastOrder, t.Tag
FROM dbo.Customers c
CROSS APPLY (SELECT MAX(o.OrderDate) AS LastOrder FROM dbo.Orders o WHERE o.CustomerId = c.CustomerId) x
OUTER APPLY dbo.fnCustomerTags(c.CustomerId) AS t
OUTER APPLY STRING_SPLIT(c.Keywords, ',') AS kw;

SELECT ProductLine, [2023], [2024]
FROM (SELECT ProductLine, SalesYear, Revenue FROM rpt.YearlySales) AS src
PIVOT (SUM(Revenue) FOR SalesYear IN ([2023], [2024])) AS pvt;

SELECT ProductLine, SalesYear, Revenue
FROM rpt.SalesWide
UNPIVOT (Revenue FOR SalesYear IN (Y2023, Y2024)) AS u;
