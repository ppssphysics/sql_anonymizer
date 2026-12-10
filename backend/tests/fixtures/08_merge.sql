MERGE INTO dbo.DimCustomer AS tgt
USING (SELECT CustomerKey, FullName, Email FROM stg.Customer) AS src
    ON tgt.CustomerKey = src.CustomerKey
WHEN MATCHED AND tgt.Email <> src.Email THEN
    UPDATE SET tgt.Email = src.Email, tgt.FullName = src.FullName
WHEN NOT MATCHED BY TARGET THEN
    INSERT (CustomerKey, FullName, Email) VALUES (src.CustomerKey, src.FullName, src.Email)
WHEN NOT MATCHED BY SOURCE THEN
    DELETE
OUTPUT $action, inserted.*, deleted.CustomerKey INTO dbo.MergeLog;
