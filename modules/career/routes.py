import os
import time
import json
from flask import render_template, request, redirect, url_for, flash, current_app, send_from_directory, jsonify, session
from werkzeug.utils import secure_filename
from extensions import db
from models import User, JobDescription, SkillAnalysis, LearningRoadmap, CareerRecommendation
from modules.auth.utils import login_required, get_current_user
from modules.profile.parser import extract_text_from_file, extract_skills_from_text, load_skills_taxonomy, load_career_roles
from modules.workflow import require_step_unlocked, remove_uploaded_file_safely
from skills_taxonomy import normalize_skill
from . import career_bp

def allowed_jd_file(filename):
    """Validate allowed file extension for Job Descriptions."""
    allowed = current_app.config.get('ALLOWED_JD_EXTENSIONS', {'pdf', 'docx', 'txt'})
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed

@career_bp.route('', methods=['GET'])
@career_bp.route('/', methods=['GET'])
@login_required
@require_step_unlocked(2)
def index():
    """
    Unified Career Role Selection and Job Description Upload Hub.
    Displays active target, curated predefined roles, and custom JD upload options.
    """
    user = get_current_user()

    # Active target career role
    active_target = user.get_active_target()

    # All saved target career roles for this user
    all_targets = JobDescription.query.filter_by(user_id=user.id).order_by(JobDescription.created_at.desc()).all()

    # Curated predefined industry career roles
    predefined_roles = load_career_roles()
    categories = sorted(list(set(r.get('category', 'General') for r in predefined_roles)))

    # Taxonomy skills for autocomplete datalist
    taxonomy = load_skills_taxonomy()
    all_taxonomy_skills = sorted([item['canonical'] for item in taxonomy])

    # Check for pending review after JD paste or upload
    pending_jd = None
    pending_skills = []
    pending_jd_id = session.pop('pending_review_jd_id', None)

    if pending_jd_id:
        target_jd = db.session.get(JobDescription, pending_jd_id)
        if target_jd and target_jd.user_id == user.id:
            pending_jd = target_jd
            pending_skills = target_jd.get_required_skills_list()
    elif active_target and request.args.get('edit_skills') == '1':
        # User explicitly requested to edit skills of active target
        pending_jd = active_target
        pending_skills = active_target.get_required_skills_list()

    raw_tab = request.args.get('tab', 'predefined').strip().lower()
    if raw_tab in ('jd', 'job_description', 'paste', 'upload'):
        active_tab = 'jd'
    else:
        active_tab = 'predefined'

    max_upload_mb = max(1, int(current_app.config.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024) / (1024 * 1024)))

    return render_template(
        'career/index.html',
        user=user,
        active_target=active_target,
        all_targets=all_targets,
        predefined_roles=predefined_roles,
        categories=categories,
        pending_jd=pending_jd,
        pending_skills=pending_skills,
        taxonomy_skills=all_taxonomy_skills,
        active_tab=active_tab,
        max_upload_mb=max_upload_mb
    )


@career_bp.route('/select-predefined', methods=['POST'])
@login_required
@require_step_unlocked(2)
def select_predefined():
    """Select a curated predefined career role as the active target."""
    user = get_current_user()
    role_id = request.form.get('role_id', '').strip()

    predefined_roles = load_career_roles()
    selected_role = next((r for r in predefined_roles if r.get('id') == role_id), None)

    if not selected_role:
        flash('Selected career role could not be found. Please choose from the available roles.', 'danger')
        return redirect(url_for('career.index'))

    # Deactivate any previous active target for this user
    JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})

    # Create new active JobDescription record
    jd = JobDescription(
        user_id=user.id,
        role_title=selected_role['title'],
        company="Industry Standard Benchmark",
        source_type='predefined',
        raw_text=selected_role.get('description', ''),
        required_skills=json.dumps(selected_role.get('required_skills', [])),
        is_active=True
    )
    db.session.add(jd)

    # Sync User.target_role
    user.target_role = selected_role['title']

    try:
        db.session.commit()
        flash(
            f'Target career role set to "{selected_role["title"]}" with {len(selected_role.get("required_skills", []))} required skills!',
            'success'
        )
    except Exception as e:
        db.session.rollback()
        flash(f'Failed to set career role: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/jd/analyze', methods=['POST'])
