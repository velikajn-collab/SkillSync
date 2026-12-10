import json
from flask import render_template, redirect, url_for, flash, request
from extensions import db
from models import JobDescription
from modules.auth.utils import login_required, get_current_user
from modules.profile.parser import load_career_roles
from modules.workflow import require_step_unlocked
from . import roadmap_bp
from .engine import (
    get_or_generate_roadmap,
    get_or_generate_career_recommendations,
    STAGE_METADATA
)

@roadmap_bp.route('', methods=['GET'])
@roadmap_bp.route('/', methods=['GET'])
@login_required
@require_step_unlocked(4)
def index():
    """
    Unified Hub for Personalized Learning Roadmap and Career Recommendations.
    Presents missing skills organized into logical learning steps with verified resources,
    and displays suitable career roles matched against confirmed profile skills.
    """
    user = get_current_user()

    # Active view tab: 'roadmap' or 'careers'
    active_view = request.args.get('view', 'roadmap').lower()
    if active_view not in ['roadmap', 'careers']:
        active_view = 'roadmap'

    # Retrieve or compute fresh roadmap
    roadmap_record, active_target, roadmap_status = get_or_generate_roadmap(user)

    # Organize roadmap steps into logical learning stages for timeline presentation
    roadmap_stages = {}
    total_roadmap_steps = 0
    if roadmap_record:
        items = roadmap_record.get_roadmap_list()
        total_roadmap_steps = len(items)
        for item in items:
            st_num = item.get('stage_number', 1)
            if st_num not in roadmap_stages:
                st_meta = STAGE_METADATA.get(st_num, STAGE_METADATA[1])
                roadmap_stages[st_num] = {
                    'stage_number': st_num,
                    'stage_title': item.get('stage_title', st_meta['title']),
                    'stage_icon': item.get('stage_icon', st_meta['icon']),
                    'stage_badge_class': item.get('stage_badge_class', st_meta['badge_class']),
                    'stage_description': st_meta['description'],
                    'skills': []
                }
            roadmap_stages[st_num]['skills'].append(item)

    # Retrieve or compute career recommendations
    recommendations, recs_status = get_or_generate_career_recommendations(user)

    # Sort stages ascending by stage number
    sorted_stages = [roadmap_stages[k] for k in sorted(roadmap_stages.keys())]

    return render_template(
        'roadmap/index.html',
        user=user,
        active_target=active_target,
        roadmap_record=roadmap_record,
        roadmap_stages=sorted_stages,
        total_roadmap_steps=total_roadmap_steps,
        roadmap_status=roadmap_status,
        recommendations=recommendations,
        recs_status=recs_status,
        active_view=active_view
    )


@roadmap_bp.route('/regenerate', methods=['POST'])
@login_required
@require_step_unlocked(4)
def regenerate():
    """Force re-computation of the personalized learning roadmap."""
    user = get_current_user()
    active_target = user.get_active_target()

    if not active_target:
        flash('Please select an active career target before generating a roadmap.', 'warning')
        return redirect(url_for('career.index'))

    roadmap_record, _, status = get_or_generate_roadmap(user, force_regenerate=True)

    if status == 'all_matched':
        flash('Congratulations! You already match 100% of required skills for your target role.', 'info')
    elif status == 'active':
        flash(f'Personalized learning roadmap for "{active_target.role_title}" updated successfully!', 'success')
    else:
        flash('Roadmap updated.', 'info')

    return redirect(url_for('roadmap.index', view='roadmap'))


@roadmap_bp.route('/refresh-recommendations', methods=['POST'])
@login_required
@require_step_unlocked(4)
def refresh_recommendations():
    """Force recalculation of career recommendations."""
    user = get_current_user()
    recs, status = get_or_generate_career_recommendations(user, force_regenerate=True)

    if status == 'empty_profile':
        flash('Please add skills to your profile or upload a resume to receive career recommendations.', 'warning')
    else:
        flash('Career recommendations refreshed successfully based on your skills!', 'success')

    return redirect(url_for('roadmap.index', view='careers'))


@roadmap_bp.route('/select-role/<role_id>', methods=['POST'])
@login_required
@require_step_unlocked(4)
def select_role(role_id):
    """
    Directly set a recommended career role as the active target,
    recalculating the skill gap analysis and generating a new roadmap.
    """
    user = get_current_user()
    predefined_roles = load_career_roles()
    selected_role = next((r for r in predefined_roles if r.get('id') == role_id), None)

    if not selected_role:
        flash('Selected career role could not be found.', 'danger')
        return redirect(url_for('roadmap.index', view='careers'))

    # Deactivate previous targets
    JobDescription.query.filter_by(user_id=user.id).update({'is_active': False})

    # Create new active target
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
    user.target_role = selected_role['title']

    try:
        db.session.commit()
        # Automatically generate new roadmap for the selected role
        get_or_generate_roadmap(user, force_regenerate=True)
        flash(
            f'Target career role switched to "{selected_role["title"]}"! Your personalized roadmap is ready.',
            'success'
        )
    except Exception as e:
        db.session.rollback()
        flash(f'Failed to set career target: {str(e)}', 'danger')

    return redirect(url_for('roadmap.index', view='roadmap'))
