import os
import time
import json
from flask import render_template, request, redirect, url_for, flash, current_app, send_from_directory, jsonify, session
from werkzeug.utils import secure_filename
from extensions import db
from models import User, UserProfile, Resume, SkillAnalysis, LearningRoadmap, CareerRecommendation
from modules.auth.utils import login_required, get_current_user
from modules.workflow import remove_uploaded_file_safely
from . import profile_bp
from .parser import extract_text_from_file, extract_skills_from_text, load_skills_taxonomy
from skills_taxonomy import normalize_skill

VALID_SECTIONS = ('basics', 'education', 'skills', 'projects')


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']


def _parse_skills_payload(raw_value):
    """Parse JSON list or comma-separated skill string into a list."""
    if not raw_value:
        return []
    try:
        parsed = json.loads(raw_value)
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass
    return [s.strip() for s in raw_value.split(',') if s.strip()]


def _normalize_structured_field(raw_value, allowed_keys):
    """Persist structured JSON list cleanly while preserving plain-text submissions."""
    if not raw_value:
        return ''
    trimmed = raw_value.strip()
    if not trimmed:
        return ''
    if trimmed.startswith('['):
        try:
            parsed = json.loads(trimmed)
            if isinstance(parsed, list):
                cleaned = []
                for entry in parsed:
                    if isinstance(entry, dict):
                        item = {k: str(entry.get(k, '') or '').strip() for k in allowed_keys}
                        if any(item.values()):
                            cleaned.append(item)
                return json.dumps(cleaned) if cleaned else ''
        except Exception:
            pass
    return trimmed


@profile_bp.route('', methods=['GET'])
@profile_bp.route('/', methods=['GET'])
@login_required
def index():
    user = get_current_user()

    # Ensure UserProfile exists
    profile = user.profile
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.session.add(profile)
        db.session.commit()

    # Active resume
    active_resume = Resume.query.filter_by(user_id=user.id).order_by(Resume.uploaded_at.desc()).first()

    # Check if there are pending extracted skills to review
    pending_skills = []
    pending_resume_id = session.pop('pending_review_resume_id', None)
    if pending_resume_id:
        target_resume = db.session.get(Resume, pending_resume_id)
        if target_resume and target_resume.user_id == user.id:
            pending_skills = target_resume.get_skills_list()
    elif active_resume:
        pending_skills = active_resume.get_skills_list()

    requested_section = request.args.get('section', '').strip().lower()
    if requested_section in VALID_SECTIONS:
        active_section = requested_section
    elif pending_resume_id:
        active_section = 'skills'
    else:
        active_section = 'basics'

    # Taxonomy skills for reference / autocomplete
    taxonomy = load_skills_taxonomy()
    all_taxonomy_skills = sorted([item['canonical'] for item in taxonomy])

    skills_with_proficiencies = profile.get_skills_with_proficiencies()
    projects_list = profile.get_projects_list()
    experience_list = profile.get_experience_list()
    certifications_list = profile.get_certifications_list()

    checklist = {
        'skills_added': len(skills_with_proficiencies) > 0,
        'skills_count': len(skills_with_proficiencies),
        'project_added': len(projects_list) > 0,
        'certificate_added': len(certifications_list) > 0,
    }

    max_upload_mb = max(1, int(current_app.config.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024) / (1024 * 1024)))

    return render_template(
        'profile/index.html',
        user=user,
        profile=profile,
        active_resume=active_resume,
        pending_skills=pending_skills,
        taxonomy_skills=all_taxonomy_skills,
        skills_with_proficiencies=skills_with_proficiencies,
        proficiency_levels=list(UserProfile.VALID_PROFICIENCIES),
        projects_list=projects_list,
        experience_list=experience_list,
        certifications_list=certifications_list,
        checklist=checklist,
        active_section=active_section,
        max_upload_mb=max_upload_mb
    )


