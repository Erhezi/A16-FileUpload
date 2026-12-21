/* =============================================================================
   SCSSaving.vw_MainSavings  (database: PBI)

   Rollback copy, taken 2026-12-18: the logic before vw_RealizationPolicy, where savings
   start the month after the SL5 month unless SCSSaving.SpecialRules says otherwise.
   Running this puts this version back over the live view.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_MainSavings] AS
with base as(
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
2026 as [Saving Realization Year],
[SL5 Year Month] as [Year Month]
from [SCSSaving].vw_OperationalSavings

union all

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
IIF([Saving Entered Year] < 2026, 2026, [Saving Entered Year]),
2027 as [Saving Realization Year],
[SL5 Year Month] AS [Year Month]
from [SCSSaving].vw_OperationalSavings

union all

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

/*
union all 
-- dummy rebate 1
select 'Rebate Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'N.A.' as [Project Stage],
'Pending Review' AS [Rebate Status],
'2026-01-01' as [Start Date],
'Include' as [Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
2026 as [Saving Entered Year],
2026 as [Saving Realization Year],
'2026-Full' AS [Year Month]
*/

union all 
-- dummy rebate 2 (2025 Enter, 2026 Rel)
select 'Rebate Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'N.A.' as [Project Stage],
'' AS [Rebate Status],
'2025-01-01' as [Start Date],
'Include' as [Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
2025 as [Saving Entered Year],
2026 as [Saving Realization Year],
'2025-Full' AS [Year Month]

union all 
-- dummy rebate 3 (2024 Enter, 2025 Rel)
select 'Rebate Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'N.A.' as [Project Stage],
'' AS [Rebate Status],
'2024-07-01' as [Start Date],
'Include' as [Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
2024 as [Saving Entered Year],
2025 as [Saving Realization Year],
'2024-Full' AS [Year Month]

union all 
-- dummy rebate 4 (2026 Enter, 2027 Rel)
select 'Rebate Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'N.A.' as [Project Stage],
'' AS [Rebate Status],
'2026-01-01' as [Start Date],
'Include' as [Supplemental Staffing Filter],
'Rebate' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
2026 as [Saving Entered Year],
2027 as [Saving Realization Year],
'2026-Full' AS [Year Month]

/*
union all
-- dummy ops
select 'Operating Savings' as [Savings Channel],
'00000000' as ID,
'00000000' as [Wave ID],
'00000000 - NULL' as [Initiative Description],
'SL5' as [Project Stage],
'N.A.' AS [Rebate Status],
'2026-01-01' as [Start Date],
'Include' as [Supplemental Staffing Filter],
'SCM - Med / Surg Spend' as [Accountable Workstream],
0.0 as [Net Recurring Benefit],
0.0 as [Rebate Amount],
0.0 as [Total Savings],
2026 as [Saving Entered Year],
2026 as [Saving Realization Year],
'2026-Full' AS [Year Month]
*/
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
)

select trx.*, [Target Amount], [Total Target Amount]
from trx
left join [PBI].[SCSSaving].[YearTarget] [target]
on trx.[Saving Realization Year] = [target].[Saving Realization Year]
and trx.[Savings Channel] = [target].[Savings Channel]
;
GO
