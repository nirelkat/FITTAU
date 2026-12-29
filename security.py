"""FITTAU - login checks (decorators) and CSRF protection."""
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for

import db
import subscriptions
import clock


# ---------------------------------------------------------------------------
# Who is logged in?  The session keeps only the role and the id; everything else
# (approval, subscription, ...) is read from the database on every request.
# ---------------------------------------------------------------------------
def login_user(role, user_id, name):
    session.clear()
    session["role"] = role
    session["user_id"] = user_id
    session["name"] = name
    session["csrf_token"] = secrets.token_hex(16)


def logout_user():
    session.clear()


def trainee_required(view):
    """Only a logged-in trainee. Loads g.trainee and g.status for the view."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if session.get("role") != "trainee":
            flash("Please log in as a trainee.", "error")
            return redirect(url_for("login"))
        g.trainee, g.status = subscriptions.status_for(session["user_id"], clock.today())
        if g.trainee is None:
            logout_user()
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def active_required(view):
    """Trainee with an ACTIVE subscription (needed for everything about trainings)."""
    @wraps(view)
    @trainee_required
    def wrapper(*args, **kwargs):
        if not g.status["active"]:
            flash(inactive_reason(g.status), "error")
            return redirect(url_for("trainee_dashboard"))
        return view(*args, **kwargs)
    return wrapper


def inactive_reason(status):
    return {
        "pending": "Your registration is waiting for manager approval.",
        "no_declaration": "Please sign the health declaration to activate your subscription.",
        "expired": "Your subscription has ended - buy a new one to continue.",
        "none": "You have no subscription yet - buy one to see and book trainings.",
    }.get(status["state"], "You need an active subscription.")


def manager_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if session.get("role") != "manager":
            if session.get("role") == "trainee":
                abort(403)
            flash("Please log in as a manager.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# CSRF: every POST form carries the token of the session ({{ csrf_input() }})
# ---------------------------------------------------------------------------
def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf_token", "")):
            abort(400, "The form expired. Please go back, reload the page and try again.")
