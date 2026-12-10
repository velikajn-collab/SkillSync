import json
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db
from skills_taxonomy import (
    get_score_label,
    get_skill_display_name,
    normalize_skill,
)

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    target_role = db.Column(db.String(100), nullable=True)  # Ready for Phase 3 role selection
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    # Relationships for Phase 2, Phase 3, Phase 4, & Phase 5
    profile = db.relationship('UserProfile', back_populates='user', uselist=False, cascade='all, delete-orphan')
    resumes = db.relationship('Resume', back_populates='user', cascade='all, delete-orphan', order_by='Resume.uploaded_at.desc()')
    job_descriptions = db.relationship('JobDescription', back_populates='user', cascade='all, delete-orphan', order_by='JobDescription.created_at.desc()')
    analyses = db.relationship('SkillAnalysis', back_populates='user', cascade='all, delete-orphan', order_by='SkillAnalysis.updated_at.desc()')
    roadmaps = db.relationship('LearningRoadmap', back_populates='user', cascade='all, delete-orphan', order_by='LearningRoadmap.updated_at.desc()')
    career_recommendations = db.relationship('CareerRecommendation', back_populates='user', cascade='all, delete-orphan', order_by='CareerRecommendation.match_percentage.desc()')

    def set_password(self, password):
        """Hash and store password."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verify hashed password."""
        return check_password_hash(self.password_hash, password)

    def get_initials(self):
        """Return 1 or 2 letter uppercase initials for user avatar."""
        if not self.full_name:
            return "U"
        parts = self.full_name.strip().split()
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[1][0]}".upper()
        return parts[0][:2].upper()

    def get_active_target(self):
        """Return the user's active target role / job description, or None."""
        for jd in self.job_descriptions:
            if jd.is_active:
                return jd
        return None

    def get_latest_analysis(self, target_id=None):
        """Return the latest SkillAnalysis for this user, optionally filtered by target ID."""
        for a in self.analyses:
            if target_id is None or a.job_description_id == target_id:
                return a
        return None

    def get_latest_roadmap(self, target_id=None):
        """Return the latest LearningRoadmap for this user, optionally filtered by target ID."""
        for r in self.roadmaps:
            if target_id is None or r.job_description_id == target_id:
                return r
        return None

    def __repr__(self):
        return f"<User {self.email}>"


