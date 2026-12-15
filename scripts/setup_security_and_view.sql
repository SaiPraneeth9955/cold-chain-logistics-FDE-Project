-- Run via python -m scripts.ingest_legacy_data after provisioning a dedicated SQL login.
-- The loader binds the agent login in the final batch. All objects live in SQL_DATABASE.

IF SCHEMA_ID(N'FDE_VIEWS') IS NULL
    EXEC(N'CREATE SCHEMA FDE_VIEWS AUTHORIZATION dbo');
GO

CREATE OR ALTER VIEW FDE_VIEWS.VW_ACTIVE_FLEET AS
SELECT
    TS_UTC AS [Timestamp],
    V_LAT AS Latitude,
    V_LON AS Longitude,
    CAST(IOT_TEMP_VAL_C AS FLOAT) AS Current_Temperature_C,
    CGO_COND_CD AS Cargo_Condition_Code,
    RISK_CLS_TXT AS Risk_Classification,
    DELAY_PROB_DEC AS Delay_Probability,
    PRT_CNG_LVL AS Port_Congestion_Level,
    RT_RSK_IDX AS Route_Risk_Index
FROM dbo.TBL_SC_FLEET_HIST_RAW;
GO

IF OBJECT_ID(N'FDE_VIEWS.AgentAuditLog', N'U') IS NULL
BEGIN
    CREATE TABLE FDE_VIEWS.AgentAuditLog (
        LogID INT IDENTITY(1,1) PRIMARY KEY,
        [Timestamp] DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME(),
        SessionID VARCHAR(50) NOT NULL,
        NodeExecuted VARCHAR(50) NOT NULL,
        ToolName VARCHAR(100) NULL,
        Content NVARCHAR(MAX) NOT NULL
    );
END;
GO

DECLARE @agent sysname = ?;
DECLARE @identifier nvarchar(258) = QUOTENAME(@agent);
IF @identifier IS NULL OR NOT EXISTS (
    SELECT 1 FROM sys.sql_logins WHERE name = @agent AND is_disabled = 0
)
    THROW 50001, 'Provision an enabled SQL Server agent login first.', 1;

IF USER_ID(@agent) IS NULL
    EXEC(N'CREATE USER ' + @identifier + N' FOR LOGIN ' + @identifier);
IF NOT EXISTS (
    SELECT 1 FROM sys.database_principals
    WHERE name = @agent AND sid = SUSER_SID(@agent)
)
    THROW 50002, 'Database user is already mapped to a different login.', 1;

EXEC(
    N'GRANT SELECT ON OBJECT::FDE_VIEWS.VW_ACTIVE_FLEET TO ' + @identifier + N'; ' +
    N'GRANT INSERT ON OBJECT::FDE_VIEWS.AgentAuditLog TO ' + @identifier + N'; ' +
    N'DENY SELECT, INSERT, UPDATE, DELETE, ALTER ON SCHEMA::dbo TO ' + @identifier + N'; ' +
    N'DENY SELECT, UPDATE, DELETE, ALTER ON OBJECT::FDE_VIEWS.AgentAuditLog TO ' + @identifier + N';'
);
