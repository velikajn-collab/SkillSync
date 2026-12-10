import os
import json
import copy
import logging
from datetime import datetime, timezone
from extensions import db
from models import LearningRoadmap, CareerRecommendation
from modules.analysis.engine import (
    get_or_compute_analysis,
    get_user_skill_levels,
)
from modules.profile.parser import load_career_roles
from skills_taxonomy import (
    calculate_skill_match,
    get_skill_category,
    get_skill_display_name,
    normalize_skill,
)

logger = logging.getLogger(__name__)

RESOURCES_DATA_PATH = os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', '..', 'data', 'learning_resources.json')

_learning_resources_cache = None

STAGE_METADATA = {
    1: {
        'title': 'Basics & Core Programming',
        'badge_class': 'badge-stage-foundation',
        'icon': 'bi-code-square',
        'description': 'Learn core programming syntax, fundamentals, and problem-solving logic.'
    },
    2: {
        'title': 'Frameworks & App Building',
        'badge_class': 'badge-stage-framework',
        'icon': 'bi-layers-half',
        'description': 'Build web apps, user interfaces, and backend services.'
    },
    3: {
        'title': 'Databases & Data',
        'badge_class': 'badge-stage-data',
        'icon': 'bi-database-fill',
        'description': 'Organize data, write queries, and connect databases to your apps.'
    },
    4: {
        'title': 'Cloud, Tools & Deployment',
        'badge_class': 'badge-stage-devops',
        'icon': 'bi-cloud-check-fill',
        'description': 'Package, deploy, and run your apps smoothly.'
    }
}

PRIORITY_ORDER = {
    'to learn': 1,           # 0% coverage first
    'needs improvement': 2,  # 60% direct match at lower level
    'partly covered': 3,     # 50% related foundation already present
}


