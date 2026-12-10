/* File header
   /* nested block comment */
   still inside the outer comment
*/
SELECT/*inline*/CustomerId, -- trailing comment
       'not -- a comment' AS Txt, -- another
       '/* not a comment either */' AS Txt2,
       [weird /* bracket */ name] AS Col3
FROM dbo.Customers -- the table



WHERE Active = 1 /* multi
line */ AND Region = 'EU'
-- comment at end of file with no newline