@profile_bp.route('/save', methods=['POST'])
@login_required
def save():
    user = get_current_user()
    profile = user.profile
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.session.add(profile)

    # Basic info (full_name if submitted; email remains read-only account identifier)
    if 'full_name' in request.form:
        submitted_name = request.form.get('full_name', '').strip()
        if submitted_name:
            user.full_name = submitted_name
            session['user_name'] = submitted_name

    # Contact & Academic info
    profile.education_level = request.form.get('education_level', '').strip()
    profile.specialization = request.form.get('specialization', '').strip()
    profile.institution = request.form.get('institution', '').strip()
    profile.graduation_year = request.form.get('graduation_year', '').strip()
    profile.phone = request.form.get('phone', '').strip()

    # Skills input (JSON list or comma-separated) & optional proficiencies map
    previous_state = {
        normalize_skill(k): v
        for k, v in profile.get_skill_proficiencies().items()
        if normalize_skill(k)
    }
    skills_raw = request.form.get('skills', '').strip()
    profile.set_skills_list(_parse_skills_payload(skills_raw))

    proficiencies_raw = request.form.get('skill_proficiencies', '').strip()
    if proficiencies_raw:
        try:
            parsed_profs = json.loads(proficiencies_raw)
            if isinstance(parsed_profs, dict):
                profile.set_skill_proficiencies(parsed_profs)
        except Exception:
            pass

    updated_state = {
        normalize_skill(k): v
        for k, v in profile.get_skill_proficiencies().items()
        if normalize_skill(k)
    }

    if previous_state != updated_state:
        SkillAnalysis.query.filter_by(user_id=user.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id).delete()
        CareerRecommendation.query.filter_by(user_id=user.id).delete()

    # Projects, Experience, Certifications (supports both structured JSON and plain text)
    profile.projects = _normalize_structured_field(
        request.form.get('projects', ''),
        ('title', 'tech', 'description')
    )
    profile.experience = _normalize_structured_field(
        request.form.get('experience', ''),
        ('role', 'organization', 'duration', 'description')
    )
    profile.certifications = _normalize_structured_field(
        request.form.get('certifications', ''),
        ('name', 'issuer', 'year')
    )

    action = request.form.get('action', 'save').strip()
    active_section = request.form.get('active_section', '').strip().lower()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        flash(f'An error occurred while saving your profile: {str(e)}', 'danger')
        return redirect(url_for('profile.index'))

    if action == 'save_and_continue':
        skills_count = len(profile.get_skills_list())
        if skills_count < 3:
            flash(
                f'Profile saved! Please add at least 3 skills (currently {skills_count}) before continuing to Step 2.',
                'warning'
            )
            return redirect(url_for('profile.index', section='skills'))
        flash('Profile saved! Now choose your target role in Step 2.', 'success')
        return redirect(url_for('career.index'))

    flash('Profile details updated successfully!', 'success')
    if active_section in VALID_SECTIONS:
        return redirect(url_for('profile.index', section=active_section))
    return redirect(url_for('profile.index'))


