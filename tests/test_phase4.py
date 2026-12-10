import json
import unittest
from datetime import datetime, timezone
from app import create_app
from extensions import db
from models import User, UserProfile, Resume, JobDescription, SkillAnalysis
from config import Config
from modules.analysis.engine import (
    normalize_skill,
    get_confirmed_available_skills,
    get_normalized_required_skills,
    calculate_gap_and_score,
    get_or_compute_analysis
)

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False

class Phase4TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        # Primary test user
        self.user1 = User(full_name='Vikram Patel', email='vikram@example.com')
        self.user1.set_password('Pass1234')
        db.session.add(self.user1)

        # Secondary test user for multi-user isolation
        self.user2 = User(full_name='Ananya Iyer', email='ananya@example.com')
        self.user2.set_password('Pass1234')
        db.session.add(self.user2)

        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def login_as_user1(self):
        return self.client.post('/auth/login', data={
            'email': 'vikram@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

    def test_skill_alias_normalization_with_taxonomy(self):
        """Tests normalization against central SKILL_TAXONOMY without unauthorized mappings"""
        # Aliases defined in taxonomy resolve to lowercase canonical names
        self.assertEqual(normalize_skill("python3"), "python")
        self.assertEqual(normalize_skill("py"), "python")
        self.assertEqual(normalize_skill("postgres"), "postgresql")
        self.assertEqual(normalize_skill("postgresql"), "postgresql")
        self.assertEqual(normalize_skill("js"), "javascript")
        self.assertEqual(normalize_skill("react.js"), "react")
        self.assertEqual(normalize_skill("ts"), "typescript")
        self.assertEqual(normalize_skill("HTML5"), "html")
        self.assertEqual(normalize_skill("Flask"), "flask")

        # Unknown skills are cleaned and lowercased safely
        self.assertEqual(normalize_skill("CustomToolX"), "customtoolx")

    def test_only_confirmed_profile_skills_included(self):
        """Only explicitly approved/confirmed profile skills are included; raw resume extracts are excluded"""
        # User has confirmed skills in profile
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'SQL'])
        db.session.add(profile)

        # User has an unreviewed resume with unconfirmed raw extracted skills
        resume = Resume(
            user_id=self.user1.id,
            original_filename='unreviewed_resume.pdf',
            stored_filename='unreviewed.pdf',
            file_path='/dummy/path',
            extracted_skills=json.dumps(['Docker', 'Kubernetes', 'AWS', 'Java'])
        )
        db.session.add(resume)
        db.session.commit()

        # Engine must ONLY retrieve confirmed profile skills
        available = get_confirmed_available_skills(self.user1)
        self.assertIn("Python", available)
        self.assertIn("SQL", available)
        # Unconfirmed resume skills must NOT be in available skills
        self.assertNotIn("Docker", available)
        self.assertNotIn("Kubernetes", available)
        self.assertNotIn("AWS", available)
        self.assertNotIn("Java", available)
        self.assertEqual(len(available), 2)

    def test_combining_and_deduplicating_confirmed_skills(self):
        """Confirmed skills are normalized and deduplicated case-insensitively"""
        profile = UserProfile(user_id=self.user1.id)
        # Includes lowercase alias and canonical variations
        profile.set_skills_list(['python', 'Python', 'py', 'SQL', 'sql', 'structured query language'])
        db.session.add(profile)
        db.session.commit()

        available = get_confirmed_available_skills(self.user1)
        self.assertEqual(available, ['Python', 'SQL'])

    def test_exact_and_alias_skill_matching(self):
        """Tests that direct, partial, and missing skill sets partition required skills accurately"""
        available = ['Python', 'SQL', 'Git', 'HTML5']
        required = ['Python', 'Flask', 'SQL', 'Docker']

        calc = calculate_gap_and_score(available, required)

        self.assertEqual(calc['total_required_count'], 4)
        self.assertEqual(calc['matched_count'], 2)
        self.assertEqual(calc['missing_count'], 2)
        self.assertEqual(calc['matched_skills'], ['Python', 'SQL'])
        self.assertEqual(calc['missing_skills'], ['Docker', 'Flask'])
        self.assertEqual(calc['surplus_skills'], ['Git', 'HTML5'])
        # Python (100) + Flask (50 via Python) + SQL (100) + Docker (0) = 250 / 4 = 63%
        self.assertEqual(calc['match_percentage'], 63)

    def test_match_percentage_calculation_precision(self):
        """Tests mathematical match score formula with whole-number rounding"""
        # 3 of 4 = 75%
        calc1 = calculate_gap_and_score(['A', 'B', 'C'], ['A', 'B', 'C', 'D'])
        self.assertEqual(calc1['match_percentage'], 75)

        # 2 of 3 = 67%
        calc2 = calculate_gap_and_score(['A', 'B'], ['A', 'B', 'C'])
        self.assertEqual(calc2['match_percentage'], 67)

        # 4 of 4 = 100%
        calc3 = calculate_gap_and_score(['A', 'B', 'C', 'D'], ['A', 'B', 'C', 'D'])
        self.assertEqual(calc3['match_percentage'], 100)

        # 0 of 5 = 0%
        calc4 = calculate_gap_and_score([], ['A', 'B', 'C', 'D', 'E'])
        self.assertEqual(calc4['match_percentage'], 0)

    def test_empty_required_skills_handling(self):
        """Empty required skills must not trigger ZeroDivisionError and match score is None"""
        calc = calculate_gap_and_score(['Python', 'SQL'], [])
        self.assertIsNone(calc['match_percentage'])
        self.assertEqual(calc['total_required_count'], 0)
        self.assertEqual(calc['matched_count'], 0)
        self.assertEqual(calc['missing_count'], 0)

        # Verify endpoint locks Step 3 when target has 0 required skills
        self.login_as_user1()
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'SQL', 'Git'])
        db.session.add(profile)
        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Empty Role Target',
            required_skills='[]',
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Empty Role Target'
        db.session.commit()

        response = self.client.get('/analysis', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'at least 1 required skill', response.data)

    def test_analysis_database_persistence(self):
        """Verifies SkillAnalysis records are saved with all metrics linked to user and target JD"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'SQL'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Python Backend Dev',
            company='Tech Solutions',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'PostgreSQL', 'Docker']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Python Backend Dev'
        db.session.commit()

        analysis, target = get_or_compute_analysis(self.user1)
        self.assertIsNotNone(analysis)
        self.assertEqual(analysis.user_id, self.user1.id)
        self.assertEqual(analysis.job_description_id, jd.id)
        self.assertEqual(analysis.target_role_title, 'Python Backend Dev')
        self.assertEqual(analysis.total_required_count, 5)
        self.assertEqual(analysis.matched_count, 3)
        self.assertEqual(analysis.missing_count, 2)
        # Python(100) + Flask(100) + SQL(100) + PostgreSQL(50 via SQL) + Docker(0) = 350 / 5 = 70%
        self.assertEqual(analysis.match_percentage, 70.0)

        # Verify from database query
        saved = SkillAnalysis.query.filter_by(user_id=self.user1.id).first()
        self.assertIsNotNone(saved)
        self.assertEqual(saved.match_percentage, 70.0)
        self.assertIn('Python', saved.get_matched_skills_list())
        self.assertIn('Docker', saved.get_missing_skills_list())

        # Verify that deleting the JobDescription preserves the SkillAnalysis with NULL job_description_id
        db.session.delete(jd)
        db.session.commit()

        reloaded_saved = db.session.get(SkillAnalysis, saved.id)
        self.assertIsNotNone(reloaded_saved)
        self.assertIsNone(reloaded_saved.job_description_id)
        self.assertEqual(reloaded_saved.target_role_title, 'Python Backend Dev')
        self.assertEqual(reloaded_saved.match_percentage, 70.0)

    def test_recalculation_on_profile_skills_change(self):
        """Adding a missing skill to profile updates the analysis and increases match score"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Full Stack Engineer',
            required_skills=json.dumps(['Python', 'React']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Full Stack Engineer'
        db.session.commit()

        # First run: 1 of 2 = 50.0%
        analysis1, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(analysis1.match_percentage, 50.0)

        # Update profile skills to add 'React'
        profile.set_skills_list(['Python', 'React'])
        db.session.commit()

        # Engine detects stale profile skills and recalculates: 2 of 2 = 100.0%
        analysis2, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(analysis2.match_percentage, 100.0)
        self.assertEqual(analysis2.missing_count, 0)
        self.assertIn('React', analysis2.get_matched_skills_list())

    def test_recalculation_on_target_role_switch(self):
        """Switching active career target recalculates against new requirements"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Pandas', 'NumPy'])
        db.session.add(profile)

        jd1 = JobDescription(
            user_id=self.user1.id,
            role_title='Role 1: Data Analyst',
            required_skills=json.dumps(['Python', 'Pandas', 'NumPy', 'SQL']),
            is_active=True
        )
        jd2 = JobDescription(
            user_id=self.user1.id,
            role_title='Role 2: Frontend Developer',
            required_skills=json.dumps(['JavaScript', 'React', 'HTML5', 'CSS3']),
            is_active=False
        )
        db.session.add_all([jd1, jd2])
        self.user1.target_role = 'Role 1: Data Analyst'
        db.session.commit()

        # Analysis against Role 1: 3 of 4 = 75.0%
        analysis1, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(analysis1.match_percentage, 75.0)
        self.assertEqual(analysis1.job_description_id, jd1.id)

        # Switch active target to Role 2
        jd1.is_active = False
        jd2.is_active = True
        self.user1.target_role = 'Role 2: Frontend Developer'
        db.session.commit()

        # Engine recalculates against Role 2: 0 of 4 = 0.0%
        analysis2, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(analysis2.match_percentage, 0.0)
        self.assertEqual(analysis2.job_description_id, jd2.id)
        self.assertEqual(analysis2.missing_count, 4)

    def test_recalculation_when_target_required_skills_change(self):
        """Modifying required skills on the active JD triggers automatic recalculation"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Python Developer',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Python Developer'
        db.session.commit()

        # Initial: 2 of 4 = 50.0%
        analysis, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(analysis.match_percentage, 50.0)

        # Modify required skills on target JD (remove Docker, add nothing new -> 2 of 3)
        jd.set_required_skills_list(['Python', 'Flask', 'SQL'])
        db.session.commit()

        # Automatic recalculation detects change in required skills: 2 of 3 = 67%
        fresh_analysis, _ = get_or_compute_analysis(self.user1)
        self.assertEqual(fresh_analysis.match_percentage, 67.0)
        self.assertEqual(fresh_analysis.total_required_count, 3)

    def test_manual_recalculate_button_updates_record(self):
        """POST to /analysis/recalculate forces an update to the database record"""
        self.login_as_user1()

        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Python Web Dev',
            required_skills=json.dumps(['Python', 'Flask', 'PostgreSQL']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Python Web Dev'
        db.session.commit()

        response = self.client.post('/analysis/recalculate', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'recalculated successfully', response.data)

        # Verify database record updated
        record = SkillAnalysis.query.filter_by(user_id=self.user1.id, job_description_id=jd.id).first()
        self.assertIsNotNone(record)
        self.assertEqual(record.matched_count, 2)
        self.assertEqual(record.total_required_count, 3)

    def test_unauthenticated_access_redirects(self):
        """Unauthenticated requests to /analysis/ must redirect to /auth/login"""
        response = self.client.get('/analysis', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def test_multi_user_data_isolation(self):
        """Analyses remain isolated between users and User 1 cannot access User 2's data"""
        # User 2 sets up a target and analysis
        profile2 = UserProfile(user_id=self.user2.id)
        profile2.set_skills_list(['Java', 'Spring Boot'])
        db.session.add(profile2)

        jd_user2 = JobDescription(
            user_id=self.user2.id,
            role_title='Java Enterprise Dev',
            required_skills=json.dumps(['Java', 'Spring Boot', 'MySQL']),
            is_active=True
        )
        db.session.add(jd_user2)
        self.user2.target_role = 'Java Enterprise Dev'
        db.session.commit()

        analysis_u2, _ = get_or_compute_analysis(self.user2)

        # Login as User 1 (who has 3 skills but no target yet)
        profile1 = UserProfile(user_id=self.user1.id)
        profile1.set_skills_list(['Python', 'SQL', 'Git'])
        db.session.add(profile1)
        db.session.commit()
        self.login_as_user1()

        response = self.client.get('/analysis', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        # User 1 must NOT see User 2's target role or data
        self.assertNotIn(b'Java Enterprise Dev', response.data)
        self.assertIn(b'No Target Role Selected', response.data)

        # User 1's analysis queries only return User 1's records
        u1_records = SkillAnalysis.query.filter_by(user_id=self.user1.id).all()
        self.assertEqual(len(u1_records), 0)

if __name__ == '__main__':
    unittest.main()
