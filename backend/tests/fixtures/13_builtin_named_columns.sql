SELECT p.Year, p.Month, p.Name, p.Type, p.Status, p.Value,
       YEAR(p.CreatedAt) AS CreatedYear,
       MONTH(p.CreatedAt) AS CreatedMonth
FROM dbo.Periods p
WHERE p.Type = 'Q' AND Status = 1 AND Value > 10 AND Name LIKE 'X%';

SELECT Year, Month, Name, Type, Status, Value, Date, Level, Source, Target, Range, Row
FROM dbo.Settings
ORDER BY Year, Month;

SELECT CAST(Value AS DATE) AS [Date], CONVERT(TIME, Date) AS t, DATEPART(year, Date) AS y
FROM dbo.Settings;
