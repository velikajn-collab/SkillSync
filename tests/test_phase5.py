import json
import unittest
from datetime import datetime, timezone
from app import create_app
from extensions import db
from models import (
    User,
    UserProfile,
    JobDescription,
    SkillAnalysis,
    LearningRoadmap,
    CareerRecommendation
)
from config import Config
from modules.analysis.engine import get_or_compute_analysis
from modules.roadmap.engine import (
    load_learning_resources,
    get_skill_resource_entry,
    get_or_generate_roadmap,
    get_or_generate_career_recommendations
)
from modules.profile.parser import load_career_roles

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False

class Phase5TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        # Primary test user (Vikram)
        self.user1 = User(full_name='Vikram Patel', email='vikram@example.com')
        self.user1.set_password('Pass1234')
        db.session.add(self.user1)

        # Secondary test user (Ananya) for multi-user isolation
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

    def login_as_user2(self):
        return self.client.post('/auth/login', data={
            'email': 'ananya@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

    # ==================== PART A: LEARNING ROADMAP TESTS ====================

    def test_curated_learning_resources_catalog(self):
        """Curated resources catalog contains verified URLs, topics, and beginner-friendly explanations"""
        catalog = load_learning_resources()
        self.assertGreater(len(catalog), 20)

        # Verify key core skills are present
        for skill in ['python', 'flask', 'react', 'sql', 'docker', 'git', 'javascript', 'html5', 'css3']:
            self.assertIn(skill, catalog)
            entry = catalog[skill]
            self.assertTrue(entry.get('short_explanation'))
            self.assertGreater(len(entry.get('topics', [])), 1)
            self.assertGreater(len(entry.get('resources', [])), 0)

            # Check that every resource has valid, non-empty, genuine HTTPS URL
            for res in entry.get('resources', []):
                self.assertTrue(res.get('url', '').startswith('https://'))
                self.assertTrue(res.get('title'))
                self.assertTrue(res.get('type'))

    def test_roadmap_generation_from_missing_skills(self):
        """Roadmap is generated strictly from the missing skills identified in Phase 4 gap analysis"""
        # User confirmed skills: Python, SQL
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'SQL'])
        db.session.add(profile)

        # Target role requires: Python, Flask, SQL, Docker, REST API
        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Python Backend Specialist',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker', 'REST API']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Python Backend Specialist'
        db.session.commit()

        roadmap_record, target, status = get_or_generate_roadmap(self.user1)

        self.assertEqual(status, 'active')
        self.assertIsNotNone(roadmap_record)
        self.assertEqual(target.id, jd.id)
        self.assertEqual(roadmap_record.missing_skills_count, 3)

        # Missing skills: Docker, Flask, REST API
        roadmap_items = roadmap_record.get_roadmap_list()
        missing_names = [item['skill_name'] for item in roadmap_items]

        self.assertIn('Flask', missing_names)
        self.assertIn('Docker', missing_names)
        self.assertIn('REST API', missing_names)

        # Matched skills MUST NOT be in the roadmap
        self.assertNotIn('Python', missing_names)
        self.assertNotIn('SQL', missing_names)

    def test_roadmap_logical_stage_organization_and_steps(self):
        """Roadmap items are organized into logical sequential stages and numbered steps"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list([])  # Missing all skills
        db.session.add(profile)

        # Target requiring skills across stages:
        # Python (Stage 1), Flask (Stage 2), SQL (Stage 3), Docker (Stage 4)
        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Full Stack Python Engineer',
            required_skills=json.dumps(['Docker', 'SQL', 'Flask', 'Python']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Full Stack Python Engineer'
        db.session.commit()

        roadmap_record, _, status = get_or_generate_roadmap(self.user1)
        self.assertEqual(status, 'active')

        items = roadmap_record.get_roadmap_list()
        self.assertEqual(len(items), 4)

        # Sequential step numbering: 1, 2, 3, 4
        self.assertEqual([item['step_number'] for item in items], [1, 2, 3, 4])

        # Stage progression should be non-decreasing: Stage 1 -> Stage 2 -> Stage 3 -> Stage 4
        stages = [item['stage_number'] for item in items]
        self.assertEqual(stages, sorted(stages))

        # Check skill assignments
        self.assertEqual(items[0]['skill_name'], 'Python')
        self.assertEqual(items[0]['stage_number'], 1)

        self.assertEqual(items[1]['skill_name'], 'Flask')
        self.assertEqual(items[1]['stage_number'], 2)

        self.assertEqual(items[2]['skill_name'], 'SQL')
        self.assertEqual(items[2]['stage_number'], 3)

        self.assertEqual(items[3]['skill_name'], 'Docker')
        self.assertEqual(items[3]['stage_number'], 4)

    def test_roadmap_item_details_and_resources(self):
        """Each roadmap item contains skill name, explanation, topics, and verified resources"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Web Developer',
            required_skills=json.dumps(['Python', 'React']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Web Developer'
        db.session.commit()

        roadmap_record, _, _ = get_or_generate_roadmap(self.user1)
        items = roadmap_record.get_roadmap_list()
        self.assertEqual(len(items), 1)

        react_item = items[0]
        self.assertEqual(react_item['skill_name'], 'React')
        self.assertTrue(len(react_item['short_explanation']) > 15)
        self.assertGreater(len(react_item['topics']), 0)
        self.assertGreater(len(react_item['resources']), 0)

        # Check resource link properties
        res = react_item['resources'][0]
        self.assertTrue(res['url'].startswith('https://'))
        self.assertIn('react', res['url'].lower())
        self.assertTrue(res['title'])

    def test_roadmap_when_100_percent_prepared(self):
        """When user already has all required skills (100% match), status is 'all_matched'"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Junior Python Dev',
            required_skills=json.dumps(['Python', 'Flask']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Junior Python Dev'
        db.session.commit()

        get_or_compute_analysis(self.user1)
        roadmap_record, target, status = get_or_generate_roadmap(self.user1)
        self.assertEqual(status, 'all_matched')
        self.assertIsNone(roadmap_record)

        # Check rendered web page
        self.login_as_user1()
        response = self.client.get('/roadmap', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'100% Skill Readiness Achieved', response.data)

    def test_roadmap_empty_target_and_empty_skills_handling(self):
        """User with no active target role or empty required skills is redirected away from locked /roadmap"""
        self.login_as_user1()

        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'SQL'])
        db.session.add(profile)
        db.session.commit()

        # No target role set -> locked /roadmap redirects to Target Role page
        response = self.client.get('/roadmap', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/career', response.headers['Location'])

        # Target exists with 0 skills -> locked /roadmap redirects to Target Role page
        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Undefined Role',
            required_skills='[]',
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Undefined Role'
        db.session.commit()

        response2 = self.client.get('/roadmap', follow_redirects=False)
        self.assertEqual(response2.status_code, 302)
        self.assertIn('/career', response2.headers['Location'])

    def test_roadmap_database_persistence(self):
        """LearningRoadmap is persisted in SQLite with all metrics linked to user and active JD"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Backend Developer',
            company='DevCorp',
            required_skills=json.dumps(['Python', 'Flask', 'SQL']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Backend Developer'
        db.session.commit()

        record, _, _ = get_or_generate_roadmap(self.user1)
        self.assertIsNotNone(record.id)

        # Query from DB directly
        saved = db.session.get(LearningRoadmap, record.id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.user_id, self.user1.id)
        self.assertEqual(saved.job_description_id, jd.id)
        self.assertEqual(saved.target_role_title, 'Backend Developer')
        self.assertEqual(saved.missing_skills_count, 2)
        self.assertEqual(saved.matched_skills_count, 1)

        # Deleting JD sets job_description_id to NULL without deleting the roadmap record
        db.session.delete(jd)
        db.session.commit()

        reloaded = db.session.get(LearningRoadmap, record.id)
        self.assertIsNotNone(reloaded)
        self.assertIsNone(reloaded.job_description_id)
        self.assertEqual(reloaded.target_role_title, 'Backend Developer')

    def test_manual_regenerate_roadmap_post(self):
        """POST /roadmap/regenerate forces re-computation of the roadmap record"""
        self.login_as_user1()

        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Git', 'Docker'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Python Engineer',
            required_skills=json.dumps(['Python', 'Flask']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Python Engineer'
        db.session.commit()

        # Initial analysis and roadmap
        get_or_compute_analysis(self.user1)
        r1, _, _ = get_or_generate_roadmap(self.user1)
        t1 = r1.updated_at

        # Call regenerate endpoint
        response = self.client.post('/roadmap/regenerate', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'updated successfully', response.data)

        # Reload
        r2 = LearningRoadmap.query.filter_by(user_id=self.user1.id).first()
        self.assertIsNotNone(r2)

    # ==================== PART B: CAREER RECOMMENDATIONS TESTS ====================

    def test_career_recommendations_ranking(self):
        """Career recommendations compare confirmed skills with predefined roles and rank by match %"""
        # User has skills that align strongly with Data Analyst: Python, SQL, Pandas
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'SQL', 'Pandas', 'NumPy'])
        db.session.add(profile)
        db.session.commit()

        recs, status = get_or_generate_career_recommendations(self.user1)
        self.assertEqual(status, 'active')
        self.assertGreater(len(recs), 0)

        # Verify sorted in descending order of match percentage
        scores = [r.match_percentage for r in recs]
        self.assertEqual(scores, sorted(scores, reverse=True))

        # Data Analyst role requires Python, SQL, Pandas, NumPy, Data Structures, Problem Solving
        # User has 4 of 6 = 66.7%, which should be near top rank
        top_roles = [r.role_title for r in recs[:3]]
        self.assertIn('Data Analyst', top_roles)

    def test_career_recommendations_structure_and_explanations(self):
        """Recommendations contain role title, match %, matched skills, missing skills, and explanation"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'Flask', 'SQL', 'REST API', 'Git'])
        db.session.add(profile)
        db.session.commit()

        recs, status = get_or_generate_career_recommendations(self.user1)
        self.assertEqual(status, 'active')

        # Find Full Stack Python Developer in recs
        full_stack = next((r for r in recs if r.role_title == 'Full Stack Python Developer'), None)
        self.assertIsNotNone(full_stack)

        self.assertGreater(full_stack.match_percentage, 50.0)
        matched = full_stack.get_matched_skills_list()
        missing = full_stack.get_missing_skills_list()

        self.assertIn('Python', matched)
        self.assertIn('Flask', matched)
        self.assertIn('SQL', matched)
        self.assertIn('Git', matched)
        self.assertIn('REST API', matched)

        # HTML5, CSS3, JavaScript are missing
        self.assertIn('HTML5', missing)
        self.assertIn('CSS3', missing)

        # Explanation reason must be generated and non-empty
        self.assertTrue(len(full_stack.recommendation_reason) > 20)
        self.assertIn('Python', full_stack.recommendation_reason)

    def test_career_recommendations_suppressed_when_no_skills(self):
        """Roles are not recommended when user has 0 confirmed profile skills and /roadmap is locked"""
        # User has empty profile
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list([])
        db.session.add(profile)
        db.session.commit()

        recs, status = get_or_generate_career_recommendations(self.user1)
        self.assertEqual(status, 'empty_profile')
        self.assertEqual(len(recs), 0)

        # Locked /roadmap redirects to Step 1 Profile
        self.login_as_user1()
        response = self.client.get('/roadmap?view=careers', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/profile', response.headers['Location'])

    def test_career_recommendations_database_persistence(self):
        """CareerRecommendation records are saved in SQLite database linked to User"""
        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['JavaScript', 'React', 'HTML5', 'CSS3'])
        db.session.add(profile)
        db.session.commit()

        recs, status = get_or_generate_career_recommendations(self.user1)
        self.assertEqual(status, 'active')

        # Verify records exist in database
        saved_recs = CareerRecommendation.query.filter_by(user_id=self.user1.id).all()
        self.assertEqual(len(saved_recs), len(recs))

        # Check frontend developer entry
        frontend_rec = next((r for r in saved_recs if 'Frontend' in r.role_title), None)
        self.assertIsNotNone(frontend_rec)
        self.assertEqual(frontend_rec.user_id, self.user1.id)
        self.assertGreater(frontend_rec.match_percentage, 50.0)

    def test_select_role_from_recommendations(self):
        """POST /roadmap/select-role/<role_id> sets active target and regenerates roadmap"""
        self.login_as_user1()

        profile = UserProfile(user_id=self.user1.id)
        profile.set_skills_list(['Python', 'SQL', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user1.id,
            role_title='Initial Role',
            required_skills=json.dumps(['Python', 'SQL']),
            is_active=True
        )
        db.session.add(jd)
        self.user1.target_role = 'Initial Role'
        db.session.commit()
        get_or_compute_analysis(self.user1)

        # Select 'full-stack-python' role
        response = self.client.post('/roadmap/select-role/full-stack-python', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Target career role switched to', response.data)

        # Verify user's active target role is updated
        user = db.session.get(User, self.user1.id)
        active_target = user.get_active_target()
        self.assertIsNotNone(active_target)
        self.assertEqual(active_target.role_title, 'Full Stack Python Developer')

        # Verify a new roadmap was automatically generated
        roadmap = user.get_latest_roadmap()
        self.assertIsNotNone(roadmap)
        self.assertEqual(roadmap.target_role_title, 'Full Stack Python Developer')
        self.assertIn('Flask', [i['skill_name'] for i in roadmap.get_roadmap_list()])

    # ==================== SECURITY & ISOLATION TESTS ====================

    def test_unauthenticated_roadmap_access_redirects(self):
        """Unauthenticated requests to /roadmap must redirect to /auth/login"""
        response = self.client.get('/roadmap', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def test_multi_user_roadmap_and_recommendation_isolation(self):
        """Users can only access their own roadmap and recommendations"""
        # User 1 sets up roadmap and recommendations
        profile1 = UserProfile(user_id=self.user1.id)
        profile1.set_skills_list(['Python', 'Flask'])
        db.session.add(profile1)

        jd1 = JobDescription(
            user_id=self.user1.id,
            role_title='Python Backend Architect',
            required_skills=json.dumps(['Python', 'Flask', 'Docker']),
            is_active=True
        )
        db.session.add(jd1)
        self.user1.target_role = 'Python Backend Architect'
        db.session.commit()

        get_or_generate_roadmap(self.user1)
        get_or_generate_career_recommendations(self.user1)

        # User 2 logs in (has no target and empty profile)
        self.login_as_user2()

        response = self.client.get('/roadmap', follow_redirects=True)
        self.assertEqual(response.status_code, 200)

        # User 2 must NOT see User 1's target role or roadmap (and is redirected to Step 1 Profile)
        self.assertNotIn(b'Python Backend Architect', response.data)
        self.assertIn(b'Your Profile', response.data)

        # Check DB isolation
        u2_roadmaps = LearningRoadmap.query.filter_by(user_id=self.user2.id).all()
        self.assertEqual(len(u2_roadmaps), 0)

        u2_recs = CareerRecommendation.query.filter_by(user_id=self.user2.id).all()
        self.assertEqual(len(u2_recs), 0)

if __name__ == '__main__':
    unittest.main()
