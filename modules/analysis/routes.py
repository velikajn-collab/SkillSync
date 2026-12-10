from flask import render_template, redirect, url_for, flash, request
from modules.auth.utils import login_required, get_current_user
from modules.workflow import require_step_unlocked
from . import analysis_bp
from .engine import get_or_compute_analysis

@analysis_bp.route('', methods=['GET'])
@analysis_bp.route('/', methods=['GET'])
@login_required
@require_step_unlocked(3)
def index():
    """
    Skill Gap Analysis and Match Score Dashboard.
    Displays match percentage, score label, and the three skill groups:
    Skills you have, Needs improvement, and Skills to learn.
    Automatically recalculates if profile skills, skill levels, or target skills have changed.
    """
    user = get_current_user()
    analysis, active_target = get_or_compute_analysis(user)

    have_skills = analysis.get_have_skills() if analysis else []
    needs_improvement_skills = analysis.get_needs_improvement_skills() if analysis else []
    to_learn_skills = analysis.get_to_learn_skills() if analysis else []
    score_label = analysis.get_score_label() if analysis else None

    return render_template(
        'analysis/index.html',
        user=user,
        active_target=active_target,
        analysis=analysis,
        have_skills=have_skills,
        needs_improvement_skills=needs_improvement_skills,
        to_learn_skills=to_learn_skills,
        score_label=score_label,
    )


@analysis_bp.route('/recalculate', methods=['POST'])
@login_required
@require_step_unlocked(3)
def recalculate():
    """
    Manually trigger full skill gap re-evaluation against the active target.
    Updates the database record and refreshes the score.
    """
    user = get_current_user()
    active_target = user.get_active_target()

    if not active_target:
        flash('Please select a target career role or upload a job description first.', 'warning')
        return redirect(url_for('career.index'))

    analysis, _ = get_or_compute_analysis(user, force_recalculate=True)
    flash(f'Your skill match for "{active_target.role_title}" was recalculated successfully!', 'success')
    return redirect(url_for('analysis.index'))
