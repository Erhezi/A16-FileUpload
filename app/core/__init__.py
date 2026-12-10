"""
The upload framework every module shares.

  module.py     UploadModule, the base class a module subclasses, and UploadError
  pipeline.py   the upload flow: check, archive, load, then the activity log and ETL health
  routes.py     the page, /status and /upload that every module gets
  registry.py   builds the modules listed in modules.yaml when the app starts
  target_db.py  connections to a module's target database, and table name checks
  archive.py    keeps an exact copy of each file loaded
  power_bi.py   when a load should show in Power BI
  csrf.py       the per-session token every change carries

A module (app/modules/<name>/) supplies only what is its own: how to read and check the
file, how to load it, and any extra pages or routes it needs.
"""
