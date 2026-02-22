"""
PeerTutor Swap App
-------------------
This module implements a minimal viable product (MVP) for a barter‑based
peer tutoring service. The application allows users to register with a
username and password, specify what skills they can teach and what skills
they want to learn, create offers to trade their teaching time for help
learning another skill and automatically matches complementary offers from
other users.  The goal is to demonstrate a simple end‑to‑end
implementation with a clean web interface and basic matching logic.

Key features:
  - User registration and login using hashed passwords.
  - Profile management with lists of offered and wanted skills.
  - Creation of barter offers specifying the skill offered, the skill
    desired and hours available.
  - Automatic matching of complementary offers from other users
    (skill_offered == other.skill_wanted and skill_wanted == other.skill_offered).
  - Storage of users, offers and matches in a local SQLite database.
  - Basic session management using Flask's session.

This file defines the Flask application, database helpers and routes for
rendering templates and handling form submissions.  It also exposes a
``match_offers`` function used in tests to verify that the matching
algorithm behaves correctly.
"""

from __future__ import annotations

import os
import json
import sqlite3  # Needed for IntegrityError in registration
from flask import Flask, g, render_template, request, redirect, url_for, session, flash

# Import data layer functions from model.  We alias some names for
# clarity and to prevent namespace pollution.  The model module does
# not depend on Flask so it can be tested independently.
from .model import (
    DATABASE as MODEL_DATABASE,
    init_db as model_init_db,
    create_user as model_create_user,
    authenticate_user as model_authenticate_user,
    insert_offer as model_insert_offer,
    match_offers as model_match_offers,
    get_user_by_id as model_get_user_by_id,
    get_offers_for_user as model_get_offers_for_user,
    get_matches_for_user as model_get_matches_for_user,
    accept_match as model_accept_match,
    decline_match as model_decline_match,
)

# Initialize the Flask application
app = Flask(__name__)

# Secret key for session management; in production this should be set via
# environment variables for security.
app.secret_key = os.environ.get("PEERTUTOR_SECRET", "dev_secret_key")

# Path to the SQLite database file
DATABASE = MODEL_DATABASE  # Reuse the path defined in model.py

# Register a custom Jinja filter to decode JSON strings into Python objects.
@app.template_filter('loads')
def json_loads_filter(value: str):
    """Parse a JSON string into a Python object for use in templates.

    This filter is used in templates to convert JSON stored in the database
    back into Python lists. If parsing fails, an empty list is returned.
    """
    try:
        return json.loads(value) if value else []
    except Exception:
        return []


def get_db():
    """Return a per‑request database connection.

    Although the model functions open a fresh connection each time, we
    maintain a connection on the Flask ``g`` object for cases where
    multiple queries need to share the same connection.  The connection
    uses the same database file as the model.
    """
    if 'db' not in g:
        import sqlite3  # Local import to avoid dependency in model tests
        conn = sqlite3.connect(DATABASE)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(exception) -> None:
    """Close the database connection stored on ``g`` at the end of the request."""
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db() -> None:
    """Initialize the database using the schema from the model."""
    # Simply delegate to the model's init_db function which reads schema.sql
    model_init_db()


def query_db(query: str, args: tuple = (), one: bool = False):
    """Execute a SQL query using the request's connection and return the results."""
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    if one:
        return rv[0] if rv else None
    return rv


def create_user(username: str, password: str, skills_offered, skills_wanted, contact: str):
    """Wrapper around the model function to create a user with contact information."""
    return model_create_user(username, password, skills_offered, skills_wanted, contact)


def authenticate_user(username: str, password: str):
    """Delegate authentication to the model layer."""
    return model_authenticate_user(username, password)


def insert_offer(user_id: int, skill_offered: str, skill_wanted: str, hours: int) -> int:
    return model_insert_offer(user_id, skill_offered, skill_wanted, hours)


def match_offers(new_offer_id: int):
    return model_match_offers(new_offer_id)


def get_user_by_id(user_id: int):
    return model_get_user_by_id(user_id)


def get_offers_for_user(user_id: int):
    return model_get_offers_for_user(user_id)


def get_matches_for_user(user_id: int):
    return model_get_matches_for_user(user_id)


def accept_match(match_id: int, user_id: int):
    """Proxy to model layer to record match acceptance.

    Returns the partner's contact information when the match is fully
    accepted.  Otherwise returns None.
    """
    return model_accept_match(match_id, user_id)


def decline_match(match_id: int, user_id: int) -> None:
    """Proxy to model layer to decline a pending match."""
    return model_decline_match(match_id, user_id)


# ---- Flask Routes ----

