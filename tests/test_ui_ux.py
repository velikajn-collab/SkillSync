import json
import re
import unittest
from app import create_app
from config import Config
from extensions import db
from models import User, UserProfile, JobDescription


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False


class UIUXTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.user = User(full_name='Aarav Mehta', email='aarav@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)
        db.session.commit()

        profile = UserProfile(user_id=self.user.id)
        profile.set_skills_list(['Python', 'Flask', 'SQL', 'Docker'])
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user.id,
            role_title='Backend Cloud Engineer',
            source_type='pasted_text',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Kubernetes', 'AWS']),
            is_active=True
        )
        db.session.add(jd)
        self.user.target_role = 'Backend Cloud Engineer'
        db.session.commit()

        self.client.post('/auth/login', data={
            'email': 'aarav@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _extract_main_text(self, html):
        match = re.search(r'<main[^>]*>(.*?)</main>', html, re.S)
        main_html = match.group(1) if match else html
        return re.sub(r'<[^>]+>', ' ', main_html)

    def test_sidebar_items_order_and_user_footer_across_all_pages(self):
        routes = [
            ('/dashboard', 'Dashboard'),
            ('/profile/', 'Profile'),
            ('/career/', 'Target Role'),
            ('/analysis/', 'Skill Match'),
            ('/roadmap/', 'Roadmap'),
        ]
        expected_labels = ['Dashboard', 'Profile', 'Target Role', 'Skill Match', 'Roadmap']

        for url, expected_active in routes:
            resp = self.client.get(url, follow_redirects=True)
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

            # Desktop sidebar and mobile offcanvas present
            self.assertIn('id="desktopSidebar"', html)
            self.assertIn('id="sidebarToggleBtn"', html)
            self.assertIn('id="mobileSidebarOffcanvas"', html)

            # Extract desktop nav labels in exact order
            desktop_section = html.split('id="desktopSidebar"')[1].split('</aside>')[0]
            labels = re.findall(r'<span class="sidebar-label">([^<]+)</span>', desktop_section)
            self.assertEqual(labels, expected_labels + ['Sign Out'])

            # Sidebar bottom no longer displays user name/email; Settings, Sign Out modal trigger & reusable modal present
            self.assertNotIn('Aarav Mehta', desktop_section)
            self.assertNotIn('aarav@example.com', desktop_section)
            self.assertIn('/settings', desktop_section)
            self.assertIn('data-bs-target="#signOutModal"', desktop_section)
            self.assertIn('id="signOutModal"', html)
            self.assertIn('action="/auth/logout"', html)

            # Active state matches current page
            active_matches = re.findall(
                r'class="sidebar-link active[^"]*"[^>]*aria-label="([^"]+)"',
                desktop_section
            )
            self.assertEqual(active_matches, [expected_active])

    def test_no_technical_jargon_or_phase_labels_in_rendered_pages(self):
        forbidden_phrases = [
            'Phase 1', 'Phase 2', 'Phase 3', 'Phase 4', 'Phase 5', 'Phase 6',
            'Profile Management &amp; Resume Parsing',
            'Unified Career Role &amp; Job Description Hub',
            'Skill Gap Analysis &amp; Match Score',
            'Confirmed Skills',
            'Competency Evaluation Summary',
            'Substantial Skill Gap',
            'Matched Skills',
            'Missing Skills',
            'Transferable Competencies',
            'Upload &amp; Extract Skills',
            'BCA Final Year Project',
            'Built with Flask',
        ]

        for url in ['/dashboard', '/profile/', '/career/', '/analysis/', '/roadmap/', '/roadmap/?view=careers']:
            resp = self.client.get(url, follow_redirects=True)
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            for phrase in forbidden_phrases:
                self.assertNotIn(phrase, html, f'Found "{phrase}" on {url}')
            visible_text = self._extract_main_text(html)
            self.assertNotIn('benchmark', visible_text.lower(), f'Found "benchmark" on {url}')

    def test_new_friendly_wording_present(self):
        profile_html = self.client.get('/profile/', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Your Profile', profile_html)
        self.assertIn('Your Skills', profile_html)
        self.assertIn('Upload resume', profile_html)

        career_html = self.client.get('/career/', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Choose Your Target Role', career_html)

        analysis_html = self.client.get('/analysis/', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Your Skill Match', analysis_html)
        self.assertIn('How well you match', analysis_html)
        self.assertIn('Skills you have', analysis_html)
        self.assertIn('Needs improvement', analysis_html)
        self.assertIn('Skills to learn', analysis_html)
        self.assertNotIn('Other skills you have', analysis_html)

    def test_no_repeated_target_role_or_active_target_or_counts(self):
        for url in ['/dashboard', '/career/', '/analysis/', '/roadmap/']:
            html = self.client.get(url, follow_redirects=True).get_data(as_text=True)
            main_text = self._extract_main_text(html)
            self.assertEqual(
                main_text.count('Backend Cloud Engineer'),
                1,
                f'Expected target role once on {url}, found {main_text.count("Backend Cloud Engineer")}'
            )
            if url != '/dashboard':
                self.assertEqual(
                    main_text.count('Active Target'),
                    1,
                    f'Expected "Active Target" once on {url}, found {main_text.count("Active Target")}'
                )

        # On Skill Match page, summary counts and score label appear only once
        analysis_html = self.client.get('/analysis/', follow_redirects=True).get_data(as_text=True)
        analysis_text = self._extract_main_text(analysis_html)
        self.assertEqual(analysis_text.count('3 skills you have'), 1)
        self.assertEqual(analysis_text.count('1 need improvement'), 1)
        self.assertEqual(analysis_text.count('1 to learn'), 1)
        self.assertEqual(analysis_text.count('Getting there'), 1)
        self.assertNotIn('Confirmed', analysis_text)
        self.assertNotIn('Gaps', analysis_text)

    def test_sidebar_dashboard_above_four_steps(self):
        html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        desktop_section = html.split('id="desktopSidebar"')[1].split('id="mobileSidebarOffcanvas"')[0]
        self.assertIn('4-Step Guide', desktop_section)
        self.assertLess(
            desktop_section.index('Dashboard'),
            desktop_section.index('4-Step Guide')
        )
        self.assertLess(
            desktop_section.index('4-Step Guide'),
            desktop_section.index('Profile')
        )

    def test_guided_stepper_and_step_footer_navigation(self):
        step_routes = [
            ('/profile/', 'Profile', 'Step 1'),
            ('/career/', 'Target Role', 'Step 2'),
            ('/analysis/', 'Skill Match', 'Step 3'),
            ('/roadmap/', 'Roadmap', 'Step 4'),
        ]
        for url, expected_title, expected_kicker in step_routes:
            html = self.client.get(url, follow_redirects=True).get_data(as_text=True)
            self.assertIn('class="guided-stepper mb-4"', html)
            self.assertIn('class="step-nav-footer', html)
            current_match = re.search(
                r'<a[^>]*class="guided-step-item is-current[^"]*"[^>]*aria-current="step"[^>]*>(.*?)</a>',
                html,
                re.S
            )
            self.assertIsNotNone(current_match, f'Missing current step indicator on {url}')
            self.assertIn(expected_kicker, current_match.group(1))
            self.assertIn(expected_title, current_match.group(1))

    def test_step1_save_and_continue_requires_three_skills_degree_optional(self):
        # Fewer than 3 skills -> stays on Step 1 with warning
        resp_two = self.client.post('/profile/save', data={
            'education_level': '',
            'skills': json.dumps(['Python', 'SQL']),
            'action': 'save_and_continue'
        }, follow_redirects=False)
        self.assertEqual(resp_two.status_code, 302)
        self.assertIn('/profile', resp_two.headers['Location'])

        followed_two = self.client.get('/profile/', follow_redirects=True)
        self.assertIn(b'at least 3 skills', followed_two.data)

        # Exactly 3 skills and blank Degree / Qualification -> succeeds and redirects to Step 2
        resp_three = self.client.post('/profile/save', data={
            'education_level': '',
            'skills': json.dumps(['Python', 'SQL', 'Flask']),
            'action': 'save_and_continue'
        }, follow_redirects=False)
        self.assertEqual(resp_three.status_code, 302)
        self.assertIn('/career', resp_three.headers['Location'])

    def test_step2_jd_sync_save_and_continue_redirects_to_analysis(self):
        jd = JobDescription.query.filter_by(user_id=self.user.id, is_active=True).first()
        resp = self.client.post('/career/jd/sync-skills', data={
            'jd_id': jd.id,
            'role_title': 'Backend Cloud Engineer',
            'approved_skills': json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
            'action': 'save_and_continue'
        }, follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/analysis', resp.headers['Location'])

    def test_target_role_has_two_tabs_and_single_continue_button(self):
        html = self.client.get('/career/', follow_redirects=True).get_data(as_text=True)
        main_match = re.search(r'<main[^>]*>(.*?)</main>', html, re.S)
        self.assertIsNotNone(main_match)
        main_html = main_match.group(1)

        # Exactly two tabs: Career Roles and Job Description
        tabs_nav_match = re.search(
            r'<ul[^>]*id="careerModeTabs"[^>]*>(.*?)</ul>',
            main_html,
            re.S,
        )
        self.assertIsNotNone(tabs_nav_match)
        tabs_nav_html = tabs_nav_match.group(1)
        tab_buttons = re.findall(
            r'<button[^>]*role="tab"[^>]*>(.*?)</button>',
            tabs_nav_html,
            re.S,
        )
        tab_labels = [re.sub(r'<[^>]+>', ' ', t).strip() for t in tab_buttons]
        self.assertEqual(tab_labels, ['Career Roles', 'Job Description'])
        self.assertNotIn('Paste Job Description', tabs_nav_html)
        self.assertNotIn('Upload Job Description', tabs_nav_html)

        # Top action area contains only Edit Required Skills and Change target role
        top_actions_match = re.search(
            r'id="targetTopActions"[^>]*>(.*?)</div>',
            main_html,
            re.S,
        )
        self.assertIsNotNone(top_actions_match)
        top_actions_html = top_actions_match.group(1)
        self.assertIn('Edit Required Skills', top_actions_html)
        self.assertIn('Change target role', top_actions_html)
        self.assertNotIn('Continue to Step 3', top_actions_html)
        self.assertNotIn('Continue to Skill Match', top_actions_html)
        self.assertNotIn('View File', top_actions_html)

        # Exactly one Continue to Step 3 button at the bottom of the page
        self.assertEqual(main_html.count('Continue to Step 3'), 1)
        footer_match = re.search(r'<div class="step-nav-footer[^"]*"[^>]*>(.*?)</div>', main_html, re.S)
        self.assertIsNotNone(footer_match)
        self.assertIn('Continue to Step 3', footer_match.group(1))

    def test_audit_all_six_pages_for_duplicate_actions_and_nav_integrity(self):
        # Ensure analysis & roadmap exist so all 6 pages render their full active states
        self.client.get('/analysis/', follow_redirects=True)
        self.client.get('/roadmap/', follow_redirects=True)

        # 1. Dashboard
        dash_html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        self.assertIn('id="desktopSidebar"', dash_html)
        self.assertIn('class="dashboard-timeline', dash_html)

        # 2. Profile
        prof_html = self.client.get('/profile/', follow_redirects=True).get_data(as_text=True)
        prof_main = re.search(r'<main[^>]*>(.*?)</main>', prof_html, re.S).group(1)
        self.assertEqual(prof_main.count('id="saveProfileBtn"'), 1)
        self.assertEqual(prof_main.count('id="saveAndContinueBtn"'), 1)
        self.assertEqual(prof_main.count('id="backToDashboardLink"'), 1)

        # 3. Target Role
        career_html = self.client.get('/career/', follow_redirects=True).get_data(as_text=True)
        career_main = re.search(r'<main[^>]*>(.*?)</main>', career_html, re.S).group(1)
        self.assertEqual(career_main.count('Continue to Step 3'), 1)
        self.assertEqual(career_main.count('Analyze &amp; Extract Required Skills'), 1)
        # Only one link to /analysis/ inside <main> (excluding guided stepper)
        career_without_stepper = re.sub(r'<nav class="guided-stepper.*?</nav>', '', career_main, flags=re.S)
        self.assertEqual(career_without_stepper.count('href="/analysis/"'), 1)

        # 4. Skill Match
        analysis_html = self.client.get('/analysis/', follow_redirects=True).get_data(as_text=True)
        analysis_main = re.search(r'<main[^>]*>(.*?)</main>', analysis_html, re.S).group(1)
        self.assertNotIn('View Learning Roadmap', analysis_main)
        self.assertEqual(analysis_main.count('Continue to Step 4'), 1)
        analysis_without_stepper_or_modal = re.sub(
            r'<nav class="guided-stepper.*?</nav>|<div class="modal fade" id="changeTargetRoleModal".*?</div>\s*</div>\s*</div>\s*</div>',
            '',
            analysis_main,
            flags=re.S,
        )
        self.assertEqual(analysis_without_stepper_or_modal.count('href="/roadmap/"'), 1)
        self.assertEqual(analysis_without_stepper_or_modal.count('Refresh Match'), 1)
        self.assertEqual(analysis_without_stepper_or_modal.count('id="changeTargetRoleBtn"'), 1)

        # 5. Roadmap (both tabs)
        roadmap_html = self.client.get('/roadmap/', follow_redirects=True).get_data(as_text=True)
        roadmap_main = re.search(r'<main[^>]*>(.*?)</main>', roadmap_html, re.S).group(1)
        self.assertNotIn('View Skill Match', roadmap_main)
        self.assertEqual(roadmap_main.count('Back to Step 3: Skill Match'), 1)
        self.assertEqual(roadmap_main.count('Back to Dashboard'), 1)
        roadmap_without_stepper = re.sub(r'<nav class="guided-stepper.*?</nav>', '', roadmap_main, flags=re.S)
        self.assertEqual(roadmap_without_stepper.count('href="/analysis/"'), 1)

        careers_html = self.client.get('/roadmap/?view=careers', follow_redirects=True).get_data(as_text=True)
        careers_main = re.search(r'<main[^>]*>(.*?)</main>', careers_html, re.S).group(1)
        self.assertEqual(careers_main.count('Refresh Matches'), 1)
        self.assertEqual(careers_main.count('Back to Step 3: Skill Match'), 1)
        self.assertEqual(careers_main.count('Back to Dashboard'), 1)

        # 6. Settings
        settings_html = self.client.get('/settings', follow_redirects=True).get_data(as_text=True)
        settings_main = re.search(r'<main[^>]*>(.*?)</main>', settings_html, re.S).group(1)
        self.assertEqual(settings_main.count('id="startOverBtn"'), 1)

        # Sidebar links & step tracker preserved across workflow pages
        for page_html in (prof_html, career_html, analysis_html, roadmap_html):
            self.assertIn('id="desktopSidebar"', page_html)
            self.assertIn('class="guided-stepper', page_html)


if __name__ == '__main__':
    unittest.main()
