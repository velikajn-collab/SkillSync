import io
import json
import os
import sqlite3
import tempfile
import unittest
from docx import Document
from app import create_app
from config import Config
from extensions import db
from models import User, UserProfile, Resume


class RedesignTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_redesign_test_resumes')


class ProfileRedesignTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(RedesignTestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)

        self.user = User(full_name='Neha Kapoor', email='neha@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)
        db.session.commit()

        self.client.post('/auth/login', data={
            'email': 'neha@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_profile_page_renders_four_sections_and_stepper_without_redirect(self):
        """GET /profile/ renders all 4 sections, stepper, and does not auto-redirect."""
        resp = self.client.get('/profile/', follow_redirects=False)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        # 4-section stepper
        self.assertIn('data-section="basics"', html)
        self.assertIn('data-section="education"', html)
        self.assertIn('data-section="skills"', html)
        self.assertIn('data-section="projects"', html)
        self.assertIn('Projects &amp; Experience', html)

        # Navigation controls
        self.assertIn('id="sectionBackBtn"', html)
        self.assertIn('id="sectionNextBtn"', html)
        self.assertIn('id="saveAndContinueBtn"', html)
        self.assertIn('Save &amp; Continue', html)

        # Basics fields (email read-only)
        self.assertIn('name="full_name"', html)
        self.assertIn('neha@example.com', html)
        self.assertIn('readonly', html)
        self.assertIn('name="phone"', html)

        # Two-column Skills layout & checklist
        self.assertIn('col-lg-7', html)
        self.assertIn('col-lg-5', html)
        self.assertIn('Add selected to my profile', html)
        self.assertIn('Skills added', html)
        self.assertIn('Project added', html)
        self.assertIn('Certificate added', html)

    def test_save_basics_education_skills_proficiencies_and_structured_entries(self):
        """Saving profile persists full_name, education, skill proficiencies, projects, experience, and certifications."""
        projects_payload = [
            {'title': 'SkillSync Portal', 'tech': 'Python, Flask', 'description': 'Career guidance platform'}
        ]
        experience_payload = [
            {'role': 'Backend Intern', 'organization': 'TechCorp', 'duration': '3 Months', 'description': 'Built REST APIs'}
        ]
        certs_payload = [
            {'name': 'Python for Everybody', 'issuer': 'Coursera', 'year': '2025'}
        ]
        proficiencies_payload = {
            'Python': 'Advanced',
            'Flask': 'Intermediate',
            'SQL': 'Beginner'
        }

        resp = self.client.post('/profile/save', data={
            'active_section': 'projects',
            'full_name': 'Neha Kapoor Updated',
            'phone': '+91 9811122233',
            'education_level': 'BCA',
            'specialization': 'Software Development',
            'institution': 'National Institute of Tech',
            'graduation_year': '2026',
            'skills': json.dumps(['Python', 'Flask', 'SQL']),
            'skill_proficiencies': json.dumps(proficiencies_payload),
            'projects': json.dumps(projects_payload),
            'experience': json.dumps(experience_payload),
            'certifications': json.dumps(certs_payload),
            'action': 'save'
        }, follow_redirects=False)

        self.assertEqual(resp.status_code, 302)
        self.assertIn('/profile', resp.headers['Location'])

        db.session.expire_all()
        user = db.session.get(User, self.user.id)
        self.assertEqual(user.full_name, 'Neha Kapoor Updated')
        self.assertEqual(user.email, 'neha@example.com')

        profile = user.profile
        self.assertEqual(profile.phone, '+91 9811122233')
        self.assertEqual(profile.education_level, 'BCA')
        self.assertEqual(profile.specialization, 'Software Development')
        self.assertEqual(profile.institution, 'National Institute of Tech')
        self.assertEqual(profile.graduation_year, '2026')

        self.assertEqual(profile.get_skills_list(), ['Python', 'Flask', 'SQL'])
        profs = profile.get_skill_proficiencies()
        self.assertEqual(profs['Python'], 'Advanced')
        self.assertEqual(profs['Flask'], 'Intermediate')
        self.assertEqual(profs['SQL'], 'Beginner')

        self.assertEqual(len(profile.get_projects_list()), 1)
        self.assertEqual(profile.get_projects_list()[0]['title'], 'SkillSync Portal')
        self.assertEqual(len(profile.get_experience_list()), 1)
        self.assertEqual(profile.get_experience_list()[0]['role'], 'Backend Intern')
        self.assertEqual(len(profile.get_certifications_list()), 1)
        self.assertEqual(profile.get_certifications_list()[0]['name'], 'Python for Everybody')

        # Verify checklist reflects saved items on GET
        page_html = self.client.get('/profile/?section=skills', follow_redirects=True).get_data(as_text=True)
        self.assertIn('3 added', page_html)
        self.assertNotIn('Incomplete</span>', page_html)

    def test_upload_pdf_and_docx_resumes_and_selective_skill_sync(self):
        """Uploading PDF and DOCX extracts skills without auto-adding; syncing selected adds only ticked non-duplicates."""
        # Pre-seed 1 manual skill with Advanced proficiency
        profile = UserProfile(user_id=self.user.id)
        profile.set_skills_list(['Python'])
        profile.set_skill_proficiencies({'Python': 'Advanced'})
        db.session.add(profile)
        db.session.commit()

        # 1. Upload DOCX via AJAX
        doc = Document()
        doc.add_paragraph('Skills: Python, Flask, Docker, Git')
        docx_stream = io.BytesIO()
        doc.save(docx_stream)
        docx_stream.seek(0)

        docx_resp = self.client.post(
            '/profile/resume/upload',
            data={'resume_file': (docx_stream, 'neha_resume.docx')},
            headers={'X-Requested-With': 'XMLHttpRequest'},
            content_type='multipart/form-data'
        )
        self.assertEqual(docx_resp.status_code, 200)
        docx_json = docx_resp.get_json()
        self.assertTrue(docx_json['success'])
        self.assertIn('Flask', docx_json['skills'])
        self.assertIn('Docker', docx_json['skills'])

        # Verify extracted skills were NOT automatically added to UserProfile
        db.session.refresh(profile)
        self.assertEqual(profile.get_skills_list(), ['Python'])

        # 2. Upload real PDF (using existing uploaded PDF in uploads/resumes if present, or minimal valid PDF)
        sample_pdf_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'uploads', 'resumes', 'sample_candidate_resume.pdf'
        )
        if os.path.exists(sample_pdf_path):
            with open(sample_pdf_path, 'rb') as pf:
                pdf_bytes = io.BytesIO(pf.read())
            pdf_resp = self.client.post(
                '/profile/resume/upload',
                data={'resume_file': (pdf_bytes, 'sample_resume.pdf')},
                headers={'X-Requested-With': 'XMLHttpRequest'},
                content_type='multipart/form-data'
            )
            self.assertEqual(pdf_resp.status_code, 200)
            pdf_json = pdf_resp.get_json()
            self.assertTrue(pdf_json['success'])
            self.assertIsInstance(pdf_json['skills'], list)

        # 3. User unticks Git and only selects Python (duplicate) and Flask + Docker
        sync_resp = self.client.post(
            '/profile/skills/sync-extracted',
            data={
                'approved_skills': json.dumps(['Python', 'Flask', 'Docker']),
                'current_skills': json.dumps(['Python']),
                'skill_proficiencies': json.dumps({'Python': 'Advanced'}),
                'mode': 'merge'
            },
            headers={'X-Requested-With': 'XMLHttpRequest'}
        )
        self.assertEqual(sync_resp.status_code, 200)
        sync_json = sync_resp.get_json()
        self.assertTrue(sync_json['success'])
        self.assertEqual(sync_json['added_count'], 2)
        self.assertEqual(sync_json['skills'], ['Python', 'Flask', 'Docker'])

        db.session.refresh(profile)
        self.assertEqual(profile.get_skills_list(), ['Python', 'Flask', 'Docker'])
        self.assertNotIn('Git', profile.get_skills_list())
        # Manual proficiency preserved
        self.assertEqual(profile.get_skill_proficiencies()['Python'], 'Advanced')

    def test_legacy_plain_text_projects_and_sqlite_migration(self):
        """Legacy plain-text projects/experience/certs parse cleanly and migration adds skill_proficiencies safely."""
        profile = UserProfile(
            user_id=self.user.id,
            skills=json.dumps(['Python', 'SQL']),
            projects='SkillSync App\nExpense Tracker',
            experience='Web Intern at ABC',
            certifications='AWS Cloud Practitioner'
        )
        db.session.add(profile)
        db.session.commit()

        self.assertEqual(len(profile.get_projects_list()), 2)
        self.assertEqual(profile.get_projects_list()[0]['title'], 'SkillSync App')
        self.assertEqual(profile.get_experience_list()[0]['role'], 'Web Intern at ABC')
        self.assertEqual(profile.get_certifications_list()[0]['name'], 'AWS Cloud Practitioner')
        self.assertEqual(profile.get_skill_proficiencies(), {'Python': 'Intermediate', 'SQL': 'Intermediate'})

        # Test migration on a legacy SQLite file without skill_proficiencies column
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as tf:
            temp_db_path = tf.name

        try:
            conn = sqlite3.connect(temp_db_path)
            conn.execute('''
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY,
                    full_name VARCHAR(100) NOT NULL,
                    email VARCHAR(120) UNIQUE NOT NULL,
                    password_hash VARCHAR(256) NOT NULL,
                    target_role VARCHAR(100),
                    created_at DATETIME
                )
            ''')
            conn.execute('''
                CREATE TABLE user_profiles (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER UNIQUE NOT NULL,
                    education_level VARCHAR(100),
                    specialization VARCHAR(150),
                    institution VARCHAR(200),
                    graduation_year VARCHAR(10),
                    phone VARCHAR(20),
                    skills TEXT,
                    certifications TEXT,
                    projects TEXT,
                    experience TEXT,
                    updated_at DATETIME
                )
            ''')
            conn.execute("INSERT INTO user_profiles (id, user_id, skills) VALUES (1, 1, '[\"Python\"]')")
            conn.commit()
            conn.close()

            class TempFileConfig(Config):
                TESTING = True
                SQLALCHEMY_DATABASE_URI = f'sqlite:///{temp_db_path}'

            migrated_app = create_app(TempFileConfig)
            conn2 = sqlite3.connect(temp_db_path)
            cols = [r[1] for r in conn2.execute('PRAGMA table_info(user_profiles)').fetchall()]
            row = conn2.execute('SELECT skills, skill_proficiencies FROM user_profiles WHERE id = 1').fetchone()
            conn2.close()
            with migrated_app.app_context():
                db.engine.dispose()

            self.assertIn('skill_proficiencies', cols)
            self.assertEqual(row[0], '["Python"]')
        finally:
            if os.path.exists(temp_db_path):
                try:
                    os.remove(temp_db_path)
                except OSError:
                    pass

    def test_save_and_continue_minimum_three_skills_enforcement(self):
        """Save & Continue stays on Profile Skills section if < 3 skills, redirects to /career when >= 3."""
        resp_fail = self.client.post('/profile/save', data={
            'full_name': 'Neha Kapoor',
            'skills': json.dumps(['Python', 'SQL']),
            'action': 'save_and_continue'
        }, follow_redirects=False)
        self.assertEqual(resp_fail.status_code, 302)
        self.assertIn('/profile', resp_fail.headers['Location'])
        self.assertIn('section=skills', resp_fail.headers['Location'])

        resp_pass = self.client.post('/profile/save', data={
            'full_name': 'Neha Kapoor',
            'skills': json.dumps(['Python', 'SQL', 'Flask']),
            'skill_proficiencies': json.dumps({'Python': 'Advanced', 'SQL': 'Intermediate', 'Flask': 'Beginner'}),
            'action': 'save_and_continue'
        }, follow_redirects=False)
        self.assertEqual(resp_pass.status_code, 302)
        self.assertIn('/career', resp_pass.headers['Location'])


if __name__ == '__main__':
    unittest.main()