@login_required
@require_step_unlocked(2)
def analyze_jd():
    """
    Unified Job Description submission handler for the combined Job Description tab.
    File input takes priority over pasted text; reuses existing upload_jd / paste_jd handlers.
    """
    uploaded_file = request.files.get('jd_file')
    has_file = bool(uploaded_file and uploaded_file.filename and uploaded_file.filename.strip())
    jd_text = request.form.get('jd_text', '').strip()
    has_text = bool(jd_text)

    if has_file:
        if has_text:
            flash('The uploaded file will be used instead of the pasted text.', 'info')
        return upload_jd()

    if has_text:
        return paste_jd()

    msg = 'Please paste a job description or upload a PDF, DOCX, or TXT file to analyze.'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': False, 'error': msg}), 400
    flash(msg, 'warning')
    return redirect(url_for('career.index', tab='jd'))


@career_bp.route('/jd/paste', methods=['POST'])
@login_required
@require_step_unlocked(2)
def paste_jd():
    """Extract required skills from pasted Job Description text."""
    user = get_current_user()
    role_title = request.form.get('role_title', '').strip()
    company = request.form.get('company', '').strip()
    jd_text = request.form.get('jd_text', '').strip()

    if not jd_text:
        flash('Please paste the job description text to analyze.', 'warning')
        return redirect(url_for('career.index'))

    # Infer role title if not provided
    if not role_title:
        first_line = jd_text.strip().splitlines()[0][:60].strip()
        role_title = first_line if len(first_line) > 3 else "Custom Target Role"

    # Extract required skills using maintainable boundary-aware matcher
    extracted_skills = extract_skills_from_text(jd_text)

    # Deactivate previous targets
    JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})

    jd = JobDescription(
        user_id=user.id,
        role_title=role_title,
        company=company if company else None,
        source_type='pasted_text',
        raw_text=jd_text,
        required_skills=json.dumps(extracted_skills),
        is_active=True
    )
    db.session.add(jd)
    user.target_role = role_title

    try:
        db.session.commit()
        session['pending_review_jd_id'] = jd.id
        flash(
            f'Job description for "{role_title}" processed! Found {len(extracted_skills)} matching skills for your review.',
            'success'
        )

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'jd_id': jd.id,
                'role_title': role_title,
                'skills': extracted_skills
            })
    except Exception as e:
        db.session.rollback()
        flash(f'Error processing job description: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/jd/upload', methods=['POST'])
@login_required
@require_step_unlocked(2)
def upload_jd():
    """Upload and parse a Job Description document (PDF, DOCX, or TXT)."""
    user = get_current_user()

    if 'jd_file' not in request.files:
        flash('No file selected. Please choose a PDF, DOCX, or TXT document.', 'warning')
        return redirect(url_for('career.index'))

    file = request.files['jd_file']
    if not file or file.filename == '':
        flash('No file chosen.', 'warning')
        return redirect(url_for('career.index'))

    if not allowed_jd_file(file.filename):
        flash('Unsupported file format. Please upload a PDF, DOCX, or TXT document.', 'danger')
        return redirect(url_for('career.index'))

    role_title = request.form.get('role_title', '').strip()
    company = request.form.get('company', '').strip()

    safe_original = secure_filename(file.filename) or "job_description.pdf"
    unique_filename = f"user_{user.id}_{int(time.time())}_{safe_original}"

    upload_dir = current_app.config.get('JD_UPLOAD_FOLDER', os.path.join(current_app.root_path, 'uploads', 'job_descriptions'))
    os.makedirs(upload_dir, exist_ok=True)
    destination_path = os.path.join(upload_dir, unique_filename)

    try:
        file.save(destination_path)
        file_size = os.path.getsize(destination_path)

        # Extract text from file
        extracted_text = extract_text_from_file(destination_path)
        if not extracted_text or len(extracted_text.strip()) < 10:
            flash('Document uploaded, but little or no text could be extracted. Please check the file.', 'warning')
            extracted_text = extracted_text or ""

        # Extract skills
        extracted_skills = extract_skills_from_text(extracted_text)

        # Default role title if left blank
        if not role_title:
            base_name = os.path.splitext(safe_original)[0].replace('_', ' ').replace('-', ' ').title()
            role_title = base_name if len(base_name) > 3 else "Target Job Role"

        # Deactivate previous targets
        JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})

        jd = JobDescription(
            user_id=user.id,
            role_title=role_title,
            company=company if company else None,
            source_type='uploaded_file',
            original_filename=file.filename,
            stored_filename=unique_filename,
            file_path=destination_path,
            file_size=file_size,
            raw_text=extracted_text,
            required_skills=json.dumps(extracted_skills),
            is_active=True
        )
        db.session.add(jd)
        user.target_role = role_title
        db.session.commit()

        session['pending_review_jd_id'] = jd.id
        flash(
            f'Job description "{file.filename}" uploaded successfully! Extracted {len(extracted_skills)} skills for your review.',
            'success'
        )

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'jd_id': jd.id,
                'role_title': role_title,
                'skills': extracted_skills
            })

    except Exception as e:
        db.session.rollback()
        if os.path.exists(destination_path):
            try:
                os.remove(destination_path)
            except OSError:
                pass
        flash(f'Error processing job description file: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/jd/sync-skills', methods=['POST'])
