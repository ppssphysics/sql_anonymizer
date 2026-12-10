SELECT TOP (10) WITH TIES o.OrderId, o.Amount * 1.5e2 AS Scaled, $12.50 AS Fee, 0x1F AS Mask,
       IIF(o.Amount > .5, 'big', 'small') AS Size,
       o.CreatedAt AT TIME ZONE 'UTC' AS CreatedUtc
FROM dbo.Orders o
WHERE o.Amount BETWEEN 1 AND 100
  AND o.Notes COLLATE Latin1_General_CI_AS LIKE '%rush%'
ORDER BY o.Amount DESC
OFFSET 10 ROWS FETCH NEXT 5 ROWS ONLY;

SELECT d.Id, (SELECT x.Code + ',' FROM dbo.Codes x WHERE x.DocId = d.Id FOR XML PATH(''), TYPE).value('.', 'NVARCHAR(MAX)') AS Codes
FROM dbo.Docs d;