@profile_bp.route('/resume/upload', methods=['POST'])
@login_required
def upload_resume():
    user = get_current_user()
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if 'resume_file' not in request.files:
        msg = 'No resume file selected. Please choose a PDF or DOCX file.'
        if is_ajax:
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'warning')
        return redirect(url_for('profile.index', section='skills'))

    file = request.files['resume_file']
    if not file or file.filename == '':
        msg = 'No file selected.'
        if is_ajax:
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'warning')
        return redirect(url_for('profile.index', section='skills'))

    if not allowed_file(file.filename):
        msg = 'Invalid file format. Only PDF and DOCX files are supported.'
        if is_ajax:
            return jsonify({'success': False, 'error': msg}), 400
        flash(msg, 'danger')
        return redirect(url_for('profile.index', section='skills'))

    # Secure filename with timestamp and user ID prefix
    safe_original = secure_filename(file.filename)
    if not safe_original:
        safe_original = "resume.pdf"

    unique_filename = f"user_{user.id}_{int(time.time())}_{safe_original}"
    upload_dir = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_dir, exist_ok=True)
    destination_path = os.path.join(upload_dir, unique_filename)

    try:
        file.save(destination_path)
        file_size = os.path.getsize(destination_path)

        # Extract text
        extracted_text = extract_text_from_file(destination_path)
        warning_msg = None
        if not extracted_text or len(extracted_text.strip()) < 10:
            warning_msg = 'Resume uploaded, but very little text could be read. Ensure your document contains selectable text.'
            extracted_text = extracted_text or ""

        # Extract skills using maintainable keyword/alias matching
        extracted_skills = extract_skills_from_text(extracted_text)

        # Save to database
        resume = Resume(
            user_id=user.id,
            original_filename=file.filename,
            stored_filename=unique_filename,
            file_path=destination_path,
            file_size=file_size,
            extracted_text=extracted_text,
            extracted_skills=json.dumps(extracted_skills)
        )
        db.session.add(resume)
        db.session.commit()

        if is_ajax:
            return jsonify({
                'success': True,
                'resume_id': resume.id,
                'filename': resume.original_filename,
                'file_size_formatted': resume.formatted_file_size(),
                'uploaded_at': resume.uploaded_at.strftime('%b %d, %Y'),
                'download_url': url_for('profile.download_resume', resume_id=resume.id),
                'delete_url': url_for('profile.delete_resume', resume_id=resume.id),
                'skills': extracted_skills,
                'warning': warning_msg,
                'message': f'Resume "{resume.original_filename}" uploaded! Found {len(extracted_skills)} matching skills for your review.'
            })

        if warning_msg:
            flash(warning_msg, 'warning')
        session['pending_review_resume_id'] = resume.id
        flash(
            f'Resume "{file.filename}" uploaded successfully! Found {len(extracted_skills)} matching skills for your review.',
            'success'
        )

    except Exception as e:
        db.session.rollback()
        if os.path.exists(destination_path):
            try:
                os.remove(destination_path)
            except OSError:
                pass

        if is_ajax:
            return jsonify({'success': False, 'error': str(e)}), 400
        flash(f'Error processing resume file: {str(e)}', 'danger')

    return redirect(url_for('profile.index', section='skills'))


@profile_bp.route('/skills/sync-extracted', methods=['POST'])
@login_required
def sync_extracted_skills():
    """
    Apply user-reviewed and approved skills into their UserProfile.
    """
    user = get_current_user()
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    profile = user.profile
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.session.add(profile)

    previous_state = {
        normalize_skill(k): v
        for k, v in profile.get_skill_proficiencies().items()
        if normalize_skill(k)
    }
    approved_skills = _parse_skills_payload(request.form.get('approved_skills', '[]'))
    mode = request.form.get('mode', 'merge').strip()

    if mode == 'replace':
        profile.set_skills_list(approved_skills)
        added_count = len(profile.get_skills_list())
    else:
        # Preserve existing manual skills (including unsaved UI list if supplied)
        if 'current_skills' in request.form:
            base_skills = _parse_skills_payload(request.form.get('current_skills', '[]'))
        else:
            base_skills = profile.get_skills_list()

        base_canon = {
            normalize_skill(s.get('name', '') if isinstance(s, dict) else str(s))
            for s in base_skills
            if normalize_skill(s.get('name', '') if isinstance(s, dict) else str(s))
        }
        new_unique = []
        seen_new = set()
        for s in approved_skills:
            if not isinstance(s, str):
                continue
            canon = normalize_skill(s)
            if canon and canon not in base_canon and canon not in seen_new:
                seen_new.add(canon)
                new_unique.append(s)
        added_count = len(new_unique)
        profile.set_skills_list(base_skills + approved_skills)

    proficiencies_raw = request.form.get('skill_proficiencies', '').strip()
    if proficiencies_raw:
        try:
            parsed_profs = json.loads(proficiencies_raw)
            if isinstance(parsed_profs, dict):
                profile.set_skill_proficiencies(parsed_profs)
        except Exception:
            pass

    updated_state = {
        normalize_skill(k): v
        for k, v in profile.get_skill_proficiencies().items()
        if normalize_skill(k)
    }
    if previous_state != updated_state:
        SkillAnalysis.query.filter_by(user_id=user.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id).delete()
        CareerRecommendation.query.filter_by(user_id=user.id).delete()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        if is_ajax:
            return jsonify({'success': False, 'error': f'Failed to update skills: {str(e)}'}), 500
        flash(f'Failed to update skills: {str(e)}', 'danger')
        return redirect(url_for('profile.index', section='skills'))

    total_skills = len(profile.get_skills_list())
    if is_ajax:
        if added_count > 0:
            msg = f'Added {added_count} new skill{"s" if added_count != 1 else ""} to your profile ({total_skills} total).'
        else:
            msg = 'All selected skills are already in your profile.'
        return jsonify({
            'success': True,
            'skills': profile.get_skills_list(),
            'skills_with_proficiencies': profile.get_skills_with_proficiencies(),
            'added_count': added_count,
            'total_count': total_skills,
            'message': msg
        })

    flash(f'Successfully updated your profile skills! ({total_skills} total skills)', 'success')
    return redirect(url_for('profile.index', section='skills'))