class UserProfile(db.Model):
    __tablename__ = 'user_profiles'

    VALID_PROFICIENCIES = ('Beginner', 'Intermediate', 'Advanced')
    DEFAULT_PROFICIENCY = 'Intermediate'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)

    # Education & Academic Details
    education_level = db.Column(db.String(100), nullable=True)   # e.g., BCA, B.Tech, MCA, BSc CS
    specialization = db.Column(db.String(150), nullable=True)    # e.g., Computer Applications, Software Eng.
    institution = db.Column(db.String(200), nullable=True)       # e.g., College or University Name
    graduation_year = db.Column(db.String(10), nullable=True)    # e.g., 2026
    phone = db.Column(db.String(20), nullable=True)

    # Core Profile Content (Stored as JSON / Structured Text)
    skills = db.Column(db.Text, nullable=True, default='[]')
    skill_proficiencies = db.Column(db.Text, nullable=True, default='{}')
    certifications = db.Column(db.Text, nullable=True)
    projects = db.Column(db.Text, nullable=True)
    experience = db.Column(db.Text, nullable=True)

    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', back_populates='profile')

    @classmethod
    def normalize_proficiency(cls, level):
        """Normalize a proficiency label to Beginner, Intermediate, or Advanced."""
        if isinstance(level, str):
            cleaned = level.strip().capitalize()
            if cleaned in cls.VALID_PROFICIENCIES:
                return cleaned
        return cls.DEFAULT_PROFICIENCY

    def get_skills_list(self):
        """Return list of skill strings."""
        if not self.skills:
            return []
        try:
            parsed = json.loads(self.skills)
            if isinstance(parsed, list):
                result = []
                for s in parsed:
                    if isinstance(s, str) and s.strip():
                        result.append(s.strip())
                    elif isinstance(s, dict) and isinstance(s.get('name'), str) and s.get('name').strip():
                        result.append(s.get('name').strip())
                return result
        except Exception:
            pass
        # Fallback to comma-separated
        return [s.strip() for s in self.skills.split(',') if s.strip()]

    def set_skills_list(self, skill_list):
        """Normalize, deduplicate, and store skills as a JSON list while preserving proficiencies."""
        existing_profs = self._raw_proficiency_map()
        cleaned = []
        seen = set()
        next_profs = {}

        for item in skill_list:
            if isinstance(item, dict):
                raw_name = item.get('name', '')
                explicit_level = item.get('proficiency')
            else:
                raw_name = item
                explicit_level = None

            if not isinstance(raw_name, str):
                continue
            canon_key = normalize_skill(raw_name)
            display_name = get_skill_display_name(raw_name)
            if canon_key and display_name and canon_key not in seen:
                seen.add(canon_key)
                cleaned.append(display_name)
                if explicit_level:
                    next_profs[display_name] = self.normalize_proficiency(explicit_level)
                elif canon_key in existing_profs:
                    next_profs[display_name] = existing_profs[canon_key]
                else:
                    next_profs[display_name] = self.DEFAULT_PROFICIENCY

        self.skills = json.dumps(cleaned)
        self.skill_proficiencies = json.dumps(next_profs)

    def _raw_proficiency_map(self):
        """Return canonical normalized skill -> proficiency map from stored JSON."""
        if not self.skill_proficiencies:
            return {}
        try:
            parsed = json.loads(self.skill_proficiencies)
            if isinstance(parsed, dict):
                mapped = {}
                for k, v in parsed.items():
                    canon = normalize_skill(str(k))
                    if canon:
                        mapped[canon] = self.normalize_proficiency(v)
                return mapped
        except Exception:
            pass
        return {}

    def get_skill_proficiencies(self):
        """Return dict mapping each saved skill name to its proficiency level."""
        raw_map = self._raw_proficiency_map()
        result = {}
        for skill in self.get_skills_list():
            canon = normalize_skill(skill)
            result[skill] = raw_map.get(canon, self.DEFAULT_PROFICIENCY)
        return result

    def set_skill_proficiencies(self, prof_map):
        """Update stored proficiencies for the user's current skills."""
        if not isinstance(prof_map, dict):
            return
        canon_input = {}
        for k, v in prof_map.items():
            canon = normalize_skill(str(k))
            if canon:
                canon_input[canon] = self.normalize_proficiency(v)
        existing_map = self._raw_proficiency_map()
        updated = {}
        for skill in self.get_skills_list():
            canon = normalize_skill(skill)
            if canon in canon_input:
                updated[skill] = canon_input[canon]
            elif canon in existing_map:
                updated[skill] = existing_map[canon]
            else:
                updated[skill] = self.DEFAULT_PROFICIENCY
        self.skill_proficiencies = json.dumps(updated)

    def get_skills_with_proficiencies(self):
        """Return list of {'name': skill, 'proficiency': level} dicts."""
        profs = self.get_skill_proficiencies()
        return [
            {'name': skill, 'proficiency': profs.get(skill, self.DEFAULT_PROFICIENCY)}
            for skill in self.get_skills_list()
        ]

    @staticmethod
    def _parse_structured_items(raw_value, field_keys, primary_key):
        """Parse either JSON list of dicts or legacy plain-text lines into structured dicts."""
        if not raw_value or not isinstance(raw_value, str):
            return []
        trimmed = raw_value.strip()
        if not trimmed:
            return []
        try:
            parsed = json.loads(trimmed)
            if isinstance(parsed, list):
                items = []
                for entry in parsed:
                    if isinstance(entry, dict):
                        cleaned = {k: str(entry.get(k, '') or '').strip() for k in field_keys}
                        if any(cleaned.values()):
                            items.append(cleaned)
                    elif isinstance(entry, str) and entry.strip():
                        blank = {k: '' for k in field_keys}
                        blank[primary_key] = entry.strip()
                        items.append(blank)
                return items
        except Exception:
            pass

        items = []
        for line in trimmed.splitlines():
            clean_line = line.strip().lstrip('•*-– ').strip()
            if clean_line:
                entry = {k: '' for k in field_keys}
                entry[primary_key] = clean_line
                items.append(entry)
        return items

    def get_projects_list(self):
        """Return list of project dicts with title, tech, and description."""
        return self._parse_structured_items(self.projects, ('title', 'tech', 'description'), 'title')

    def get_experience_list(self):
        """Return list of experience dicts with role, organization, duration, and description."""
        return self._parse_structured_items(self.experience, ('role', 'organization', 'duration', 'description'), 'role')

    def get_certifications_list(self):
        """Return list of certification dicts with name, issuer, and year."""
        return self._parse_structured_items(self.certifications, ('name', 'issuer', 'year'), 'name')

    def completion_percentage(self):
        """Calculate overall profile completeness for the student dashboard."""
        score = 0
        if self.education_level and self.institution:
            score += 25
        skills_count = len(self.get_skills_list())
        if skills_count >= 5:
            score += 30
        elif skills_count > 0:
            score += 15
        if len(self.get_projects_list()) > 0:
            score += 20
        if len(self.get_experience_list()) > 0:
            score += 15
        if len(self.get_certifications_list()) > 0:
            score += 10
        return min(score, 100)

    def __repr__(self):
        return f"<UserProfile for User ID {self.user_id}>"


