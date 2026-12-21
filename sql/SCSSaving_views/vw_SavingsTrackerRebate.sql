/* =============================================================================
   SCSSaving.vw_SavingsTrackerRebate  (database: PBI)

   Copy of the view in production on 2026-12-18.
   ============================================================================= */
USE PBI;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO
CREATE OR ALTER VIEW [SCSSaving].[vw_SavingsTrackerRebate] AS

with rebate2 as (
select InitiativeID, 
concat(Initiative_Type, coalesce(wave_category_RB, '')) as Initiative_Type, -- in prep for up-coming category adaptation
Initiative_Desc, Wave_ID,
case when Wave_ID like '642%' or Wave_ID like '%10448%' or Initiative_Desc like '%contigency workforce management%' then 'Include'
     else 'Include' end [Supplemental Staffing Filter], -- include everything in rebate
transaction_date as createTime, Last_Refreshed as LastUpdateTime,
STATUS, IsDeleted, Cost_Savings_Type_CS, Rebates_Type_RB, Check_Number_RB, Vendor_Name,
Start_Date, End_Date,
Savings_Amount,
Last_Refreshed as DASHBOARD_UPDATE_TIME
from DB1.savingsTracker.VW_SAVINGS_TRACKER_REPORT_DAILY_DISTRIBUTION -- legacy [savingstracker].[dbo].[savings_daily_transactions_new], changed 2026-07-16
where Initiative_Type = 'Rebate'
and Start_Date >= '2025-01-01'
and STATUS = 'Approved' -- changed 2026-01-28 per Joe's request
)

select *
from rebate2;
GO
