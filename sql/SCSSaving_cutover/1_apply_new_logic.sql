/* =============================================================================
   Step 1 of 2: put the new logic into the four views Power BI reads  (database: PBI)

   The text is that of the _NewLogic views on 2026-12-18 with _NewLogic taken out of the
   names. vw_RealizationPolicy is not touched, so it still skips the 2026 rules, and the
   rules stay in the table. Operating savings must come out the same for every initiative,
   or everything is rolled back. Run it in 2026: the new logic follows today's date, so
   from 2027-01-01 the numbers differ by design and the check refuses.

   Then refresh and check the Power BI report before running step 2.
   To undo: run the four scripts in SCSSaving_rollback_2026-12-18.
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
CREATE OR ALTER VIEW [SCSSaving].[vw_OperationalSavings] AS
with a as(
select i.[Initiative ID], [Accountable Workstream], [Initiative Name],
[Weekly Status], Stage, [L5 Date], i.[SL5 Date], 
[Net Recurring Benefits Annualized], [Onetime Benefits Annualized],
p.[Realization Year Month] as [SL5 Year Month], -- now realization year month is taking the name of SL5 Year Month
case when p.[Current Year] = convert(varchar(4), YEAR(GETDATE())) then p.[Current Year Months] -- from current year entered
     when p.[Current Year] = convert(varchar(4), YEAR(GETDATE()) - 1) then p.[Next Year Months] -- from previous year entered
     else 0 end [2026 Months],
case when p.[Current Year] = convert(varchar(4), YEAR(GETDATE())) then p.[Next Year Months]  -- from current year entered
     else 0 end [2027 Months],
(select try_convert(date, (max([loaded stamp]))) from [PBI].[SCSSaving].[Initiatives_stg]) as [Last Update Date]
from [PBI].[SCSSaving].[Initiatives] [i]
left join [PBI].[SCSSaving].[vw_RealizationPolicy] [p]
on i.[Initiative ID] = p.[Initiative ID]
where i.[SL5 Date] BETWEEN DATEFROMPARTS(YEAR(GETDATE())-1, 1, 1) AND DATEFROMPARTS(YEAR(GETDATE()), 12, 31) -- from previous year to current year
),
C as (
select A.*,
case when year([SL5 Date]) = year(getdate()) then ([Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00) + [Onetime Benefits Annualized]
     else [Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00 end as [2026 Realized Saving],
[Net Recurring Benefits Annualized] * [2027 Months]*1.0 /12.00 as [2027 Pending Saving],
YEAR([SL5 Date]) as [Saving Entered Year],
case when a.[Initiative ID] in (642, 10448) then 'Exclude' else 'Include' end [Supplemental Staffing Filter]
from A
)

SELECT  [Initiative ID], [Accountable Workstream], [Initiative Name], Stage,
[Supplemental Staffing Filter], [SL5 Date] as [Initiative Tracking Start Date],
[SL5 Year Month], 
convert(int, [Saving Entered Year]) as [Saving Entered Year], 
[2026 Months], [2027 Months],
[2026 Realized Saving], [2027 Pending Saving],
dateadd(day, -7, [Last Update Date]) as [Previous Refresh Date],
[Last Update Date] as [Current Refresh Date]
FROM C
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_OperationalSavings_Stages] AS
with a as(
select i.[Initiative ID], i.[Accountable Workstream],
i.[Initiative Name], i.[Stage], i.[L5 Date], i.[SL5 Date],
i.[L4 Date], i.[SL4 Date], i.[L3 Date], i.[SL3 Date],
case when p.[Current Year] = convert(varchar(4), YEAR(GETDATE())) then p.[Current Year Months] -- from current year entered
     when p.[Current Year] = convert(varchar(4), YEAR(GETDATE()) - 1) then p.[Next Year Months] -- from previous year entered
     else 0 end [2026 Months],
case when p.[Current Year] = convert(varchar(4), YEAR(GETDATE())) then p.[Next Year Months]  -- from current year entered
     else 0 end [2027 Months],
i.[Net Recurring Benefits Annualized], i.[Onetime Benefits Annualized],
i.[create stamp], i.[update stamp],
p.[Realization Year Month] as [SL5 Year Month], -- now realization year month is taking the name of SL5 Year Month
left(try_convert(varchar(10), [SL4 Date]), 7) [SL4 Year Month],
left(try_convert(varchar(10), [L4 Date]), 7) [L4 Year Month],
left(try_convert(varchar(10), [SL3 Date]), 7) [SL3 Year Month],
left(try_convert(varchar(10), [L3 Date]), 7) [L3 Year Month],
coalesce(coalesce(coalesce([L4 Date], [SL4 Date]), [L3 Date]), [SL3 Date]) as [Latest Date Before SL5],
datediff(day, [L4 Date], i.[SL5 Date]) as [L4 to SL5 Days],
datediff(day, [SL4 Date], i.[SL5 Date]) as [SL4 to SL5 Days],
datediff(day, [L3 Date], i.[SL5 Date]) as [L3 to SL5 Days],
datediff(day, [SL3 Date], i.[SL5 Date]) as [SL3 to SL5 Days],
try_convert(int, month(getdatE())) as [Default Offset Months]
from [PBI].[SCSSaving].[Initiatives] [i]
left join [PBI].[SCSSaving].[vw_RealizationPolicy] [p]
on i.[Initiative ID] = p.[Initiative ID]
),
B as(
SELECT [Initiative ID], [Accountable Workstream],
[Initiative Name], [Stage], [L5 Date],
[SL5 Date], [L4 Date], [SL4 Date], [L3 Date], [SL3 Date],
[2026 Months],
[2027 Months],
[Default Offset Months],
[Net Recurring Benefits Annualized],
[Onetime Benefits Annualized],
YEAR(GETDATE()) as [Current Fiscal Year],
coalesce(coalesce(coalesce(coalesce([SL5 Year Month], [L4 Year Month]), [SL4 Year Month]), [L3 Year Month]), [SL3 Year Month]) as [Year Month],
coalesce(coalesce([SL5 Year Month], [SL4 Year Month]), [SL3 Year Month]) as [Year Month SL],
case when stage like '%L5' then 'L5'
     when stage like '%L4' then 'L4'
	 when stage like '%L3' then 'L3'
	 else null end [Stage Group],
case when stage like '%L5' then 'Realization'
     else 'Pending Realization' end [Realization Group],
[Latest Date Before SL5],
case when stage not like '%L5' THEN datediff(day, [Latest Date Before SL5], getdate()) 
ELSE 0 END as [Days Pending Current Stage],
[L4 to SL5 Days],
[SL4 to SL5 Days],
[L3 to SL5 Days],
[SL3 to SL5 Days],
'1' as dummy,
(select try_convert(date, (max([loaded stamp]))) from [PBI].[SCSSaving].[Initiatives_stg]) as [Last Update Date]
FROM a
),
Hisotrical_median_days as(
select distinct '1' as dummy,
percentile_cont(0.5) within group (order by [L4 to SL5 Days]) over (partition by [realization Group]) [Median L4 to SL5 Days],
percentile_cont(0.5) within group (order by [SL4 to SL5 Days]) over (partition by [realization Group]) [Median SL4 to SL5 Days],
percentile_cont(0.5) within group (order by [L3 to SL5 Days]) over (partition by [realization Group]) [Median L3 to SL5 Days],
percentile_cont(0.5) within group (order by [SL3 to SL5 Days]) over (partition by [realization Group]) [Median SL3 to SL5 Days]
from B
where [Realization Group] = 'Realization'
and [Initiative ID] not in (642, 10448)
and [SL5 Date] between DATEFROMPARTS(YEAR(GETDATE()) - 1, 1, 1)
               AND DATEFROMPARTS(YEAR(GETDATE()) - 1, 12, 31) -- move the adapt to previous year start and end
),
Historical_median_days_by_ws as(
select distinct '1' as dummy, [Accountable Workstream],
percentile_cont(0.5) within group (order by [L4 to SL5 Days]) over (partition by [realization Group], [Accountable Workstream]) [Median L4 to SL5 Days by WS],
percentile_cont(0.5) within group (order by [SL4 to SL5 Days]) over (partition by [realization Group], [Accountable Workstream]) [Median SL4 to SL5 Days by WS],
percentile_cont(0.5) within group (order by [L3 to SL5 Days]) over (partition by [realization Group], [Accountable Workstream]) [Median L3 to SL5 Days by WS],
percentile_cont(0.5) within group (order by [SL3 to SL5 Days]) over (partition by [realization Group], [Accountable Workstream]) [Median SL3 to SL5 Days by WS]
from B
where [Realization Group] = 'Realization'
and [Initiative ID] not in (642, 10448)
and [SL5 Date] between DATEFROMPARTS(YEAR(GETDATE()) - 1, 1, 1)
               AND DATEFROMPARTS(YEAR(GETDATE()) - 1, 12, 31) -- move the adapt to previous year start and end
),
Median_pending_days as(
select distinct Stage, [Realization Group],
percentile_cont(0.5) within group (order by [Days Pending Current Stage]) over (partition by [Stage]) [Median Pending Days at Current Stage]
from B
where [Realization Group] = 'Pending Realization'
),
C as (
select B.*, mpd.[Median Pending Days at Current Stage],
hmd.[Median L3 to SL5 Days], hmd.[Median L4 to SL5 Days], hmd.[Median SL3 to SL5 Days], hmd.[Median SL4 to SL5 Days],
hmdws.[Median L3 to SL5 Days by WS], hmdws.[Median L4 to SL5 Days by WS], hmdws.[Median SL3 to SL5 Days by WS], 
hmdws.[Median SL4 to SL5 Days by WS],
case when Year([SL5 Date]) = [Current Fiscal Year] then ([Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00) + [Onetime Benefits Annualized] --added 2026-06-08
     else [Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00 end as [2026 Realized Saving],
[Net Recurring Benefits Annualized] * [2027 Months]*1.0 /12.00 as [2027 Pending Saving],
case when b.[Initiative ID] in (642, 10448) then 'Exclude' else 'Include' end [Supplemental Staffing Filter]
from B
LEFT JOIN Median_pending_days [mpd]
on b.Stage = mpd.Stage
left join Hisotrical_median_days [hmd]
on b.dummy = hmd.dummy
left join Historical_median_days_by_ws [hmdws]
on b.dummy = hmdws.dummy and b.[Accountable Workstream] = hmdws.[Accountable Workstream]
)


SELECT  *,
concat([Initiative ID], ' - ' , [Initiative Name]) [Initiative Description],
case 
	when [Stage] = 'L5' then 10
	when [Stage] = 'SL5' then 20
	when [Stage] = 'L4' then 30
	when [Stage] = 'SL4' then 40
	when [Stage] = 'L3' then 50
	when [Stage] = 'SL3' then 60
	ELSE 999 END [StageOrder]
FROM C
where (([SL5 Date] between DATEFROMPARTS(YEAR(GETDATE()) - 1, 1, 1) and DATEFROMPARTS(YEAR(GETDATE()), 12, 31)) or ([SL5 Date] is null))
and Stage in ('L5', 'SL5', 'L4', 'SL4', 'L3', 'SL3')
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_Median_Months_Raw] AS
select round([L4 to SL5 Days]/30.417, 2) [L4], 
round([SL4 to SL5 Days]/30.417, 2) [SL4], 
round([L3 to SL5 Days]/30.417, 2) [L3], 
round([SL3 to SL5 Days]/30.417, 2) [SL3], 
[Accountable Workstream], [Initiative ID]
from SCSSaving.vw_OperationalSavings_Stages
where [Realization Group] = 'Realization' 
and [Initiative ID] not in (642, 10448)
and [SL5 Date] between DATEFROMPARTS(YEAR(GETDATE()) - 1, 1, 1) and DATEFROMPARTS(YEAR(GETDATE()) - 1, 12, 31)
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_MainSavings] AS
with base as(
-- current year ops savings
select 'Operating Savings' as [Savings Channel],
[Initiative ID] as ID,
try_convert(varchar(50), [Initiative ID]) as [Wave ID],
concat(try_convert(varchar(50), [Initiative ID]), ' - ', [Initiative Name]) as [Initiative Description],
[Stage] as [Project Stage],
'N.A.' as [Rebate Status],
[Initiative Tracking Start Date] as [Start Date],
[Supplemental Staffing Filter],
[Accountable Workstream],
[2026 Realized Saving] as [Net Recurring Benefit],
0.0 as [Rebate Amount],
[2026 Realized Saving] as [Total Savings],
[Saving Entered Year],
YEAR(GETDATE()) as [Saving Realization Year],
[SL5 Year Month] as [Year Month]
from [SCSSaving].vw_OperationalSavings

union all

-- next year ops savings
select 'Operating Savings' as [Savings Channel],
[Initiative ID] as ID,
try_convert(varchar(50), [Initiative ID]) as [Wave ID],
concat(try_convert(varchar(50), [Initiative ID]), ' - ', [Initiative Name]) as [Initiative Description],
[Stage] as [Project Stage],
'N.A.' as [Rebate Status],
[Initiative Tracking Start Date] as [Start Date],
[Supplemental Staffing Filter],
[Accountable Workstream],
[2027 Pending Saving] as [Net Recurring Benefit],
0.0 as [Rebate Amount],
[2027 Pending Saving] as [Total Savings],
IIF([Saving Entered Year] < year(getdate()), year(getdate()), [Saving Entered Year]),
YEAR(GETDATE()) + 1 as [Saving Realization Year],
[SL5 Year Month] AS [Year Month]
from [SCSSaving].vw_OperationalSavings

union all

-- rebate saving all years
select 'Rebate Savings' as [Savings Channel],
InitiativeID as ID,
Wave_ID as [Wave ID],
concat(iif(Wave_ID = 'N/A', 'N.A.', Wave_ID), ' - ', Initiative_Desc) as [Initiative Description],
'N.A.' as [Project Stage],
[Status] AS [Rebate Status],
[Start_Date] as [Start Date],
[Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
[Savings_Amount] as [Rebate Amount],
[Savings_Amount] as [Total Savings],
YEAR([Start_Date]) as [Saving Entered Year],
YEAR([Start_Date]) as [Saving Realization Year],
left(try_convert(varchar(10), [Start_Date]), 7) as [Year Month]
from [SCSSaving].vw_SavingsTrackerRebate


union all 

-- dummy rebate - for PBI visual when there is no rebate available yet for current year
select 'Rebate Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'N.A.' as [Project Stage],
'Pending Review' AS [Rebate Status],
DATEFROMPARTS(YEAR(GETDATE()), 1, 1) as [Start Date],
'Include' as [Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
YEAR(GETDATE()) as [Saving Entered Year],
YEAR(GETDATE()) as [Saving Realization Year],
concat(year(getdate()), '-Full') AS [Year Month]
WHERE NOT EXISTS (
	SELECT 1 
	FROM [SCSSaving].vw_SavingsTrackerRebate
	WHERE YEAR([Start_Date]) = YEAR(GETDATE())
	)


union all
-- dummy ops -- when we have no operating savings for current year entered current year
select 'Operating Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'SL5' as [Project Stage],
'N.A.' AS [Rebate Status],
DATEFROMPARTS(YEAR(GETDATE()), 1, 1) as [Start Date],
'Include' as [Supplemental Staffing Filter],
'SCM - Med / Surg Spend' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
YEAR(GETDATE()) as [Saving Entered Year],
YEAR(GETDATE()) as [Saving Realization Year],
concat(year(getdate()), '-Full') AS [Year Month]
WHERE NOT EXISTS (
	SELECT 1 
	FROM [SCSSaving].vw_OperationalSavings
	WHERE [Saving Entered Year] = YEAR(GETDATE())
	)
),
trx as(
select base.*, 
(select max([Previous Refresh Date]) from [SCSSaving].vw_OperationalSavings) as [OPS Previous Refresh Date],
(select max([Current Refresh Date]) from [SCSSaving].vw_OperationalSavings) as [OPS Refresh Date],
--(select try_convert(date, max(DASHBOARD_UPDATE_TIME)) from [SCSSaving].vw_SavingsTrackerRebate) as [RBS Refresh Date]
(select try_convert(date, max(Last_Refreshed)) from DB1.savingsTracker.vw_SAVINGS_TRACKER_REPORT_DAILY_DISTRIBUTION) as [RBS Refresh Date]
from base
-- 2025
union all
select *
from [PBI].[SCSSaving].[YearlySnapshot2025]
where [Savings Channel] = 'Operating Savings'
-- 2026 (haven't made the copy yet)
/*
union all
select *
from [PBI].[SCSSaving].[YearlySnapshot2026]
where [Savings Channel] = 'Operating Savings' 
*/
)

select trx.*, [Target Amount], [Total Target Amount]
from trx
left join [PBI].[SCSSaving].[YearTarget] [target]
on trx.[Saving Realization Year] = [target].[Saving Realization Year]
and trx.[Savings Channel] = [target].[Savings Channel]
;
GO
IF @@TRANCOUNT = 0 SET NOEXEC ON;  -- an earlier step failed: run nothing more
GO
-- Keep the change only if every part ran and every initiative's operating savings are the same as before.
IF (SELECT COUNT(*) FROM sys.views WHERE schema_id = SCHEMA_ID('SCSSaving') AND modify_date >= (SELECT started FROM #run)
        AND name IN ('vw_OperationalSavings', 'vw_OperationalSavings_Stages', 'vw_Median_Months_Raw', 'vw_MainSavings')) = 4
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
SELECT CASE WHEN done = 1 THEN 'Done: the four views have the new logic and savings are unchanged.' ELSE 'NOTHING CHANGED: a check or a statement failed. See the Messages tab.' END AS [Result] FROM #run;
GO
