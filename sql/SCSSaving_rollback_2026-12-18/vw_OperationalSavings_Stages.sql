/* =============================================================================
   SCSSaving.vw_OperationalSavings_Stages  (database: PBI)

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
CREATE OR ALTER VIEW [SCSSaving].[vw_OperationalSavings_Stages] AS
with a as(
select i.[Initiative ID], i.[Accountable Workstream],
i.[Initiative Name], i.[Stage], i.[L5 Date], i.[SL5 Date],
i.[L4 Date], i.[SL4 Date], i.[L3 Date], i.[SL3 Date],
i.[Net Recurring Benefits Annualized], i.[Onetime Benefits Annualized],
i.[create stamp], i.[update stamp],
case when sp.[rule code] is null then left(try_convert(varchar(10), [SL5 Date]), 7)
     else concat(sp.[YEAR], '-', sp.[rule code]) end [SL5 Year Month],
left(try_convert(varchar(10), [SL4 Date]), 7) [SL4 Year Month],
left(try_convert(varchar(10), [L4 Date]), 7) [L4 Year Month],
left(try_convert(varchar(10), [SL3 Date]), 7) [SL3 Year Month],
left(try_convert(varchar(10), [L3 Date]), 7) [L3 Year Month],
coalesce(coalesce(coalesce([L4 Date], [SL4 Date]), [L3 Date]), [SL3 Date]) as [Latest Date Before SL5],
datediff(day, [L4 Date], [SL5 Date]) as [L4 to SL5 Days],
datediff(day, [SL4 Date], [SL5 Date]) as [SL4 to SL5 Days],
datediff(day, [L3 Date], [SL5 Date]) as [L3 to SL5 Days],
datediff(day, [SL3 Date], [SL5 Date]) as [SL3 to SL5 Days],
try_convert(int, month(getdatE())) as [Default Offset Months]
from [PBI].[SCSSaving].[Initiatives] [i]
left join (select * from [PBI].[SCSSaving].[SpecialRules]) [sp]
on i.[Initiative ID] = sp.[Initiative ID]
),
B as(
SELECT [Initiative ID], [Accountable Workstream],
[Initiative Name], [Stage], [L5 Date],
[SL5 Date], [L4 Date], [SL4 Date], [L3 Date], [SL3 Date],
case 
	when (left([SL5 Year Month], 4) = '2025' and [SL5 Year Month] <> '2025-FULL') then try_convert(int, right([SL5 Year Month], 2))
	when (left([SL5 Year Month], 4) = '2026' and [SL5 Year Month] <> '2026-FULL') then (12 - try_convert(int, right([SL5 Year Month], 2)))
	when [SL5 Year Month] = '2025-FULL' THEN 0
	when [SL5 Year Month] = '2026-FULL' THEN 12
	ELSE (12 - [Default Offset Months]) end [2026 Months],
case 
	when (left([SL5 Year Month], 4) = '2026' and [SL5 Year Month] <> '2026-FULL') then try_convert(int, right([SL5 Year Month], 2))
	when left([SL5 Year Month], 4) = '2025' then 0
	when [SL5 Year Month] in ('2025-FULL', '2026-FULL') THEN 0
	ELSE [Default Offset Months] end [2027 Months],
[Default Offset Months],
[Net Recurring Benefits Annualized],
[Onetime Benefits Annualized],
2026 as [Current Fiscal Year],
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
and [SL5 Date] between '2025-01-01' and '2025-12-31'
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
and [SL5 Date] between '2025-01-01' and '2025-12-31'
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
where (([SL5 Date] between '2025-01-01' and '2026-12-31') or ([SL5 Date] is null))
and Stage in ('L5', 'SL5', 'L4', 'SL4', 'L3', 'SL3')
GO
