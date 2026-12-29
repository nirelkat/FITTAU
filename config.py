"""FITTAU - application settings and business constants.

Connection details come from environment variables so the same code runs on a
laptop and on a PaaS (PythonAnywhere, Azure, ...).  Business rules from the
project guidelines are kept here as named constants, never as "magic numbers"
inside the code.
"""
import os

# ---------------------------------------------------------------------------
# Flask / database
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")

DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_USER = os.environ.get("DB_USER", "root")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
DB_NAME = os.environ.get("DB_NAME", "fittau")

# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------
TIMEZONE = "Asia/Jerusalem"        # the studio's clock (servers are often UTC)
# For demos and tests only: pretend it is this moment, e.g. "2027-01-05 10:30"
FAKE_NOW = os.environ.get("FITTAU_NOW")

# ---------------------------------------------------------------------------
# Business rules (see the project guidelines)
# ---------------------------------------------------------------------------
TRAINING_MINUTES = 60              # one uniform duration for every training (our assumption)
REGULAR_CAPACITY = 20              # max participants in a regular training
REGISTRATION_WINDOW_DAYS = 14      # a trainee may register for the next 14 days
MAX_REGULAR_PER_WEEK = 3           # active regular registrations per Sunday-Saturday week
FREE_SPECIAL_PER_MONTH = 2         # free special registrations per calendar month

STUDIO_NAME = "FITTAU"