class Resume(db.Model):
    __tablename__ = 'resumes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer, nullable=True)  # in bytes

    extracted_text = db.Column(db.Text, nullable=True)
    extracted_skills = db.Column(db.Text, nullable=True, default='[]')  # JSON list
    uploaded_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', back_populates='resumes')

    def get_skills_list(self):
        if not self.extracted_skills:
            return []
        try:
            return json.loads(self.extracted_skills)
        except Exception:
            return []

    def formatted_file_size(self):
        if not self.file_size:
            return "0 KB"
        kb = self.file_size / 1024
        if kb >= 1024:
            return f"{kb / 1024:.1f} MB"
        return f"{kb:.1f} KB"

    def __repr__(self):
        return f"<Resume {self.original_filename} (User {self.user_id})>"


class JobDescription(db.Model):
    __tablename__ = 'job_descriptions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    role_title = db.Column(db.String(150), nullable=False)
    company = db.Column(db.String(150), nullable=True)
    source_type = db.Column(db.String(50), nullable=False, default='predefined')  # 'predefined', 'pasted_text', 'uploaded_file'

    # File storage fields (for uploaded_file)
    original_filename = db.Column(db.String(255), nullable=True)
    stored_filename = db.Column(db.String(255), nullable=True)
    file_path = db.Column(db.String(500), nullable=True)
    file_size = db.Column(db.Integer, nullable=True)

    # Raw content & extracted required skills
    raw_text = db.Column(db.Text, nullable=True)
    required_skills = db.Column(db.Text, nullable=True, default='[]')  # JSON list
    is_active = db.Column(db.Boolean, default=True)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', back_populates='job_descriptions')
    analyses = db.relationship('SkillAnalysis', back_populates='job_description')

    def get_required_skills_list(self):
        """Return list of skill strings required by this job description."""
        if not self.required_skills:
            return []
        try:
            parsed = json.loads(self.required_skills)
            if isinstance(parsed, list):
                return [s.strip() for s in parsed if s and isinstance(s, str)]
        except Exception:
            pass
        return [s.strip() for s in self.required_skills.split(',') if s.strip()]

    def set_required_skills_list(self, skill_list):
        """Normalize, deduplicate, and store required skills as a JSON list."""
        cleaned = []
        seen = set()
        for item in skill_list:
            if not isinstance(item, str):
                continue
            canon_key = normalize_skill(item)
            display_name = get_skill_display_name(item)
            if canon_key and display_name and canon_key not in seen:
                seen.add(canon_key)
                cleaned.append(display_name)
        self.required_skills = json.dumps(cleaned)

    def formatted_file_size(self):
        if not self.file_size:
            return "0 KB"
        kb = self.file_size / 1024
        if kb >= 1024:
            return f"{kb / 1024:.1f} MB"
        return f"{kb:.1f} KB"

    def __repr__(self):
        return f"<JobDescription {self.role_title} (User {self.user_id}, Active={self.is_active})>"


