import os

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY')
    if not SECRET_KEY or not SECRET_KEY.strip():
        raise RuntimeError(
            "SECRET_KEY environment variable is missing. "
            "Set SECRET_KEY before starting SkillSync "
            "(for example, in PowerShell: $env:SECRET_KEY='your-secret-key')."
        )
    
    # SQLite Database located inside the instance folder
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        f"sqlite:///{os.path.join(basedir, 'instance', 'skillsync.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Secure private file upload configurations
    UPLOAD_FOLDER = os.path.join(basedir, 'uploads', 'resumes')
    JD_UPLOAD_FOLDER = os.path.join(basedir, 'uploads', 'job_descriptions')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max limit
    ALLOWED_EXTENSIONS = {'pdf', 'docx'}
    ALLOWED_JD_EXTENSIONS = {'pdf', 'docx', 'txt'}
