import json
import logging
from datetime import datetime, timezone
from extensions import db
from models import SkillAnalysis
from skills_taxonomy import (
    calculate_skill_match,
    get_score_label,
    get_skill_display_name,
    normalize_skill,
    normalize_skill_level,
)

logger = logging.getLogger(__name__)

ANALYSIS_SCHEMA_VERSION = 2


def get_confirmed_available_skills(user):
    """
    Extract ONLY user-confirmed and approved skills from UserProfile.
    Does NOT include unreviewed or raw extracted resume skills.
    Normalizes and deduplicates canonically.
    """
    if not user or not user.profile:
        return []

    raw_skills = user.profile.get_skills_list()
    normalized_skills = []
    seen = set()

    for skill in raw_skills:
        canon = normalize_skill(skill)
        display = get_skill_display_name(skill)
        if canon and display and canon not in seen:
            seen.add(canon)
            normalized_skills.append(display)

    return sorted(normalized_skills)


def get_user_skill_levels(user):
    """
    Extract user's confirmed profile skills together with their proficiency levels.
    Returns list of {'name': display_name, 'canonical': canon, 'proficiency': level_name}.
    """
    if not user or not user.profile:
        return []

    items = user.profile.get_skills_with_proficiencies()
    deduped = {}
    for entry in items:
        raw_name = entry.get('name', '')
        canon = normalize_skill(raw_name)
        display = get_skill_display_name(raw_name)
        if not canon or not display:
            continue
        level_name, level_num = normalize_skill_level(entry.get('proficiency'))
        existing = deduped.get(canon)
        if not existing or level_num > existing['level_num']:
            deduped[canon] = {
                'name': display,
                'canonical': canon,
                'proficiency': level_name,
                'level_num': level_num,
            }
    return sorted(deduped.values(), key=lambda x: x['name'].lower())


def get_user_skill_levels_map(user):
    """Return canonical_skill -> level_name dict for fast staleness comparison."""
    return {
        item['canonical']: item['proficiency']
        for item in get_user_skill_levels(user)
    }


def get_normalized_required_skills(job_description):
    """
    Extract required skills from the active JobDescription target.
    Normalizes and deduplicates canonically while preserving display order.
    """
    if not job_description:
        return []

    raw_skills = job_description.get_required_skills_list()
    normalized_skills = []
    seen = set()

    for skill in raw_skills:
        canon = normalize_skill(skill)
        display = get_skill_display_name(skill)
        if canon and display and canon not in seen:
            seen.add(canon)
            normalized_skills.append(display)

    return normalized_skills


def calculate_gap_and_score(available_skills, required_skills):
    """
    Compare available confirmed skills (with optional levels) against required target skills
    using the central taxonomy-based calculate_skill_match engine.
    """
    return calculate_skill_match(available_skills, required_skills)


def is_stored_analysis_current(user, active_target, analysis):
    """
    Verify that a persisted SkillAnalysis reflects the user's current skills,
    skill levels, target role, and taxonomy matching schema.
    """
    if not user or not active_target or not analysis:
        return False
    if analysis.job_description_id != active_target.id:
        return False
    if analysis.target_role_title != active_target.role_title:
        return False

    details = analysis.get_match_details()
    if not details or details.get('schema_version') != ANALYSIS_SCHEMA_VERSION:
        return False

    current_levels_map = get_user_skill_levels_map(user)
    stored_levels_map = details.get('user_skill_levels', {})
    if current_levels_map != stored_levels_map:
        return False

    current_required = [normalize_skill(s) for s in get_normalized_required_skills(active_target)]
    stored_required = [normalize_skill(s) for s in analysis.get_required_skills_list()]
    return set(current_required) == set(stored_required)


def get_or_compute_analysis(user, force_recalculate=False):
    """
    Retrieve current fresh SkillAnalysis for the user's active career target.
    If analysis does not exist, is stale (skills, skill levels, or target changed),
    or force_recalculate is True, recalculates and updates the database record automatically.
    Returns tuple of (SkillAnalysis or None, active_target or None).
    """
    active_target = user.get_active_target()
    if not active_target:
        return None, None

    current_user_skills = get_user_skill_levels(user)
    current_required = get_normalized_required_skills(active_target)

    # Retrieve existing analysis specifically for this user and this active target
    analysis = SkillAnalysis.query.filter_by(
        user_id=user.id,
        job_description_id=active_target.id
    ).order_by(SkillAnalysis.updated_at.desc()).first()

    if analysis and not force_recalculate and is_stored_analysis_current(user, active_target, analysis):
        return analysis, active_target

    # Recalculate using central matching engine
    calc = calculate_skill_match(current_user_skills, current_required)

    if not analysis:
        analysis = SkillAnalysis(
            user_id=user.id,
            job_description_id=active_target.id,
            target_role_title=active_target.role_title,
            target_company=active_target.company
        )
        db.session.add(analysis)
    else:
        analysis.target_role_title = active_target.role_title
        analysis.target_company = active_target.company
        analysis.updated_at = datetime.now(timezone.utc)

    details_payload = {
        'schema_version': ANALYSIS_SCHEMA_VERSION,
        'score_label': calc['score_label'],
        'have_count': calc['have_count'],
        'needs_improvement_count': calc['needs_improvement_count'],
        'to_learn_count': calc['to_learn_count'],
        'user_skill_levels': calc['user_skill_levels'],
        'results': calc['results'],
        'have_skills': calc['have_skills'],
        'needs_improvement_skills': calc['needs_improvement_skills'],
        'to_learn_skills': calc['to_learn_skills'],
    }

    analysis.match_percentage = float(calc['match_percentage']) if calc['match_percentage'] is not None else None
    analysis.total_required_count = calc['total_required_count']
    analysis.matched_count = calc['matched_count']
    analysis.missing_count = calc['missing_count']
    analysis.available_skills = json.dumps(calc['available_skills'])
    analysis.required_skills = json.dumps(calc['required_skills'])
    analysis.matched_skills = json.dumps(calc['matched_skills'])
    analysis.missing_skills = json.dumps(calc['missing_skills'])
    analysis.surplus_skills = json.dumps(calc['surplus_skills'])
    analysis.match_details = json.dumps(details_payload)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Failed to persist skill analysis: {e}")

    return analysis, active_target
