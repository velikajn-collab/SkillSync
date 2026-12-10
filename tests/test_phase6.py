import os
import io
import json
import tempfile
import unittest
from docx import Document
from app import create_app
from extensions import db
from models import (
    User,
    UserProfile,
    Resume,
    JobDescription,
    SkillAnalysis,
    LearningRoadmap,
    CareerRecommendation
)
from config import Config
from modules.analysis.engine import get_or_compute_analysis
from modules.roadmap.engine import get_or_generate_roadmap, get_or_generate_career_recommendations

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_phase6_test_resumes')
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_phase6_test_jds')

class Phase6TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(self.app.config['JD_UPLOAD_FOLDER'], exist_ok=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    # ==================== 1. END-TO-END WORKFLOW INTEGRATION TEST ====================

    def test_complete_e2e_application_workflow(self):
        """
        Execute full end-to-end user workflow:
        1. Register new user
        2. Authenticate / Login
        3. Create & edit user profile
        4. Upload resume & parse skills
        5. Sync approved skills into profile
        6. Select career role benchmark
        7. Compute & verify skill-gap analysis and match score
        8. Generate & verify personalized learning roadmap
        9. Generate & verify suitable career recommendations
        10. Verify full dashboard integration containing all aggregated results
        11. Switch benchmark target role directly from recommendation
        12. Sign out securely and verify protected routes redirect to login
        """
        # Step 1: Registration
        reg_resp = self.client.post('/auth/register', data={
            'full_name': 'Rohan Sharma',
            'email': 'rohan@example.com',
            'password': 'SecurePassword123',
            'confirm_password': 'SecurePassword123'
        }, follow_redirects=True)
        self.assertEqual(reg_resp.status_code, 200)
        self.assertIn(b'Your account has been created successfully', reg_resp.data)

        # Verify user in database
        user = User.query.filter_by(email='rohan@example.com').first()
        self.assertIsNotNone(user)
        self.assertEqual(user.full_name, 'Rohan Sharma')

        # Step 2: Login
        login_resp = self.client.post('/auth/login', data={
            'email': 'rohan@example.com',
            'password': 'SecurePassword123'
        }, follow_redirects=True)
        self.assertEqual(login_resp.status_code, 200)
        self.assertIn(b'Welcome back', login_resp.data)

        # Step 3: Profile Creation and Editing
        save_profile_resp = self.client.post('/profile/save', data={
            'education_level': 'Bachelor of Computer Applications (BCA)',
            'specialization': 'Software Engineering',
            'institution': 'Delhi Technological University',
            'graduation_year': '2026',
            'phone': '+91 9988776655',
            'skills': json.dumps(['Python', 'SQL']),
            'projects': 'SkillSync Final Year Project',
            'experience': 'Backend Intern',
            'certifications': 'Python Certified Associate'
        }, follow_redirects=True)
        self.assertEqual(save_profile_resp.status_code, 200)
        self.assertIn(b'Profile details updated successfully', save_profile_resp.data)

        # Verify profile record
        profile = UserProfile.query.filter_by(user_id=user.id).first()
        self.assertIsNotNone(profile)
        self.assertEqual(profile.education_level, 'Bachelor of Computer Applications (BCA)')
        self.assertIn('Python', profile.get_skills_list())
        self.assertIn('SQL', profile.get_skills_list())

        # Step 4: Resume Upload & Skill Extraction
        doc = Document()
        doc.add_heading("Rohan Sharma - Resume", 0)
        doc.add_paragraph("Education: BCA Graduate, 2026.")
        doc.add_paragraph("Skills: Python, Flask, SQL, Git, HTML5, CSS3, REST API.")
        docx_stream = io.BytesIO()
        doc.save(docx_stream)
        docx_stream.seek(0)

        upload_resume_resp = self.client.post('/profile/resume/upload', data={
            'resume_file': (docx_stream, 'rohan_resume.docx')
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(upload_resume_resp.status_code, 200)
        self.assertIn(b'uploaded successfully', upload_resume_resp.data)

        # Step 5: Sync Extracted Skills into Profile
        sync_skills_resp = self.client.post('/profile/skills/sync-extracted', data={
            'approved_skills': json.dumps(['Flask', 'Git', 'HTML5', 'CSS3', 'REST API']),
            'mode': 'merge'
        }, follow_redirects=True)
        self.assertEqual(sync_skills_resp.status_code, 200)
        self.assertIn(b'Successfully updated your profile skills', sync_skills_resp.data)

        # Reload profile and verify combined skills
        db.session.refresh(profile)
        confirmed_skills = profile.get_skills_list()
        self.assertIn('Python', confirmed_skills)
        self.assertIn('Flask', confirmed_skills)
        self.assertIn('SQL', confirmed_skills)
        self.assertIn('Git', confirmed_skills)
        self.assertIn('HTML5', confirmed_skills)
        self.assertIn('CSS3', confirmed_skills)
        self.assertIn('REST API', confirmed_skills)

        # Step 6: Career Role Benchmark Selection
        select_role_resp = self.client.post('/career/select-predefined', data={
            'role_id': 'full-stack-python'
        }, follow_redirects=True)
        self.assertEqual(select_role_resp.status_code, 200)
        self.assertIn(b'Target career role set to', select_role_resp.data)
        self.assertIn(b'Full Stack Python Developer', select_role_resp.data)

        # Step 7: Skill Match Calculation
        analysis_resp = self.client.get('/analysis', follow_redirects=True)
        self.assertEqual(analysis_resp.status_code, 200)
        self.assertIn(b'Your Skill Match', analysis_resp.data)
        self.assertIn(b'Full Stack Python Developer', analysis_resp.data)

        # Verify analysis record in database
        analysis = SkillAnalysis.query.filter_by(user_id=user.id).first()
        self.assertIsNotNone(analysis)
        self.assertEqual(analysis.target_role_title, 'Full Stack Python Developer')
        # Full Stack Python requires: Python, Flask, HTML5, CSS3, JavaScript, SQL, Git, REST API (8 total)
        # Rohan has: Python, Flask, SQL, Git, HTML5, CSS3, REST API (7 of 8) -> missing JavaScript
        self.assertEqual(analysis.total_required_count, 8)
        self.assertEqual(analysis.matched_count, 7)
        self.assertEqual(analysis.missing_count, 1)
        self.assertEqual(analysis.match_percentage, 88.0)
        self.assertIn('JavaScript', analysis.get_missing_skills_list())
        self.assertIn('Python', analysis.get_matched_skills_list())

        # Step 8: Personalized Learning Roadmap Generation
        roadmap_resp = self.client.get('/roadmap', follow_redirects=True)
        self.assertEqual(roadmap_resp.status_code, 200)
        self.assertIn(b'Personalized Roadmap &amp; Career Recommendations', roadmap_resp.data)
        # Roadmap should contain missing skill: JavaScript
        self.assertIn(b'JavaScript', roadmap_resp.data)

        # Step 9: Career Recommendations
        recs_resp = self.client.get('/roadmap?view=careers', follow_redirects=True)
        self.assertEqual(recs_resp.status_code, 200)
        self.assertIn(b'Career Recommendations', recs_resp.data)

        # Step 10: Complete Main Dashboard Integration
        dash_resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(dash_resp.status_code, 200)

        # A: User identity & Welcome banner
        self.assertIn(b'Welcome back, Rohan Sharma!', dash_resp.data)
        self.assertIn(b'Full Stack Python Developer', dash_resp.data)

        # B: Tracker reflects 88% match & 1 skill to learn
        self.assertIn(b'88% match', dash_resp.data)
        self.assertIn(b'1 skill to learn', dash_resp.data)

        # C: Personalized Learning Roadmap summary on Dashboard (restored original section)
        self.assertIn(b'Personalized Learning Roadmap', dash_resp.data)
        self.assertIn(b'JavaScript', dash_resp.data)
        self.assertIn(b'Open Roadmap', dash_resp.data)
        self.assertIn(b'View All Steps', dash_resp.data)

        # D: Deleted dashboard sections are absent
        self.assertNotIn(b'Recommended Career Roles', dash_resp.data)
        self.assertNotIn(b'Your Skill Match', dash_resp.data)

        # Step 11: Switch Target Role via Career Recommendation
        switch_resp = self.client.post('/roadmap/select-role/frontend-developer', follow_redirects=True)
        self.assertEqual(switch_resp.status_code, 200)
        self.assertIn(b'Target career role switched to', switch_resp.data)

        # Verify active target updated
        db.session.refresh(user)
        active_target = user.get_active_target()
        self.assertEqual(active_target.role_title, 'Frontend Web Developer')

        # Verify dashboard now reflects Frontend Web Developer
        dash_updated = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(dash_updated.status_code, 200)
        self.assertIn(b'Frontend Web Developer', dash_updated.data)

        # Step 12: Logout & Protected Routes Enforcement
        logout_resp = self.client.post('/auth/logout', follow_redirects=True)
        self.assertEqual(logout_resp.status_code, 200)
        self.assertIn(b'Sign In', logout_resp.data)

        # Verify protected routes reject unauthenticated access
        for protected_url in ['/dashboard', '/profile', '/career', '/analysis', '/roadmap']:
            resp = self.client.get(protected_url, follow_redirects=False)
            self.assertEqual(resp.status_code, 302, f"Route {protected_url} was not protected")
            self.assertIn('/auth/login', resp.headers['Location'])

    # ==================== 2. DASHBOARD EMPTY STATES & NO-TARGET TESTS ====================

    def test_dashboard_empty_states_for_new_user(self):
        """New user with no profile skills or target role sees friendly empty states on dashboard"""
        user = User(full_name='Priya Sen', email='priya@example.com')
        user.set_password('Pass1234')
        db.session.add(user)
        db.session.commit()

        # Login
        self.client.post('/auth/login', data={
            'email': 'priya@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

        resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

        # Verifies simplified dashboard empty state and restored roadmap awaiting target state
        self.assertIn(b'Welcome back, Priya Sen!', resp.data)
        self.assertIn(b'Add your skills', resp.data)
        self.assertIn(b'Choose a target role', resp.data)
        self.assertIn(b'Analysis pending', resp.data)
        self.assertIn(b'Complete your skill match', resp.data)
        self.assertIn(b'Awaiting Career Target', resp.data)
        self.assertIn(b'Add Skills First', resp.data)

    def test_dashboard_100_percent_prepared_state(self):
        """When user matches 100% of skills for benchmark, dashboard displays readiness celebration"""
        user = User(full_name='Karan Mehta', email='karan@example.com')
        user.set_password('Pass1234')
        db.session.add(user)
        db.session.commit()

        profile = UserProfile(user_id=user.id)
        profile.set_skills_list(['Python', 'Flask', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=user.id,
            role_title='Junior Python Dev',
            required_skills=json.dumps(['Python', 'Flask']),
            is_active=True
        )
        db.session.add(jd)
        user.target_role = 'Junior Python Dev'
        db.session.commit()

        get_or_compute_analysis(user)
        get_or_generate_roadmap(user)

        self.client.post('/auth/login', data={
            'email': 'karan@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

        resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)

        # Check 100% match visuals on simplified dashboard + restored roadmap readiness block
        self.assertIn(b'100% match', resp.data)
        self.assertIn(b'All skills matched', resp.data)
        self.assertIn(b'100% Skill Readiness Achieved!', resp.data)
        self.assertIn(b'Explore Recommended Roles', resp.data)
        self.assertIn(b'Open Roadmap', resp.data)

    # ==================== 3. MULTI-USER DATA ISOLATION & SECURITY ====================

    def test_multi_user_dashboard_and_file_isolation(self):
        """Verify strict multi-user boundary: User B cannot view User A's data or files"""
        user_a = User(full_name='Alice Wonderland', email='alice@example.com')
        user_a.set_password('AlicePass1')
        user_b = User(full_name='Bob Builder', email='bob@example.com')
        user_b.set_password('BobPass1')
        db.session.add_all([user_a, user_b])
        db.session.commit()

        # Alice creates profile and target role
        profile_a = UserProfile(user_id=user_a.id)
        profile_a.set_skills_list(['Python', 'Docker', 'Kubernetes'])
        db.session.add(profile_a)

        jd_a = JobDescription(
            user_id=user_a.id,
            role_title='DevOps Architect',
            required_skills=json.dumps(['Python', 'Docker', 'Kubernetes', 'AWS', 'Terraform']),
            is_active=True
        )
        db.session.add(jd_a)
        user_a.target_role = 'DevOps Architect'
        db.session.commit()

        # Generate analysis & roadmap for Alice
        get_or_compute_analysis(user_a)
        get_or_generate_roadmap(user_a)
        get_or_generate_career_recommendations(user_a)

        # Bob has 3 skills (Step 2 unlocked) but no target role
        profile_b = UserProfile(user_id=user_b.id)
        profile_b.set_skills_list(['HTML5', 'CSS3', 'JavaScript'])
        db.session.add(profile_b)
        db.session.commit()

        # Login as Bob
        self.client.post('/auth/login', data={
            'email': 'bob@example.com',
            'password': 'BobPass1'
        }, follow_redirects=True)

        # Bob accesses dashboard
        bob_dash = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(bob_dash.status_code, 200)

        # Bob MUST NOT see Alice's target role, skills, or score
        self.assertNotIn(b'DevOps Architect', bob_dash.data)
        self.assertNotIn(b'Terraform', bob_dash.data)
        self.assertIn(b'Bob Builder', bob_dash.data)
        self.assertIn(b'Choose a target role', bob_dash.data)
        self.assertIn(b'Awaiting Career Target', bob_dash.data)

        # Bob attempts unauthorized download of Alice's JD
        unauth_resp = self.client.get(f'/career/jd/download/{jd_a.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized', unauth_resp.data)

        # Bob attempts unauthorized deletion of Alice's JD
        unauth_delete = self.client.post(f'/career/jd/delete/{jd_a.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized action', unauth_delete.data)
        self.assertIsNotNone(db.session.get(JobDescription, jd_a.id))

    # ==================== 4. ERROR HANDLING & ROUTE ROBUSTNESS ====================

    def test_custom_404_error_handler(self):
        """Non-existent URL triggers custom 404 page"""
        resp = self.client.get('/non-existent-page-url')
        self.assertEqual(resp.status_code, 404)
        self.assertIn(b'Page Not Found', resp.data)

if __name__ == '__main__':
    unittest.main()
