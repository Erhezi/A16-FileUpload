/* =============================================================================
   SCSSaving.vw_OperationalSavings  (database: PBI)

   Copy of the view in production on 2026-12-21, after the switch to the new logic.
   Needs vw_RealizationPolicy.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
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
