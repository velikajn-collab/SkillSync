import os
import io
import json
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from docx import Document
from app import create_app
from extensions import db
from models import User, UserProfile, JobDescription
from config import Config
import modules.career.routes as career_routes
from modules.profile.parser import load_career_roles, extract_skills_from_text, extract_text_from_file

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_test_jds')

class Phase3TestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        # Primary test user
        self.user = User(full_name='Maya Sharma', email='maya@example.com')
        self.user.set_password('Secret123')
        db.session.add(self.user)

        # Secondary test user for access control testing
        self.user2 = User(full_name='Rahul Verma', email='rahul@example.com')
        self.user2.set_password('Secret123')
        db.session.add(self.user2)

        db.session.commit()

        # Unlock Step 2 (Target Role) for primary test user by satisfying Step 1 (3+ skills)
        profile = UserProfile(user_id=self.user.id)
        profile.set_skills_list(['Python', 'SQL', 'Git'])
        db.session.add(profile)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def login_as_user(self):
        return self.client.post('/auth/login', data={
            'email': 'maya@example.com',
            'password': 'Secret123'
        }, follow_redirects=True)

    def test_predefined_roles_catalog_loaded(self):
        """Verify the curated career roles catalog loads and contains essential roles"""
        roles = load_career_roles()
        self.assertIsInstance(roles, list)
        self.assertGreater(len(roles), 5)
        
        role_ids = [r['id'] for r in roles]
        self.assertIn('full-stack-python', role_ids)
        self.assertIn('frontend-developer', role_ids)
        self.assertIn('data-analyst', role_ids)
        self.assertIn('cloud-devops-engineer', role_ids)

    def test_unauthenticated_career_access_redirects(self):
        """Unauthenticated access to /career must redirect to login page"""
        response = self.client.get('/career', follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/auth/login', response.headers['Location'])

    def test_select_predefined_career_role(self):
        """User can select an industry-standard role and set it as active benchmark"""
        self.login_as_user()

        response = self.client.post('/career/select-predefined', data={
            'role_id': 'full-stack-python'
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Target career role set to', response.data)
        self.assertIn(b'Full Stack Python Developer', response.data)

        # Verify database record
        user = db.session.get(User, self.user.id)
        self.assertEqual(user.target_role, 'Full Stack Python Developer')

        active_target = user.get_active_target()
        self.assertIsNotNone(active_target)
        self.assertEqual(active_target.role_title, 'Full Stack Python Developer')
        self.assertEqual(active_target.source_type, 'predefined')
        self.assertTrue(active_target.is_active)

        skills = active_target.get_required_skills_list()
        self.assertIn('Python', skills)
        self.assertIn('Flask', skills)
        self.assertIn('SQL', skills)
        self.assertIn('REST API', skills)

    def test_paste_job_description_extracts_skills(self):
        """User can paste custom job description text and automatically extract required skills"""
        self.login_as_user()

        jd_text = """
        Job Opening: Junior Backend Engineer
        We are seeking talented developers with strong skills in Python, Flask, and PostgreSQL.
        You should have experience with Docker, Git version control, and building REST APIs.
        Bonus: Knowledge of Linux and Agile / Scrum methodologies.
        """

        response = self.client.post('/career/jd/paste', data={
            'role_title': 'Junior Backend Engineer',
            'company': 'FinTech Innovations Ltd.',
            'jd_text': jd_text
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'processed! Found', response.data)

        user = db.session.get(User, self.user.id)
        self.assertEqual(user.target_role, 'Junior Backend Engineer')

        active_target = user.get_active_target()
        self.assertIsNotNone(active_target)
        self.assertEqual(active_target.source_type, 'pasted_text')
        self.assertEqual(active_target.company, 'FinTech Innovations Ltd.')

        skills = active_target.get_required_skills_list()
        self.assertIn('Python', skills)
        self.assertIn('Flask', skills)
        self.assertIn('PostgreSQL', skills)
        self.assertIn('Docker', skills)
        self.assertIn('Git', skills)
        self.assertIn('REST API', skills)
        self.assertIn('Linux', skills)

    def test_upload_job_description_docx(self):
        """Test uploading a real DOCX job description, extracting text and skills securely"""
        self.login_as_user()

        # Build in-memory DOCX
        doc = Document()
        doc.add_heading("Cloud & DevOps Associate Opening", 0)
        doc.add_paragraph("Company: Global Cloud Solutions")
        doc.add_paragraph("Key Technical Requirements: Linux operating systems, Docker containerization, Kubernetes orchestration, AWS cloud platform, Git, and Python.")

        docx_stream = io.BytesIO()
        doc.save(docx_stream)
        docx_stream.seek(0)

        response = self.client.post('/career/jd/upload', data={
            'role_title': 'Cloud & DevOps Associate',
            'company': 'Global Cloud Solutions',
            'jd_file': (docx_stream, 'cloud_jd.docx')
        }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'uploaded successfully', response.data)

        user = db.session.get(User, self.user.id)
        active_target = user.get_active_target()
        self.assertIsNotNone(active_target)
        self.assertEqual(active_target.source_type, 'uploaded_file')
        self.assertEqual(active_target.original_filename, 'cloud_jd.docx')
        self.assertTrue(active_target.stored_filename.startswith(f"user_{self.user.id}_"))

        skills = active_target.get_required_skills_list()
        self.assertIn('Linux', skills)
        self.assertIn('Docker', skills)
        self.assertIn('Kubernetes', skills)
        self.assertIn('AWS', skills)
        self.assertIn('Git', skills)
        self.assertIn('Python', skills)

    def test_upload_job_description_txt(self):
        """Test uploading a plain text (.txt) job description document"""
        self.login_as_user()

        txt_content = "Requirements: Strong problem solving with Java, Spring Boot, MySQL, and Data Structures."
        txt_stream = io.BytesIO(txt_content.encode('utf-8'))

        response = self.client.post('/career/jd/upload', data={
            'role_title': 'Java Backend Intern',
            'company': 'Tech Corp',
            'jd_file': (txt_stream, 'job_spec.txt')
        }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'uploaded successfully', response.data)

        user = db.session.get(User, self.user.id)
        active_target = user.get_active_target()
        self.assertIsNotNone(active_target)
        self.assertIn('Java', active_target.get_required_skills_list())
        self.assertIn('Spring Boot', active_target.get_required_skills_list())
        self.assertIn('MySQL', active_target.get_required_skills_list())

    def test_sync_and_refine_required_skills(self):
        """User can review, refine, add, or delete required skills for their target role"""
        self.login_as_user()

        # Create target
        jd = JobDescription(
            user_id=self.user.id,
            role_title='Full Stack Developer',
            source_type='predefined',
            required_skills=json.dumps(['Python', 'HTML5', 'CSS3']),
            is_active=True
        )
        db.session.add(jd)
        self.user.target_role = 'Full Stack Developer'
        db.session.commit()

        # Sync refined skills
        refined_skills = ['Python', 'HTML5', 'CSS3', 'JavaScript', 'Bootstrap', 'SQLite']
        response = self.client.post('/career/jd/sync-skills', data={
            'jd_id': jd.id,
            'role_title': 'Senior Full Stack Developer',
            'company': 'Custom Refinement',
            'approved_skills': json.dumps(refined_skills)
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'updated successfully', response.data)

        updated_jd = db.session.get(JobDescription, jd.id)
        self.assertEqual(updated_jd.role_title, 'Senior Full Stack Developer')
        self.assertEqual(len(updated_jd.get_required_skills_list()), 6)
        self.assertIn('JavaScript', updated_jd.get_required_skills_list())
        self.assertIn('SQLite', updated_jd.get_required_skills_list())

    def test_switch_active_target(self):
        """User can switch between multiple saved target roles"""
        self.login_as_user()

        jd1 = JobDescription(
            user_id=self.user.id,
            role_title='Role 1: Python Dev',
            source_type='predefined',
            is_active=True
        )
        jd2 = JobDescription(
            user_id=self.user.id,
            role_title='Role 2: Data Analyst',
            source_type='predefined',
            is_active=False
        )
        db.session.add_all([jd1, jd2])
        self.user.target_role = 'Role 1: Python Dev'
        db.session.commit()

        # Switch to jd2
        response = self.client.post(f'/career/jd/set-active/{jd2.id}', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Active career target switched to', response.data)
        self.assertIn(b'Role 2: Data Analyst', response.data)

        user = db.session.get(User, self.user.id)
        self.assertEqual(user.target_role, 'Role 2: Data Analyst')
        self.assertFalse(db.session.get(JobDescription, jd1.id).is_active)
        self.assertTrue(db.session.get(JobDescription, jd2.id).is_active)

    def test_unauthorized_download_and_delete_prevented(self):
        """User cannot download or delete another user's job description document"""
        # Create a JD owned by user 2
        jd_user2 = JobDescription(
            user_id=self.user2.id,
            role_title='Private Role',
            source_type='uploaded_file',
            original_filename='private_jd.pdf',
            stored_filename='user_2_private.pdf',
            is_active=True
        )
        db.session.add(jd_user2)
        db.session.commit()

        # Login as user 1
        self.login_as_user()

        # Attempt download
        response = self.client.get(f'/career/jd/download/{jd_user2.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized', response.data)

        # Attempt delete
        delete_response = self.client.post(f'/career/jd/delete/{jd_user2.id}', follow_redirects=True)
        self.assertIn(b'Unauthorized action', delete_response.data)

        # Verify record still exists
        self.assertIsNotNone(db.session.get(JobDescription, jd_user2.id))

    def test_delete_active_jd_updates_target_role(self):
        """Deleting an active target gracefully cleans up user's active role"""
        self.login_as_user()

        jd = JobDescription(
            user_id=self.user.id,
            role_title='Temporary Role',
            source_type='predefined',
            is_active=True
        )
        db.session.add(jd)
        self.user.target_role = 'Temporary Role'
        db.session.commit()

        response = self.client.post(f'/career/jd/delete/{jd.id}', follow_redirects=True)
        self.assertEqual(response.status_code, 200)

        user = db.session.get(User, self.user.id)
        self.assertIsNone(user.target_role)
        self.assertIsNone(db.session.get(JobDescription, jd.id))

    # ==================== COMBINED JOB DESCRIPTION TAB & PRIORITY TESTS ====================

    def test_analyze_jd_pasted_text_only_reuses_paste_logic(self):
        """Pasted text only invokes paste_jd logic and saves target as Pasted text."""
        self.login_as_user()

        with patch.object(career_routes, 'paste_jd', wraps=career_routes.paste_jd) as mock_paste, \
             patch.object(career_routes, 'upload_jd', wraps=career_routes.upload_jd) as mock_upload:
            resp = self.client.post('/career/jd/analyze', data={
                'role_title': 'Junior Python Developer',
                'company': 'Acme Tech',
                'jd_text': 'Looking for skills in Python, Flask, SQL, and Git.',
            }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(mock_paste.call_count, 1)
        self.assertEqual(mock_upload.call_count, 0)

        active = db.session.get(User, self.user.id).get_active_target()
        self.assertIsNotNone(active)
        self.assertEqual(active.source_type, 'pasted_text')
        self.assertEqual(active.role_title, 'Junior Python Developer')
        self.assertEqual(active.company, 'Acme Tech')
        self.assertIn('Python', active.get_required_skills_list())
        self.assertIn('Flask', active.get_required_skills_list())

    def test_analyze_jd_file_only_reuses_upload_logic(self):
        """File only (PDF/DOCX/TXT) invokes upload_jd logic and saves uploaded file and target."""
        self.login_as_user()

        txt_stream = io.BytesIO(b'Required skills: Docker, Kubernetes, Linux, and Python.')
        with patch.object(career_routes, 'upload_jd', wraps=career_routes.upload_jd) as mock_upload, \
             patch.object(career_routes, 'paste_jd', wraps=career_routes.paste_jd) as mock_paste:
            resp = self.client.post('/career/jd/analyze', data={
                'role_title': 'Cloud Intern',
                'company': 'SkyOps',
                'jd_text': '',
                'jd_file': (txt_stream, 'cloud_intern.txt'),
            }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(mock_upload.call_count, 1)
        self.assertEqual(mock_paste.call_count, 0)

        active = db.session.get(User, self.user.id).get_active_target()
        self.assertIsNotNone(active)
        self.assertEqual(active.source_type, 'uploaded_file')
        self.assertEqual(active.original_filename, 'cloud_intern.txt')
        self.assertTrue(os.path.exists(active.file_path))
        self.assertIn('Docker', active.get_required_skills_list())
        self.assertIn('Kubernetes', active.get_required_skills_list())

    def test_analyze_jd_both_text_and_file_prioritizes_file_with_note(self):
        """When both text and file are provided, file is processed, text is ignored, and priority note is shown."""
        self.login_as_user()

        doc = Document()
        doc.add_paragraph('Required: Docker, Kubernetes, AWS')
        stream = io.BytesIO()
        doc.save(stream)
        stream.seek(0)

        with patch.object(career_routes, 'upload_jd', wraps=career_routes.upload_jd) as mock_upload, \
             patch.object(career_routes, 'paste_jd', wraps=career_routes.paste_jd) as mock_paste:
            resp = self.client.post('/career/jd/analyze', data={
                'role_title': 'Platform Engineer',
                'company': 'CloudCo',
                'jd_text': 'Should not be used: React, TypeScript, CSS3',
                'jd_file': (stream, 'platform_jd.docx'),
            }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(mock_upload.call_count, 1)
        self.assertEqual(mock_paste.call_count, 0)

        html = resp.get_data(as_text=True)
        self.assertIn('The uploaded file will be used instead of the pasted text.', html)

        active = db.session.get(User, self.user.id).get_active_target()
        self.assertIsNotNone(active)
        self.assertEqual(active.source_type, 'uploaded_file')
        self.assertEqual(JobDescription.query.filter_by(user_id=self.user.id).count(), 1)
        skills = active.get_required_skills_list()
        self.assertIn('Docker', skills)
        self.assertNotIn('React', skills)

    def test_analyze_jd_neither_input_shows_friendly_error_without_extraction(self):
        """Submitting empty form shows friendly validation error and does not invoke extraction logic."""
        self.login_as_user()

        with patch.object(career_routes, 'extract_skills_from_text') as mock_extract, \
             patch.object(career_routes, 'extract_text_from_file') as mock_extract_file, \
             patch.object(career_routes, 'paste_jd') as mock_paste, \
             patch.object(career_routes, 'upload_jd') as mock_upload:
            resp = self.client.post('/career/jd/analyze', data={
                'role_title': '',
                'company': '',
                'jd_text': '   ',
            }, content_type='multipart/form-data', follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('Please paste a job description or upload a PDF, DOCX, or TXT file to analyze.', html)
        mock_extract.assert_not_called()
        mock_extract_file.assert_not_called()
        mock_paste.assert_not_called()
        mock_upload.assert_not_called()
        self.assertEqual(JobDescription.query.filter_by(user_id=self.user.id).count(), 0)

    def test_jd_tab_client_clear_text_and_remove_file_are_independent(self):
        """
        Execute the rendered Career page inline script in Node.js to verify:
        - Removing selected file clears filename/file only while keeping pasted text.
        - Clicking Clear clears pasted text only while keeping selected file.
        """
        self.login_as_user()
        html = self.client.get('/career/?tab=jd', follow_redirects=True).get_data(as_text=True)
        scripts = re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', html, re.S)
        career_script = next((s for s in scripts if 'analyzeJdForm' in s), None)
        self.assertIsNotNone(career_script, 'Inline Career JS not found')

        node_harness = f"""
const vm = require('vm');
const makeClassList = (initial = []) => {{
  const set = new Set(initial);
  return {{
    add: (...c) => c.forEach(x => set.add(x)),
    remove: (...c) => c.forEach(x => set.delete(x)),
    toggle: (c, force) => force === undefined ? (set.has(c) ? (set.delete(c), false) : (set.add(c), true)) : (force ? (set.add(c), true) : (set.delete(c), false)),
    contains: (c) => set.has(c),
  }};
}};
const makeEl = (id, opts = {{}}) => {{
  const listeners = {{}};
  return {{
    id,
    value: opts.value || '',
    files: opts.files || [],
    textContent: '',
    disabled: false,
    dataset: {{}},
    classList: makeClassList(opts.classes || []),
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    dispatch: (ev, extra = {{}}) => (listeners[ev] || []).forEach(fn => fn(Object.assign({{ preventDefault: () => {{}}, stopPropagation: () => {{}}, target: {{ classList: makeClassList() }}, closest: () => null }}, extra))),
    querySelectorAll: () => [],
    getAttribute: () => '',
    focus: () => {{}},
  }};
}};
const elements = {{
  analyzeJdForm: makeEl('analyzeJdForm'),
  analyzeJdSubmitBtn: makeEl('analyzeJdSubmitBtn'),
  clearPasteJdBtn: makeEl('clearPasteJdBtn'),
  jd_text: makeEl('jd_text'),
  jd_file: (() => {{
    const el = makeEl('jd_file');
    let _val = '';
    let _files = [];
    Object.defineProperty(el, 'value', {{
      get: () => _val,
      set: (v) => {{ _val = v; if (v === '') _files = []; }},
    }});
    Object.defineProperty(el, 'files', {{
      get: () => _files,
      set: (f) => {{ _files = f; }},
    }});
    return el;
  }})(),
  jdUploadDropzone: makeEl('jdUploadDropzone'),
  selectedJdFilePreview: makeEl('selectedJdFilePreview', {{ classes: ['d-none'] }}),
  selectedJdFileName: makeEl('selectedJdFileName'),
  clearSelectedJdFileBtn: makeEl('clearSelectedJdFileBtn'),
  jdFilePriorityNote: makeEl('jdFilePriorityNote', {{ classes: ['d-none'] }}),
  jdEmptyValidationAlert: makeEl('jdEmptyValidationAlert', {{ classes: ['d-none'] }}),
}};
let domReadyCb = null;
const document = {{
  addEventListener: (ev, fn) => {{ if (ev === 'DOMContentLoaded') domReadyCb = fn; }},
  getElementById: (id) => elements[id] || null,
  querySelectorAll: () => [],
}};
vm.runInNewContext({json.dumps(career_script)}, {{ document, window: {{}}, DataTransfer: function() {{ this.items = {{ add: () => {{}} }}; }} }});
domReadyCb();

// Scenario A: Both text and file selected -> Remove file clears file only, keeps pasted text
elements.jd_text.value = 'Python and Flask required';
elements.jd_file.files = [{{ name: 'backend_role.pdf' }}];
elements.jd_file.value = 'C:/fakepath/backend_role.pdf';
elements.jd_text.dispatch('input');
elements.jd_file.dispatch('change');
const noteVisibleBoth = !elements.jdFilePriorityNote.classList.contains('d-none');
const previewNameBefore = elements.selectedJdFileName.textContent;

elements.clearSelectedJdFileBtn.dispatch('click');
const afterRemoveFile = {{
  fileValue: elements.jd_file.value,
  fileName: elements.selectedJdFileName.textContent,
  previewHidden: elements.selectedJdFilePreview.classList.contains('d-none'),
  textPreserved: elements.jd_text.value,
  noteHidden: elements.jdFilePriorityNote.classList.contains('d-none'),
}};

// Scenario B: Re-select file with text -> Click Clear clears text only, keeps file
elements.jd_file.files = [{{ name: 'backend_role.pdf' }}];
elements.jd_file.value = 'C:/fakepath/backend_role.pdf';
elements.jd_file.dispatch('change');
elements.clearPasteJdBtn.dispatch('click');
const afterClearText = {{
  textValue: elements.jd_text.value,
  fileValuePreserved: elements.jd_file.value,
  fileNamePreserved: elements.selectedJdFileName.textContent,
  previewVisible: !elements.selectedJdFilePreview.classList.contains('d-none'),
  noteHidden: elements.jdFilePriorityNote.classList.contains('d-none'),
}};

console.log(JSON.stringify({{ noteVisibleBoth, previewNameBefore, afterRemoveFile, afterClearText }}));
"""
        proc = subprocess.run(['node', '-e', node_harness], capture_output=True, text=True, check=True)
        result = json.loads(proc.stdout.strip())
        self.assertTrue(result['noteVisibleBoth'])
        self.assertEqual(result['previewNameBefore'], 'backend_role.pdf')
        self.assertEqual(result['afterRemoveFile']['fileValue'], '')
        self.assertEqual(result['afterRemoveFile']['fileName'], '')
        self.assertTrue(result['afterRemoveFile']['previewHidden'])
        self.assertEqual(result['afterRemoveFile']['textPreserved'], 'Python and Flask required')
        self.assertTrue(result['afterRemoveFile']['noteHidden'])

        self.assertEqual(result['afterClearText']['textValue'], '')
        self.assertEqual(result['afterClearText']['fileValuePreserved'], 'C:/fakepath/backend_role.pdf')
        self.assertEqual(result['afterClearText']['fileNamePreserved'], 'backend_role.pdf')
        self.assertTrue(result['afterClearText']['previewVisible'])
        self.assertTrue(result['afterClearText']['noteHidden'])

    def test_saved_source_labels_and_target_actions_regression(self):
        """Saved targets display Standard role, Pasted text, and Uploaded file; edit/download/remove/change still work."""
        self.login_as_user()

        # 1. Standard role
        self.client.post('/career/select-predefined', data={'role_id': 'full-stack-python'}, follow_redirects=True)
        html_std = self.client.get('/career/', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Standard role', html_std)

        # 2. Pasted text
        self.client.post('/career/jd/analyze', data={
            'role_title': 'Pasted Backend Role',
            'jd_text': 'Python, Flask, SQL',
        }, content_type='multipart/form-data', follow_redirects=True)
        html_paste = self.client.get('/career/', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Pasted text', html_paste)
        self.assertIn('Standard role', html_paste)

        # 3. Uploaded file
        txt_stream = io.BytesIO(b'Docker, Kubernetes, AWS, Linux')
        self.client.post('/career/jd/analyze', data={
            'role_title': 'Uploaded DevOps Role',
            'jd_file': (txt_stream, 'devops_jd.txt'),
        }, content_type='multipart/form-data', follow_redirects=True)
        html_up = self.client.get('/career/?tab=jd', follow_redirects=True).get_data(as_text=True)
        self.assertIn('Uploaded file', html_up)
        self.assertIn('Pasted text', html_up)
        self.assertIn('Standard role', html_up)

        active = db.session.get(User, self.user.id).get_active_target()
        self.assertEqual(active.source_type, 'uploaded_file')

        # Regression: download works
        dl_resp = self.client.get(f'/career/jd/download/{active.id}', follow_redirects=False)
        self.assertEqual(dl_resp.status_code, 200)
        self.assertIn(b'Docker, Kubernetes, AWS, Linux', dl_resp.data)
        dl_resp.close()

        # Regression: edit required skills works
        edit_resp = self.client.post('/career/jd/sync-skills', data={
            'jd_id': active.id,
            'role_title': 'Uploaded DevOps Role',
            'approved_skills': json.dumps(['Docker', 'Kubernetes', 'Terraform']),
            'action': 'save',
        }, follow_redirects=True)
        self.assertEqual(edit_resp.status_code, 200)
        self.assertIn('Terraform', db.session.get(JobDescription, active.id).get_required_skills_list())

        # Regression: remove uploaded file works
        rm_resp = self.client.post(f'/career/jd/remove-file/{active.id}', follow_redirects=True)
        self.assertEqual(rm_resp.status_code, 200)
        self.assertIsNone(db.session.get(JobDescription, active.id))

        # Regression: change target role works
        self.client.post('/career/select-predefined', data={'role_id': 'data-analyst'}, follow_redirects=True)
        chg_resp = self.client.post('/career/change-target-role', follow_redirects=True)
        self.assertEqual(chg_resp.status_code, 200)
        self.assertIsNone(db.session.get(User, self.user.id).get_active_target())

if __name__ == '__main__':
    unittest.main()
