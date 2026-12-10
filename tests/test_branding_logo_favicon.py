import os
import re
import unittest
from html.parser import HTMLParser
from flask import render_template
from app import create_app
from config import Config
from extensions import db
from models import User


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False


class _HeadAndBrandParser(HTMLParser):
    """Collect <head> icon links and brand/logo elements for verification."""

    def __init__(self):
        super().__init__()
        self.in_head = False
        self.icon_links = []
        self.imgs = []
        self.brand_links = []

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        if tag == 'head':
            self.in_head = True
        elif tag == 'link' and self.in_head:
            rel = attr_dict.get('rel', '')
            if 'icon' in rel or 'apple-touch-icon' in rel:
                self.icon_links.append(attr_dict)
        elif tag == 'img':
            self.imgs.append(attr_dict)
        elif tag == 'a':
            classes = attr_dict.get('class', '').split()
            if 'skillsync-brand' in classes:
                self.brand_links.append(attr_dict)

    def handle_endtag(self, tag):
        if tag == 'head':
            self.in_head = False


class BrandingLogoFaviconTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.user = User(full_name='Aarav Mehta', email='aarav@example.com')
        self.user.set_password('Password123!')
        db.session.add(self.user)
        db.session.commit()

        self.root_dir = os.path.dirname(os.path.dirname(__file__))

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def _login(self):
        resp = self.client.post('/auth/login', data={
            'email': 'aarav@example.com',
            'password': 'Password123!',
        }, follow_redirects=False)
        self.assertEqual(resp.status_code, 302)

    def _assert_favicons(self, html):
        parser = _HeadAndBrandParser()
        parser.feed(html)

        self.assertEqual(len(parser.icon_links), 4, f'Expected 4 icon links, got {parser.icon_links}')
        by_href = {link.get('href', ''): link for link in parser.icon_links}

        ico = next((v for k, v in by_href.items() if k.endswith('/static/images/favicon.ico')), None)
        png32 = next((v for k, v in by_href.items() if k.endswith('/static/images/favicon-32.png')), None)
        png16 = next((v for k, v in by_href.items() if k.endswith('/static/images/favicon-16.png')), None)
        apple = next((v for k, v in by_href.items() if k.endswith('/static/images/apple-touch-icon.png')), None)

        self.assertIsNotNone(ico)
        self.assertEqual(ico.get('rel'), 'icon')
        self.assertEqual(ico.get('type'), 'image/x-icon')

        self.assertIsNotNone(png32)
        self.assertEqual(png32.get('rel'), 'icon')
        self.assertEqual(png32.get('type'), 'image/png')
        self.assertEqual(png32.get('sizes'), '32x32')

        self.assertIsNotNone(png16)
        self.assertEqual(png16.get('rel'), 'icon')
        self.assertEqual(png16.get('type'), 'image/png')
        self.assertEqual(png16.get('sizes'), '16x16')

        self.assertIsNotNone(apple)
        self.assertEqual(apple.get('rel'), 'apple-touch-icon')
        self.assertEqual(apple.get('sizes'), '180x180')

    def test_static_brand_and_favicon_assets_exist_and_serve(self):
        expected_assets = [
            'images/skillsync-logo-square-128.png',
            'images/skillsync-logo-square-512.png',
            'images/skillsync-logo-tile-white-512.png',
            'images/favicon.ico',
            'images/favicon-16.png',
            'images/favicon-32.png',
            'images/favicon-48.png',
            'images/apple-touch-icon.png',
        ]
        for rel_path in expected_assets:
            disk_path = os.path.join(self.root_dir, 'static', *rel_path.split('/'))
            self.assertTrue(os.path.isfile(disk_path), f'Missing static asset on disk: {disk_path}')

            with self.client.get(f'/static/{rel_path}') as resp:
                self.assertEqual(resp.status_code, 200, f'Failed to serve /static/{rel_path}')
                self.assertGreater(len(resp.data), 0)

    def test_favicons_present_on_base_auth_and_error_templates_without_duplicates(self):
        # Login & Register (unauthenticated)
        for url in ('/auth/login', '/auth/register'):
            html = self.client.get(url).get_data(as_text=True)
            self._assert_favicons(html)

        # 404 Error Page (unauthenticated)
        resp_404 = self.client.get('/does-not-exist-brand-check')
        self.assertEqual(resp_404.status_code, 404)
        self._assert_favicons(resp_404.get_data(as_text=True))

        # 500 Error Template rendered in app context
        with self.app.test_request_context('/'):
            html_500 = render_template('errors/500.html')
        self._assert_favicons(html_500)

        # Authenticated pages (Dashboard & Settings)
        self._login()
        for url in ('/dashboard', '/settings'):
            html = self.client.get(url, follow_redirects=True).get_data(as_text=True)
            self._assert_favicons(html)

    def test_sidebar_and_mobile_nav_logos_light_dark_and_collapsed_css(self):
        self._login()
        html = self.client.get('/dashboard', follow_redirects=True).get_data(as_text=True)

        # Legacy blue box markup removed
        self.assertNotIn('brand-icon-box', html)
        self.assertNotIn('class="brand-logo', html)
        self.assertNotIn('sidebar-brand-text', html)

        desktop = html.split('id="desktopSidebar"')[1].split('</aside>')[0]
        mobile_bar = html.split('<header class="mobile-topbar')[1].split('</header>')[0]
        mobile_drawer = html.split('id="mobileSidebarOffcanvas"')[1].split('<div class="app-main-wrapper">')[0]

        for region_name, region_html in (
            ('desktop_sidebar', desktop),
            ('mobile_topbar', mobile_bar),
            ('mobile_offcanvas', mobile_drawer),
        ):
            self.assertIn('class="skillsync-brand', region_html, region_name)
            self.assertIn('aria-label="SkillSync Dashboard"', region_html, region_name)
            self.assertIn('<span class="skillsync-brand-text">SkillSync</span>', region_html, region_name)

            parser = _HeadAndBrandParser()
            parser.feed(region_html)
            srcs = [img.get('src', '') for img in parser.imgs]
            alts = [img.get('alt', '') for img in parser.imgs]

            self.assertTrue(any(s.endswith('/static/images/skillsync-logo-square-128.png') for s in srcs), region_name)
            self.assertTrue(any(s.endswith('/static/images/skillsync-logo-tile-white-512.png') for s in srcs), region_name)
            self.assertEqual(alts, ['SkillSync logo', 'SkillSync logo'], region_name)
            for img in parser.imgs:
                self.assertIn('skillsync-brand-logo', img.get('class', '').split())
                self.assertIsNone(img.get('tabindex'))

        # Verify CSS rules for sizing, aspect ratio, focus, collapsed centering/hiding, and theme switching
        css_path = os.path.join(self.root_dir, 'static', 'css', 'style.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        self.assertNotIn('.brand-icon-box', css)
        self.assertNotIn('.brand-logo', css)
        self.assertNotIn('.sidebar-brand-text', css)

        self.assertRegex(css, r'\.skillsync-logo-frame-nav\s*\{[^}]*width:\s*38px;[^}]*height:\s*38px;')
        self.assertRegex(css, r'\.skillsync-logo-frame-auth\s*\{[^}]*width:\s*64px;[^}]*height:\s*64px;')
        self.assertRegex(css, r'\.skillsync-brand-logo\s*\{[^}]*object-fit:\s*contain;')
        self.assertIn('.skillsync-brand:focus-visible', css)
        self.assertRegex(css, r'html\.sidebar-collapsed\s+\.skillsync-sidebar\s+\.skillsync-brand\s*\{[^}]*justify-content:\s*center;')
        self.assertIn('html.sidebar-collapsed .skillsync-sidebar .skillsync-brand-text', css)
        self.assertIn('[data-bs-theme="dark"] .skillsync-logo-light', css)
        self.assertIn('[data-bs-theme="dark"] .skillsync-logo-dark', css)

    def test_auth_pages_logos_theme_switching_and_forms_intact(self):
        # Login page
        login_html = self.client.get('/auth/login').get_data(as_text=True)
        self.assertNotIn('brand-icon-box', login_html)
        self.assertIn('Welcome Back', login_html)
        self.assertIn('name="email"', login_html)
        self.assertIn('name="password"', login_html)
        self.assertIn('name="remember"', login_html)
        self.assertIn('Create an account', login_html)
        self.assertIn('class="skillsync-auth-logo"', login_html)
        self.assertLess(login_html.index('skillsync-auth-logo'), login_html.index('>Welcome Back</h3>'))

        # Register page
        reg_html = self.client.get('/auth/register').get_data(as_text=True)
        self.assertNotIn('brand-icon-box', reg_html)
        self.assertIn('Create Account', reg_html)
        self.assertIn('name="full_name"', reg_html)
        self.assertIn('name="email"', reg_html)
        self.assertIn('name="password"', reg_html)
        self.assertIn('name="confirm_password"', reg_html)
        self.assertIn('id="agreeTerms"', reg_html)
        self.assertIn('class="skillsync-auth-logo"', reg_html)
        self.assertLess(reg_html.index('skillsync-auth-logo'), reg_html.index('>Create Account</h3>'))

        # Both pages include light and dark logo variants in top bar and auth card
        for page_name, html in (('login', login_html), ('register', reg_html)):
            parser = _HeadAndBrandParser()
            parser.feed(html)
            light_imgs = [i for i in parser.imgs if 'skillsync-logo-light' in i.get('class', '').split()]
            dark_imgs = [i for i in parser.imgs if 'skillsync-logo-dark' in i.get('class', '').split()]
            self.assertEqual(len(light_imgs), 2, page_name)
            self.assertEqual(len(dark_imgs), 2, page_name)
            for img in light_imgs:
                self.assertTrue(img.get('src', '').endswith('/static/images/skillsync-logo-square-128.png'))
                self.assertEqual(img.get('alt'), 'SkillSync logo')
            for img in dark_imgs:
                self.assertTrue(img.get('src', '').endswith('/static/images/skillsync-logo-tile-white-512.png'))
                self.assertEqual(img.get('alt'), 'SkillSync logo')

            # Theme script runs before style.css and uses single localStorage key
            head_html = html.split('</head>')[0]
            self.assertIn('skillsync-theme', head_html)
            self.assertLess(head_html.index('skillsync-theme'), head_html.index('static/css/style.css'))


if __name__ == '__main__':
    unittest.main()
