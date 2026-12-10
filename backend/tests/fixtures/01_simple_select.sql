-- Monthly revenue per customer
SELECT c.CustomerId,
       c.CustomerName,
       COUNT(o.OrderId)      AS OrderCount,
       SUM(o.TotalAmount)    AS Revenue
FROM dbo.Customers AS c
INNER JOIN dbo.Orders o ON o.CustomerId = c.CustomerId
WHERE o.OrderDate >= '2024-01-01'
GROUP BY c.CustomerId, c.CustomerName
HAVING SUM(o.TotalAmount) > 1000
ORDER BY Revenue DESC;
