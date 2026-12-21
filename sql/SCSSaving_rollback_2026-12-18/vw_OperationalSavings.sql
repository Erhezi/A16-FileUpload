/* =============================================================================
   SCSSaving.vw_OperationalSavings  (database: PBI)

   Rollback copy, taken 2026-12-18: the logic before vw_RealizationPolicy, where savings
   start the month after the SL5 month unless SCSSaving.SpecialRules says otherwise.
   Running this puts this version back over the live view.
   Reads every SpecialRules row, the 2026 ones included, so check the table against
   SpecialRules.csv in this folder before rolling back.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_OperationalSavings] AS
with a as(
select i.*, 
case when sp.[rule code] is null then left(try_convert(varchar(10), [SL5 Date]), 7)
     else concat(sp.[YEAR], '-', sp.[rule code]) end [SL5 Year Month]
from [PBI].[SCSSaving].[Initiatives] [i]
left join (select * from [PBI].[SCSSaving].[SpecialRules]) [sp]
on i.[Initiative ID] = sp.[Initiative ID]
),
B as(
SELECT [Initiative ID], [Accountable Workstream],
[Initiative Name], [Weekly Status], [Stage], [L5 Date],
[SL5 Date], [L4 Date], [Net Recurring Benefits Annualized],
[Onetime Benefits Annualized],
2026 as [Current Fiscal Year],
[SL5 Year Month],
case 
	when (left([SL5 Year Month], 4) = '2025' and [SL5 Year Month] <> '2025-FULL') then try_convert(int, right([SL5 Year Month], 2))
	when (left([SL5 Year Month], 4) = '2026' and [SL5 Year Month] <> '2026-FULL') then (12 - try_convert(int, right([SL5 Year Month], 2)))
	when [SL5 Year Month] = '2025-FULL' THEN 0
	when [SL5 Year Month] = '2026-FULL' THEN 12
	ELSE 0 end [2026 Months],
case 
	when (left([SL5 Year Month], 4) = '2026' and [SL5 Year Month] <> '2026-FULL') then try_convert(int, right([SL5 Year Month], 2))
	ELSE 0 end [2027 Months],
(select try_convert(date, (max([loaded stamp]))) from [PBI].[SCSSaving].[Initiatives_stg]) as [Last Update Date]
FROM a
),
C as (
select B.*,
case when left([SL5 Year Month], 4) = [Current Fiscal Year] then ([Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00) + [Onetime Benefits Annualized]
     else [Net Recurring Benefits Annualized] * [2026 Months]*1.0 /12.00 end as [2026 Realized Saving],
[Net Recurring Benefits Annualized] * [2027 Months]*1.0 /12.00 as [2027 Pending Saving],
CASE
    WHEN YEAR([SL5 DATE]) <= [Current Fiscal Year] then YEAR([SL5 DATE])
	else 'Out of Scope' end [Saving Entered Year],
case when b.[Initiative ID] in (642, 10448) then 'Exclude' else 'Include' end [Supplemental Staffing Filter]
from B
where [SL5 Date] BETWEEN '2025-01-01' AND '2026-12-31'
)

SELECT  [Initiative ID], [Accountable Workstream], [Initiative Name], Stage,
[Supplemental Staffing Filter], [SL5 Date] as [Initiative Tracking Start Date],
[SL5 Year Month], [Saving Entered Year], [2026 Months], [2027 Months],
[2026 Realized Saving], [2027 Pending Saving],
dateadd(day, -7, [Last Update Date]) as [Previous Refresh Date],
[Last Update Date] as [Current Refresh Date]
FROM C
GO