@login_required
@require_step_unlocked(2)
def sync_skills():
    """Save reviewed and finalized required skills for a Job Description."""
    user = get_current_user()
    jd_id = request.form.get('jd_id', type=int)

    if not jd_id:
        flash('Invalid target job reference.', 'danger')
        return redirect(url_for('career.index'))

    jd = db.session.get(JobDescription, jd_id)
    if not jd or jd.user_id != user.id:
        flash('Unauthorized action: Target role not found.', 'danger')
        return redirect(url_for('career.index'))

    previous_title = jd.role_title
    previous_skills = {normalize_skill(s) for s in jd.get_required_skills_list()}

    # Update role title or company if modified during review
    new_title = request.form.get('role_title', '').strip()
    if new_title:
        jd.role_title = new_title
        if jd.is_active:
            user.target_role = new_title

    new_company = request.form.get('company', '').strip()
    if new_company:
        jd.company = new_company

    # Parse approved skills
    approved_skills_raw = request.form.get('approved_skills', '[]')
    try:
        approved_skills = json.loads(approved_skills_raw)
        if not isinstance(approved_skills, list):
            approved_skills = [s.strip() for s in approved_skills_raw.split(',') if s.strip()]
    except Exception:
        approved_skills = [s.strip() for s in approved_skills_raw.split(',') if s.strip()]

    jd.set_required_skills_list(approved_skills)
    updated_skills = {normalize_skill(s) for s in jd.get_required_skills_list()}
    if previous_title != jd.role_title or previous_skills != updated_skills:
        SkillAnalysis.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()

    action = request.form.get('action', 'save').strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        flash(f'Failed to update required skills: {str(e)}', 'danger')
        return redirect(url_for('career.index'))

    saved_count = len(jd.get_required_skills_list())
    if action == 'save_and_continue':
        if saved_count == 0:
            flash('Please add at least 1 required skill before continuing to Step 3.', 'warning')
            return redirect(url_for('career.index', edit_skills=1))
        flash(
            f'Required skills for "{jd.role_title}" saved! Here is your Skill Match.',
            'success'
        )
        return redirect(url_for('analysis.index'))

    flash(
        f'Required skills for "{jd.role_title}" updated successfully! ({saved_count} skills saved)',
        'success'
    )
    return redirect(url_for('career.index'))


@career_bp.route('/jd/set-active/<int:jd_id>', methods=['POST'])
@login_required
@require_step_unlocked(2)
def set_active(jd_id):
    """Switch user's active career target among saved job descriptions."""
    user = get_current_user()
    target_jd = db.session.get(JobDescription, jd_id)

    if not target_jd or target_jd.user_id != user.id:
        flash('Target job description not found or unauthorized.', 'danger')
        return redirect(url_for('career.index'))

    # Deactivate others and activate this one
    JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})
    target_jd.is_active = True
    user.target_role = target_jd.role_title

    try:
        db.session.commit()
        flash(f'Active career target switched to "{target_jd.role_title}".', 'info')
    except Exception as e:
        db.session.rollback()
        flash(f'Failed to change active target: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/jd/download/<int:jd_id>', methods=['GET'])
