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
from models import JobDescription, Resume, User, UserProfile
from modules.analysis.engine import get_or_compute_analysis
from modules.roadmap.engine import get_or_generate_career_recommendations, get_or_generate_roadmap
from modules.workflow import get_workflow_status


class DashboardTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_dashboard_test_resumes')
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_dashboard_test_jds')


class DashboardSimplificationTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(DashboardTestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(self.app.config['JD_UPLOAD_FOLDER'], exist_ok=True)

        self.user = User(full_name='Ananya Sharma', email='ananya@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)
        db.session.commit()

        self.client.post('/auth/login', data={
            'email': 'ananya@example.com',
            'password': 'Pass1234',
        }, follow_redirects=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _main_html(self, html):
        match = re.search(r'<main[^>]*>(.*?)</main>', html, re.S)
        return match.group(1) if match else html

    def _banner_html(self, main_html):
        banner_match = re.search(
            r'<section[^>]*class="hero-welcome-banner[^"]*"[^>]*>(.*?)</section>',
            main_html,
            re.S,
        )
        self.assertIsNotNone(banner_match, 'Welcome banner <section> not found on dashboard')
        return banner_match.group(1)

    def _timeline_steps(self, main_html):
        nav_match = re.search(
            r'<nav[^>]*class="dashboard-timeline[^"]*"[^>]*>(.*?)</nav>',
            main_html,
            re.S,
        )
        self.assertIsNotNone(nav_match, 'Progress timeline <nav> not found on dashboard')
        return re.findall(
            r'<li\s+class="dashboard-timeline-step\s+([^"]+)"[^>]*>(.*?)</li>',
            nav_match.group(1),
            re.S,
        )

    def test_new_user_dashboard_structure_locked_steps_and_server_guard(self):
        resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        main = self._main_html(html)

        # Welcome banner in fresh-start state: greeting, fresh-start subtitle, and Profile CTA link
        banner_html = self._banner_html(main)
        self.assertIn('Welcome back, Ananya Sharma!', banner_html)
        self.assertIn('It only takes a few minutes.', banner_html)
        self.assertIn('Start by creating your profile', banner_html)
        self.assertIn('href="/profile/"', banner_html)
        self.assertIn('bi-arrow-right', banner_html)
        self.assertNotIn('quick look at your learning progress', banner_html)

        # User details card in right column without Edit Profile / Settings buttons
        aside_match = re.search(r'<aside[^>]*aria-label="User details"[^>]*>(.*?)</aside>', main, re.S)
        self.assertIsNotNone(aside_match)
        aside_html = aside_match.group(1)
        self.assertIn('AS', aside_html)
        self.assertIn('Ananya Sharma', aside_html)
        self.assertIn('ananya@example.com', aside_html)
        self.assertIn('Not added yet', aside_html)
        self.assertNotIn('Edit Profile &amp; Resume', main)
        self.assertNotIn('Settings &amp; Reset Options', main)

        # Deleted sections remain absent
        self.assertNotIn('Your Skill Match', main)
        self.assertNotIn('Recommended Career Roles', main)
        self.assertNotIn('4-Step Guided Flow', main)

        # Restored Personalized Learning Roadmap in left column below progress tracker
        self.assertIn('Personalized Learning Roadmap', main)
        self.assertIn('Step-by-step resources for the skills you need next.', main)
        self.assertIn('Awaiting Career Target', main)
        self.assertIn('Add Skills First', main)
        self.assertLess(main.index('dashboard-timeline'), main.index('Personalized Learning Roadmap'))
        self.assertLess(main.index('col-lg-8'), main.index('col-lg-4'))
        self.assertLess(main.index('Personalized Learning Roadmap'), main.index('aria-label="User details"'))

        # Exactly 4 tracker steps & STEP 1..4 labels before step names
        steps = self._timeline_steps(main)
        self.assertEqual(len(steps), 4)
        labels = re.findall(r'<span class="dashboard-timeline-step-label">([^<]+)</span>', main)
        self.assertEqual(labels, ['STEP 1', 'STEP 2', 'STEP 3', 'STEP 4'])

        cls1, body1 = steps[0]
        self.assertIn('is-current', cls1)
        self.assertIn('href="/profile/"', body1)
        self.assertIn('class="dashboard-timeline-trigger dashboard-timeline-link"', body1)
        self.assertIn('dashboard-timeline-circle', body1)
        self.assertIn('<span>1</span>', body1)
        body1_text = body1.split('dashboard-timeline-body')[1]
        self.assertIn('STEP 1', body1_text)
        self.assertIn('Profile', body1_text)
        self.assertLess(body1_text.index('STEP 1'), body1_text.index('Profile'))
        self.assertIn('Add your skills', body1_text)
        # Whole step is single <a> wrapping circle + body, with no nested buttons
        self.assertNotIn('<button', body1)

        expected_locked = [
            ('STEP 2', 'Target Role', 'Choose a target role'),
            ('STEP 3', 'Skill Match', 'Analysis pending'),
            ('STEP 4', 'Roadmap', 'Complete your skill match'),
        ]
        for (cls, body), (step_lbl, title, status) in zip(steps[1:], expected_locked):
            self.assertIn('is-locked', cls)
            body_text = body.split('dashboard-timeline-body')[1]
            self.assertIn(step_lbl, body_text)
            self.assertIn(title, body_text)
            self.assertLess(body_text.index(step_lbl), body_text.index(title))
            self.assertIn(status, body_text)
            self.assertIn('bi-lock-fill', body)
            self.assertIn('data-locked-step="true"', body)
            self.assertIn('aria-disabled="true"', body)
            self.assertNotIn('<a ', body)
            self.assertNotIn('href=', body)

        # Locked step toast feedback present
        self.assertIn('id="lockedStepToast"', html)
        self.assertIn('Complete the previous step first.', html)
        self.assertIn('.dashboard-timeline-locked-trigger', html)

        # Server-side workflow guard still blocks locked routes
        for locked_url in ['/career/', '/analysis/', '/roadmap/']:
            guard_resp = self.client.get(locked_url, follow_redirects=False)
            self.assertEqual(guard_resp.status_code, 302, f'{locked_url} must remain guarded')

    def test_partially_completed_user_roadmap_waiting_and_tappable_steps(self):
        profile = UserProfile(
            user_id=self.user.id,
            education_level='BCA',
            institution='City College',
        )
        profile.set_skills_list(['Python', 'SQL', 'Git', 'HTML5'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user.id,
            role_title='Full Stack Python Developer',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
            is_active=True,
        )
        db.session.add(jd)
        self.user.target_role = 'Full Stack Python Developer'
        db.session.commit()

        html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        main = self._main_html(html)

        # Normal welcome banner: greeting + normal subtitle, zero buttons/links
        banner_html = self._banner_html(main)
        self.assertIn('Welcome back, Ananya Sharma!', banner_html)
        self.assertIn('quick look at your learning progress', banner_html)
        self.assertNotIn('Start by creating your profile', banner_html)
        self.assertNotIn('<a ', banner_html)
        self.assertNotIn('<button', banner_html)

        steps = self._timeline_steps(main)

        # Steps 1-3 unlocked whole-step links; Step 4 locked trigger; all STEP 1..4 labels ordered
        labels = re.findall(r'<span class="dashboard-timeline-step-label">([^<]+)</span>', main)
        self.assertEqual(labels, ['STEP 1', 'STEP 2', 'STEP 3', 'STEP 4'])

        self.assertIn('is-done', steps[0][0])
        self.assertIn('bi-check-lg', steps[0][1])
        b0 = steps[0][1].split('dashboard-timeline-body')[1]
        self.assertLess(b0.index('STEP 1'), b0.index('Profile'))
        self.assertIn('href="/profile/"', steps[0][1])
        self.assertIn('4 skills added', steps[0][1])

        self.assertIn('is-done', steps[1][0])
        self.assertIn('bi-check-lg', steps[1][1])
        b1 = steps[1][1].split('dashboard-timeline-body')[1]
        self.assertLess(b1.index('STEP 2'), b1.index('Target Role'))
        self.assertIn('href="/career/"', steps[1][1])
        self.assertIn('Full Stack Python Developer', steps[1][1])

        self.assertIn('is-current', steps[2][0])
        self.assertIn('<span>3</span>', steps[2][1])
        b2 = steps[2][1].split('dashboard-timeline-body')[1]
        self.assertLess(b2.index('STEP 3'), b2.index('Skill Match'))
        self.assertIn('href="/analysis/"', steps[2][1])
        self.assertIn('Analysis pending', steps[2][1])

        self.assertIn('is-locked', steps[3][0])
        self.assertIn('bi-lock-fill', steps[3][1])
        b3 = steps[3][1].split('dashboard-timeline-body')[1]
        self.assertLess(b3.index('STEP 4'), b3.index('Roadmap'))
        self.assertIn('data-locked-step="true"', steps[3][1])
        self.assertNotIn('<a ', steps[3][1])

        # Restored roadmap waiting-for-skill-match state
        self.assertIn('Roadmap Waiting for Skill Match', main)
        self.assertIn('Check your Skill Match first to generate your personalized learning roadmap.', main)
        self.assertIn('Check Skill Match', main)

    def test_completed_user_restored_roadmap_filled_state_and_all_steps_tappable(self):
        profile = UserProfile(
            user_id=self.user.id,
            education_level='B.Tech',
            institution='Tech University',
        )
        profile.set_skills_list(['Python', 'SQL', 'Git'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user.id,
            role_title='Backend Developer',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
            is_active=True,
        )
        db.session.add(jd)
        self.user.target_role = 'Backend Developer'
        db.session.commit()

        get_or_compute_analysis(self.user)
        get_or_generate_roadmap(self.user)

        resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        main = self._main_html(html)
        steps = self._timeline_steps(main)

        # All 4 steps unlocked & clickable via whole-step <a>
        for idx, expected_href in enumerate(['/profile/', '/career/', '/analysis/', '/roadmap/']):
            self.assertIn('is-done', steps[idx][0])
            self.assertIn('bi-check-lg', steps[idx][1])
            self.assertIn(f'href="{expected_href}"', steps[idx][1])
            self.assertIn('dashboard-timeline-link', steps[idx][1])
            self.assertNotIn('<button', steps[idx][1])

        # Restored original filled roadmap section & buttons
        self.assertIn('Personalized Learning Roadmap', main)
        self.assertIn('Open Roadmap', main)
        self.assertIn('roadmap-step-badge', main)
        self.assertIn('Docker', main)
        self.assertIn('Flask', main)
        self.assertIn('Resource', main)
        self.assertIn('Showing 2 of 2 steps', main)
        self.assertIn('View All Steps', main)
        self.assertIn('href="/roadmap/"', main)

        # Other pages & sidebar unchanged
        self.assertIn('/settings', html)
        self.assertEqual(self.client.get('/settings').status_code, 200)
        analysis_html = self.client.get('/analysis/').get_data(as_text=True)
        self.assertIn('Skills you have', analysis_html)
        self.assertIn('Needs improvement', analysis_html)
        self.assertIn('Skills to learn', analysis_html)
        careers_html = self.client.get('/roadmap/?view=careers').get_data(as_text=True)
        self.assertIn('Career Roles Matched to Your Skills', careers_html)

    def test_timeline_hover_focus_and_responsive_css_present(self):
        css_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'css', 'style.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()
        self.assertIn('.dashboard-timeline-list', css)
        self.assertIn('.dashboard-timeline-step-label', css)
        self.assertIn('.dashboard-timeline-step.is-done .dashboard-timeline-step-label', css)
        self.assertIn('.dashboard-timeline-step.is-current .dashboard-timeline-step-label', css)
        self.assertIn('.dashboard-timeline-step.is-locked .dashboard-timeline-step-label', css)
        self.assertIn('text-transform: uppercase', css)
        self.assertIn('white-space: nowrap', css)
        self.assertIn('a.dashboard-timeline-link:hover', css)
        self.assertIn('a.dashboard-timeline-link:focus-visible', css)
        self.assertIn('button.dashboard-timeline-locked-trigger:focus-visible', css)
        self.assertIn('grid-template-columns: repeat(4, minmax(0, 1fr))', css)
        self.assertIn('@media (prefers-reduced-motion: reduce)', css)

    def test_fresh_start_banner_brand_new_user(self):
        # Another user has saved skills; must not affect the logged-in user's banner
        other = User(full_name='Other User', email='other@example.com')
        other.set_password('Pass1234')
        db.session.add(other)
        db.session.commit()
        other_profile = UserProfile(user_id=other.id)
        other_profile.set_skills_list(['Python', 'SQL', 'Docker'])
        db.session.add(other_profile)
        db.session.commit()

        brand_new = User(full_name='Riya Kapoor', email='riya@example.com')
        brand_new.set_password('Pass1234')
        db.session.add(brand_new)
        db.session.commit()

        self.client.post('/auth/logout', follow_redirects=False)
        self.client.post('/auth/login', data={
            'email': 'riya@example.com',
            'password': 'Pass1234',
        }, follow_redirects=True)

        resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        main = self._main_html(resp.get_data(as_text=True))
        banner_html = self._banner_html(main)

        self.assertIn('Welcome back, Riya Kapoor!', banner_html)
        self.assertIn('It only takes a few minutes.', banner_html)
        self.assertIn('Start by creating your profile', banner_html)
        self.assertIn('href="/profile/"', banner_html)
        self.assertIn('bi-arrow-right', banner_html)
        self.assertNotIn('quick look at your learning progress', banner_html)

    def test_fresh_start_banner_after_start_over(self):
        profile = UserProfile(user_id=self.user.id, education_level='BCA')
        profile.set_skills_list(['Python', 'Flask', 'SQL', 'Docker'])
        db.session.add(profile)
        jd = JobDescription(
            user_id=self.user.id,
            role_title='Backend Developer',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
            is_active=True,
        )
        db.session.add(jd)
        self.user.target_role = 'Backend Developer'
        db.session.commit()
        get_or_compute_analysis(self.user)
        get_or_generate_roadmap(self.user)
        get_or_generate_career_recommendations(self.user)

        # Perform existing Start Over action
        reset_resp = self.client.post('/settings/start-over', follow_redirects=False)
        self.assertEqual(reset_resp.status_code, 302)

        # Open Dashboard
        dash_resp = self.client.get('/dashboard', follow_redirects=True)
        self.assertEqual(dash_resp.status_code, 200)
        main = self._main_html(dash_resp.get_data(as_text=True))
        banner_html = self._banner_html(main)

        self.assertIn('Welcome back, Ananya Sharma!', banner_html)
        self.assertIn('It only takes a few minutes.', banner_html)
        self.assertIn('Start by creating your profile', banner_html)
        self.assertIn('href="/profile/"', banner_html)
        self.assertIn('bi-arrow-right', banner_html)

        # Step 1 is current according to existing workflow status function & timeline
        db.session.expire_all()
        refreshed_user = db.session.get(User, self.user.id)
        wf = get_workflow_status(refreshed_user)
        self.assertEqual(wf['skills_count'], 0)
        self.assertFalse(wf['step1_done'])
        self.assertEqual(wf['current_step'], 1)
        steps = self._timeline_steps(main)
        self.assertIn('is-current', steps[0][0])

    def test_fresh_start_banner_hidden_after_saving_one_skill(self):
        # Confirm fresh-start state initially
        initial_main = self._main_html(self.client.get('/dashboard').get_data(as_text=True))
        self.assertIn('Start by creating your profile', self._banner_html(initial_main))

        # Save exactly one skill to the profile
        save_resp = self.client.post('/profile/save', data={
            'full_name': 'Ananya Sharma',
            'skills': json.dumps(['Python']),
            'action': 'save',
        }, follow_redirects=False)
        self.assertEqual(save_resp.status_code, 302)

        # Reload Dashboard
        dash_html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        main = self._main_html(dash_html)
        banner_html = self._banner_html(main)

        self.assertIn('Welcome back, Ananya Sharma!', banner_html)
        self.assertIn('quick look at your learning progress', banner_html)
        self.assertNotIn('It only takes a few minutes.', banner_html)
        self.assertNotIn('Start by creating your profile', banner_html)
        self.assertNotIn('<a ', banner_html)
        self.assertNotIn('<button', banner_html)

    def test_fresh_start_banner_remains_visible_with_unsaved_extracted_skills(self):
        doc = Document()
        doc.add_paragraph('Experienced with Python, Flask, SQL, Docker, and Git.')
        stream = io.BytesIO()
        doc.save(stream)
        stream.seek(0)

        upload_resp = self.client.post(
            '/profile/resume/upload',
            data={'resume_file': (stream, 'candidate_resume.docx')},
            content_type='multipart/form-data',
            follow_redirects=False,
        )
        self.assertEqual(upload_resp.status_code, 302)

        # Confirm extracted skill suggestions exist on Resume, while profile still has 0 saved skills
        resume = Resume.query.filter_by(user_id=self.user.id).first()
        self.assertIsNotNone(resume)
        self.assertGreater(len(resume.get_skills_list()), 0)
        db.session.expire_all()
        user_profile = db.session.get(User, self.user.id).profile
        self.assertEqual(user_profile.get_skills_list() if user_profile else [], [])

        # Dashboard must still show fresh-start banner and CTA
        dash_html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        main = self._main_html(dash_html)
        banner_html = self._banner_html(main)

        self.assertIn('Welcome back, Ananya Sharma!', banner_html)
        self.assertIn('It only takes a few minutes.', banner_html)
        self.assertIn('Start by creating your profile', banner_html)
        self.assertIn('href="/profile/"', banner_html)

        # Clean up uploaded temp resume file
        if resume.file_path and os.path.exists(resume.file_path):
            os.remove(resume.file_path)

    def test_fresh_start_banner_hidden_for_existing_user(self):
        existing_user = User(full_name='Kabir Verma', email='kabir@example.com')
        existing_user.set_password('Pass1234')
        db.session.add(existing_user)
        db.session.commit()
        profile = UserProfile(user_id=existing_user.id)
        profile.set_skills_list(['SQL'])
        db.session.add(profile)
        db.session.commit()

        self.client.post('/auth/logout', follow_redirects=False)
        self.client.post('/auth/login', data={
            'email': 'kabir@example.com',
            'password': 'Pass1234',
        }, follow_redirects=True)

        dash_html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        main = self._main_html(dash_html)
        banner_html = self._banner_html(main)

        self.assertIn('Welcome back, Kabir Verma!', banner_html)
        self.assertIn('quick look at your learning progress', banner_html)
        self.assertNotIn('It only takes a few minutes.', banner_html)
        self.assertNotIn('Start by creating your profile', banner_html)
        self.assertNotIn('<a ', banner_html)
        self.assertNotIn('<button', banner_html)

    def test_fresh_start_banner_css_rules_present(self):
        css_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'css', 'style.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()
        self.assertIn('.hero-welcome-inner', css)
        self.assertIn('.hero-fresh-start-btn', css)
        self.assertIn('.hero-fresh-start-btn:hover', css)
        self.assertIn('.hero-fresh-start-btn:focus-visible', css)
        self.assertIn('min-height: 44px', css)
        self.assertIn('width: 100%', css)


if __name__ == '__main__':
    unittest.main()
