WITH Sales AS (
    SELECT s.SalesPersonId, s.Region, s.Amount, s.SaleDate
    FROM dbo.SalesFact s
), Ranked (SalesPersonId, Region, Amount, rn) AS (
    SELECT SalesPersonId, Region, Amount,
           ROW_NUMBER() OVER (PARTITION BY Region ORDER BY Amount DESC) AS rn
    FROM Sales
)
SELECT r.Region, r.SalesPersonId, r.Amount,
       SUM(r.Amount) OVER (PARTITION BY r.Region ORDER BY r.Amount ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS RunningTotal,
       LAG(r.Amount, 1, 0) OVER (ORDER BY r.Amount) AS PrevAmount
FROM Ranked r
WHERE r.rn <= 3;

WITH OrgChart AS (
    SELECT EmployeeId, ManagerId, 0 AS Lvl FROM hr.Employees WHERE ManagerId IS NULL
    UNION ALL
    SELECT e.EmployeeId, e.ManagerId, oc.Lvl + 1
    FROM hr.Employees e JOIN OrgChart oc ON e.ManagerId = oc.EmployeeId
)
SELECT * FROM OrgChart OPTION (MAXRECURSION 100);
