import hmac
import secrets
from flask import current_app, jsonify, request, session


def generate_csrf_token():
    """Generate and persist a per-session CSRF token."""
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['_csrf_token'] = token
    return token


def validate_csrf_request():
    """Validate CSRF token on state-changing HTTP requests when enabled."""
    if not current_app.config.get('WTF_CSRF_ENABLED', True):
        return None

    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None

    session_token = session.get('_csrf_token')
    submitted_token = (
        request.form.get('csrf_token')
        or request.headers.get('X-CSRFToken')
        or request.headers.get('X-CSRF-Token')
    )

    if not session_token or not submitted_token or not hmac.compare_digest(str(session_token), str(submitted_token)):
        msg = 'Invalid or missing CSRF token. Please refresh the page and try again.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': msg}), 400
        return msg, 400

    return None
