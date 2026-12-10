SELECT od.[Date], od.Quantity, p.[Product Name], [s].[Region]
FROM [SalesDB].[dbo].[Order Details] AS od
JOIN SalesDB.Inventory.Products p ON p.ProductId = od.ProductId
JOIN [LinkedSrv].[Warehouse].[stg].[Stock] AS s ON s.ProductId = p.ProductId
JOIN Archive..OldOrders ao ON ao.OrderId = od.OrderId
WHERE od.[Date] > DATEADD(day, -30, GETDATE())
  AND "p"."Category" = 'Bikes'
  AND [od].[a.b] IS NOT NULL;