@login_required
@require_step_unlocked(2)
def download_jd(jd_id):
    """Secure download of uploaded job description document with owner authorization."""
    user = get_current_user()
    jd = db.session.get(JobDescription, jd_id)

    if not jd or jd.user_id != user.id:
        flash('Unauthorized: You do not have permission to access this file.', 'danger')
        return redirect(url_for('career.index'))

    if not jd.stored_filename:
        flash('No physical file associated with this target description.', 'warning')
        return redirect(url_for('career.index'))

    upload_dir = current_app.config.get('JD_UPLOAD_FOLDER', os.path.join(current_app.root_path, 'uploads', 'job_descriptions'))
    file_path = os.path.join(upload_dir, jd.stored_filename)

    if not os.path.exists(file_path):
        flash('The requested file could not be found on the server.', 'warning')
        return redirect(url_for('career.index'))

    return send_from_directory(
        upload_dir,
        jd.stored_filename,
        as_attachment=True,
        download_name=jd.original_filename or f"{jd.role_title}.pdf"
    )


@career_bp.route('/jd/delete/<int:jd_id>', methods=['POST'])
@login_required
@require_step_unlocked(2)
def delete_jd(jd_id):
    """Delete a saved target career role / job description record."""
    user = get_current_user()
    jd = db.session.get(JobDescription, jd_id)

    if not jd or jd.user_id != user.id:
        flash('Unauthorized action.', 'danger')
        return redirect(url_for('career.index'))

    was_active = jd.is_active
    stored_name = jd.stored_filename
    upload_dir = current_app.config.get('JD_UPLOAD_FOLDER', os.path.join(current_app.root_path, 'uploads', 'job_descriptions'))

    try:
        SkillAnalysis.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()
        db.session.delete(jd)

        # If deleted role was active, pick the newest remaining target or clear target_role
        if was_active:
            remaining = JobDescription.query.filter(
                JobDescription.user_id == user.id,
                JobDescription.id != jd_id
            ).order_by(JobDescription.created_at.desc()).first()

            if remaining:
                remaining.is_active = True
                user.target_role = remaining.role_title
            else:
                user.target_role = None

        db.session.commit()
        remove_uploaded_file_safely(upload_dir, stored_name)
        flash('Target job description removed successfully.', 'info')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting job description: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/change-target-role', methods=['POST'])
@login_required
def change_target_role():
    """
    Clear the active target role, its associated job description, skill match analysis,
    roadmap, and recommendations while preserving profile, education, projects, experience,
    certificates, and skills.
    """
    user = get_current_user()
    active_target = user.get_active_target()
    upload_dir = current_app.config.get('JD_UPLOAD_FOLDER', os.path.join(current_app.root_path, 'uploads', 'job_descriptions'))
    stored_name = active_target.stored_filename if active_target else None

    try:
        if active_target:
            db.session.delete(active_target)
        JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})
        user.target_role = None

        SkillAnalysis.query.filter_by(user_id=user.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id).delete()
        CareerRecommendation.query.filter_by(user_id=user.id).delete()

        db.session.commit()
        remove_uploaded_file_safely(upload_dir, stored_name)
        session.pop('pending_review_jd_id', None)
        flash('Your target role has been cleared. Choose a new role to continue.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not clear your target role: {str(e)}', 'danger')

    return redirect(url_for('career.index'))


@career_bp.route('/jd/remove-file/<int:jd_id>', methods=['POST'])
@login_required
@require_step_unlocked(2)
def remove_jd_file(jd_id):
    """
    Remove an uploaded JD file and its extracted text/skills without affecting profile resumes.
    Deletes any associated analysis or roadmap so stale results never remain.
    """
    user = get_current_user()
    jd = db.session.get(JobDescription, jd_id)

    if not jd or jd.user_id != user.id:
        flash('Unauthorized action.', 'danger')
        return redirect(url_for('career.index', tab='upload'))

    was_active = jd.is_active
    stored_name = jd.stored_filename
    upload_dir = current_app.config.get('JD_UPLOAD_FOLDER', os.path.join(current_app.root_path, 'uploads', 'job_descriptions'))

    try:
        SkillAnalysis.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id, job_description_id=jd.id).delete()

        if was_active:
            user.target_role = None
            SkillAnalysis.query.filter_by(user_id=user.id).delete()
            LearningRoadmap.query.filter_by(user_id=user.id).delete()

        db.session.delete(jd)
        db.session.commit()
        remove_uploaded_file_safely(upload_dir, stored_name)
        session.pop('pending_review_jd_id', None)
        flash('Uploaded job description file removed. You can upload another file anytime.', 'info')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not remove job description file: {str(e)}', 'danger')

    return redirect(url_for('career.index', tab='upload'))
