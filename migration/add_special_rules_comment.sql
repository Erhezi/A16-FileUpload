/* =============================================================================
   SCSSaving.SpecialRules: Comment column  (database: PBI)

   Added 2026-12-02 for the Special Rules table on the Wave File page, which shows
   this table and lets the logins in FILEUPLOAD_SPECIAL_RULES_EDITORS change it.
   Nullable, so the rows already there are untouched. The vw_OperationalSavings
   views read only Initiative ID, Year and Rule Code, so they are unaffected.
   Safe to re-run.
   ============================================================================= */
USE PBI;
GO

IF COL_LENGTH('SCSSaving.SpecialRules', 'Comment') IS NULL
    ALTER TABLE SCSSaving.SpecialRules ADD [Comment] NVARCHAR(500) NULL;
GO
