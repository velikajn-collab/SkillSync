import os
from flask import current_app, flash, redirect, render_template, request, session, url_for
from extensions import db
from models import CareerRecommendation, JobDescription, LearningRoadmap, Resume, SkillAnalysis, User
from modules.auth.utils import (
    get_current_user,
    login_required,
    validate_name_and_email,
    validate_password_pair,
)
from modules.roadmap.engine import get_or_generate_career_recommendations
from modules.workflow import (
    get_workflow_status,
    is_analysis_valid,
    is_roadmap_valid,
    remove_uploaded_file_safely,
)
from . import dashboard_bp


@dashboard_bp.route('/')
@dashboard_bp.route('/dashboard')
@login_required
def index():
    user = get_current_user()

    profile = user.profile
    confirmed_skills = profile.get_skills_list() if profile else []
    skills_count = len(confirmed_skills)
    completion_pct = profile.completion_percentage() if profile else 0

    active_target = user.get_active_target() if user else None
    target_skills_count = len(active_target.get_required_skills_list()) if active_target else 0

    workflow_status = get_workflow_status(user)
    step1_done = workflow_status['step1_done']
    step2_saved = workflow_status['step2_saved']
    show_fresh_start_cta = bool(
        workflow_status
        and not workflow_status['step1_done']
        and workflow_status['skills_count'] == 0
    )

    analysis = None
    match_percentage = None
    roadmap_record = None
    roadmap_steps_preview = []
    roadmap_status = 'no_target'

    if active_target:
        if not step1_done:
            roadmap_status = 'profile_incomplete'
        elif target_skills_count == 0:
            roadmap_status = 'no_required_skills'
        else:
            latest_analysis = user.get_latest_analysis(active_target.id)
            if is_analysis_valid(user, active_target, latest_analysis):
                analysis = latest_analysis
                if analysis.match_percentage is not None:
                    match_percentage = analysis.match_percentage

                if analysis.missing_count == 0 and analysis.total_required_count > 0:
                    roadmap_status = 'all_matched'
                else:
                    latest_roadmap = user.get_latest_roadmap(active_target.id)
                    if is_roadmap_valid(active_target, analysis, latest_roadmap):
                        roadmap_record = latest_roadmap
                        roadmap_status = 'active'
                        all_steps = roadmap_record.get_roadmap_list()
                        roadmap_steps_preview = all_steps[:4]
                    else:
                        roadmap_status = 'needs_roadmap'
            else:
                roadmap_status = 'needs_analysis'
    elif skills_count > 0:
        roadmap_status = 'no_target'

    # Retrieve or generate career recommendations for the user (returns empty_profile if 0 skills)
    recommendations, recs_status = get_or_generate_career_recommendations(user)
    top_recommendations = recommendations[:3] if recommendations else []

    if match_percentage is not None:
        target_status_text = f"{int(match_percentage) if match_percentage.is_integer() else match_percentage}% Match"
    elif active_target:
        target_status_text = 'Target Selected'
    else:
        target_status_text = 'No Target Selected'

    system_overview = {
        'profile_status': f'{completion_pct}% Complete' if completion_pct > 0 else 'Pending Setup',
        'completion_pct': completion_pct,
        'target_role': user.target_role if user.target_role else 'Not Selected Yet',
        'target_skills_count': target_skills_count,
        'active_target': active_target,
        'extracted_skills_count': skills_count,
        'confirmed_skills': confirmed_skills,
        'analysis': analysis,
        'match_percentage': match_percentage,
        'target_status_text': target_status_text,
        'roadmap_record': roadmap_record,
        'roadmap_status': roadmap_status,
        'total_roadmap_steps': len(roadmap_record.get_roadmap_list()) if roadmap_record else 0,
        'total_recommendations': len(recommendations) if recommendations else 0
    }

    return render_template(
        'dashboard/index.html',
        user=user,
        profile=profile,
        overview=system_overview,
        active_target=active_target,
        analysis=analysis,
        roadmap_record=roadmap_record,
        roadmap_steps_preview=roadmap_steps_preview,
        roadmap_status=roadmap_status,
        top_recommendations=top_recommendations,
        recs_status=recs_status,
        show_fresh_start_cta=show_fresh_start_cta
    )


@dashboard_bp.route('/settings', methods=['GET'])
@login_required
def settings():
    """Settings and reset management page, separate from the main 4-step workflow."""
    user = get_current_user()
    return render_template(
        'dashboard/settings.html',
        user=user,
        profile=user.profile,
        active_target=user.get_active_target()
    )


