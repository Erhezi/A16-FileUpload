# File Upload

Internal Flask app where procurement users upload files that refresh database tables,
without sending them to the data team. Each kind of upload is a **module**. The first is the
**Wave File Refresh**, which loads the weekly Wave export into the PBI tables behind the SCS
Savings Power BI dashboard. It began as a page in the Savings Tracker and is now this app's
own code.

Every module shares one flow: sign-in → the module's page → upload → checks → an exact copy to
the archive folder → load into the target tables → activity log and ETL health. A module
supplies only what is its own (how to read and load its file, plus any extras such as Wave's
special rules), and its settings live in `modules.yaml`. See [Upload modules](#upload-modules).

## How it fits together

| Concern | Where | Notes |
| --- | --- | --- |
| Sign-in | IIS Windows Authentication | Same method as the Savings Tracker |
| Upload modules | `modules.yaml` | One block per module: file types, archive folder, target tables, ETL health names |
| Users and roles | `SCSFileIngestor.InternalUpload` (`Users`, `UserRoles`, `UserRoleAssignments`) | This app's own, separate from the tracker |
| Activity log | `SCSFileIngestor.InternalUpload.UserActivityLog` | This app's own data |
| Run history | `SCSFileIngestor.InternalUpload.ETLHealth` | Same columns as `MedlineReport.ETLHealth` |
| Wave load target | `PBI` (`SCSSaving` schema) | Production. There is no test copy |
| Special rules | `PBI.SCSSaving.SpecialRules` | Edited on the Wave File page by the logins in `special_rules_editors` (default `dli2`) |
| Archived exports | `\\montefiore.org\centralfiles\data\Procurement PMO\dli2\FileUpload\WaveExport` | This app's own folder since 2026-11-11. Earlier copies are in `...\SavingsTrackerV2\Wave_Exports` |

Only active people listed in `InternalUpload.Users` get in, and nobody is added
automatically. Anyone else sees a Request Access page, and the attempt goes in the activity log.
A role belongs to one module (`UserRoles.Module` is the module's key in `modules.yaml`), and a
person can hold roles in several modules, one `UserRoleAssignments` row each. The
`wave_refresh` module has Admin and User, and both can do everything in it today. The home page
(`/`) takes someone with one module straight to it, and lists the modules for someone with
several.

There is no user management page. To add someone, run:

```sql
INSERT INTO SCSFileIngestor.InternalUpload.Users (Username, FullName, Email)
VALUES ('jdoe', 'Jane Doe', 'jdoe@montefiore.org');

-- Once per module the person needs:
INSERT INTO SCSFileIngestor.InternalUpload.UserRoleAssignments (UserID, RoleID)
SELECT u.ID, r.ID
FROM SCSFileIngestor.InternalUpload.Users u
JOIN SCSFileIngestor.InternalUpload.UserRoles r ON r.Name = 'User' AND r.Module = 'wave_refresh'
WHERE u.Username = 'jdoe';
```

`Username` is the Windows login without the domain. Set `IsActive` to 0 to turn someone off
everywhere, or delete one `UserRoleAssignments` row to take away one module.

## What a refresh does

The **Wave File** page (`/wave-refresh`) offers **Check File Only**, which changes
nothing, and **Upload & Refresh**:

1. Validates the workbook: `initiative` tab, required columns, L0-L5 rows (submitted
   L1-L5 stages become `SL1`-`SL5`), unique whole-number IDs, staging column lengths,
   and a creation date that is not in the future, not older than
   `max_export_age_days` (10) and not older than the data already loaded.
2. Archives the exact upload to `archive_path` as
   `<upload time>_created_<native creation time>_<original name>`, both in Eastern time.
3. In one transaction on `PBI`: clears and reloads `SCSSaving.Initiatives_stg`, runs
   `SCSSaving.sp_MergeInitiativesFromStage`, and reads savings by channel from
   `SCSSaving.vw_MainSavings` before and after. Any failure rolls back. The
   `WaveL5.refresh` application lock keeps it from overlapping `refresh_wave.py`.
4. Records the attempt in the activity log and in `InternalUpload.ETLHealth`.
5. Estimates when Power BI will show the load, from the `power_bi` schedule.

The table, view and procedure names, the archive folder and the schedule are in the
`wave_refresh` block of `modules.yaml`. The code is in `app/modules/wave/`.

### Which date counts

Every date check uses the file's native creation time, read from inside the file. The
date in the filename is only a label and is never read, so renaming a file changes nothing.

| Export | Where the creation time comes from |
| --- | --- |
| Saved by Excel (`Weekly Full Export_*`) | The `dcterms:created` property |
| Wave's own download (`Full export ... - Wave - *`) | Its zip entry times, which Wave stamps in UTC. It has no `created` property |

A file with neither is refused. The date, in Eastern time, is also written as `loaded stamp`,
which the dashboard views report as `Last Update Date`.

`app/modules/wave/export.py` started as a copy of the Savings Tracker's module, but it is
now this app's own and does not need to match the tracker's copy. Its transformation still
follows the WaveL5 `fileprocess.ipynb`, where `native_created_at` is the source of the date
rule, because that notebook and this app load the same tables.

## Special rules

The Wave File page shows `PBI.SCSSaving.SpecialRules` beside the refresh history. A rule sets
the first month one initiative's savings count, `[Year]-[Rule Code]`, in place of the usual
start that `SCSSaving.vw_RealizationPolicy` gives: the month after the SL5 Date, or the SL5
month itself for SL5 Dates from 2026-10-01. Savings then count for 12 months from that month;
`Full` counts the whole of `[Year]`. Every view behind the dashboard takes its start month
from `vw_RealizationPolicy`, so a rule for any year applies. Rules are for one-off exceptions,
not for moving a whole month or quarter. Until 2026-12-21 the views counted from the month
*after* a rule's month.

**Rule Code** is a two-digit month (`01`-`12`) or `Full`; the page offers only those. The view
reads the code's last two characters as a month number, so any other value makes the
dashboard views fail or count the wrong months. `Initiative ID` is the table's primary
key, so an initiative has at most one rule. It can't be changed once the rule exists: to move
a rule to another initiative, delete it and add a new one.

Everyone with Wave access sees the table. Only the Windows logins in `special_rules_editors`
in `modules.yaml` (default `dli2`; on a server, `FILEUPLOAD_WAVE_SPECIAL_RULES_EDITORS`,
comma-separated) can add, change or delete a rule. Changes apply to the views at once and reach Power BI at its next scheduled
refresh. A rule must name an initiative that is in `SCSSaving.Initiatives`, since a rule for
any other ID changes nothing. Every attempt is logged with what changed (see below).

`Comment` (`NVARCHAR(500) NULL`) was added on 2026-12-02 by
`migration/add_special_rules_comment.sql`, which is safe to re-run. The page cannot read
the table on a database that does not have it. The table shows a comment icon instead of the
text; clicking it opens the full comment.

## Savings views

The dashboard reads views in `PBI.SCSSaving`. The app does not create or change them, but
`sql/` keeps their scripts:

| Folder | What it holds |
| --- | --- |
| `sql/SCSSaving_views/` | Every `SCSSaving` view as it is in production. Update the file whenever a view changes |
| `sql/SCSSaving_rollback_2026-12-18/` | The four views from before the 2026-12-21 switch, and a copy of `SpecialRules`. Put the 28 deleted rules back from it before running them |
| `sql/SCSSaving_cutover/` | The two scripts that made that switch, kept as a record |

How savings are spread, how to change that, and the to-dos for the start of 2027 are in
[wave saving.md](wave%20saving.md).

## Activity log

Each row in `InternalUpload.UserActivityLog` is one user action. `UploadType` is the
module's `upload_type` (`WAVE`), or `APP` for anything outside a module, such as the home page.

| ActivityType | Written when |
| --- | --- |
| `PAGE_VIEW` | A module's page is opened |
| `ACCESS_DENIED` | Someone without access reaches a page or API, or an upload fails the session token check |
| `FILE_VALIDATE` | A file goes through Check File Only, whether it passes or not |
| `FILE_REFRESH` | A load is attempted. `Status` is `success` only if the target was updated |
| `SPECIAL_RULE_ADD`, `SPECIAL_RULE_UPDATE`, `SPECIAL_RULE_DELETE` | An editor saves a special rule. `Message` holds the rule, or for a change only the fields that changed, before and after |

For uploads, `DetailJson` holds only the receipt fields the module names: `mode` and
`database_updated`, plus `realization_year` for Wave.
`FileSizeKB` is rounded up to a whole KB, as Windows Explorer shows it. A failed log write never changes what
the user sees, so a load that reached PBI still reports its real result; the failure goes
to `app.log` instead (see [Logs](#logs)). That also means **a missing log table does not stop the app**,
so create the table before deploying.

`SCSFileIngestor` has no test copy, so local runs write to the same table. Use
`Environment` to separate them:

```sql
SELECT TOP 50 StartedAt, Username, ActivityType, Status, FileName, [RowCount], Message
FROM SCSFileIngestor.InternalUpload.UserActivityLog
WHERE Environment = 'production'
ORDER BY StartedAt DESC;
```

## ETL health

Each **Upload & Refresh** attempt, in any module, adds one row to `InternalUpload.ETLHealth`,
which has the same columns as `MedlineReport.ETLHealth`. **Check File Only** adds none. The
names come from the module's `etl_health` and `target` blocks; for Wave:

| Column | Value |
| --- | --- |
| `ProcessName`, `ProcessID` | `Wave Refresh`, `WAVEREFRESH_W_DL` |
| `SourceFilePath` | The archived copy. Empty if the attempt stopped before archiving |
| `LastRunTime` | When the attempt started, in Eastern time |
| `TargetTableName`, `STGTableName` | `[PBI].[SCSSaving].[Initiatives]`, `[PBI].[SCSSaving].[Initiatives_stg]` |
| `TaskStatus` | `SUCCESS`, or `FAIL` for anything else, including a file the checks refused |
| `RowCount` | Rows loaded. 0 on `FAIL`, because a failed load rolls back |
| `PackagePath`, `LogFilePath` | `run.py` in the app folder, and `app.log` (see [Logs](#logs)) |
| `ProcessFrequency` | `Weekly` |
| `Error` | What the user was told. Empty on `SUCCESS` |
| `Duration` | Whole seconds |

As with the activity log, a failed write here never changes what the user sees. It goes to
`app.log` instead.

## Upload modules

### How the code is laid out

| Path | Holds |
| --- | --- |
| `modules.yaml` | One block per module. Its name is the module key, which `UserRoles.Module` uses |
| `app/core/module.py` | `UploadModule`, the base class: the hooks a module fills in and the settings it reads |
| `app/core/pipeline.py` | The upload flow every module shares, from file to receipt, logs and ETL health |
| `app/core/routes.py` | The page, `/status` and `/upload` every module gets, each behind a role in the module |
| `app/core/registry.py` | Builds the modules listed in `modules.yaml` when the app starts |
| `app/core/target_db.py`, `archive.py`, `power_bi.py`, `csrf.py` | Target connections and table name checks, the archive copy, the Power BI estimate, the session token |
| `app/modules/wave/` | The Wave module: `export.py` (workbook checks), `database.py` (the PBI load), `special_rules.py` and `routes.py` (special rules) |
| `app/templates/upload.html` | A page that works for any module. Wave has its own, `wave_refresh.html` |

Each module gets `/<url>` for its page and `/api/<url>/status` and `/api/<url>/upload` for its
API, on a blueprint named after its key. A module adds its own routes under `/api/<url>`, as
Wave does for special rules.

### What the shared flow does

1. **Sign-in and access.** The person needs a role in the module. A refusal is logged as `ACCESS_DENIED`.
2. **Session token.** Every upload and change carries the page's token.
3. **File type.** The extension must be in the module's `accept` list.
4. **`parse()`** (the module's): reads and checks the file without touching a database. Any
   problem raises `UploadError`, which the user sees with its details.
5. **Check File Only:** `compare()` (optional) takes a read-only look at the target. Nothing is loaded.
6. **Upload & Refresh:** the exact bytes are saved to `archive_path` and read back to check
   them; then `load()` (the module's) writes the target, all or nothing. A failed archive copy
   stops the load.
7. **Records.** The activity log and, for a load, ETL health. A failed write never changes the result.
8. **`after_upload()`** (optional): follow-up checks on the file, which can add to the result.
   A failure here only adds a warning.

### Adding an upload module

Say the new upload is the *XYZ refresh*:

1. **Code.** Create `app/modules/xyz/__init__.py` with a subclass of `UploadModule`. Write
   `parse()` to return a `ParsedUpload` (or a subclass carrying what you read) and `load()` to
   write the target in one transaction. Override `compare()`, `after_upload()`, `status()`,
   `page_context()`, `archive_name()` or `register_routes()` only if the module needs them.
   `tests/test_modules.py` has `XyzModule`, a complete module in about 25 lines.
2. **Settings.** Add a block to `modules.yaml`. Copy Wave's, then set `handler:
   app.modules.xyz:XyzModule`, a new `url`, `upload_type` and `env_prefix`, the `target` tables,
   `archive_path` and `etl_health` names. Use `template: upload.html` to start with the shared page.
3. **Roles.** Add the module's roles and give them to people:
   ```sql
   INSERT INTO SCSFileIngestor.InternalUpload.UserRoles (Name, Module) VALUES ('User', 'xyz_refresh');
   ```
   then a `UserRoleAssignments` row per person, as in the SQL near the top.
4. **Access.** Give the app pool account write access to the new `archive_path` and the rights
   the load needs on the target database.
5. **Tests.** Add tests for `parse()` and `load()`. The app checks every module's settings when
   it starts, so a typo in `modules.yaml` stops the app instead of an upload.

A module that needs more than `upload.html` shows can extend it (blocks `intro`,
`upload_note`, `panels`, `confirm_note` and `module_js`) or have its own page, as Wave does.

## Run locally

```powershell
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # FILEUPLOAD_ENVIRONMENT=development
.venv\Scripts\python run.py
```

Open <http://127.0.0.1:5016/fileupload/>. You are signed in as your Windows login, which must
be listed in `InternalUpload.Users` because local runs use the same table as the server. The
server only listens on this machine.

**Upload & Refresh is off in development** for every module, because the targets are
production. Check File Only works and is read-only. To load from a local run on purpose, set
the module's variable in `.env`, such as `FILEUPLOAD_WAVE_REFRESH_ENABLED=true`.

## Tests

```powershell
.venv\Scripts\python -m pytest tests
```

The tests use in-memory SQLite and never touch SQL Server.

## Deploy to IIS

The app gets its own IIS site on port 8070 of `ynbbstvwp03`, separate from PLM on 5080:
<http://ynbbstvwp03:8070/fileupload/>. The `/fileupload` prefix lives in the app's Python code,
the way `/plm` does in PLM, so the site's root is the app folder and `/` redirects to the prefix.

The app can sit in any folder. `D:\FileUpload\A16-FileUpload` is only the expected location.
`web.config` follows the folder IIS points at, except `scriptProcessor`, which IIS needs as a
fixed path. Step 3 fills that in.

The app's tables already exist in `SCSFileIngestor`. Run
`migration/create_internal_upload_schema.sql` there once more for the 2026-12-03 change, which
adds `UserRoleAssignments`, copies each user's role into it and drops `Users.RoleID`. On a new
database, run it first. It is safe to re-run.

1. Copy the app to the server. Do not copy `.venv`, `.env` or `logs`.
2. In that folder, create the virtual environment:
   `python -m venv .venv`, then `.venv\Scripts\pip install -r requirements.txt`.
   Use a Python installed for all users, because the app pool account has to run it.
3. In that folder, run `.venv\Scripts\python set_server_path.py`. It writes the real path into
   `web.config`, creates `logs`, and prints the path.
4. As an administrator, run `.venv\Scripts\wfastcgi-enable`. It must show the same paths as
   step 3, or IIS answers 500 with "The <handler> scriptProcessor could not be found in
   <fastCGI> application configuration".
5. Create `.env` containing only `FILEUPLOAD_SECRET_KEY`. The app refuses to start without it.
   Use a new key, not PLM's. `web.config` sets `FILEUPLOAD_ENVIRONMENT` and `FILEUPLOAD_URL_PREFIX`.
6. Create an app pool for this app with **No Managed Code**. Run it as a domain account in
   `DM_MONTYNT\APP_MMC_ProcurementServer_Users`. That group is `db_owner` on
   `SCSFileIngestor` and `PBI`, so no new grants are needed.
7. Give the pool account Read on the app folder and Modify on `logs`. Without Modify, every
   request answers 500. It also needs write access to the `app_logs` folder and to each
   module's `archive_path` on the shared drive (`WaveExport` for Wave), which
   `DM_MONTYNT\MonteFs_Data_Procurement PMO_Modify` has.
8. Create an IIS site with the app folder as its physical path, that pool, and an http binding
   on port 8070. Allow port 8070 through the server's firewall. If IIS answers 500.19 saying the
   `handlers` section is locked, run
   `%windir%\system32\inetsrv\appcmd unlock config -section:system.webServer/handlers`.
9. On the site, enable Windows Authentication and disable Anonymous Authentication. The Windows
   Authentication role service must be installed on the server. PLM does not use it, so it may
   not be.
10. Open <http://ynbbstvwp03:8070/fileupload/>, run **Check File Only** on a current export, and
    read the new `FILE_VALIDATE` row in the activity log. A 200 proves nothing here: a failed log
    write never changes the response. `app.log` in `app_logs` should show a `Started` line
    with `environment=production`.

To update the app later, copy the code without `web.config`, `.env`, `.venv` and `logs`, then
recycle this app's pool. If `web.config` does get replaced, run step 3 again.

A refresh takes about 6 seconds today, within the IIS FastCGI default `activityTimeout` of
30 seconds. Raise that timeout if the merge procedure grows much slower.

### Logs

| File | Holds |
| --- | --- |
| `app.log` | Errors and warnings the app handles itself, including failed activity log writes, plus a `Started` line for each process. On the server it is in `\\montefiore.org\centralfiles\data\Procurement PMO\dli2\FileUpload\app_logs`. Local runs use `logs\app.log` in the app folder |
| `logs\wfastcgi.log` | Failures before the app is running, such as a missing `FILEUPLOAD_SECRET_KEY`. Always in the app folder on the server |

Neither file rotates. If the share is unreachable when an IIS process starts, that process
runs without `app.log` until the pool recycles. Uploads are not affected. Set `FILEUPLOAD_LOG_FILE` in
`.env` to log somewhere else.

## Settings

Every setting is an environment variable starting with `FILEUPLOAD_`, such as
`FILEUPLOAD_DB_SERVER`. The prefix means a variable another app sets on the same server, such
as `DB_SERVER` or `SECRET_KEY`, never changes this app. Highest first, a value comes from:

1. `<appSettings>` in `web.config` on the server
2. Windows environment variables
3. `.env` in the app folder, which never replaces a value already set
4. The default in `app/config.py`

Each upload module's settings are in `modules.yaml`, and any single value there can be replaced
the same way, with `FILEUPLOAD_<env_prefix>_<path in capitals, joined by _>`: for example
`FILEUPLOAD_WAVE_ARCHIVE_PATH`, `FILEUPLOAD_WAVE_TARGET_SERVER` or
`FILEUPLOAD_WAVE_POWER_BI_LEAD_MINUTES`. A list takes comma-separated values. Blank connection
values in a module's `target` use the shared `FILEUPLOAD_DB_*` settings. Keep passwords out of
`modules.yaml`; set `FILEUPLOAD_<env_prefix>_TARGET_PASSWORD` instead.

Settings are read when a process starts. A `web.config` change restarts the app by itself. A
`.env` or `modules.yaml` change needs an app pool recycle, or a restart of `run.py` locally.
See `.env.example` for what is usually set, `app/config.py` and `modules.yaml` for everything else.
