import os
from functools import wraps
from flask import flash, jsonify, redirect, request, url_for
from modules.auth.utils import get_current_user


def remove_uploaded_file_safely(folder, stored_filename):
    """Delete a file only if it exists directly within the designated upload folder."""
    if not folder or not stored_filename:
        return False
    safe_name = os.path.basename(stored_filename)
    if not safe_name:
        return False
    abs_folder = os.path.abspath(folder)
    candidate_path = os.path.abspath(os.path.join(abs_folder, safe_name))
    if not candidate_path.startswith(abs_folder + os.sep):
        return False
    if os.path.isfile(candidate_path):
        try:
            os.remove(candidate_path)
            return True
        except OSError:
            return False
    return False


def is_analysis_valid(user, active_target, analysis):
    """Check whether a saved SkillAnalysis matches the user's current skills, levels, and target role."""
    from modules.analysis.engine import is_stored_analysis_current
    if not user or not active_target or not analysis:
        return False
    if len(active_target.get_required_skills_list()) == 0:
        return False
    return is_stored_analysis_current(user, active_target, analysis)


def is_roadmap_valid(active_target, analysis, roadmap):
    """Check whether a saved LearningRoadmap matches the current valid analysis."""
    from skills_taxonomy import normalize_skill
    if not active_target or not analysis or not roadmap:
        return False
    if roadmap.job_description_id != active_target.id:
        return False
    if roadmap.target_role_title != active_target.role_title:
        return False

    details = analysis.get_match_details()
    if details and 'results' in details:
        current_items = {
            (normalize_skill(r['required_skill']), r['status'], r['coverage'])
            for r in details['results']
            if r.get('coverage', 0) < 100
        }
        stored_items = {
            (
                normalize_skill(str(item.get('skill_name', ''))),
                item.get('status', 'to learn'),
                item.get('coverage', 0),
            )
            for item in roadmap.get_roadmap_list()
            if item.get('skill_name')
        }
        return current_items == stored_items

    current_missing = {normalize_skill(s) for s in analysis.get_missing_skills_list()}
    stored_missing = {
        normalize_skill(str(item.get('skill_name', '')))
        for item in roadmap.get_roadmap_list()
        if item.get('skill_name')
    }
    return current_missing == stored_missing


def get_workflow_status(user):
    """Recalculate all 4 guided workflow step states directly from database records."""
    if not user:
        return None

    skills_count = len(user.profile.get_skills_list()) if user.profile else 0
    step1_done = skills_count >= 3
    step1_unlocked = True

    active_target = user.get_active_target()
    step2_saved = bool(active_target and len(active_target.get_required_skills_list()) > 0)
    step2_unlocked = step1_done
    step2_done = step2_saved

    latest_analysis = user.get_latest_analysis(active_target.id) if active_target else None
    step3_unlocked = step1_done and step2_saved
    step3_done = bool(step3_unlocked and is_analysis_valid(user, active_target, latest_analysis))

    latest_roadmap = user.get_latest_roadmap(active_target.id) if active_target else None
    step4_unlocked = step3_unlocked and step3_done
    all_matched = bool(
        step3_done
        and latest_analysis is not None
        and latest_analysis.missing_count == 0
        and latest_analysis.total_required_count > 0
    )
    step4_done = bool(
        step4_unlocked and (all_matched or is_roadmap_valid(active_target, latest_analysis, latest_roadmap))
    )

    if not step1_done:
        current_step = 1
    elif not step2_saved:
        current_step = 2
    elif not step3_done:
        current_step = 3
    else:
        current_step = 4

    return {
        'skills_count': skills_count,
        'step1_done': step1_done,
        'step1_unlocked': step1_unlocked,
        'step2_saved': step2_saved,
        'step2_done': step2_done,
        'step2_unlocked': step2_unlocked,
        'step3_done': step3_done,
        'step3_unlocked': step3_unlocked,
        'step4_done': step4_done,
        'step4_unlocked': step4_unlocked,
        'current_step': current_step,
    }


def _locked_redirect(message, target_url):
    """Return a JSON 403 for AJAX or flash + redirect for standard requests."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': False, 'error': message, 'redirect_url': target_url}), 403
    flash(message, 'warning')
    return redirect(target_url)


def require_step_unlocked(step_number):
    """Decorator enforcing backend workflow prerequisites for guided workflow routes."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_current_user()
            if not user:
                return redirect(url_for('auth.login', next=request.url))

            status = get_workflow_status(user)
            if step_number == 2 and not status['step2_unlocked']:
                return _locked_redirect(
                    'Please add at least 3 skills to your profile before choosing a target role.',
                    url_for('profile.index', section='skills'),
                )
            if step_number == 3 and not status['step3_unlocked']:
                if not status['step1_done']:
                    return _locked_redirect(
                        'Please add at least 3 skills to your profile first.',
                        url_for('profile.index', section='skills'),
                    )
                return _locked_redirect(
                    'Please select a target role with at least 1 required skill before viewing your Skill Match.',
                    url_for('career.index'),
                )
            if step_number == 4 and not status['step4_unlocked']:
                if not status['step1_done']:
                    return _locked_redirect(
                        'Please add at least 3 skills to your profile first.',
                        url_for('profile.index', section='skills'),
                    )
                if not status['step2_saved']:
                    return _locked_redirect(
                        'Please select a target role with at least 1 required skill first.',
                        url_for('career.index'),
                    )
                return _locked_redirect(
                    'Please check your Skill Match first to unlock your Learning Roadmap.',
                    url_for('analysis.index'),
                )
            return f(*args, **kwargs)
        return decorated_function
    return decorator