@profile_bp.route('/resume/download/<int:resume_id>', methods=['GET'])
@login_required
def download_resume(resume_id):
    """
    Secure download route preventing unauthorized access to uploaded files.
    Only the owner of the resume can view or download it.
    """
    user = get_current_user()
    resume = db.session.get(Resume, resume_id)

    if not resume or resume.user_id != user.id:
        flash('Unauthorized access: You do not have permission to access this file.', 'danger')
        return redirect(url_for('profile.index'))

    upload_dir = current_app.config['UPLOAD_FOLDER']
    file_path = os.path.join(upload_dir, resume.stored_filename)

    if not os.path.exists(file_path):
        flash('The requested file could not be found on the server.', 'warning')
        return redirect(url_for('profile.index'))

    return send_from_directory(
        upload_dir,
        resume.stored_filename,
        as_attachment=True,
        download_name=resume.original_filename
    )


@profile_bp.route('/resume/delete/<int:resume_id>', methods=['POST'])
@login_required
def delete_resume(resume_id):
    """
    Delete a resume file and its database record with owner verification.
    """
    user = get_current_user()
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    resume = db.session.get(Resume, resume_id)

    if not resume or resume.user_id != user.id:
        if is_ajax:
            return jsonify({'success': False, 'error': 'Unauthorized action.'}), 403
        flash('Unauthorized action.', 'danger')
        return redirect(url_for('profile.index'))

    upload_dir = current_app.config['UPLOAD_FOLDER']

    try:
        stored_name = resume.stored_filename
        db.session.delete(resume)
        db.session.commit()
        remove_uploaded_file_safely(upload_dir, stored_name)
        if is_ajax:
            return jsonify({'success': True, 'message': 'Resume removed successfully.'})
        flash('Resume removed successfully.', 'info')
    except Exception as e:
        db.session.rollback()
        if is_ajax:
            return jsonify({'success': False, 'error': f'Error deleting resume: {str(e)}'}), 500
        flash(f'Error deleting resume: {str(e)}', 'danger')

    return redirect(url_for('profile.index', section='skills'))


@profile_bp.route('/skills/clear', methods=['POST'])
@login_required
def clear_skills():
    """
    Clear all profile skills, extracted resume skill data, uploaded profile resumes,
    and invalidated analyses/roadmaps/recommendations while keeping target role and non-skill profile info.
    """
    user = get_current_user()
    upload_dir = current_app.config['UPLOAD_FOLDER']
    resumes = Resume.query.filter_by(user_id=user.id).all()
    resume_filenames = [r.stored_filename for r in resumes if r.stored_filename]

    try:
        if user.profile:
            user.profile.skills = '[]'
            user.profile.skill_proficiencies = '{}'

        for resume in resumes:
            db.session.delete(resume)

        SkillAnalysis.query.filter_by(user_id=user.id).delete()
        LearningRoadmap.query.filter_by(user_id=user.id).delete()
        CareerRecommendation.query.filter_by(user_id=user.id).delete()

        db.session.commit()

        for stored_name in resume_filenames:
            remove_uploaded_file_safely(upload_dir, stored_name)

        session.pop('pending_review_resume_id', None)
        flash('Your skills have been cleared. Add your skills to continue.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not clear your skills: {str(e)}', 'danger')

    return redirect(url_for('profile.index', section='skills'))
