import os
from flask import Flask, render_template, redirect, url_for, session, request, jsonify, flash
from sqlalchemy import inspect, text
from werkzeug.exceptions import RequestEntityTooLarge
from config import Config
from extensions import db
from models import User, UserProfile, Resume, JobDescription, SkillAnalysis, LearningRoadmap, CareerRecommendation
from modules.auth import auth_bp
from modules.auth.csrf import generate_csrf_token, validate_csrf_request
from modules.dashboard import dashboard_bp
from modules.profile import profile_bp
from modules.career import career_bp
from modules.analysis import analysis_bp
from modules.roadmap import roadmap_bp
from modules.workflow import get_workflow_status


def _ensure_profile_schema(app_logger=None):
    """Safely add missing columns to existing SQLite databases without losing data."""
    try:
        inspector = inspect(db.engine)
        table_names = set(inspector.get_table_names())

        if 'user_profiles' in table_names:
            existing_cols = {col['name'] for col in inspector.get_columns('user_profiles')}
            if 'skill_proficiencies' not in existing_cols:
                db.session.execute(text("ALTER TABLE user_profiles ADD COLUMN skill_proficiencies TEXT DEFAULT '{}'"))
                db.session.commit()

        if 'skill_analyses' in table_names:
            analysis_cols = {col['name'] for col in inspector.get_columns('skill_analyses')}
            if 'match_details' not in analysis_cols:
                db.session.execute(text("ALTER TABLE skill_analyses ADD COLUMN match_details TEXT"))
                db.session.commit()
    except Exception as exc:
        db.session.rollback()
        if app_logger:
            app_logger.warning(f"Skipped schema migration check: {exc}")

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Ensure instance and upload directories exist
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config.get('JD_UPLOAD_FOLDER', os.path.join(app.root_path, 'uploads', 'job_descriptions')), exist_ok=True)

    # Initialize extensions
    db.init_app(app)

    # Register Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(career_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(roadmap_bp)

    # CSRF protection for state-changing requests
    app.jinja_env.globals['csrf_token'] = generate_csrf_token

    @app.before_request
    def csrf_protect():
        return validate_csrf_request()

    # Global context processor to make current user info & 4-step status available across templates
    @app.context_processor
    def inject_user():
        current_user = None
        workflow_status = None
        if 'user_id' in session:
            current_user = db.session.get(User, session['user_id'])
            if current_user:
                workflow_status = get_workflow_status(current_user)
        return dict(current_user=current_user, workflow_status=workflow_status)

    # Error handlers
    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template('errors/500.html'), 500

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(e):
        max_mb = max(1, int(app.config.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024) / (1024 * 1024)))
        msg = f'File is too large. Maximum allowed size is {max_mb} MB.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': msg}), 413
        flash(msg, 'danger')
        return redirect(request.referrer or url_for('profile.index'))

    # Create tables automatically on startup and apply safe column migrations
    with app.app_context():
        db.create_all()
        _ensure_profile_schema(app.logger)

    return app

app = create_app()

if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)
