/* =============================================================================
   SCSSaving.vw_RealizationPolicy  (database: PBI)

   Copy of the view in production on 2026-12-21, after the switch to the new logic.
   The month each initiative's savings start counting. The four views Power BI reads
   take it from here, so a policy change is made in this view only:
     SL5 Date before 2026-10-01     the month after SL5 (Next Month)
     SL5 Date 2026-10-01 or later   the SL5 month itself (Current Month)
     a SpecialRules row             the rule's month, the first month counted (Special)
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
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
