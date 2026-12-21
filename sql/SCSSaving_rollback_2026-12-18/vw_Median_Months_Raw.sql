/* =============================================================================
   SCSSaving.vw_Median_Months_Raw  (database: PBI)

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
CREATE OR ALTER VIEW [SCSSaving].[vw_Median_Months_Raw] AS
select round([L4 to SL5 Days]/30.417, 2) [L4], 
round([SL4 to SL5 Days]/30.417, 2) [SL4], 
round([L3 to SL5 Days]/30.417, 2) [L3], 
round([SL3 to SL5 Days]/30.417, 2) [SL3], 
[Accountable Workstream], [Initiative ID]
from SCSSaving.vw_OperationalSavings_Stages
where [Realization Group] = 'Realization' 
and [Initiative ID] not in (642, 10448)
and [SL5 Date] between '2025-01-01' and '2025-12-31'
GO
