from functools import wraps
import re
from flask import session, redirect, url_for, flash, request
from extensions import db
from models import User

def login_required(f):
    """
    Decorator to ensure route is only accessible by authenticated users.
    Redirects to login page if user is not in session.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('auth.login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

def get_current_user():
    """Retrieve current logged-in User model or None."""
    user_id = session.get('user_id')
    if user_id:
        return db.session.get(User, user_id)
    return None

EMAIL_REGEX = r'^[\w\.-]+@[\w\.-]+\.\w+$'


def validate_name_and_email(full_name, email):
    """Validate full name and email address using registration rules."""
    errors = []
    if not full_name or len(full_name.strip()) < 2:
        errors.append("Full name must be at least 2 characters long.")
    if not email or not re.match(EMAIL_REGEX, email.strip()):
        errors.append("Please provide a valid email address.")
    return errors


def validate_password_pair(password, confirm_password):
    """Validate password strength and confirmation using registration rules."""
    errors = []
    if not password or len(password) < 6:
        errors.append("Password must be at least 6 characters long.")
    if password != confirm_password:
        errors.append("Passwords do not match.")
    return errors


def validate_registration(full_name, email, password, confirm_password):
    """Validate user registration inputs."""
    return (
        validate_name_and_email(full_name, email)
        + validate_password_pair(password, confirm_password)
    )
