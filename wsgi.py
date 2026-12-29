"""Entry point for a PaaS (e.g. PythonAnywhere: point the WSGI file at `from wsgi import app as application`)."""
from app import app as application   # noqa: F401
