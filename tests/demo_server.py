"""Run the site locally on a SQLite copy of the seed data (no MySQL needed) - for screenshots and demos only."""
import os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
import config, db, sqlite_shim
config.FAKE_NOW = os.environ.get("FITTAU_NOW", "2026-12-29 11:00:00")
path = os.path.join(tempfile.mkdtemp(), "demo.sqlite")
sqlite_shim.build_database(path, os.path.join(ROOT, "sql/table_creation.sql"), os.path.join(ROOT, "sql/data_insert.sql"))
db.connect = lambda: sqlite_shim.FakeConnection(path)
import app as app_module
app_module.app.run(port=int(os.environ.get("PORT", "5055")))
