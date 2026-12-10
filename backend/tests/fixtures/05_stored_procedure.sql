CREATE OR ALTER PROCEDURE dbo.usp_ProcessOrders
    @CustomerId INT,
    @FromDate DATE = NULL,
    @Result NVARCHAR(200) OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @Counter INT = 0, @Total DECIMAL(18, 2);

    IF @FromDate IS NULL
        SET @FromDate = DATEADD(month, -1, CAST(GETDATE() AS DATE));
    ELSE
        SET @FromDate = CONVERT(DATE, @FromDate);

    BEGIN TRY
        BEGIN TRANSACTION;
        WHILE @Counter < 10
        BEGIN
            SET @Counter += 1;
            UPDATE dbo.Orders SET Status = 'Processed', ProcessedAt = SYSUTCDATETIME()
            WHERE CustomerId = @CustomerId AND OrderDate >= @FromDate AND BatchNo = @Counter;
        END;
        SELECT @Total = SUM(Amount) FROM dbo.Orders WHERE CustomerId = @CustomerId;
        SET @Result = CONCAT('Total: ', @Total);
        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @Result = ERROR_MESSAGE();
        THROW;
    END CATCH;
    RETURN 0;
END;