class SkillAnalysis(db.Model):
    __tablename__ = 'skill_analyses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    job_description_id = db.Column(db.Integer, db.ForeignKey('job_descriptions.id', ondelete='SET NULL'), nullable=True)

    target_role_title = db.Column(db.String(150), nullable=False)
    target_company = db.Column(db.String(150), nullable=True)

    match_percentage = db.Column(db.Float, nullable=True)
    total_required_count = db.Column(db.Integer, nullable=False, default=0)
    matched_count = db.Column(db.Integer, nullable=False, default=0)
    missing_count = db.Column(db.Integer, nullable=False, default=0)

    # Serialized JSON lists
    available_skills = db.Column(db.Text, nullable=True, default='[]')
    required_skills = db.Column(db.Text, nullable=True, default='[]')
    matched_skills = db.Column(db.Text, nullable=True, default='[]')
    missing_skills = db.Column(db.Text, nullable=True, default='[]')
    surplus_skills = db.Column(db.Text, nullable=True, default='[]')
    match_details = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    user = db.relationship('User', back_populates='analyses')
    job_description = db.relationship('JobDescription', back_populates='analyses')

    def get_available_skills_list(self):
        if not self.available_skills:
            return []
        try:
            return json.loads(self.available_skills)
        except Exception:
            return []

    def get_required_skills_list(self):
        if not self.required_skills:
            return []
        try:
            return json.loads(self.required_skills)
        except Exception:
            return []

    def get_matched_skills_list(self):
        if not self.matched_skills:
            return []
        try:
            return json.loads(self.matched_skills)
        except Exception:
            return []

    def get_missing_skills_list(self):
        if not self.missing_skills:
            return []
        try:
            return json.loads(self.missing_skills)
        except Exception:
            return []

    def get_surplus_skills_list(self):
        if not self.surplus_skills:
            return []
        try:
            return json.loads(self.surplus_skills)
        except Exception:
            return []

    def get_match_details(self):
        """Return parsed structured match details dict if available, else None."""
        if not self.match_details:
            return None
        try:
            parsed = json.loads(self.match_details)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    def get_have_skills(self):
        details = self.get_match_details()
        if details:
            return details.get('have_skills', [])
        return [
            {
                'required_skill': s,
                'required_level': 'Intermediate',
                'user_skill': s,
                'user_level': 'Intermediate',
                'coverage': 100,
                'status': 'have',
                'group': 'have',
                'short_reason': 'Your level: Intermediate',
            }
            for s in self.get_matched_skills_list()
        ]

    def get_needs_improvement_skills(self):
        details = self.get_match_details()
        if details:
            return details.get('needs_improvement_skills', [])
        return []

    def get_to_learn_skills(self):
        details = self.get_match_details()
        if details:
            return details.get('to_learn_skills', [])
        return [
            {
                'required_skill': s,
                'required_level': 'Intermediate',
                'user_skill': None,
                'user_level': None,
                'coverage': 0,
                'status': 'to learn',
                'group': 'to_learn',
                'short_reason': 'Not yet on your profile',
            }
            for s in self.get_missing_skills_list()
        ]

    def get_score_label(self):
        details = self.get_match_details()
        if details and details.get('score_label'):
            return details['score_label']
        return get_score_label(self.match_percentage)

    def formatted_score(self):
        """Return formatted whole-number percentage string e.g. '70%' or None."""
        if self.match_percentage is None:
            return None
        return f"{int(round(self.match_percentage))}%"

    def __repr__(self):
        return f"<SkillAnalysis User {self.user_id} Target '{self.target_role_title}' Score: {self.match_percentage}%>"


class LearningRoadmap(db.Model):
    __tablename__ = 'learning_roadmaps'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    job_description_id = db.Column(db.Integer, db.ForeignKey('job_descriptions.id', ondelete='SET NULL'), nullable=True)

    target_role_title = db.Column(db.String(150), nullable=False)
    target_company = db.Column(db.String(150), nullable=True)

    total_skills_count = db.Column(db.Integer, nullable=False, default=0)
    matched_skills_count = db.Column(db.Integer, nullable=False, default=0)
    missing_skills_count = db.Column(db.Integer, nullable=False, default=0)

    # JSON-encoded roadmap stages with sequential steps, skills, explanations, topics, and verified resource links
    roadmap_data = db.Column(db.Text, nullable=False, default='[]')

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', back_populates='roadmaps')
    job_description = db.relationship('JobDescription', backref=db.backref('roadmaps', lazy=True))

    def get_roadmap_list(self):
        if not self.roadmap_data:
            return []
        try:
            return json.loads(self.roadmap_data)
        except Exception:
            return []

    def __repr__(self):
        return f"<LearningRoadmap User {self.user_id} Target '{self.target_role_title}' Missing: {self.missing_skills_count}>"


class CareerRecommendation(db.Model):
    __tablename__ = 'career_recommendations'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    role_id = db.Column(db.String(100), nullable=False)
    role_title = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(100), nullable=True)
    level = db.Column(db.String(50), nullable=True)
    description = db.Column(db.Text, nullable=True)

    match_percentage = db.Column(db.Float, nullable=False, default=0.0)
    matched_count = db.Column(db.Integer, nullable=False, default=0)
    missing_count = db.Column(db.Integer, nullable=False, default=0)
    total_required_count = db.Column(db.Integer, nullable=False, default=0)

    # JSON lists
    matched_skills = db.Column(db.Text, nullable=True, default='[]')
    missing_skills = db.Column(db.Text, nullable=True, default='[]')
    recommendation_reason = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', back_populates='career_recommendations')

    def get_matched_skills_list(self):
        if not self.matched_skills:
            return []
        try:
            return json.loads(self.matched_skills)
        except Exception:
            return []

    def get_missing_skills_list(self):
        if not self.missing_skills:
            return []
        try:
            return json.loads(self.missing_skills)
        except Exception:
            return []

    def formatted_score(self):
        if self.match_percentage is None:
            return "0%"
        return f"{int(round(self.match_percentage))}%"

    def __repr__(self):
        return f"<CareerRecommendation User {self.user_id} Role '{self.role_title}' Score: {self.match_percentage}%>"
