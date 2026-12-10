import io
import json
import os
import re
import tempfile
import unittest

from app import create_app
from config import Config
from extensions import db
from models import (
    CareerRecommendation,
    JobDescription,
    LearningRoadmap,
    SkillAnalysis,
    User,
    UserProfile,
)
from modules.analysis.engine import get_or_compute_analysis
from modules.roadmap.engine import get_or_generate_roadmap
from skills_taxonomy import (
    SKILL_TAXONOMY,
    calculate_skill_match,
    get_score_label,
    normalize_skill,
)


class SkillMatchTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_matching_test_resumes')
    JD_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'skillsync_matching_test_jds')


class SkillMatchingEngineUnitTests(unittest.TestCase):
    """Unit tests for central taxonomy, normalization, and calculate_skill_match."""

    def test_01_exact_match(self):
        res = calculate_skill_match(
            user_skills={'Python': 'Intermediate'},
            required_skills=[{'name': 'Python', 'level': 'Intermediate'}],
        )
        self.assertEqual(res['match_percentage'], 100)
        item = res['results'][0]
        self.assertEqual(item['coverage'], 100)
        self.assertEqual(item['status'], 'have')
        self.assertEqual(len(res['have_skills']), 1)

    def test_02_higher_level_match(self):
        res = calculate_skill_match(
            user_skills={'Python': 'Advanced'},
            required_skills=[{'name': 'Python', 'level': 'Intermediate'}],
        )
        self.assertEqual(res['match_percentage'], 100)
        item = res['results'][0]
        self.assertEqual(item['coverage'], 100)
        self.assertEqual(item['status'], 'have')
        self.assertEqual(item['user_level'], 'Advanced')
        self.assertEqual(item['required_level'], 'Intermediate')

    def test_03_lower_level_match(self):
        res = calculate_skill_match(
            user_skills={'Python': 'Beginner'},
            required_skills=[{'name': 'Python', 'level': 'Intermediate'}],
        )
        self.assertEqual(res['match_percentage'], 60)
        item = res['results'][0]
        self.assertEqual(item['coverage'], 60)
        self.assertEqual(item['status'], 'needs improvement')
        self.assertEqual(item['group'], 'needs_improvement')
        self.assertIn('Beginner', item['explanation'])
        self.assertIn('Intermediate', item['explanation'])

    def test_04_related_skill_match(self):
        res = calculate_skill_match(
            user_skills={'SQL': 'Intermediate'},
            required_skills=[{'name': 'MySQL', 'level': 'Intermediate'}],
        )
        self.assertEqual(res['match_percentage'], 50)
        item = res['results'][0]
        self.assertEqual(item['coverage'], 50)
        self.assertEqual(item['status'], 'partly covered')
        self.assertEqual(item['group'], 'needs_improvement')
        self.assertEqual(item['user_skill'], 'SQL')

    def test_05_alias_normalization(self):
        self.assertEqual(normalize_skill(' JS '), 'javascript')
        self.assertEqual(normalize_skill('Postgres'), 'postgresql')
        self.assertEqual(normalize_skill('PY'), 'python')
        self.assertEqual(normalize_skill('Structured Query Language'), 'sql')
        self.assertEqual(normalize_skill('HTML5'), 'html')

        res = calculate_skill_match(
            user_skills=['JS'],
            required_skills=['JavaScript'],
        )
        self.assertEqual(res['match_percentage'], 100)
        self.assertEqual(res['results'][0]['status'], 'have')

    def test_06_no_match(self):
        res = calculate_skill_match(
            user_skills=['HTML'],
            required_skills=['Docker'],
        )
        self.assertEqual(res['match_percentage'], 0)
        item = res['results'][0]
        self.assertEqual(item['coverage'], 0)
        self.assertEqual(item['status'], 'to learn')
        self.assertEqual(item['group'], 'to_learn')

    def test_07_related_skill_explanation(self):
        res = calculate_skill_match(
            user_skills=['Python'],
            required_skills=['Flask'],
        )
        self.assertEqual(res['match_percentage'], 50)
        item = res['results'][0]
        self.assertEqual(item['status'], 'partly covered')
        self.assertIn('Python', item['explanation'])
        self.assertIn('Partly covered by Python', item['short_reason'])

    def test_08_overall_score_averaging_and_rounding(self):
        # 100 + 50 + 100 + 50 + 50 = 350 / 5 = 70%
        res1 = calculate_skill_match(
            user_skills={'SQL': 'Intermediate', 'Python': 'Intermediate', 'Docker': 'Advanced', 'React': 'Advanced'},
            required_skills=['SQL', 'MySQL', 'Python', 'Database Design', 'PostgreSQL'],
        )
        self.assertEqual(res1['match_percentage'], 70)

        # Surplus unrelated skills (Docker, React) must NOT inflate score above 70%
        res2 = calculate_skill_match(
            user_skills={'SQL': 'Intermediate', 'Python': 'Intermediate'},
            required_skills=['SQL', 'MySQL', 'Python', 'Database Design', 'PostgreSQL'],
        )
        self.assertEqual(res2['match_percentage'], 70)

        # Rounding check: (100 + 100 + 0) / 3 = 66.666 -> 67%
        res3 = calculate_skill_match(
            user_skills=['Python', 'Git'],
            required_skills=['Python', 'Git', 'Docker'],
        )
        self.assertEqual(res3['match_percentage'], 67)

        # Empty required list handled safely
        res_empty = calculate_skill_match(['Python'], [])
        self.assertIsNone(res_empty['match_percentage'])
        self.assertEqual(res_empty['total_required_count'], 0)

    def test_09_unknown_skill_handled_safely(self):
        self.assertEqual(normalize_skill('  Proprietary  Engine X  '), 'proprietary engine x')
        self.assertEqual(normalize_skill(''), '')
        self.assertEqual(normalize_skill(None), '')

        res_miss = calculate_skill_match(['Python'], ['Proprietary Engine X'])
        self.assertEqual(res_miss['match_percentage'], 0)
        self.assertEqual(res_miss['results'][0]['status'], 'to learn')

        res_hit = calculate_skill_match(['  proprietary engine x '], ['Proprietary Engine X'])
        self.assertEqual(res_hit['match_percentage'], 100)
        self.assertEqual(res_hit['results'][0]['status'], 'have')

    def test_10_database_administrator_example(self):
        dba_required = [
            'SQL',
            'MySQL',
            'PostgreSQL',
            'SQLite',
            'Database Design',
            'Linux',
        ]
        res = calculate_skill_match(
            user_skills={'SQL': 'Intermediate'},
            required_skills=dba_required,
        )
        # Exact-match only would be 1/6 ~= 16.7%; taxonomy-based partial credit yields much higher score
        self.assertGreater(res['match_percentage'], 30)
        by_skill = {r['required_skill']: r for r in res['results']}
        self.assertEqual(by_skill['SQL']['coverage'], 100)
        self.assertEqual(by_skill['MySQL']['coverage'], 50)
        self.assertEqual(by_skill['PostgreSQL']['coverage'], 50)
        self.assertEqual(by_skill['SQLite']['coverage'], 50)
        self.assertEqual(by_skill['Database Design']['coverage'], 50)
        self.assertEqual(by_skill['Linux']['coverage'], 0)

    def test_score_labels_boundaries(self):
        self.assertEqual(get_score_label(39), 'Just getting started')
        self.assertEqual(get_score_label(40), 'Getting there')
        self.assertEqual(get_score_label(70), 'Getting there')
        self.assertEqual(get_score_label(71), 'Almost ready')

    def test_no_undeserved_credit_for_unrelated_skills(self):
        # SQL should NOT cover MongoDB (NoSQL); Python should NOT cover Docker
        res = calculate_skill_match(
            user_skills={'SQL': 'Advanced', 'Python': 'Advanced'},
            required_skills=['MongoDB', 'Docker'],
        )
        self.assertEqual(res['match_percentage'], 0)
        self.assertEqual(len(res['to_learn_skills']), 2)

    def test_taxonomy_covers_predefined_role_skills(self):
        roles_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'career_roles.json')
        with open(roles_path, 'r', encoding='utf-8') as f:
            roles = json.load(f)
        for role in roles:
            for skill in role.get('required_skills', []):
                canon = normalize_skill(skill)
                self.assertIn(canon, SKILL_TAXONOMY, f"Missing '{skill}' ('{canon}') in SKILL_TAXONOMY")


