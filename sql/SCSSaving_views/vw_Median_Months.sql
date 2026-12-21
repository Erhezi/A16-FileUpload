/* =============================================================================
   SCSSaving.vw_Median_Months  (database: PBI)

   Copy of the view in production on 2026-12-18.
   Needs vw_OperationalSavings_Stages.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_Median_Months] AS

select distinct 'All' as [Accountable Workstream],
round([Median SL3 to SL5 Days]/30.417, 2) [SL3 to SL5], round([Median L3 to SL5 Days]/30.417,2) [L3 to SL5],
round([Median SL4 to SL5 Days]/30.417, 2) [SL4 to SL5], round([Median L4 to SL5 Days]/30.417,2) [L4 to SL5]
from SCSSaving.vw_OperationalSavings_Stages
where [Realization Group] = 'Realization'

union all

select distinct [Accountable Workstream],
round([Median SL3 to SL5 Days by WS]/30.417,2), round([Median L3 to SL5 Days by WS]/30.417,2),
round([Median SL4 to SL5 Days by WS]/30.417,2), round([Median L4 to SL5 Days by WS]/30.417,2)
from SCSSaving.vw_OperationalSavings_Stages
where [Realization Group] = 'Realization'
GO
