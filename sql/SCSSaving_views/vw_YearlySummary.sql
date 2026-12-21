/* =============================================================================
   SCSSaving.vw_YearlySummary  (database: PBI)

   Copy of the view in production on 2026-12-18.
   Needs vw_MainSavings.
   SQL Server still stores this view's text under its old name, vw_YearTarget. The name
   is corrected here, because running the stored text would create a second view.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_YearlySummary] AS

select [Saving Realization Year], [Saving Entered Year],
[Savings Channel],
case when [Savings Channel] = 'Operating Savings' and [Saving Entered Year] = 2026 and [Saving Realization Year] = 2026 then 35000000.00
     when [Savings Channel] = 'Rebate Savings' and [Saving Entered Year] = 2026 then 25000000.00
	 when [Savings Channel] = 'Operating Savings' and [Saving Entered Year] = 2025 and [Saving Realization Year] = 2025 then 25000000.00
	 when [Savings Channel] = 'Rebate Savings' and [Saving Entered Year] = 2025 then 28000000.00
	 ELSE 0.00 END [Target Amount],
[Savings Amount], [update stamp]
from(
select [Saving Realization Year], [Saving Entered Year],
[Savings Channel],
SUM([Total Savings]) as [Savings Amount],
MAX([OPS Refresh Date]) as [update stamp]
from [PBI].[SCSSaving].vw_MainSavings
WHERE [Supplemental Staffing Filter] = 'Include' and [Savings Channel] in ('Operating Savings', 'Rebate Savings')
GROUP BY [Saving Realization Year], [Saving Entered Year], [Savings Channel]
)[x]
GO
