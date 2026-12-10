import json
import os
import re
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from unittest.mock import patch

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


class SettingsTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_settings_test_resumes')
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_settings_test_jds')


class CsrfSettingsTestConfig(SettingsTestConfig):
    WTF_CSRF_ENABLED = True


class SettingsAccountThemeTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(SettingsTestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(self.app.config['JD_UPLOAD_FOLDER'], exist_ok=True)

        self.user = User(full_name='Aarav Mehta', email='aarav@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)

        self.other_user = User(full_name='Diya Rao', email='diya@example.com')
        self.other_user.set_password('OtherPass123')
        db.session.add(self.other_user)
        db.session.commit()

        self._seed_user_data(self.user, 'u1')
        self._seed_user_data(self.other_user, 'u2')

        self.login_as('aarav@example.com', 'Pass1234')

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _seed_user_data(self, user, prefix):
        profile = UserProfile(
            user_id=user.id,
            phone='+91 9000011111',
            education_level='BCA',
            specialization='Cloud Computing',
            institution=f'{prefix} College',
            graduation_year='2026',
            projects=json.dumps([{'title': f'{prefix} Project', 'tech': 'Python', 'description': 'API'}]),
            experience=json.dumps([{'role': f'{prefix} Intern', 'organization': 'Acme', 'duration': '3m', 'description': 'Backend'}]),
            certifications=json.dumps([{'name': f'{prefix} Cert', 'issuer': 'Coursera', 'year': '2025'}]),
        )
        profile.set_skills_list(['Python', 'Flask', 'SQL', 'Docker'])
        db.session.add(profile)

        resume_name = f'user_{user.id}_{prefix}_resume.docx'
        resume_path = os.path.join(self.app.config['UPLOAD_FOLDER'], resume_name)
        with open(resume_path, 'wb') as f:
            f.write(b'resume-content')
        resume = Resume(
            user_id=user.id,
            original_filename=f'{prefix}_resume.docx',
            stored_filename=resume_name,
            file_path=resume_path,
            file_size=14,
            extracted_text='Python Flask SQL Docker',
            extracted_skills=json.dumps(['Python', 'Flask', 'SQL', 'Docker']),
        )
        db.session.add(resume)

        jd_name = f'user_{user.id}_{prefix}_jd.txt'
        jd_path = os.path.join(self.app.config['JD_UPLOAD_FOLDER'], jd_name)
        with open(jd_path, 'w', encoding='utf-8') as f:
            f.write('Required: Python, Flask, SQL, Kubernetes')
        jd = JobDescription(
            user_id=user.id,
            role_title=f'{prefix} Backend Engineer',
            company=f'{prefix}Corp',
            source_type='uploaded_file',
            original_filename=f'{prefix}_jd.txt',
            stored_filename=jd_name,
            file_path=jd_path,
            file_size=40,
            raw_text='Required: Python, Flask, SQL, Kubernetes',
            required_skills=json.dumps(['Python', 'Flask', 'SQL', 'Kubernetes']),
            is_active=True,
        )
        db.session.add(jd)
        user.target_role = jd.role_title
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

    # ==================== A. SETTINGS LAYOUT ====================

    def test_settings_flat_layout_heading_sections_and_actions(self):
        resp = self.client.get('/settings', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        main = re.search(r'<main[^>]*>(.*?)</main>', html, re.S).group(1)

        # Heading is Settings; old description and breadcrumb removed
        h1_match = re.search(r'<h1[^>]*>(.*?)</h1>', main, re.S)
        self.assertIsNotNone(h1_match)
        self.assertEqual(re.sub(r'<[^>]+>', '', h1_match.group(1)).strip(), 'Settings')
        self.assertNotIn('Manage your account overview and reset options', main)
        self.assertNotIn('aria-label="breadcrumb"', main)

        # Flat layout without old card wrappers
        self.assertIn('class="settings-page"', main)
        self.assertNotIn('skillsync-card', main)

        # Exact section order: Account -> Appearance -> Delete account -> Reset
        titles = re.findall(r'<h2 class="settings-section-title"[^>]*>([^<]+)</h2>', main)
        self.assertEqual(titles, ['Account', 'Appearance', 'Delete account', 'Reset'])

        # Account details & actions
        self.assertIn('AM', main)
        self.assertIn('Aarav Mehta', main)
        self.assertIn('aarav@example.com', main)
        self.assertIn('Member since', main)
        self.assertIn('Edit name &amp; email', main)
        self.assertIn('Change password', main)

        # Appearance choices
        self.assertIn('Theme', main)
        self.assertIn('Choose how SkillSync looks on your device.', main)
        self.assertIn('Light', main)
        self.assertIn('Dark', main)
        self.assertIn('System', main)

        # Download my data removed; Delete account section & single button present
        self.assertNotIn('Your data', main)
        self.assertNotIn('Download my data', main)
        self.assertNotIn('/settings/data/download', main)
        self.assertNotIn('id="downloadMyDataBtn"', main)
        self.assertEqual(main.count('id="deleteAccountBtn"'), 1)
        self.assertIn('Permanently delete your account and all associated data.', main)
        self.assertIn('id="deleteAccountModal"', main)
        self.assertEqual(self.client.get('/settings/data/download', follow_redirects=False).status_code, 404)

        # Reset actions
        self.assertIn('Change target role', main)
        self.assertIn('Clear my skills', main)
        self.assertIn('Start over', main)

    # ==================== B. EDIT NAME & EMAIL ====================

    def test_edit_name_and_email_validation_uniqueness_and_isolation(self):
        # 1. Valid name and email update (normalizes email, keeps logged in)
        resp = self.client.post('/settings/account/update', data={
            'full_name': 'Aarav K Mehta',
            'email': '  AARAV.NEW@Example.COM ',
            'user_id': str(self.other_user.id),  # Must be ignored
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Account details updated successfully.', resp.data)
        db.session.expire_all()
        me = db.session.get(User, self.user.id)
        other = db.session.get(User, self.other_user.id)
        self.assertEqual(me.full_name, 'Aarav K Mehta')
        self.assertEqual(me.email, 'aarav.new@example.com')
        self.assertEqual(other.full_name, 'Diya Rao')
        self.assertEqual(other.email, 'diya@example.com')
        # Still logged in
        self.assertEqual(self.client.get('/dashboard', follow_redirects=False).status_code, 200)

        # 2. Updating with same user's existing email is allowed
        same_email_resp = self.client.post('/settings/account/update', data={
            'full_name': 'Aarav Mehta Updated',
            'email': 'aarav.new@example.com',
        }, follow_redirects=True)
        self.assertIn(b'Account details updated successfully.', same_email_resp.data)
        self.assertEqual(db.session.get(User, self.user.id).full_name, 'Aarav Mehta Updated')

        # 3. Empty name rejected
        empty_name = self.client.post('/settings/account/update', data={
            'full_name': '   ',
            'email': 'aarav.new@example.com',
        }, follow_redirects=True)
        self.assertIn(b'Full name must be at least 2 characters long.', empty_name.data)
        self.assertEqual(db.session.get(User, self.user.id).full_name, 'Aarav Mehta Updated')

        # 4. Invalid email rejected
        bad_email = self.client.post('/settings/account/update', data={
            'full_name': 'Aarav Mehta Updated',
            'email': 'not-an-email',
        }, follow_redirects=True)
        self.assertIn(b'Please provide a valid email address.', bad_email.data)
        self.assertEqual(db.session.get(User, self.user.id).email, 'aarav.new@example.com')

        # 5. Duplicate email belonging to another user rejected
        dup_email = self.client.post('/settings/account/update', data={
            'full_name': 'Aarav Mehta Updated',
            'email': 'diya@example.com',
        }, follow_redirects=True)
        self.assertIn(b'Another account already uses this email address', dup_email.data)
        self.assertEqual(db.session.get(User, self.user.id).email, 'aarav.new@example.com')

    # ==================== C. CHANGE PASSWORD ====================

    def test_change_password_validation_hashing_and_login(self):
        # 1. Wrong current password rejected
        wrong_cur = self.client.post('/settings/account/password', data={
            'current_password': 'WrongPassword',
            'new_password': 'NewPass123',
            'confirm_password': 'NewPass123',
        }, follow_redirects=True)
        self.assertIn(b'Current password is incorrect.', wrong_cur.data)
        self.assertTrue(db.session.get(User, self.user.id).check_password('Pass1234'))

        # 2. Weak password failing registration rules rejected
        weak_pw = self.client.post('/settings/account/password', data={
            'current_password': 'Pass1234',
            'new_password': '123',
            'confirm_password': '123',
        }, follow_redirects=True)
        self.assertIn(b'Password must be at least 6 characters long.', weak_pw.data)

        # 3. Mismatched confirmation rejected
        mismatch = self.client.post('/settings/account/password', data={
            'current_password': 'Pass1234',
            'new_password': 'NewPass123',
            'confirm_password': 'Different123',
        }, follow_redirects=True)
        self.assertIn(b'Passwords do not match.', mismatch.data)

        # 4. Valid password change succeeds & keeps user logged in
        ok_resp = self.client.post('/settings/account/password', data={
            'current_password': 'Pass1234',
            'new_password': 'NewStrong99',
            'confirm_password': 'NewStrong99',
        }, follow_redirects=True)
        self.assertEqual(ok_resp.status_code, 200)
        self.assertIn(b'Your password has been updated successfully.', ok_resp.data)
        self.assertEqual(self.client.get('/dashboard', follow_redirects=False).status_code, 200)

        # 5. Hash stored (not plain text)
        db.session.expire_all()
        user = db.session.get(User, self.user.id)
        self.assertNotEqual(user.password_hash, 'NewStrong99')
        self.assertTrue(user.check_password('NewStrong99'))
        self.assertFalse(user.check_password('Pass1234'))

        # 6. Old password rejected & new password works on login
        self.client.post('/auth/logout', follow_redirects=False)
        old_login = self.login_as('aarav@example.com', 'Pass1234')
        self.assertIn(b'Invalid email or password', old_login.data)

        new_login = self.login_as('aarav@example.com', 'NewStrong99')
        self.assertIn(b'Welcome back, Aarav Mehta!', new_login.data)

    # ==================== D. DELETE ACCOUNT ====================

    def test_delete_account_validation_cleanup_missing_files_and_other_user_isolation(self):
        # Opening Settings (modal) does not delete anything
        self.client.get('/settings')
        self.assertIsNotNone(db.session.get(User, self.user.id))

        # Incorrect password is rejected
        bad_pw = self.client.post('/settings/account/delete', data={
            'password': 'WrongPassword',
            'user_id': str(self.other_user.id),
        }, follow_redirects=True)
        self.assertIn(b'Incorrect password. Your account was not deleted.', bad_pw.data)
        self.assertIsNotNone(db.session.get(User, self.user.id))

        # Remove my physical JD file to verify missing files do not crash deletion
        my_jd = JobDescription.query.filter_by(user_id=self.user.id).first()
        my_resume = Resume.query.filter_by(user_id=self.user.id).first()
        other_jd = JobDescription.query.filter_by(user_id=self.other_user.id).first()
        other_resume = Resume.query.filter_by(user_id=self.other_user.id).first()

        if os.path.exists(my_jd.file_path):
            os.remove(my_jd.file_path)
        self.assertTrue(os.path.exists(my_resume.file_path))
        self.assertTrue(os.path.exists(other_jd.file_path))
        self.assertTrue(os.path.exists(other_resume.file_path))

        # Correct password deletes user, related DB records, and remaining user files
        del_resp = self.client.post('/settings/account/delete', data={
            'password': 'Pass1234',
        }, follow_redirects=False)
        self.assertEqual(del_resp.status_code, 302)
        self.assertIn('/auth/login', del_resp.headers['Location'])

        followed = self.client.get('/auth/login', follow_redirects=True)
        self.assertIn(b'permanently deleted', followed.data)

        # User is logged out
        self.assertEqual(self.client.get('/dashboard', follow_redirects=False).status_code, 302)

        # User & all related records removed
        db.session.expire_all()
        self.assertIsNone(db.session.get(User, self.user.id))
        self.assertEqual(UserProfile.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(Resume.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(JobDescription.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(LearningRoadmap.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertEqual(CareerRecommendation.query.filter_by(user_id=self.user.id).count(), 0)
        self.assertFalse(os.path.exists(my_resume.file_path))

        # Other user and their files remain completely intact
        self.assertIsNotNone(db.session.get(User, self.other_user.id))
        self.assertEqual(JobDescription.query.filter_by(user_id=self.other_user.id).count(), 1)
        self.assertTrue(os.path.exists(other_jd.file_path))
        self.assertTrue(os.path.exists(other_resume.file_path))

    def test_delete_account_db_failure_rolls_back_safely(self):
        my_resume = Resume.query.filter_by(user_id=self.user.id).first()
        with patch.object(db.session, 'commit', side_effect=RuntimeError('Simulated DB error')):
            resp = self.client.post('/settings/account/delete', data={
                'password': 'Pass1234',
            }, follow_redirects=True)
        self.assertIn(b'Could not delete your account right now', resp.data)
        self.assertNotIn(b'Your SkillSync account and all associated data have been permanently deleted.', resp.data)
        db.session.expire_all()
        self.assertIsNotNone(db.session.get(User, self.user.id))
        self.assertTrue(os.path.exists(my_resume.file_path))

    # ==================== F. LOGOUT POST & CSRF ====================

    def test_logout_csrf_post_only_and_modal_behavior(self):
        csrf_app = create_app(CsrfSettingsTestConfig)
        csrf_client = csrf_app.test_client()
        with csrf_app.app_context():
            db.create_all()
            u = User(full_name='CSRF Tester', email='csrftest@example.com')
            u.set_password('Pass1234')
            db.session.add(u)
            db.session.commit()

            login_html = csrf_client.get('/auth/login').get_data(as_text=True)
            token = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_html).group(1)
            csrf_client.post('/auth/login', data={
                'email': 'csrftest@example.com',
                'password': 'Pass1234',
                'csrf_token': token,
            }, follow_redirects=True)

            # GET logout does not log out
            self.assertEqual(csrf_client.get('/auth/logout', follow_redirects=False).status_code, 405)
            self.assertEqual(csrf_client.get('/dashboard', follow_redirects=False).status_code, 200)

            # POST logout without CSRF is rejected with 400 and user stays logged in
            self.assertEqual(csrf_client.post('/auth/logout').status_code, 400)
            self.assertEqual(csrf_client.get('/dashboard', follow_redirects=False).status_code, 200)

            # POST logout with valid CSRF succeeds
            dash_html = csrf_client.get('/dashboard').get_data(as_text=True)
            form_token = re.search(
                r'<form[^>]*id="signOutForm"[^>]*>.*?name="csrf_token"\s+value="([^"]+)"',
                dash_html,
                re.S,
            ).group(1)
            self.assertIn('Sign out of SkillSync?', dash_html)
            self.assertIn('data-bs-dismiss="modal" id="cancelSignOutBtn"', dash_html)

            out_resp = csrf_client.post('/auth/logout', data={'csrf_token': form_token}, follow_redirects=False)
            self.assertEqual(out_resp.status_code, 302)
            self.assertIn('/auth/login', out_resp.headers['Location'])
            self.assertEqual(csrf_client.get('/dashboard', follow_redirects=False).status_code, 302)

            db.session.remove()
            db.drop_all()

    # ==================== G. SIDEBAR CLEANUP ====================

    def test_sidebar_desktop_collapsed_and_mobile_no_user_block(self):
        html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)
        desktop = html.split('id="desktopSidebar"')[1].split('</aside>')[0]
        mobile = html.split('id="mobileSidebarOffcanvas"')[1].split('<div class="app-main-wrapper">')[0]

        for section in (desktop, mobile):
            self.assertNotIn('Aarav Mehta', section)
            self.assertNotIn('aarav@example.com', section)
            self.assertNotIn('sidebar-user-card', section)
            self.assertIn('/settings', section)
            self.assertIn('data-bs-target="#signOutModal"', section)
            self.assertIn('Sign Out', section)

        # Collapsed icons-only mode attributes & CSS rules preserved
        self.assertIn('id="sidebarToggleBtn"', html)
        self.assertIn('data-sidebar-tooltip="Settings"', desktop)
        self.assertIn('data-sidebar-tooltip="Sign Out"', desktop)

        css_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'css', 'style.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()
        self.assertNotIn('.sidebar-user-card', css)
        self.assertNotIn('.sidebar-user-email', css)
        self.assertIn('html.sidebar-collapsed .skillsync-sidebar .sidebar-link', css)

    # ==================== H. THEME (LIGHT / DARK / SYSTEM / EARLY SCRIPT) ====================

    def test_theme_early_head_script_persistence_and_dark_mode_css(self):
        settings_html = self.client.get('/settings', follow_redirects=True).get_data(as_text=True)
        head_html = settings_html.split('</head>')[0]

        # Early theme script runs inside <head> BEFORE style.css link
        self.assertIn('skillsync-theme', head_html)
        self.assertIn('data-bs-theme', head_html)
        self.assertLess(head_html.index('skillsync-theme'), head_html.index('static/css/style.css'))

        early_script = re.search(r'<!-- Early Theme Initialization.*?<script>(.*?)</script>', head_html, re.S).group(1)
        main_js_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'js', 'main.js')
        with open(main_js_path, 'r', encoding='utf-8') as f:
            main_js = f.read()

        node_script = f"""
const vm = require('vm');
const makeClassList = () => {{
  const s = new Set();
  return {{ toggle: (c, f) => f ? s.add(c) : s.delete(c), contains: (c) => s.has(c) }};
}};
const makeBtn = (choice) => {{
  const listeners = {{}};
  const attrs = {{ 'data-theme-choice': choice }};
  return {{
    classList: makeClassList(),
    setAttribute: (k, v) => {{ attrs[k] = v; }},
    getAttribute: (k) => attrs[k] || '',
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    click: () => (listeners.click || []).forEach(fn => fn()),
  }};
}};
const store = {{}};
const attrs = {{}};
let systemDark = true;
const btns = [makeBtn('light'), makeBtn('dark'), makeBtn('system')];
let domReady = null;
const ctx = {{
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
  }},
  window: {{
    matchMedia: () => ({{ matches: systemDark, addEventListener: () => {{}} }}),
  }},
  document: {{
    documentElement: {{
      style: {{}},
      classList: makeClassList(),
      setAttribute: (k, v) => {{ attrs[k] = v; }},
      getAttribute: (k) => attrs[k],
    }},
    addEventListener: (ev, fn) => {{ if (ev === 'DOMContentLoaded') domReady = fn; }},
    getElementById: () => null,
    querySelectorAll: (sel) => sel === '[data-theme-choice]' ? btns : [],
  }},
}};
ctx.window.document = ctx.document;
ctx.window.localStorage = ctx.localStorage;

// 1. Invalid localStorage value falls back safely to system (systemDark=true -> dark)
store['skillsync-theme'] = 'invalid-value';
vm.runInNewContext({json.dumps(early_script)}, ctx);
const invalidFallback = {{ pref: attrs['data-theme-preference'], bs: attrs['data-bs-theme'] }};

// 2. Missing localStorage falls back to system (systemDark=false -> light)
delete store['skillsync-theme'];
systemDark = false;
vm.runInNewContext({json.dumps(early_script)}, ctx);
const missingFallbackLight = {{ pref: attrs['data-theme-preference'], bs: attrs['data-bs-theme'] }};

// 3. Switching theme in Settings saves & updates immediately + persists on reload
vm.runInNewContext({json.dumps(main_js)}, ctx);
domReady();
btns[1].click(); // Select Dark
const afterSelectDark = {{
  stored: store['skillsync-theme'],
  bs: attrs['data-bs-theme'],
  darkSelected: btns[1].getAttribute('aria-checked'),
  lightSelected: btns[0].getAttribute('aria-checked'),
}};

// Simulate page refresh / navigation to another page
vm.runInNewContext({json.dumps(early_script)}, ctx);
const afterRefreshDark = {{ pref: attrs['data-theme-preference'], bs: attrs['data-bs-theme'] }};

// Select Light
btns[0].click();
const afterSelectLight = {{
  stored: store['skillsync-theme'],
  bs: attrs['data-bs-theme'],
  lightSelected: btns[0].getAttribute('aria-checked'),
}};

// Select System with dark OS
systemDark = true;
btns[2].click();
const afterSelectSystem = {{
  stored: store['skillsync-theme'],
  bs: attrs['data-bs-theme'],
  systemSelected: btns[2].getAttribute('aria-checked'),
}};

console.log(JSON.stringify({{
  invalidFallback,
  missingFallbackLight,
  afterSelectDark,
  afterRefreshDark,
  afterSelectLight,
  afterSelectSystem,
}}));
"""
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, check=True)
        res = json.loads(proc.stdout.strip())

        self.assertEqual(res['invalidFallback'], {'pref': 'system', 'bs': 'dark'})
        self.assertEqual(res['missingFallbackLight'], {'pref': 'system', 'bs': 'light'})
        self.assertEqual(res['afterSelectDark']['stored'], 'dark')
        self.assertEqual(res['afterSelectDark']['bs'], 'dark')
        self.assertEqual(res['afterSelectDark']['darkSelected'], 'true')
        self.assertEqual(res['afterSelectDark']['lightSelected'], 'false')
        self.assertEqual(res['afterRefreshDark'], {'pref': 'dark', 'bs': 'dark'})
        self.assertEqual(res['afterSelectLight']['stored'], 'light')
        self.assertEqual(res['afterSelectLight']['bs'], 'light')
        self.assertEqual(res['afterSelectLight']['lightSelected'], 'true')
        self.assertEqual(res['afterSelectSystem']['stored'], 'system')
        self.assertEqual(res['afterSelectSystem']['bs'], 'dark')
        self.assertEqual(res['afterSelectSystem']['systemSelected'], 'true')

        # Dark theme CSS & preserved status colors (green, red, blue)
        css_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'css', 'style.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()
        self.assertIn('[data-bs-theme="dark"]', css)
        self.assertIn('[data-bs-theme="dark"] .text-success', css)
        self.assertIn('[data-bs-theme="dark"] .text-danger', css)
        self.assertIn('[data-bs-theme="dark"] .text-primary', css)
        self.assertIn('.settings-page', css)
        self.assertIn('.theme-choice-btn.is-selected', css)

    # ==================== I. PASSWORD TOGGLE MARKUP, JS & CSS ====================

    def test_settings_password_fields_and_modal_toggles(self):
        html = self.client.get('/settings', follow_redirects=True).get_data(as_text=True)

        class SettingsPasswordParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inputs = []
                self.buttons = []
                self._current_button = None

            def handle_starttag(self, tag, attrs):
                attr_dict = dict(attrs)
                if tag == 'input' and attr_dict.get('type') == 'password':
                    self.inputs.append(attr_dict)
                elif tag == 'button' and 'data-password-toggle-btn' in attr_dict:
                    self._current_button = {'attrs': attr_dict, 'icons': []}
                    self.buttons.append(self._current_button)
                elif tag == 'i' and self._current_button is not None:
                    self._current_button['icons'].append(attr_dict)

            def handle_endtag(self, tag):
                if tag == 'button' and self._current_button is not None:
                    self._current_button = None

        parser = SettingsPasswordParser()
        parser.feed(html)

        expected_ids = [
            'current_password',
            'new_password',
            'confirm_new_password',
            'delete_account_password',
        ]
        self.assertEqual([inp.get('id') for inp in parser.inputs], expected_ids)
        for inp in parser.inputs:
            self.assertEqual(inp.get('type'), 'password')
            self.assertIn('data-password-toggle', inp)
            self.assertIn('password-toggle-input', inp.get('class', '').split())

        self.assertEqual([b['attrs'].get('data-target') for b in parser.buttons], expected_ids)
        for btn in parser.buttons:
            attrs = btn['attrs']
            self.assertEqual(attrs.get('type'), 'button')
            self.assertEqual(attrs.get('aria-label'), 'Show password')
            self.assertEqual(attrs.get('aria-pressed'), 'false')
            self.assertIn('password-toggle-btn', attrs.get('class', '').split())
            self.assertEqual(len(btn['icons']), 1)
            icon_classes = btn['icons'][0].get('class', '').split()
            self.assertIn('bi', icon_classes)
            self.assertIn('bi-eye', icon_classes)
            self.assertEqual(btn['icons'][0].get('aria-hidden'), 'true')

    def test_shared_password_toggle_js_behavior_and_css(self):
        root_dir = os.path.dirname(os.path.dirname(__file__))
        main_js_path = os.path.join(root_dir, 'static', 'js', 'main.js')
        css_path = os.path.join(root_dir, 'static', 'css', 'style.css')

        with open(main_js_path, 'r', encoding='utf-8') as f:
            main_js = f.read()
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        # Shared reusable function exists; no duplicate inline querySelectorAll('.password-toggle-btn') block
        self.assertIn('function initPasswordToggles', main_js)
        self.assertEqual(main_js.count('initPasswordToggles('), 3)
        self.assertNotIn("document.querySelectorAll('.password-toggle-btn')", main_js)

        # CSS checks for wrapper, right padding, focus-visible, mobile, and dark theme
        self.assertIn('.input-icon-group > i', css)
        self.assertIn('.password-field-wrapper', css)
        self.assertIn('.password-field-wrapper .password-toggle-input', css)
        self.assertIn('.password-toggle-btn:focus-visible', css)
        self.assertIn('[data-bs-theme="dark"] .password-toggle-btn', css)
        self.assertIn('@media (max-width: 575.98px)', css)

        node_script = f"""
const vm = require('vm');
const makeClassList = (initial = []) => {{
  const s = new Set(initial);
  return {{
    add: (c) => s.add(c),
    remove: (c) => s.delete(c),
    contains: (c) => s.has(c),
    toggle: (c, force) => {{
      if (force === undefined) {{
        if (s.has(c)) {{ s.delete(c); return false; }}
        s.add(c); return true;
      }}
      if (force) {{ s.add(c); return true; }}
      s.delete(c); return false;
    }},
  }};
}};

const makeField = (id, initialValue = '') => {{
  const inputAttrs = {{ id, type: 'password', 'data-password-toggle': '' }};
  const btnAttrs = {{
    type: 'button',
    'data-password-toggle-btn': '',
    'data-target': id,
    'aria-label': 'Show password',
    'aria-pressed': 'false',
  }};
  const iconAttrs = {{ class: 'bi bi-eye', 'aria-hidden': 'true' }};
  const icon = {{
    classList: makeClassList(['bi', 'bi-eye']),
    setAttribute: (k, v) => {{ iconAttrs[k] = String(v); }},
    getAttribute: (k) => iconAttrs[k] || '',
  }};
  const listeners = {{}};
  let buttonFocusCount = 0;
  let wrapper = null;
  const button = {{
    getAttribute: (k) => btnAttrs[k] ?? null,
    setAttribute: (k, v) => {{ btnAttrs[k] = String(v); }},
    querySelector: (sel) => sel === 'i' ? icon : null,
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    focus: () => {{ buttonFocusCount += 1; doc.activeElement = button; }},
    click: () => {{
      let defaultPrevented = false;
      (listeners.click || []).forEach(fn => fn({{
        preventDefault: () => {{ defaultPrevented = true; }},
      }}));
      return defaultPrevented;
    }},
    getListenerCount: (ev) => (listeners[ev] || []).length,
    getFocusCount: () => buttonFocusCount,
  }};
  const input = {{
    id,
    _type: 'password',
    value: initialValue,
    selectionStart: initialValue.length,
    selectionEnd: initialValue.length,
    get type() {{ return this._type; }},
    set type(v) {{
      this._type = v;
      inputAttrs.type = v;
      // Simulate browser resetting selection to end when switching type
      this.selectionStart = this.value.length;
      this.selectionEnd = this.value.length;
    }},
    getAttribute: (k) => inputAttrs[k] ?? null,
    setAttribute: (k, v) => {{ inputAttrs[k] = String(v); }},
    setSelectionRange: function (start, end) {{
      this.selectionStart = start;
      this.selectionEnd = end;
    }},
    closest: (sel) => sel === '.password-field-wrapper' ? wrapper : null,
  }};
  wrapper = {{
    querySelector: (sel) => sel.includes('password-toggle-btn') ? button : null,
  }};
  return {{ input, button, icon }};
}};

const fields = [
  makeField('password', 'MySecret!99'),
  makeField('confirm_password', 'Confirm!99'),
  makeField('current_password', 'OldPass1'),
  makeField('new_password', 'NewPass2'),
  makeField('confirm_new_password', 'NewPass2'),
  makeField('delete_account_password', 'DeleteMe3'),
];
const modalField = makeField('dynamic_modal_pw', 'DynPass4');

const docListeners = {{}};
const store = {{}};
let formSubmits = 0;

const makeRoot = (subset) => ({{
  querySelectorAll: (sel) => {{
    if (sel === 'input[data-password-toggle]') return subset.map(f => f.input);
    return [];
  }},
  querySelector: (sel) => null,
}});

const doc = {{
  activeElement: null,
  documentElement: {{ style: {{}}, classList: makeClassList(), setAttribute: () => {{}}, getAttribute: () => '' }},
  addEventListener: (ev, fn) => {{ (docListeners[ev] = docListeners[ev] || []).push(fn); }},
  getElementById: (id) => {{
    const found = [...fields, modalField].find(f => f.input.id === id);
    return found ? found.input : null;
  }},
  querySelectorAll: (sel) => {{
    if (sel === 'input[data-password-toggle]') return fields.map(f => f.input);
    return [];
  }},
  querySelector: () => null,
}};

const ctx = {{
  document: doc,
  window: {{ document: doc }},
  localStorage: {{
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => {{ store[k] = String(v); }},
  }},
}};
ctx.window.localStorage = ctx.localStorage;

vm.runInNewContext({json.dumps(main_js)}, ctx);
docListeners.DOMContentLoaded.forEach(fn => fn());

// 1. Place cursor in middle of field 0 and simulate keyboard activation (focus on button + click)
fields[0].input.setSelectionRange(2, 5);
fields[0].button.focus();
const prevented = fields[0].button.click();
const afterShowFirst = {{
  type0: fields[0].input.type,
  type1: fields[1].input.type,
  val0: fields[0].input.value,
  selStart0: fields[0].input.selectionStart,
  selEnd0: fields[0].input.selectionEnd,
  label0: fields[0].button.getAttribute('aria-label'),
  pressed0: fields[0].button.getAttribute('aria-pressed'),
  hasEye0: fields[0].icon.classList.contains('bi-eye'),
  hasSlash0: fields[0].icon.classList.contains('bi-eye-slash'),
  iconHidden0: fields[0].icon.getAttribute('aria-hidden'),
  prevented,
  activeIsBtn0: doc.activeElement === fields[0].button,
  formSubmits,
}};

// 2. Re-initialize (must NOT attach duplicate listeners)
ctx.window.SkillSyncPasswordToggle.init(doc);
docListeners['shown.bs.modal'].forEach(fn => fn({{ target: makeRoot(fields.slice(2)) }}));
const listenerCountsAfterReinit = fields.map(f => f.button.getListenerCount('click'));

// 3. Toggle field 0 back to hidden (if duplicate listener existed, it would end up visible!)
fields[0].button.click();
const afterHideFirst = {{
  type0: fields[0].input.type,
  val0: fields[0].input.value,
  label0: fields[0].button.getAttribute('aria-label'),
  pressed0: fields[0].button.getAttribute('aria-pressed'),
  hasEye0: fields[0].icon.classList.contains('bi-eye'),
  hasSlash0: fields[0].icon.classList.contains('bi-eye-slash'),
}};

// 4. Independent toggling across multiple fields & dynamic modal initialization + hidden reset
fields[2].button.click();
fields[5].button.click();
docListeners['shown.bs.modal'].forEach(fn => fn({{ target: makeRoot([modalField]) }}));
modalField.button.click();
const dynamicVisibleType = modalField.input.type;
const dynamicValueBeforeHide = modalField.input.value;

docListeners['hidden.bs.modal'].forEach(fn => fn({{ target: makeRoot([modalField]) }}));
const dynamicAfterModalHidden = {{
  type: modalField.input.type,
  value: modalField.input.value,
  label: modalField.button.getAttribute('aria-label'),
  pressed: modalField.button.getAttribute('aria-pressed'),
  hasEye: modalField.icon.classList.contains('bi-eye'),
}};

console.log(JSON.stringify({{
  afterShowFirst,
  listenerCountsAfterReinit,
  afterHideFirst,
  independentTypes: fields.map(f => f.input.type),
  dynamicVisibleType,
  dynamicValueBeforeHide,
  dynamicAfterModalHidden,
  storedKeys: Object.keys(store),
}}));
"""
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, check=True)
        res = json.loads(proc.stdout.strip())

        self.assertEqual(res['afterShowFirst'], {
            'type0': 'text',
            'type1': 'password',
            'val0': 'MySecret!99',
            'selStart0': 2,
            'selEnd0': 5,
            'label0': 'Hide password',
            'pressed0': 'true',
            'hasEye0': False,
            'hasSlash0': True,
            'iconHidden0': 'true',
            'prevented': True,
            'activeIsBtn0': True,
            'formSubmits': 0,
        })
        self.assertEqual(res['listenerCountsAfterReinit'], [1, 1, 1, 1, 1, 1])
        self.assertEqual(res['afterHideFirst'], {
            'type0': 'password',
            'val0': 'MySecret!99',
            'label0': 'Show password',
            'pressed0': 'false',
            'hasEye0': True,
            'hasSlash0': False,
        })
        self.assertEqual(res['independentTypes'], ['password', 'password', 'text', 'password', 'password', 'text'])
        self.assertEqual(res['dynamicVisibleType'], 'text')
        self.assertEqual(res['dynamicValueBeforeHide'], 'DynPass4')
        self.assertEqual(res['dynamicAfterModalHidden'], {
            'type': 'password',
            'value': 'DynPass4',
            'label': 'Show password',
            'pressed': 'false',
            'hasEye': True,
        })
        self.assertEqual(res['storedKeys'], [])


if __name__ == '__main__':
    unittest.main()
