UPDATE dbo.Customers
SET Note = 'O''Brien''s account',
    City = N'Zürich',
    Address = 'Line one
Line two
Line three'
WHERE Segment = 'Premium'
   OR Segment = 'Premium'
   OR Segment = N'Premium'
   OR Code = '';
