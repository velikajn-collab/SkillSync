import os
import io
import json
import tempfile
import unittest
from app import create_app
from extensions import db
from models import User, UserProfile, Resume
from config import Config
from modules.profile.parser import extract_skills_from_text, extract_text_from_file
from docx import Document

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_test_resumes')

class Phase2TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        # Create test user
        self.user = User(full_name='Alex Johnson', email='alex@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)

        # Create second user for authorization test
        self.user2 = User(full_name='Other User', email='other@example.com')
        self.user2.set_password('Pass1234')
        db.session.add(self.user2)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def login_as_user(self):
        return self.client.post('/auth/login', data={
            'email': 'alex@example.com',
            'password': 'Pass1234'
        }, follow_redirects=True)

    def test_skill_parser_keywords_and_aliases(self):
        """Test maintainable keyword and alias matching engine"""
        sample_text = """
        Experienced Junior Developer skilled in Python3, Flask web development, and ReactJS.
        Strong understanding of REST APIs, SQL databases, Docker containerization, and Git.
        Academic focus on Data Structures and Object-Oriented Programming (OOP).
        """
        extracted = extract_skills_from_text(sample_text)
        
        # Verify canonical resolution
        self.assertIn("Python", extracted)
        self.assertIn("Flask", extracted)
        self.assertIn("React", extracted)
        self.assertIn("REST API", extracted)
        self.assertIn("SQL", extracted)
        self.assertIn("Docker", extracted)
        self.assertIn("Git", extracted)
        self.assertIn("Data Structures", extracted)
        self.assertIn("Object-Oriented Programming (OOP)", extracted)

    def test_skill_parser_prevents_false_positives(self):
        """Verify boundary matcher doesn't match substrings inside other words"""
        sample_text = "Looking for good opportunities to go ahead in software."
        extracted = extract_skills_from_text(sample_text)
        # 'good' must not match 'go', nor should random words match 'C' or 'R'
        self.assertNotIn("C++", extracted)
        self.assertNotIn("React", extracted)

    def test_profile_page_requires_auth(self):
        """Unauthenticated access to /profile must redirect to /auth/login"""
        response = self.client.get('/profile', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def test_profile_save_education_and_skills(self):
        """Authenticated user can edit and save academic details and skills"""
        self.login_as_user()

        response = self.client.post('/profile/save', data={
            'education_level': 'Bachelor of Computer Applications (BCA)',
            'specialization': 'Cloud Computing & Web Applications',
            'institution': 'City Institute of Technology',
            'graduation_year': '2026',
            'phone': '+91 9876543210',
            'skills': json.dumps(['Python', 'Flask', 'SQLite', 'Bootstrap']),
            'projects': 'SkillSync - Skill Gap Analysis System in Python Flask',
            'experience': '3-month Web Development Internship',
            'certifications': 'Python for Everybody'
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Profile details updated successfully', response.data)

        # Verify database record
        profile = UserProfile.query.filter_by(user_id=self.user.id).first()
        self.assertIsNotNone(profile)
        self.assertEqual(profile.education_level, 'Bachelor of Computer Applications (BCA)')
        self.assertIn('Python', profile.get_skills_list())
        self.assertIn('Flask', profile.get_skills_list())
        self.assertGreater(profile.completion_percentage(), 50)

    def test_resume_upload_and_docx_parsing(self):
        """Test uploading a real DOCX file, extracting text, and identifying skills"""
        self.login_as_user()

        # Build a temporary in-memory DOCX file
        doc = Document()
        doc.add_heading("Alex Johnson - Software Developer Resume", 0)
        doc.add_paragraph("Education: BCA Graduate, 2026.")
        doc.add_paragraph("Technical Skills: Python, Flask, SQLite, JavaScript, HTML5, CSS3, Git, Bootstrap.")
        doc.add_paragraph("Projects: Built an e-commerce platform using Flask and MySQL.")

        docx_stream = io.BytesIO()
        doc.save(docx_stream)
        docx_stream.seek(0)

        response = self.client.post('/profile/resume/upload', data={
            'resume_file': (docx_stream, 'alex_resume.docx')
        }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'uploaded successfully', response.data)

        # Check database for saved resume record
        resume = Resume.query.filter_by(user_id=self.user.id).first()
        self.assertIsNotNone(resume)
        self.assertEqual(resume.original_filename, 'alex_resume.docx')
        
        # Verify skills were extracted from the document
        extracted_skills = resume.get_skills_list()
        self.assertIn('Python', extracted_skills)
        self.assertIn('Flask', extracted_skills)
        self.assertIn('SQLite', extracted_skills)
        self.assertIn('Git', extracted_skills)

    def test_sync_extracted_skills_to_profile(self):
        """User can review and sync approved skills into profile"""
        self.login_as_user()

        # Initially 1 skill
        profile = UserProfile(user_id=self.user.id)
        profile.set_skills_list(['Python'])
        db.session.add(profile)
        db.session.commit()

        # Sync new approved skills in 'merge' mode
        response = self.client.post('/profile/skills/sync-extracted', data={
            'approved_skills': json.dumps(['Flask', 'SQL', 'Docker']),
            'mode': 'merge'
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Successfully updated your profile skills', response.data)

        profile = UserProfile.query.filter_by(user_id=self.user.id).first()
        skills = profile.get_skills_list()
        self.assertIn('Python', skills)
        self.assertIn('Flask', skills)
        self.assertIn('SQL', skills)
        self.assertIn('Docker', skills)

    def test_unauthorized_resume_download_prevented(self):
        """User cannot download another user's uploaded resume"""
        # Create a resume belonging to user2
        dummy_path = os.path.join(self.app.config['UPLOAD_FOLDER'], 'user2_test.docx')
        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        with open(dummy_path, 'w') as f:
            f.write("confidential data")

        resume2 = Resume(
            user_id=self.user2.id,
            original_filename='private_resume.docx',
            stored_filename='user2_test.docx',
            file_path=dummy_path
        )
        db.session.add(resume2)
        db.session.commit()

        # Login as user 1
        self.login_as_user()

        # Attempt to download user2's resume
        response = self.client.get(f'/profile/resume/download/{resume2.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized access', response.data)

        # Cleanup dummy file
        if os.path.exists(dummy_path):
            os.remove(dummy_path)

if __name__ == '__main__':
    unittest.main()
