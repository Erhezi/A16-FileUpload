/* =============================================================================
   SCSSaving.vw_MainSavings  (database: PBI)

   Copy of the view in production on 2026-12-21, after the switch to the new logic.
   Needs vw_OperationalSavings and vw_SavingsTrackerRebate.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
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

-- dummy rebate - for PBI visual when there is no rebate available yet for current year (say on 2027 beginning no rebate entered yet)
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
-- dummy rebate - for PBI visual when there is no rebate realized coming from previous year (say on 2027 user click on 2026, it should be 0)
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
YEAR(GETDATE()) + 1 as [Saving Entered Year],
YEAR(GETDATE()) + 1 as [Saving Realization Year],
concat(year(getdate()), '-Full') AS [Year Month]
WHERE NOT EXISTS (
	SELECT 1 
	FROM [SCSSaving].vw_SavingsTrackerRebate
	WHERE YEAR([Start_Date]) = YEAR(GETDATE()) + 1
	)


union all
-- dummy ops -- when we have no operating savings for current year entered current year (say on 2027 beginning we don't have anything from 2027)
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


union all
-- dummy ops -- when we have no operating savings for next year entered current year (say on 2027 beginning we don't have anything bleeding to 2028)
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
YEAR(GETDATE()) + 1 as [Saving Realization Year],
concat(year(getdate()), '-Full') AS [Year Month]
WHERE NOT EXISTS (
	SELECT 1 
	FROM [SCSSaving].vw_OperationalSavings
	WHERE [Saving Entered Year] = YEAR(GETDATE())
	and [SL5 Year Month] > concat(convert(varchar(4), Year(getdate())), '-01')
	)

union all
-- dummy ops -- when we have no operating savings in next year from next year (say on 2026 we look at if 2027 had anything coming from 2027)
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
YEAR(GETDATE()) + 1 as [Saving Entered Year],
YEAR(GETDATE()) + 1 as [Saving Realization Year],
concat(year(getdate()), '-Full') AS [Year Month]
WHERE NOT EXISTS (
	SELECT 1 
	FROM [SCSSaving].vw_OperationalSavings
	WHERE [Saving Entered Year] = YEAR(GETDATE()) + 1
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