class SkillMatchingIntegrationTests(unittest.TestCase):
    """End-to-end Flask tests for matching, UI presentation, roadmap priority, and recalculation."""

    def setUp(self):
        self.app = create_app(SkillMatchTestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        os.makedirs(self.app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(self.app.config['JD_UPLOAD_FOLDER'], exist_ok=True)

        self.user = User(full_name='Test Learner', email='learner@example.com')
        self.user.set_password('Pass1234')
        db.session.add(self.user)
        db.session.commit()

        self.client.post('/auth/login', data={
            'email': 'learner@example.com',
            'password': 'Pass1234',
        }, follow_redirects=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_predefined_role_match_ui_three_groups_and_single_counts(self):
        # Profile: SQL (Intermediate), Python (Beginner), Git (Intermediate)
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['SQL', 'Python', 'Git']),
            'skill_proficiencies': json.dumps({
                'SQL': 'Intermediate',
                'Python': 'Beginner',
                'Git': 'Intermediate',
            }),
            'action': 'save',
        })

        # Select Database Administrator predefined role
        self.client.post('/career/select-predefined', data={'role_id': 'database-administrator'})

        resp = self.client.get('/analysis/', follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        # Three main groups present
        self.assertIn('Skills you have', html)
        self.assertIn('Needs improvement', html)
        self.assertIn('Skills to learn', html)
        self.assertNotIn('Other skills you have', html)

        # Partial credit explanation displayed simply
        self.assertIn('Partly covered by SQL', html)

        # Summary counts shown once
        main_text = re.sub(r'<[^>]+>', ' ', html.split('<main')[1].split('</main>')[0])
        self.assertEqual(main_text.count('1 skill you have'), 1)
        self.assertEqual(main_text.count('3 need improvement'), 1)
        self.assertEqual(main_text.count('2 to learn'), 1)

        # Score label shown once and accurate
        # DBA requires SQL(100), MySQL(50), PostgreSQL(50), SQLite(50), Linux(0), Problem Solving(0) -> 250/6 = 42% -> Getting there
        self.assertIn('42%', main_text)
        self.assertEqual(main_text.count('Getting there'), 1)

    def test_pasted_and_uploaded_jd_use_same_engine(self):
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['JS', 'Python', 'SQL']),
            'skill_proficiencies': json.dumps({
                'JS': 'Intermediate',
                'Python': 'Beginner',
                'SQL': 'Intermediate',
            }),
            'action': 'save',
        })

        # 1. Pasted JD requiring TypeScript, Flask, Docker
        self.client.post('/career/jd/paste', data={
            'role_title': 'Web Engineer',
            'jd_text': 'Required skills: TypeScript, Flask, Docker',
        })
        resp_paste = self.client.get('/analysis/')
        html_paste = resp_paste.get_data(as_text=True)
        self.assertIn('Partly covered by JavaScript', html_paste)
        self.assertIn('Partly covered by Python', html_paste)
        self.assertIn('33%', html_paste)  # (50 + 50 + 0) / 3 = 33%
        self.assertIn('Just getting started', html_paste)

        # 2. Uploaded JD (.txt) requiring JavaScript, Python, MySQL
        txt_stream = io.BytesIO(b'Must know JavaScript, Python, and MySQL.')
        self.client.post('/career/jd/upload', data={
            'role_title': 'Uploaded Role',
            'jd_file': (txt_stream, 'role_jd.txt'),
        }, content_type='multipart/form-data')

        resp_upload = self.client.get('/analysis/')
        html_upload = resp_upload.get_data(as_text=True)
        # JavaScript=100 (via JS alias), Python=60 (Beginner<Intermediate), MySQL=50 (via SQL) -> 210/3 = 70%
        self.assertIn('70%', html_upload)
        self.assertIn('Getting there', html_upload)

    def test_recalculation_when_skill_level_or_skills_change(self):
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['Python', 'SQL', 'Git']),
            'skill_proficiencies': json.dumps({
                'Python': 'Beginner',
                'SQL': 'Intermediate',
                'Git': 'Intermediate',
            }),
            'action': 'save',
        })
        self.client.post('/career/jd/paste', data={
            'role_title': 'Python Role',
            'jd_text': 'Required: Python, Flask, Docker',
        })

        # Initial: Python=60, Flask=50, Docker=0 -> 110/3 = 37%
        r1 = self.client.get('/analysis/')
        self.assertIn(b'37%', r1.data)
        self.assertIn(b'Just getting started', r1.data)

        # Change Python level Beginner -> Intermediate (invalidates old analysis!)
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['Python', 'SQL', 'Git']),
            'skill_proficiencies': json.dumps({
                'Python': 'Intermediate',
                'SQL': 'Intermediate',
                'Git': 'Intermediate',
            }),
            'action': 'save',
        })
        # Old SkillAnalysis deleted immediately on save
        self.assertEqual(SkillAnalysis.query.filter_by(user_id=self.user.id).count(), 0)

        # Viewing /analysis recalculates: Python=100, Flask=50, Docker=0 -> 150/3 = 50%
        r2 = self.client.get('/analysis/')
        self.assertIn(b'50%', r2.data)
        self.assertIn(b'Getting there', r2.data)

        # Add Docker -> Python=100, Flask=50, Docker=100 -> 250/3 = 83% -> Almost ready
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['Python', 'SQL', 'Git', 'Docker']),
            'skill_proficiencies': json.dumps({
                'Python': 'Intermediate',
                'SQL': 'Intermediate',
                'Git': 'Intermediate',
                'Docker': 'Intermediate',
            }),
            'action': 'save',
        })
        r3 = self.client.get('/analysis/')
        self.assertIn(b'83%', r3.data)
        self.assertIn(b'Almost ready', r3.data)

        # Remove Docker -> score drops back to 50%
        self.client.post('/profile/save', data={
            'full_name': 'Test Learner',
            'skills': json.dumps(['Python', 'SQL', 'Git']),
            'skill_proficiencies': json.dumps({
                'Python': 'Intermediate',
                'SQL': 'Intermediate',
                'Git': 'Intermediate',
            }),
            'action': 'save',
        })
        r4 = self.client.get('/analysis/')
        self.assertIn(b'50%', r4.data)

    def test_roadmap_prioritization_and_foundation_messaging(self):
        profile = UserProfile(user_id=self.user.id)
        profile.set_skills_list(['Python', 'Git'])
        profile.set_skill_proficiencies({'Python': 'Intermediate', 'Git': 'Beginner'})
        db.session.add(profile)

        jd = JobDescription(
            user_id=self.user.id,
            role_title='Backend Dev',
            required_skills=json.dumps(['Python', 'Flask', 'Git', 'Docker']),
            is_active=True,
        )
        db.session.add(jd)
        self.user.target_role = 'Backend Dev'
        db.session.commit()

        # Python: 100% (excluded), Docker: 0% (priority 1), Git: 60% (priority 2), Flask: 50% (priority 3)
        roadmap, _, status = get_or_generate_roadmap(self.user)
        self.assertEqual(status, 'active')
        items = roadmap.get_roadmap_list()
        ordered_skills = [i['skill_name'] for i in items]
        self.assertEqual(ordered_skills, ['Docker', 'Git', 'Flask'])

        flask_item = items[2]
        self.assertEqual(flask_item['status'], 'partly covered')
        self.assertIn('Python', flask_item['short_explanation'])


if __name__ == '__main__':
    unittest.main()