@dashboard_bp.route('/settings/start-over', methods=['POST'])
@login_required
def start_over():
    """
    Reset the user's SkillSync journey: clear profile skills, extracted resume data,
    uploaded profile resumes, target roles, job descriptions, skill analyses, roadmaps,
    and career recommendations while keeping the user account and non-skill profile info.
    """
    user = get_current_user()
    resume_dir = current_app.config['UPLOAD_FOLDER']
    jd_dir = current_app.config.get(
        'JD_UPLOAD_FOLDER',
        os.path.join(current_app.root_path, 'uploads', 'job_descriptions')
    )

    resumes = Resume.query.filter_by(user_id=user.id).all()
    resume_files = [r.stored_filename for r in resumes if r.stored_filename]

    jds = JobDescription.query.filter_by(user_id=user.id).all()
    jd_files = [j.stored_filename for j in jds if j.stored_filename]

    try:
        if user.profile:
            user.profile.skills = '[]'
            user.profile.skill_proficiencies = '{}'

        user.target_role = None

        for resume in resumes:
            db.session.delete(resume)
        for jd in jds:
            db.session.delete(jd)

        SkillAnalysis.query.filter_by(user_id=user.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id).delete()
        CareerRecommendation.query.filter_by(user_id=user.id).delete()

        db.session.commit()

        for stored_name in resume_files:
            remove_uploaded_file_safely(resume_dir, stored_name)
        for stored_name in jd_files:
            remove_uploaded_file_safely(jd_dir, stored_name)

        session.pop('pending_review_resume_id', None)
        session.pop('pending_review_jd_id', None)

        flash('Your SkillSync journey has been reset. Start by building your profile.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not reset your journey: {str(e)}', 'danger')
        return redirect(url_for('dashboard.settings'))

    return redirect(url_for('profile.index'))


@dashboard_bp.route('/settings/account/update', methods=['POST'])
@login_required
def update_account():
    """Update the currently logged-in user's full name and email address."""
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    full_name = request.form.get('full_name', '').strip()
    email = request.form.get('email', '').strip().lower()

    errors = validate_name_and_email(full_name, email)
    if errors:
        for err in errors:
            flash(err, 'danger')
        return redirect(url_for('dashboard.settings'))

    existing = User.query.filter(User.email == email, User.id != user.id).first()
    if existing:
        flash('Another account already uses this email address. Please choose a different email.', 'danger')
        return redirect(url_for('dashboard.settings'))

    try:
        user.full_name = full_name
        user.email = email
        db.session.commit()
        session['user_name'] = user.full_name
        session['user_email'] = user.email
        flash('Account details updated successfully.', 'success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Could not update account details: {str(exc)}', 'danger')

    return redirect(url_for('dashboard.settings'))


@dashboard_bp.route('/settings/account/password', methods=['POST'])
@login_required
def change_password():
    """Update the currently logged-in user's password after verifying current password."""
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')

    if not current_password or not user.check_password(current_password):
        flash('Current password is incorrect.', 'danger')
        return redirect(url_for('dashboard.settings'))

    errors = validate_password_pair(new_password, confirm_password)
    if errors:
        for err in errors:
            flash(err, 'danger')
        return redirect(url_for('dashboard.settings'))

    try:
        user.set_password(new_password)
        db.session.commit()
        flash('Your password has been updated successfully.', 'success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Could not update password: {str(exc)}', 'danger')

    return redirect(url_for('dashboard.settings'))


@dashboard_bp.route('/settings/account/delete', methods=['POST'])
@login_required
def delete_account():
    """Permanently delete the logged-in user's account, related DB records, and uploaded files."""
    user = get_current_user()
    if not user:
        return redirect(url_for('auth.login'))

    password = request.form.get('password', '')
    if not password or not user.check_password(password):
        flash('Incorrect password. Your account was not deleted.', 'danger')
        return redirect(url_for('dashboard.settings'))

    resume_dir = current_app.config['UPLOAD_FOLDER']
    jd_dir = current_app.config.get(
        'JD_UPLOAD_FOLDER',
        os.path.join(current_app.root_path, 'uploads', 'job_descriptions'),
    )

    resumes = Resume.query.filter_by(user_id=user.id).all()
    resume_files = [r.stored_filename for r in resumes if r.stored_filename]

    jds = JobDescription.query.filter_by(user_id=user.id).all()
    jd_files = [j.stored_filename for j in jds if j.stored_filename]

    try:
        db.session.delete(user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash('Could not delete your account right now. Please try again.', 'danger')
        return redirect(url_for('dashboard.settings'))

    for stored_name in resume_files:
        remove_uploaded_file_safely(resume_dir, stored_name)
    for stored_name in jd_files:
        remove_uploaded_file_safely(jd_dir, stored_name)

    session.clear()
    flash('Your SkillSync account and all associated data have been permanently deleted.', 'info')
    return redirect(url_for('auth.login'))
