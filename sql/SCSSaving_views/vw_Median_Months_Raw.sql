/* =============================================================================
   SCSSaving.vw_Median_Months_Raw  (database: PBI)

   Copy of the view in production on 2026-12-21, after the switch to the new logic.
   Needs vw_OperationalSavings_Stages.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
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
