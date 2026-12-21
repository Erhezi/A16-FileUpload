/* =============================================================================
   Step 2 of 2: remove the 2026 Q4 rules and the _NewLogic views  (database: PBI)

   Run after step 1, once the Power BI report has been checked. In one transaction it:
     - deletes the 28 SpecialRules rows that moved Q4 2026 SL5 months back one month
       (Record ID 1014 to 1041); the three 2025 Full rows stay
     - makes vw_RealizationPolicy take every rule, whatever its year
     - drops the four _NewLogic views
   The first two go together: with the rows still there, a policy that takes every rule
   would count those 28 initiatives one month too many. Operating savings must come out the
   same for every initiative, or everything is rolled back.

   To undo: put the 28 rows back from SCSSaving_rollback_2026-12-18/SpecialRules.csv before
   running the four scripts there, because the old views need them.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET LOCK_TIMEOUT 30000;  -- give up after 30 seconds if a running query holds a view
GO
DROP TABLE IF EXISTS #before, #main_before, #run;
CREATE TABLE #run (started datetime, done bit);
INSERT #run VALUES (GETDATE(), 0);
SELECT [Initiative ID], [Saving Entered Year], [2026 Months], [2027 Months], [2026 Realized Saving], [2027 Pending Saving]
INTO #before FROM SCSSaving.vw_OperationalSavings;
SELECT [Saving Realization Year], [Saving Entered Year], SUM([Total Savings]) AS [Savings]
INTO #main_before FROM SCSSaving.vw_MainSavings WHERE [Savings Channel] = 'Operating Savings'
GROUP BY [Saving Realization Year], [Saving Entered Year];
GO
BEGIN TRANSACTION;
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
IF OBJECT_DEFINITION(OBJECT_ID('SCSSaving.vw_OperationalSavings')) NOT LIKE '%vw_RealizationPolicy%'
    THROW 50000, 'Run step 1 first: vw_OperationalSavings still has the old logic and needs these rules.', 1;
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
DELETE FROM SCSSaving.SpecialRules
WHERE [Year] = '2026' AND [Rule Code] IN ('09', '10', '11') AND [Record ID] BETWEEN 1014 AND 1041;
IF @@ROWCOUNT <> 28 THROW 50000, 'Expected to delete 28 rules. The table has changed since this was written.', 1;
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_RealizationPolicy] AS
with config as(
SELECT bc.[Initiative ID], [SL5 Date], 
case when [SL5 Date] >= '2026-10-01' then FORMAT( [SL5 Date], 'yyyy-MM')
     else  FORMAT(EOMONTH([SL5 Date], 1), 'yyyy-MM')  end AS [Realization Year Month],
case when [SL5 Date] is null then null
     when [SL5 Date] >= '2026-10-01' then 'Current Month' --changed made on 12/15/2026, expected to carry all they way to 2027
     else 'Next Month' end as [Realization Policy],
case when sp.[Rule Code] is null then null 
     else concat(sp.[Year], '-' , sp.[Rule Code]) end as [Special Rule],
sp.[Rule Code]
from PBI.SCSSaving.Initiatives [bc]
left join 
PBI.SCSSaving.SpecialRules [sp]
on bc.[Initiative ID] = sp.[Initiative ID]
),
sp_applied as(
select [Initiative ID], [SL5 Date], 
case when [Special Rule] is not null then 'Special' 
     else [Realization Policy] end as [Realization Policy],
coalesce([Special Rule], [Realization Year Month]) as [Realization Year Month],
[Rule Code]
from config
)

SELECT [Initiative ID], [SL5 Date], [Realization Policy], 
convert(varchar(10), [Realization Year Month]) as [Realization Year Month],
case when [Rule Code] = 'Full' then 12 
     else 13 - cast(right([Realization Year Month], 2) as INT) end as [Current Year Months],
case when [Rule Code] = 'Full' then 0 
     else cast(right([Realization Year Month], 2) as INT) - 1 end as [Next Year Months],
left([Realization Year Month], 4) as [Current Year],
convert(varchar(4), cast(left([Realization Year Month], 4) as int) + 1) as [Next Year]
FROM sp_applied
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
DROP VIEW SCSSaving.vw_MainSavings_NewLogic;
DROP VIEW SCSSaving.vw_Median_Months_Raw_NewLogic;
DROP VIEW SCSSaving.vw_OperationalSavings_Stages_NewLogic;
DROP VIEW SCSSaving.vw_OperationalSavings_NewLogic;
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
-- Keep the change only if every part ran and every initiative's operating savings are the same as before.
IF (SELECT COUNT(*) FROM sys.views WHERE schema_id = SCHEMA_ID('SCSSaving') AND modify_date >= (SELECT started FROM #run)
        AND name IN ('vw_RealizationPolicy')) = 1
   AND NOT EXISTS (SELECT * FROM sys.views WHERE schema_id = SCHEMA_ID('SCSSaving') AND name LIKE '%[_]NewLogic')
   AND NOT EXISTS (SELECT * FROM #before EXCEPT
        SELECT [Initiative ID], [Saving Entered Year], [2026 Months], [2027 Months], [2026 Realized Saving], [2027 Pending Saving]
        FROM SCSSaving.vw_OperationalSavings)
   AND (SELECT COUNT(*) FROM #before) = (SELECT COUNT(*) FROM SCSSaving.vw_OperationalSavings)
   AND NOT EXISTS (SELECT * FROM #main_before EXCEPT
        SELECT [Saving Realization Year], [Saving Entered Year], SUM([Total Savings])
        FROM SCSSaving.vw_MainSavings WHERE [Savings Channel] = 'Operating Savings'
        GROUP BY [Saving Realization Year], [Saving Entered Year])
BEGIN
    COMMIT;
    UPDATE #run SET done = 1;
END
ELSE ROLLBACK;
GO
SET NOEXEC OFF;
GO
IF @@TRANCOUNT > 0 ROLLBACK;
SELECT CASE WHEN done = 1 THEN 'Done: rules removed, policy takes every rule, _NewLogic views dropped, savings unchanged.' ELSE 'NOTHING CHANGED: a check or a statement failed. See the Messages tab.' END AS [Result] FROM #run;
GO
