import os
import unittest
from html.parser import HTMLParser
from app import create_app
from extensions import db
from models import User
from config import Config

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False

class Phase1TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_protected_dashboard_redirects_unauthenticated(self):
        """Verify that accessing dashboard without login redirects to /auth/login"""
        response = self.client.get('/dashboard', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def test_user_registration(self):
        """Verify successful user registration and password hashing"""
        response = self.client.post('/auth/register', data={
            'full_name': 'Test Student',
            'email': 'student@example.com',
            'password': 'password123',
            'confirm_password': 'password123'
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Your account has been created successfully', response.data)

        # Verify user in database
        user = User.query.filter_by(email='student@example.com').first()
        self.assertIsNotNone(user)
        self.assertEqual(user.full_name, 'Test Student')
        # Ensure password is not plain text
        self.assertNotEqual(user.password_hash, 'password123')
        self.assertTrue(user.check_password('password123'))
        self.assertFalse(user.check_password('wrongpass'))

    def test_duplicate_registration_fails(self):
        """Verify duplicate email registration is rejected"""
        user = User(full_name='Existing User', email='student@example.com')
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()

        response = self.client.post('/auth/register', data={
            'full_name': 'Another User',
            'email': 'student@example.com',
            'password': 'password123',
            'confirm_password': 'password123'
        }, follow_redirects=True)
        self.assertIn(b'An account with this email address already exists', response.data)

    def test_login_invalid_credentials(self):
        """Verify login fails with wrong credentials"""
        user = User(full_name='Test Student', email='student@example.com')
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()

        response = self.client.post('/auth/login', data={
            'email': 'student@example.com',
            'password': 'wrongpassword'
        }, follow_redirects=True)
        self.assertIn(b'Invalid email or password', response.data)

    def test_login_and_access_dashboard(self):
        """Verify user can log in and view dashboard"""
        user = User(full_name='Test Student', email='student@example.com')
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()

        # Login
        response = self.client.post('/auth/login', data={
            'email': 'student@example.com',
            'password': 'password123'
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Welcome back, Test Student!', response.data)
        self.assertIn(b'Personalized Learning Roadmap', response.data)

    def test_logout(self):
        """Verify logout clears session and protects dashboard again"""
        user = User(full_name='Test Student', email='student@example.com')
        user.set_password('password123')
        db.session.add(user)
        db.session.commit()

        # Login first
        self.client.post('/auth/login', data={
            'email': 'student@example.com',
            'password': 'password123'
        })

        # GET logout must not log out (POST required)
        get_resp = self.client.get('/auth/logout', follow_redirects=False)
        self.assertEqual(get_resp.status_code, 405)
        self.assertEqual(self.client.get('/dashboard', follow_redirects=False).status_code, 200)

        # POST Logout
        response = self.client.post('/auth/logout', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'You have been logged out securely', response.data)

        # Attempt to access dashboard again
        response = self.client.get('/dashboard', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def _extract_password_controls(self, html):
        class PasswordFieldParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inputs = []
                self.buttons = []
                self._current_button = None

            def handle_starttag(self, tag, attrs):
                attr_dict = dict(attrs)
                if tag == 'input' and 'data-password-toggle' in attr_dict:
                    self.inputs.append(attr_dict)
                elif tag == 'button' and 'data-password-toggle-btn' in attr_dict:
                    self._current_button = {'attrs': attr_dict, 'icons': []}
                    self.buttons.append(self._current_button)
                elif tag == 'i' and self._current_button is not None:
                    self._current_button['icons'].append(attr_dict)

            def handle_endtag(self, tag):
                if tag == 'button' and self._current_button is not None:
                    self._current_button = None

        parser = PasswordFieldParser()
        parser.feed(html)
        return parser.inputs, parser.buttons

    def test_register_page_password_fields_and_toggles(self):
        """Verify Register page password & confirm password fields have independent accessible toggles"""
        html = self.client.get('/auth/register').get_data(as_text=True)
        self.assertNotIn('Toggle password visibility', html)

        inputs, buttons = self._extract_password_controls(html)
        self.assertEqual([inp.get('id') for inp in inputs], ['password', 'confirm_password'])
        for inp in inputs:
            self.assertEqual(inp.get('type'), 'password')
            self.assertIn('password-toggle-input', inp.get('class', '').split())

        self.assertEqual(len(buttons), 2)
        self.assertEqual([b['attrs'].get('data-target') for b in buttons], ['password', 'confirm_password'])
        for btn in buttons:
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

    def test_login_page_password_field_and_single_toggle(self):
        """Verify Login page password field uses one shared accessible toggle with no legacy duplicate"""
        html = self.client.get('/auth/login').get_data(as_text=True)
        self.assertNotIn('Toggle password visibility', html)

        inputs, buttons = self._extract_password_controls(html)
        self.assertEqual(len(inputs), 1)
        self.assertEqual(inputs[0].get('id'), 'password')
        self.assertEqual(inputs[0].get('type'), 'password')
        self.assertIn('password-toggle-input', inputs[0].get('class', '').split())

        self.assertEqual(len(buttons), 1)
        attrs = buttons[0]['attrs']
        self.assertEqual(attrs.get('type'), 'button')
        self.assertEqual(attrs.get('data-target'), 'password')
        self.assertEqual(attrs.get('aria-label'), 'Show password')
        self.assertEqual(attrs.get('aria-pressed'), 'false')
        self.assertIn('password-toggle-btn', attrs.get('class', '').split())
        self.assertEqual(len(buttons[0]['icons']), 1)
        icon_classes = buttons[0]['icons'][0].get('class', '').split()
        self.assertIn('bi', icon_classes)
        self.assertIn('bi-eye', icon_classes)
        self.assertEqual(buttons[0]['icons'][0].get('aria-hidden'), 'true')

if __name__ == '__main__':
    unittest.main()