@app.route('/')
def index() -> str:
    """Home page: redirect to dashboard if logged in, otherwise show landing."""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register() -> str:
    """Handle user registration."""
    if request.method == 'POST':
        username = request.form['username'].strip().lower()
        password = request.form['password']
        skills_offered = [s.strip().lower() for s in request.form['skills_offered'].split(',') if s.strip()]
        skills_wanted = [s.strip().lower() for s in request.form['skills_wanted'].split(',') if s.strip()]
        contact = request.form.get('contact', '').strip()
        try:
            user_id = create_user(username, password, skills_offered, skills_wanted, contact)
            session['user_id'] = user_id
            session['username'] = username
            flash('Registration successful!', 'success')
            return redirect(url_for('dashboard'))
        except sqlite3.IntegrityError:
            flash('Username already exists. Please choose another.', 'error')
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login() -> str:
    """Handle user login."""
    if request.method == 'POST':
        username = request.form['username'].strip().lower()
        password = request.form['password']
        user_id = authenticate_user(username, password)
        if user_id is not None:
            session['user_id'] = user_id
            session['username'] = username
            flash('Logged in successfully.', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid username or password.', 'error')
    return render_template('login.html')


@app.route('/logout')
def logout() -> str:
    """Log the user out and redirect to home page."""
    session.pop('user_id', None)
    session.pop('username', None)
    flash('Logged out.', 'success')
    return redirect(url_for('index'))


@app.route('/dashboard')
def dashboard() -> str:
    """Display the dashboard for the logged‑in user."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user = get_user_by_id(session['user_id'])
    offers = get_offers_for_user(user['id'])
    matches = get_matches_for_user(user['id'])
    # Categorise matches into pending and confirmed lists
    pending_matches = []
    confirmed_matches = []
    for m in matches:
        # Determine if the logged‑in user is tutor1 or tutor2
        is_party1 = m['tutor1'] == user['username']
        accepted_by_me = m['accepted1'] == 1 if is_party1 else m['accepted2'] == 1
        accepted_by_partner = m['accepted2'] == 1 if is_party1 else m['accepted1'] == 1
        if accepted_by_me and accepted_by_partner:
            confirmed_matches.append(m)
        else:
            pending_matches.append(m)
    return render_template(
        'dashboard.html',
        user=user,
        offers=offers,
        pending_matches=pending_matches,
        confirmed_matches=confirmed_matches,
    )


@app.route('/offer/new', methods=['GET', 'POST'])
def create_offer_route() -> str:
    """Create a new barter offer."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    user = get_user_by_id(session['user_id'])
    skills_offered = json.loads(user['skills_offered']) if user else []
    skills_wanted = json.loads(user['skills_wanted']) if user else []
    if request.method == 'POST':
        skill_offered = request.form['skill_offered']
        skill_wanted = request.form['skill_wanted']
        hours = int(request.form['hours'])
        # Insert offer into DB
        new_offer_id = insert_offer(user['id'], skill_offered, skill_wanted, hours)
        # Attempt to match
        match = match_offers(new_offer_id)
        if match:
            flash('We found a match for your offer!', 'success')
        else:
            flash('Offer created. Waiting for a matching partner.', 'info')
        return redirect(url_for('dashboard'))
    return render_template('new_offer.html', skills_offered=skills_offered, skills_wanted=skills_wanted)


@app.route('/matches')
def view_matches() -> str:
    """View matches for the logged in user."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    matches = get_matches_for_user(session['user_id'])
    # Categorise matches for dedicated matches page similar to dashboard
    user = get_user_by_id(session['user_id'])
    pending_matches = []
    confirmed_matches = []
    for m in matches:
        is_party1 = m['tutor1'] == user['username']
        accepted_by_me = m['accepted1'] == 1 if is_party1 else m['accepted2'] == 1
        accepted_by_partner = m['accepted2'] == 1 if is_party1 else m['accepted1'] == 1
        if accepted_by_me and accepted_by_partner:
            confirmed_matches.append(m)
        else:
            pending_matches.append(m)
    return render_template('matches.html', pending_matches=pending_matches, confirmed_matches=confirmed_matches, user=user)


@app.route('/match/<int:match_id>/accept', methods=['POST'])
def accept_match_route(match_id: int) -> str:
    """Handle a user's acceptance of a pending match."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    partner_contact = accept_match(match_id, session['user_id'])
    if partner_contact:
        # Both parties have now accepted
        flash(f'Match confirmed! Partner contact: {partner_contact}', 'success')
    else:
        flash('You accepted the match. Waiting for your partner.', 'info')
    return redirect(url_for('dashboard'))


@app.route('/match/<int:match_id>/decline', methods=['POST'])
def decline_match_route(match_id: int) -> str:
    """Handle a user's decline of a pending match."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    decline_match(match_id, session['user_id'])
    flash('You declined the match.', 'info')
    return redirect(url_for('dashboard'))


if __name__ == '__main__':
    # When run directly, initialise the database if needed and start the app
    if not os.path.exists(DATABASE):
        with app.app_context():
            init_db()
    app.run(debug=True)