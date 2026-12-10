import io
import json
import os
import re
import tempfile
import unittest
from docx import Document

from app import create_app
from config import Config
from extensions import db
from models import (
    CareerRecommendation,
    JobDescription,
    LearningRoadmap,
    Resume,
    SkillAnalysis,
    User,
    UserProfile,
)
from modules.analysis.engine import get_or_compute_analysis
from modules.roadmap.engine import get_or_generate_career_recommendations, get_or_generate_roadmap


class ResetTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_reset_test_resumes')
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_reset_test_jds')


class CsrfEnabledResetTestConfig(ResetTestConfig):
    WTF_CSRF_ENABLED = True


class ResetWorkflowTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(ResetTestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(self.app.config['JD_UPLOAD_FOLDER'], exist_ok=True)

        # Primary user with complete profile, resume, active target, analysis, roadmap, recommendations
        self.user = User(full_name='Aarav Mehta', email='aarav@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)

        # Secondary user to verify strict multi-user isolation
        self.other_user = User(full_name='Diya Rao', email='diya@example.com')
        self.other_user.set_password('OtherPass123')
        db.session.add(self.other_user)
        db.session.commit()

        self._seed_full_journey(self.user, prefix='u1')
        self._seed_full_journey(self.other_user, prefix='u2')

        self.login_as('aarav@example.com', 'Pass1234')

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _seed_full_journey(self, user, prefix):
        profile = UserProfile(
            user_id=user.id,
            phone='+91 9000011111',
            education_level='BCA',
            specialization='Cloud Computing',
            institution='City Tech College',
            graduation_year='2026',
            projects=json.dumps([{'title': f'{prefix} Project', 'tech': 'Python, Flask', 'description': 'Built app'}]),
            experience=json.dumps([{'role': f'{prefix} Intern', 'organization': 'Acme', 'duration': '3m', 'description': 'API'}]),
            certifications=json.dumps([{'name': f'{prefix} Cert', 'issuer': 'Coursera', 'year': '2025'}]),
        )
        profile.set_skills_list(['Python', 'Flask', 'SQL', 'Docker'])
        db.session.add(profile)

        # Resume file
        resume_name = f'user_{user.id}_resume.docx'
        resume_path = os.path.join(self.app.config['UPLOAD_FOLDER'], resume_name)
        with open(resume_path, 'wb') as f:
            f.write(b'resume-bytes')
        resume = Resume(
            user_id=user.id,
            original_filename='my_resume.docx',
            stored_filename=resume_name,
            file_path=resume_path,
            file_size=12,
            extracted_text='Python Flask SQL Docker Git',
            extracted_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker', 'Git']),
        )
        db.session.add(resume)

        # Uploaded JD target
        jd_name = f'user_{user.id}_jd.txt'
        jd_path = os.path.join(self.app.config['JD_UPLOAD_FOLDER'], jd_name)
        with open(jd_path, 'w', encoding='utf-8') as f:
            f.write('Required: Python, Flask, SQL, Kubernetes, AWS')
        jd = JobDescription(
            user_id=user.id,
            role_title='Backend Cloud Engineer',
            company='CloudCorp',
            source_type='uploaded_file',
            original_filename='backend_jd.txt',
            stored_filename=jd_name,
            file_path=jd_path,
            file_size=44,
            raw_text='Required: Python, Flask, SQL, Kubernetes, AWS',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Kubernetes', 'AWS']),
            is_active=True,
        )
        db.session.add(jd)
        user.target_role = 'Backend Cloud Engineer'
        db.session.commit()

        get_or_compute_analysis(user)
        get_or_generate_roadmap(user)
        get_or_generate_career_recommendations(user)

    def login_as(self, email, password):
        return self.client.post(
            '/auth/login',
            data={'email': email, 'password': password},
            follow_redirects=True,
        )

    def _sidebar_badges(self, html):
        desktop = html.split('id="desktopSidebar"')[1].split('id="mobileSidebarOffcanvas"')[0]
        return re.findall(r'<span\s+class="sidebar-step-badge([^"]*)"', desktop)

    # ==================== 1. CHANGE TARGET ROLE ====================

    def test_change_target_role_modal_present_on_career_and_analysis(self):
        for url in ['/career/', '/analysis/']:
            html = self.client.get(url, follow_redirects=False).get_data(as_text=True)
            self.assertIn('Change target role', html)
            self.assertIn('id="changeTargetRoleModal"', html)
            self.assertIn('Change target role?', html)
            self.assertIn(
                'This will remove your current target role, skill match and roadmap. Your profile and skills will stay.',
                html,
            )
            self.assertIn('Yes, change role', html)
            self.assertIn('/career/change-target-role', html)

    def test_change_target_role_clears_target_analysis_roadmap_keeps_profile_and_skills(self):
        jd = self.user.get_active_target()
        jd_path = jd.file_path
        resume = Resume.query.filter_by(user_id=self.user.id).first()
        resume_path = resume.file_path

        resp = self.client.post('/career/change-target-role', follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/career', resp.headers['Location'])

        followed = self.client.get('/career/', follow_redirects=False)
        self.assertEqual(followed.status_code, 200)
        html = followed.get_data(as_text=True)
        self.assertIn('Your target role has been cleared. Choose a new role to continue.', html)

        # Target role, analysis, roadmap, recommendations deleted; JD file removed
        db.session.expire_all()
        user = db.session.get(User, self.user.id)
        self.assertIsNone(user.target_role)
        self.assertIsNone(user.get_active_target())
        self.assertFalse(os.path.exists(jd_path))
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(CareerRecommendation.query.filter_by(user_id=user.id).count(), 0)

        # Profile, education, projects, experience, certs, skills, and resume stay intact
        profile = user.profile
        self.assertEqual(profile.get_skills_list(), ['Python', 'Flask', 'SQL', 'Docker'])
        self.assertEqual(profile.education_level, 'BCA')
        self.assertEqual(profile.institution, 'City Tech College')
        self.assertEqual(len(profile.get_projects_list()), 1)
        self.assertEqual(len(profile.get_experience_list()), 1)
        self.assertEqual(len(profile.get_certifications_list()), 1)
        self.assertIsNotNone(Resume.query.filter_by(user_id=user.id).first())
        self.assertTrue(os.path.exists(resume_path))

        # Sidebar states: Step 1 done, Step 2 current, Steps 3 & 4 locked
        badges = self._sidebar_badges(html)
        self.assertIn('is-done', badges[0])
        self.assertIn('is-active', badges[1])
        self.assertIn('is-locked', badges[2])
        self.assertIn('is-locked', badges[3])

        # Direct access to locked Skill Match & Roadmap blocked
        r_analysis = self.client.get('/analysis/', follow_redirects=False)
        self.assertEqual(r_analysis.status_code, 302)
        self.assertIn('/career', r_analysis.headers['Location'])

        r_roadmap = self.client.get('/roadmap/', follow_redirects=False)
        self.assertEqual(r_roadmap.status_code, 302)
        self.assertIn('/career', r_roadmap.headers['Location'])

        # Other user's data untouched
        other = db.session.get(User, self.other_user.id)
        self.assertEqual(other.target_role, 'Backend Cloud Engineer')
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=other.id).count(), 1)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=other.id).count(), 1)

    # ==================== 2. CLEAR ALL SKILLS ====================

    def test_clear_all_skills_preserves_target_and_profile_basics_locks_steps(self):
        profile_html = self.client.get('/profile/?section=skills', follow_redirects=False).get_data(as_text=True)
        self.assertIn('Clear all skills', profile_html)
        self.assertIn('id="clearAllSkillsModal"', profile_html)
        self.assertIn('Clear all skills?', profile_html)
        self.assertIn(
            'This will remove all your profile skills and extracted resume data. Your target role will stay, but your skill match will be deleted.',
            profile_html,
        )
        self.assertIn('Yes, clear skills', profile_html)

        jd = self.user.get_active_target()
        jd_path = jd.file_path
        resume = Resume.query.filter_by(user_id=self.user.id).first()
        resume_path = resume.file_path

        resp = self.client.post('/profile/skills/clear', follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/profile', resp.headers['Location'])
        self.assertIn('section=skills', resp.headers['Location'])

        followed = self.client.get('/profile/?section=skills', follow_redirects=False)
        html = followed.get_data(as_text=True)
        self.assertIn('Your skills have been cleared. Add your skills to continue.', html)

        db.session.expire_all()
        user = db.session.get(User, self.user.id)
        profile = user.profile

        # Skills and resume cleared
        self.assertEqual(profile.get_skills_list(), [])
        self.assertEqual(profile.get_skill_proficiencies(), {})
        self.assertEqual(Resume.query.filter_by(user_id=user.id).count(), 0)
        self.assertFalse(os.path.exists(resume_path))

        # Target role & JD file stay intact
        self.assertEqual(user.target_role, 'Backend Cloud Engineer')
        self.assertIsNotNone(user.get_active_target())
        self.assertTrue(os.path.exists(jd_path))

        # Non-skill profile data preserved
        self.assertEqual(profile.education_level, 'BCA')
        self.assertEqual(len(profile.get_projects_list()), 1)
        self.assertEqual(len(profile.get_experience_list()), 1)
        self.assertEqual(len(profile.get_certifications_list()), 1)

        # Analysis, roadmap, recommendations deleted
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(CareerRecommendation.query.filter_by(user_id=user.id).count(), 0)

        # Sidebar: Step 1 current, Steps 2, 3, 4 locked (no stale checkmarks!)
        badges = self._sidebar_badges(html)
        self.assertIn('is-active', badges[0])
        self.assertNotIn('is-done', badges[0])
        self.assertIn('is-locked', badges[1])
        self.assertNotIn('is-done', badges[1])
        self.assertIn('is-locked', badges[2])
        self.assertIn('is-locked', badges[3])

        # Direct access to Target Role, Skill Match, Roadmap blocked until 3+ skills added
        for locked_url in ['/career/', '/analysis/', '/roadmap/', '/roadmap/?view=careers']:
            r = self.client.get(locked_url, follow_redirects=False)
            self.assertEqual(r.status_code, 302, f'{locked_url} should be locked')
            self.assertIn('/profile', r.headers['Location'])

        # Re-add 3 skills -> does NOT auto-generate SkillAnalysis until user performs Skill Match
        self.client.post(
            '/profile/save',
            data={
                'full_name': user.full_name,
                'skills': json.dumps(['Python', 'Flask', 'SQL']),
                'action': 'save',
            },
            follow_redirects=False,
        )
        # Visit Dashboard too -> still must NOT auto-create SkillAnalysis
        self.client.get('/dashboard', follow_redirects=False)
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=user.id).count(), 0)

        # Now Target Role is unlocked again and shows completed!
        career_html = self.client.get('/career/', follow_redirects=False).get_data(as_text=True)
        badges_after = self._sidebar_badges(career_html)
        self.assertIn('is-done', badges_after[0])
        self.assertIn('is-done', badges_after[1])
        self.assertIn('is-locked', badges_after[3])

        # Perform Skill Match -> generates SkillAnalysis and unlocks Roadmap
        analysis_resp = self.client.get('/analysis/', follow_redirects=False)
        self.assertEqual(analysis_resp.status_code, 200)
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=user.id).count(), 1)
        roadmap_resp = self.client.get('/roadmap/', follow_redirects=False)
        self.assertEqual(roadmap_resp.status_code, 200)

    # ==================== 3. START OVER ====================

    def test_start_over_from_settings_resets_journey_and_preserves_account(self):
        dash_html = self.client.get('/dashboard', follow_redirects=False).get_data(as_text=True)
        self.assertIn('/settings', dash_html)

        settings_html = self.client.get('/settings', follow_redirects=False).get_data(as_text=True)
        self.assertIn('Start over', settings_html)
        self.assertIn('id="startOverModal"', settings_html)
        self.assertIn('Start your SkillSync journey over?', settings_html)
        self.assertIn(
            'This will clear your profile skills, target role, skill match and roadmap. Your account and other profile information will stay.',
            settings_html,
        )
        self.assertIn('Yes, start over', settings_html)

        resume_path = Resume.query.filter_by(user_id=self.user.id).first().file_path
        jd_path = JobDescription.query.filter_by(user_id=self.user.id).first().file_path

        resp = self.client.post('/settings/start-over', follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/profile', resp.headers['Location'])

        followed = self.client.get('/profile/', follow_redirects=False)
        html = followed.get_data(as_text=True)
        self.assertIn('Your SkillSync journey has been reset. Start by building your profile.', html)

        db.session.expire_all()
        user = db.session.get(User, self.user.id)
        self.assertIsNotNone(user)
        self.assertEqual(user.email, 'aarav@example.com')
        self.assertTrue(user.check_password('Pass1234'))
        self.assertIsNone(user.target_role)
        self.assertIsNone(user.get_active_target())

        # Cleared items
        self.assertEqual(user.profile.get_skills_list(), [])
        self.assertEqual(Resume.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(JobDescription.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=user.id).count(), 0)
        self.assertEqual(CareerRecommendation.query.filter_by(user_id=user.id).count(), 0)
        self.assertFalse(os.path.exists(resume_path))
        self.assertFalse(os.path.exists(jd_path))

        # Preserved profile items
        self.assertEqual(user.profile.phone, '+91 9000011111')
        self.assertEqual(user.profile.education_level, 'BCA')
        self.assertEqual(len(user.profile.get_projects_list()), 1)
        self.assertEqual(len(user.profile.get_experience_list()), 1)
        self.assertEqual(len(user.profile.get_certifications_list()), 1)

        # Sidebar: Step 1 current, Steps 2-4 locked
        badges = self._sidebar_badges(html)
        self.assertIn('is-active', badges[0])
        self.assertIn('is-locked', badges[1])
        self.assertIn('is-locked', badges[2])
        self.assertIn('is-locked', badges[3])

        # Other user completely untouched
        other = db.session.get(User, self.other_user.id)
        self.assertEqual(other.profile.get_skills_list(), ['Python', 'Flask', 'SQL', 'Docker'])
        self.assertEqual(other.target_role, 'Backend Cloud Engineer')
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=other.id).count(), 1)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=other.id).count(), 1)

        # Account login still works afterward
        self.client.post('/auth/logout', follow_redirects=False)
        relogin = self.login_as('aarav@example.com', 'Pass1234')
        self.assertEqual(relogin.status_code, 200)
        self.assertIn(b'Welcome back, Aarav Mehta!', relogin.data)

    # ==================== 4. JD CLEAR OPTIONS ====================

    def test_jd_paste_clear_button_and_uploaded_jd_remove_file(self):
        career_html = self.client.get('/career/?tab=upload', follow_redirects=False).get_data(as_text=True)
        self.assertIn('id="clearPasteJdBtn"', career_html)
        self.assertIn('backend_jd.txt', career_html)
        self.assertIn('id="removeUploadedJdFileBtn"', career_html)

        jd = self.user.get_active_target()
        jd_path = jd.file_path
        resume_path = Resume.query.filter_by(user_id=self.user.id).first().file_path

        # Remove uploaded JD file
        resp = self.client.post(f'/career/jd/remove-file/{jd.id}', follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/career', resp.headers['Location'])
        self.assertIn('tab=upload', resp.headers['Location'])

        db.session.expire_all()
        self.assertFalse(os.path.exists(jd_path))
        self.assertIsNone(db.session.get(JobDescription, jd.id))
        self.assertIsNone(db.session.get(User, self.user.id).target_role)
        # No stale analysis or roadmap left
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=self.user.id).count(), 0)
        # Profile resume untouched
        self.assertTrue(os.path.exists(resume_path))
        self.assertIsNotNone(Resume.query.filter_by(user_id=self.user.id).first())

        # User can upload a replacement JD immediately afterward
        doc = Document()
        doc.add_paragraph('Skills required: Python, Django, PostgreSQL, Docker')
        stream = io.BytesIO()
        doc.save(stream)
        stream.seek(0)
        upload_resp = self.client.post(
            '/career/jd/upload',
            data={
                'role_title': 'Django Developer',
                'company': 'NewCo',
                'jd_file': (stream, 'replacement_jd.docx'),
            },
            content_type='multipart/form-data',
            follow_redirects=True,
        )
        self.assertEqual(upload_resp.status_code, 200)
        self.assertIn(b'replacement_jd.docx', upload_resp.data)
        new_target = db.session.get(User, self.user.id).get_active_target()
        self.assertIsNotNone(new_target)
        self.assertEqual(new_target.role_title, 'Django Developer')

    # ==================== 5. SECURITY: METHOD, OWNERSHIP, CSRF ====================

    def test_destructive_routes_reject_get_and_cross_user_requests(self):
        for get_url in [
            '/profile/skills/clear',
            '/career/change-target-role',
            '/settings/start-over',
            '/career/jd/remove-file/1',
        ]:
            resp = self.client.get(get_url, follow_redirects=False)
            self.assertEqual(resp.status_code, 405, f'GET {get_url} must return 405')

        # Cross-user JD remove-file & delete blocked
        other_jd = self.other_user.get_active_target()
        resp_rm = self.client.post(f'/career/jd/remove-file/{other_jd.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized', resp_rm.data)
        self.assertIsNotNone(db.session.get(JobDescription, other_jd.id))

        other_resume = Resume.query.filter_by(user_id=self.other_user.id).first()
        resp_res = self.client.post(f'/profile/resume/delete/{other_resume.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized', resp_res.data)
        self.assertIsNotNone(db.session.get(Resume, other_resume.id))

    def test_csrf_enforced_when_enabled(self):
        csrf_app = create_app(CsrfEnabledResetTestConfig)
        csrf_client = csrf_app.test_client()
        with csrf_app.app_context():
            db.create_all()
            u = User(full_name='CSRF User', email='csrf@example.com')
            u.set_password('Pass1234')
            db.session.add(u)
            db.session.commit()
            p = UserProfile(user_id=u.id)
            p.set_skills_list(['Python', 'Flask', 'SQL'])
            db.session.add(p)
            db.session.commit()

            # Get login page to obtain session CSRF token
            login_page = csrf_client.get('/auth/login').get_data(as_text=True)
            m = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_page)
            self.assertIsNotNone(m)
            token = m.group(1)

            # POST login without CSRF fails with 400
            bad_login = csrf_client.post('/auth/login', data={'email': 'csrf@example.com', 'password': 'Pass1234'})
            self.assertEqual(bad_login.status_code, 400)

            # POST login with CSRF succeeds
            good_login = csrf_client.post(
                '/auth/login',
                data={'email': 'csrf@example.com', 'password': 'Pass1234', 'csrf_token': token},
                follow_redirects=True,
            )
            self.assertEqual(good_login.status_code, 200)

            # After login, fetch profile page for refreshed session CSRF token
            prof_html = csrf_client.get('/profile/?section=skills').get_data(as_text=True)
            m2 = re.search(r'name="csrf_token"\s+value="([^"]+)"', prof_html)
            self.assertIsNotNone(m2)
            new_token = m2.group(1)

            # POST clear skills without CSRF fails with 400 and preserves skills
            bad_clear = csrf_client.post('/profile/skills/clear')
            self.assertEqual(bad_clear.status_code, 400)
            self.assertEqual(db.session.get(User, u.id).profile.get_skills_list(), ['Python', 'Flask', 'SQL'])

            # POST clear skills with CSRF succeeds
            good_clear = csrf_client.post(
                '/profile/skills/clear',
                data={'csrf_token': new_token},
                follow_redirects=False,
            )
            self.assertEqual(good_clear.status_code, 302)
            db.session.expire_all()
            self.assertEqual(db.session.get(User, u.id).profile.get_skills_list(), [])

            db.session.remove()
            db.drop_all()

    # ==================== 6. BACKWARD NAVIGATION & FULL WORKFLOW AFTER RESET ====================

    def test_backward_navigation_and_full_workflow_completion_after_start_over(self):
        # Reset completely
        self.client.post('/settings/start-over', follow_redirects=False)

        # Step 1: Add 3 skills
        r1 = self.client.post(
            '/profile/save',
            data={
                'full_name': 'Aarav Mehta',
                'skills': json.dumps(['Python', 'Flask', 'SQL']),
                'action': 'save_and_continue',
            },
            follow_redirects=False,
        )
        self.assertEqual(r1.status_code, 302)
        self.assertIn('/career', r1.headers['Location'])

        # Step 2: Select predefined role
        r2 = self.client.post(
            '/career/select-predefined',
            data={'role_id': 'full-stack-python'},
            follow_redirects=False,
        )
        self.assertEqual(r2.status_code, 302)

        # Step 3: Skill Match
        r3 = self.client.get('/analysis/', follow_redirects=False)
        self.assertEqual(r3.status_code, 200)

        # Step 4: Roadmap
        r4 = self.client.get('/roadmap/', follow_redirects=False)
        self.assertEqual(r4.status_code, 200)

        # Backward navigation to completed steps works
        self.assertEqual(self.client.get('/profile/').status_code, 200)
        self.assertEqual(self.client.get('/career/').status_code, 200)
        self.assertEqual(self.client.get('/analysis/').status_code, 200)


if __name__ == '__main__':
    unittest.main()