def load_learning_resources():
    """
    Load curated and verified learning resources from data/learning_resources.json.
    Indexed by normalized canonical skill key for fast, alias-aware retrieval.
    """
    global _learning_resources_cache
    if _learning_resources_cache is not None:
        return _learning_resources_cache

    catalog = {}
    if os.path.exists(RESOURCES_DATA_PATH):
        try:
            with open(RESOURCES_DATA_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for item in data:
                    name = item.get('skill_name', '').strip()
                    if name:
                        canon = normalize_skill(name)
                        catalog[canon] = item
                        catalog[name.lower()] = item
        except Exception as e:
            logger.error(f"Error loading learning resources catalog: {e}")

    _learning_resources_cache = catalog
    return _learning_resources_cache


def get_skill_resource_entry(skill_name, target_role_title=None):
    """
    Retrieve curated, verified learning resource details for a specific skill.
    Normalizes skill name against central taxonomy.
    Provides safe, verified fallback data if the skill is not in curated resources.
    """
    canon_key = normalize_skill(skill_name)
    display_name = get_skill_display_name(skill_name)
    catalog = load_learning_resources()

    if canon_key in catalog:
        entry = copy.deepcopy(catalog[canon_key])
        entry['canonical_name'] = display_name
        return entry

    matched_cat = get_skill_category(canon_key)

    # Determine stage based on category
    stage = 2
    if any(k in matched_cat.lower() for k in ['language', 'core', 'fundamental', 'cs']):
        stage = 1
    elif any(k in matched_cat.lower() for k in ['database', 'data', 'sql', 'analytics']):
        stage = 3
    elif any(k in matched_cat.lower() for k in ['cloud', 'devops', 'tool', 'ai', 'learning']):
        stage = 4

    role_context = f" for your target role as a {target_role_title}" if target_role_title else ""

    return {
        'skill_name': display_name,
        'canonical_name': display_name,
        'category': matched_cat,
        'stage': stage,
        'difficulty': 'Beginner to Intermediate',
        'short_explanation': f"Master core concepts, best practices, and practical application of {display_name}{role_context}.",
        'topics': [
            f"Core Fundamentals, Architecture, and Concepts of {display_name}",
            "Environment Setup, Configuration, and Essential Tooling",
            "Implementation Patterns and Real-World Workflows",
            "Debugging, Testing, and Integration Best Practices"
        ],
        'resources': [
            {
                'title': 'MDN Web Docs - Technical References',
                'url': 'https://developer.mozilla.org/en-US/',
                'type': 'Documentation Portal',
                'description': f'Industry-standard web documentation and reference guides covering {display_name}.'
            },
            {
                'title': 'W3Schools Interactive Learning Web Portal',
                'url': 'https://www.w3schools.com/',
                'type': 'Interactive Tutorials',
                'description': 'Step-by-step developer tutorials and interactive live-code playgrounds.'
            }
        ]
    }


def _tailor_explanation(base_explanation, match_item):
    """
    Tailor the roadmap explanation so skills with existing foundation or lower proficiency
    build on what the user already knows instead of treating them as completely new.
    """
    status = match_item.get('status', 'to learn')
    skill_display = match_item.get('required_skill', '')
    user_skill = match_item.get('user_skill')
    user_level = match_item.get('user_level')
    req_level = match_item.get('required_level', 'Intermediate')

    if status == 'partly covered' and user_skill:
        return (
            f"You already know {user_skill} ({user_level}), giving you a helpful foundation. "
            f"Focus on {skill_display}-specific syntax, patterns, and workflows to bridge this gap."
        )
    if status == 'needs improvement':
        return (
            f"You already have {skill_display} at {user_level} level. "
            f"Build deeper practical experience to reach the {req_level} level required for this role."
        )
    return base_explanation


def get_or_generate_roadmap(user, force_regenerate=False):
    """
    Retrieve or compute a fresh personalized learning roadmap for the user's active career target.
    Prioritizes:
      1. Skills with 0% coverage ('to learn')
      2. Skills needing improvement ('needs improvement', 60%)
      3. Partially covered skills ('partly covered', 50%)
    """
    if not user:
        return None, None, 'no_target'

    analysis, active_target = get_or_compute_analysis(user)
    if not active_target:
        return None, None, 'no_target'

    if not analysis or analysis.total_required_count == 0:
        return None, active_target, 'no_required_skills'

    details = analysis.get_match_details()
    if details and 'results' in details:
        gap_items = [r for r in details['results'] if r.get('coverage', 0) < 100]
    else:
        gap_items = [
            {
                'required_skill': s,
                'required_level': 'Intermediate',
                'user_skill': None,
                'user_level': None,
                'coverage': 0,
                'status': 'to learn',
                'short_reason': 'Not yet on your profile',
            }
            for s in analysis.get_missing_skills_list()
        ]

    if not gap_items:
        return None, active_target, 'all_matched'

    existing_roadmap = LearningRoadmap.query.filter_by(
        user_id=user.id,
        job_description_id=active_target.id
    ).order_by(LearningRoadmap.updated_at.desc()).first()

    if existing_roadmap and not force_regenerate:
        stored_items = existing_roadmap.get_roadmap_list()
        stored_sig = [
            (normalize_skill(item.get('skill_name', '')), item.get('status', 'to learn'), item.get('coverage', 0))
            for item in stored_items
        ]
        # Build expected ordered signature to detect priority or status changes
        expected_entries = []
        for g in gap_items:
            entry = get_skill_resource_entry(g['required_skill'], target_role_title=active_target.role_title)
            expected_entries.append((
                PRIORITY_ORDER.get(g.get('status', 'to learn'), 1),
                entry.get('stage', 2),
                g['required_skill'].lower(),
                normalize_skill(g['required_skill']),
                g.get('status', 'to learn'),
                g.get('coverage', 0),
            ))
        expected_entries.sort(key=lambda x: (x[0], x[1], x[2]))
        expected_sig = [(x[3], x[4], x[5]) for x in expected_entries]

        if stored_sig == expected_sig and existing_roadmap.target_role_title == active_target.role_title:
            return existing_roadmap, active_target, 'active'

    # Build enriched entries with priority
    enriched_entries = []
    for g in gap_items:
        entry = get_skill_resource_entry(g['required_skill'], target_role_title=active_target.role_title)
        status = g.get('status', 'to learn')
        priority = PRIORITY_ORDER.get(status, 1)
        enriched_entries.append((priority, entry.get('stage', 2), entry.get('skill_name', '').lower(), entry, g))

    enriched_entries.sort(key=lambda x: (x[0], x[1], x[2]))

    structured_roadmap = []
    for idx, (priority, st_num, _, entry, match_item) in enumerate(enriched_entries, start=1):
        st_meta = STAGE_METADATA.get(st_num, STAGE_METADATA[2])
        status = match_item.get('status', 'to learn')
        coverage = match_item.get('coverage', 0)

        if status == 'partly covered':
            priority_label = 'Partly covered (build on foundation)'
        elif status == 'needs improvement':
            priority_label = 'Needs level improvement'
        else:
            priority_label = 'New skill to learn'

        item = {
            'step_number': idx,
            'skill_name': entry.get('skill_name'),
            'canonical_name': entry.get('canonical_name', entry.get('skill_name')),
            'category': entry.get('category', 'Technical Competency'),
            'stage_number': st_num,
            'stage_title': st_meta['title'],
            'stage_icon': st_meta['icon'],
            'stage_badge_class': st_meta['badge_class'],
            'difficulty': entry.get('difficulty', 'Beginner to Intermediate'),
            'status': status,
            'coverage': coverage,
            'priority': priority,
            'priority_label': priority_label,
            'short_reason': match_item.get('short_reason', ''),
            'user_skill': match_item.get('user_skill'),
            'user_level': match_item.get('user_level'),
            'required_level': match_item.get('required_level', 'Intermediate'),
            'short_explanation': _tailor_explanation(entry.get('short_explanation', ''), match_item),
            'topics': entry.get('topics', []),
            'resources': entry.get('resources', [])
        }
        structured_roadmap.append(item)

    if not existing_roadmap:
        roadmap_record = LearningRoadmap(
            user_id=user.id,
            job_description_id=active_target.id,
            target_role_title=active_target.role_title,
            target_company=active_target.company,
            total_skills_count=analysis.total_required_count,
            matched_skills_count=analysis.matched_count,
            missing_skills_count=len(structured_roadmap),
            roadmap_data=json.dumps(structured_roadmap)
        )
        db.session.add(roadmap_record)
    else:
        roadmap_record = existing_roadmap
        roadmap_record.target_role_title = active_target.role_title
        roadmap_record.target_company = active_target.company
        roadmap_record.total_skills_count = analysis.total_required_count
        roadmap_record.matched_skills_count = analysis.matched_count
        roadmap_record.missing_skills_count = len(structured_roadmap)
        roadmap_record.roadmap_data = json.dumps(structured_roadmap)
        roadmap_record.updated_at = datetime.now(timezone.utc)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Failed to persist learning roadmap: {e}")

    return roadmap_record, active_target, 'active'


def get_or_generate_career_recommendations(user, force_regenerate=False):
    """
    Compare user confirmed profile skills (and levels) against predefined career roles
    using the central calculate_skill_match engine.
    Ranks roles by suitability and updates stale database records automatically.
    """
    if not user:
        return [], 'empty_profile'

    user_skills = get_user_skill_levels(user)
    if not user_skills:
        return [], 'empty_profile'

    predefined_roles = load_career_roles()
    if not predefined_roles:
        return [], 'empty_profile'

    existing_recs = CareerRecommendation.query.filter_by(user_id=user.id).order_by(
        CareerRecommendation.match_percentage.desc(),
        CareerRecommendation.matched_count.desc()
    ).all()
    existing_by_role = {r.role_id: r for r in existing_recs}

    computed_records = []
    dirty = force_regenerate or len(existing_recs) != len(predefined_roles)

    for role in predefined_roles:
        role_id = role.get('id')
        role_title = role.get('title')
        required_skills = role.get('required_skills', [])

        if not required_skills:
            continue

        calc = calculate_skill_match(user_skills, required_skills)
        match_pct = float(calc['match_percentage'] or 0)
        matched = calc['matched_skills']
        needs_imp = [item['required_skill'] for item in calc['needs_improvement_skills']]
        to_learn = [item['required_skill'] for item in calc['to_learn_skills']]
        missing = sorted(needs_imp + to_learn)
        total_req = calc['total_required_count']

        matched_preview = ", ".join(matched[:3])
        partial_preview = ", ".join(needs_imp[:3])
        missing_preview = ", ".join((to_learn or needs_imp)[:3])

        if match_pct > 70.0:
            reason = (
                f"Almost ready: You already have {len(matched)} of {total_req} required skills "
                f"({match_pct:.0f}%), including {matched_preview}. "
                f"Learning {missing_preview if missing else 'a few final workflows'} will help you get ready for this role."
            )
        elif match_pct >= 40.0:
            if matched and needs_imp:
                reason = (
                    f"Getting there: You have {len(matched)} direct skill(s) ({matched_preview}) "
                    f"plus related/partial coverage in {partial_preview} ({match_pct:.0f}% match). "
                    f"Focus on {missing_preview} next to strengthen your fit."
                )
            elif matched:
                reason = (
                    f"Getting there: You already have {len(matched)} key skills ({match_pct:.0f}% match), "
                    f"such as {matched_preview}. Learning {missing_preview} next will strengthen your profile for this role."
                )
            else:
                reason = (
                    f"Getting there: Your existing skills give you partial coverage in {partial_preview} "
                    f"({match_pct:.0f}% match). Building {missing_preview} next will help you grow into this role."
                )
        elif match_pct > 0.0:
            base_skills = matched_preview or partial_preview
            reason = (
                f"Just getting started: Your skills give you a helpful base in {base_skills} "
                f"({match_pct:.0f}% match). Learning {missing_preview} next will help you move toward {role.get('category', 'this field')}."
            )
        else:
            reason = (
                f"New career path: You do not have the {total_req} skills listed for this role yet. "
                f"Starting with the basics in your roadmap will help you build up step by step."
            )

        rec_model = existing_by_role.get(role_id)
        if not rec_model:
            dirty = True
            rec_model = CareerRecommendation(
                user_id=user.id,
                role_id=role_id,
                role_title=role_title,
                category=role.get('category', 'Engineering'),
                level=role.get('level', 'Entry Level'),
                description=role.get('description', ''),
                match_percentage=match_pct,
                matched_count=len(matched),
                missing_count=len(missing),
                total_required_count=total_req,
                matched_skills=json.dumps(matched),
                missing_skills=json.dumps(missing),
                recommendation_reason=reason
            )
            db.session.add(rec_model)
        else:
            if (
                rec_model.match_percentage != match_pct
                or rec_model.get_matched_skills_list() != matched
                or rec_model.get_missing_skills_list() != missing
                or rec_model.recommendation_reason != reason
                or rec_model.role_title != role_title
            ):
                dirty = True
                rec_model.role_title = role_title
                rec_model.category = role.get('category', 'Engineering')
                rec_model.level = role.get('level', 'Entry Level')
                rec_model.description = role.get('description', '')
                rec_model.match_percentage = match_pct
                rec_model.matched_count = len(matched)
                rec_model.missing_count = len(missing)
                rec_model.total_required_count = total_req
                rec_model.matched_skills = json.dumps(matched)
                rec_model.missing_skills = json.dumps(missing)
                rec_model.recommendation_reason = reason
                rec_model.updated_at = datetime.now(timezone.utc)

        computed_records.append(rec_model)

    if dirty:
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to persist career recommendations: {e}")

    sorted_records = sorted(
        computed_records,
        key=lambda r: (r.match_percentage, r.matched_count),
        reverse=True
    )
    return sorted_records, 'active'
