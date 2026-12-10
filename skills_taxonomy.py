"""
Central Skill Taxonomy, Normalization, and Matching Engine for SkillSync.

Provides:
- SKILL_TAXONOMY: Canonical skills, aliases, categories, and directional relationship strengths.
- normalize_skill(skill_name): Single normalization helper used across all SkillSync inputs.
- calculate_skill_match(user_skills, required_skills): Taxonomy- and level-aware skill matcher.
"""

from decimal import Decimal, ROUND_HALF_UP
import re

RELATED_SKILL_THRESHOLD = 0.5

SKILL_LEVELS = {
    "beginner": 1,
    "intermediate": 2,
    "advanced": 3,
}

LEVEL_NAMES = {
    1: "Beginner",
    2: "Intermediate",
    3: "Advanced",
}

DEFAULT_REQUIRED_LEVEL = "Intermediate"
DEFAULT_USER_LEVEL = "Intermediate"

SKILL_TAXONOMY = {
    # ==================== Programming Languages ====================
    "python": {
        "display": "Python",
        "category": "Programming Languages",
        "aliases": ["python", "python3", "python 3", "py"],
        "related": {
            "flask": 0.7,
            "django": 0.7,
            "fastapi": 0.7,
            "pandas": 0.6,
            "numpy": 0.6,
            "scikit-learn": 0.55,
            "pytest": 0.55,
        },
    },
    "java": {
        "display": "Java",
        "category": "Programming Languages",
        "aliases": ["java", "core java", "j2ee", "java se", "java ee"],
        "related": {
            "spring boot": 0.75,
            "kotlin": 0.7,
            "object-oriented programming (oop)": 0.6,
        },
    },
    "c++": {
        "display": "C++",
        "category": "Programming Languages",
        "aliases": ["c++", "cpp", "c plus plus"],
        "related": {
            "c": 0.75,
            "data structures": 0.6,
            "object-oriented programming (oop)": 0.6,
        },
    },
    "c": {
        "display": "C",
        "category": "Programming Languages",
        "aliases": ["c language", "c programming", "ansi c"],
        "exact_only_aliases": ["c"],
        "related": {
            "c++": 0.75,
            "linux": 0.5,
            "data structures": 0.55,
        },
    },
    "c#": {
        "display": "C#",
        "category": "Programming Languages",
        "aliases": ["c#", "csharp", "c-sharp", ".net c#"],
        "related": {
            ".net": 0.8,
            "object-oriented programming (oop)": 0.6,
        },
    },
    "javascript": {
        "display": "JavaScript",
        "category": "Programming Languages",
        "aliases": ["javascript", "js", "ecmascript", "es6", "es6+"],
        "related": {
            "typescript": 0.8,
            "node.js": 0.7,
            "react": 0.65,
            "vue.js": 0.65,
            "angular": 0.6,
            "express.js": 0.6,
        },
    },
    "typescript": {
        "display": "TypeScript",
        "category": "Programming Languages",
        "aliases": ["typescript", "ts"],
        "related": {
            "javascript": 0.9,
            "angular": 0.65,
            "react": 0.6,
            "node.js": 0.6,
            "next.js": 0.6,
        },
    },
    "php": {
        "display": "PHP",
        "category": "Programming Languages",
        "aliases": ["php", "php7", "php8"],
        "related": {
            "sql": 0.5,
            "rest api": 0.5,
        },
    },
    "go": {
        "display": "Go",
        "category": "Programming Languages",
        "aliases": ["golang", "go language", "go programming"],
        "exact_only_aliases": ["go"],
        "related": {
            "docker": 0.5,
            "rest api": 0.55,
        },
    },
    "rust": {
        "display": "Rust",
        "category": "Programming Languages",
        "aliases": ["rust", "rustlang"],
        "related": {
            "c++": 0.6,
        },
    },
    "ruby": {
        "display": "Ruby",
        "category": "Programming Languages",
        "aliases": ["ruby", "ruby on rails", "rails"],
        "related": {
            "rest api": 0.5,
        },
    },
    "kotlin": {
        "display": "Kotlin",
        "category": "Programming Languages",
        "aliases": ["kotlin"],
        "related": {
            "java": 0.75,
            "object-oriented programming (oop)": 0.6,
        },
    },
    "swift": {
        "display": "Swift",
        "category": "Programming Languages",
        "aliases": ["swift", "swiftui"],
        "related": {
            "object-oriented programming (oop)": 0.55,
        },
    },
    "r": {
        "display": "R",
        "category": "Data & Analytics",
        "aliases": ["r language", "r programming", "rstudio"],
        "exact_only_aliases": ["r"],
        "related": {
            "statistics": 0.7,
            "data visualization": 0.6,
            "data analysis": 0.65,
        },
    },
    "scala": {
        "display": "Scala",
        "category": "Programming Languages",
        "aliases": ["scala"],
        "related": {
            "java": 0.65,
            "spark": 0.7,
        },
    },

    # ==================== Web Development ====================
    "html": {
        "display": "HTML5",
        "category": "Web Technologies",
        "aliases": ["html", "html5", "html 5"],
        "related": {
            "css": 0.5,
        },
    },
    "css": {
        "display": "CSS3",
        "category": "Web Technologies",
        "aliases": ["css", "css3", "css 3"],
        "related": {
            "html": 0.5,
            "bootstrap": 0.65,
            "tailwind css": 0.65,
            "sass": 0.75,
            "responsive design": 0.65,
        },
    },
    "sass": {
        "display": "Sass",
        "category": "Web Technologies",
        "aliases": ["sass", "scss"],
        "related": {
            "css": 0.85,
        },
    },
    "responsive design": {
        "display": "Responsive Design",
        "category": "Web Technologies",
        "aliases": ["responsive design", "responsive web design", "mobile-first design"],
        "related": {
            "css": 0.7,
            "bootstrap": 0.65,
            "tailwind css": 0.65,
        },
    },
    "rest api": {
        "display": "REST API",
        "category": "Software Architecture",
        "aliases": ["rest api", "rest apis", "restful", "restful api", "restful apis", "api integration", "apis"],
        "related": {
            "graphql": 0.6,
            "postman": 0.65,
            "flask": 0.55,
            "django": 0.55,
            "fastapi": 0.6,
            "express.js": 0.55,
        },
    },
    "graphql": {
        "display": "GraphQL",
        "category": "Software Architecture",
        "aliases": ["graphql"],
        "related": {
            "rest api": 0.65,
            "postman": 0.5,
        },
    },

    # ==================== Frameworks & Libraries ====================
    "flask": {
        "display": "Flask",
        "category": "Web Frameworks",
        "aliases": ["flask", "flask-sqlalchemy", "flask api"],
        "related": {
            "python": 0.75,
            "django": 0.7,
            "fastapi": 0.75,
            "rest api": 0.6,
        },
    },
    "django": {
        "display": "Django",
        "category": "Web Frameworks",
        "aliases": ["django", "django rest framework", "drf"],
        "related": {
            "python": 0.75,
            "flask": 0.7,
            "fastapi": 0.7,
            "rest api": 0.6,
        },
    },
    "fastapi": {
        "display": "FastAPI",
        "category": "Web Frameworks",
        "aliases": ["fastapi", "fast api"],
        "related": {
            "python": 0.75,
            "flask": 0.75,
            "django": 0.7,
            "rest api": 0.65,
        },
    },
    "react": {
        "display": "React",
        "category": "Frontend Libraries",
        "aliases": ["react", "react.js", "reactjs", "react js", "react native"],
        "related": {
            "javascript": 0.7,
            "next.js": 0.75,
            "vue.js": 0.55,
            "angular": 0.5,
        },
    },
    "next.js": {
        "display": "Next.js",
        "category": "Frontend Frameworks",
        "aliases": ["next.js", "nextjs", "next js"],
        "related": {
            "react": 0.85,
            "javascript": 0.65,
            "typescript": 0.6,
        },
    },
    "angular": {
        "display": "Angular",
        "category": "Frontend Frameworks",
        "aliases": ["angular", "angularjs", "angular 2+"],
        "related": {
            "typescript": 0.7,
            "javascript": 0.65,
            "react": 0.5,
        },
    },
    "vue.js": {
        "display": "Vue.js",
        "category": "Frontend Frameworks",
        "aliases": ["vue", "vue.js", "vuejs", "vue js"],
        "related": {
            "javascript": 0.7,
            "react": 0.55,
            "angular": 0.5,
        },
    },
    "node.js": {
        "display": "Node.js",
        "category": "Backend Runtimes",
        "aliases": ["node", "nodejs", "node.js", "node js"],
        "related": {
            "javascript": 0.75,
            "express.js": 0.8,
            "rest api": 0.55,
        },
    },
    "express.js": {
        "display": "Express.js",
        "category": "Backend Frameworks",
        "aliases": ["express", "express.js", "expressjs", "express js"],
        "related": {
            "node.js": 0.85,
            "javascript": 0.65,
            "rest api": 0.6,
        },
    },
    "spring boot": {
        "display": "Spring Boot",
        "category": "Backend Frameworks",
        "aliases": ["spring boot", "springboot", "spring framework", "spring mvc"],
        "related": {
            "java": 0.8,
            "rest api": 0.6,
        },
    },
    ".net": {
        "display": ".NET",
        "category": "Backend Frameworks",
        "aliases": [".net", "dotnet", "asp.net", "asp.net core", ".net core"],
        "related": {
            "c#": 0.85,
            "rest api": 0.55,
        },
    },
    "bootstrap": {
        "display": "Bootstrap",
        "category": "CSS Frameworks",
        "aliases": ["bootstrap", "bootstrap 5", "bootstrap 4"],
        "related": {
            "css": 0.7,
            "tailwind css": 0.55,
            "responsive design": 0.6,
        },
    },
    "tailwind css": {
        "display": "Tailwind CSS",
        "category": "CSS Frameworks",
        "aliases": ["tailwind", "tailwindcss", "tailwind css"],
        "related": {
            "css": 0.7,
            "bootstrap": 0.55,
            "responsive design": 0.6,
        },
    },

    # ==================== Databases ====================
    "sql": {
        "display": "SQL",
        "category": "Databases & Query Languages",
        "aliases": ["sql", "structured query language", "t-sql", "pl/sql", "sql queries"],
        "related": {
            "mysql": 0.8,
            "postgresql": 0.8,
            "sqlite": 0.8,
            "sql server": 0.8,
            "oracle": 0.75,
            "database design": 0.65,
        },
    },
    "mysql": {
        "display": "MySQL",
        "category": "Databases",
        "aliases": ["mysql", "my sql"],
        "related": {
            "sql": 0.85,
            "postgresql": 0.75,
            "sqlite": 0.75,
            "sql server": 0.7,
            "database design": 0.6,
        },
    },
    "postgresql": {
        "display": "PostgreSQL",
        "category": "Databases",
        "aliases": ["postgresql", "postgres", "psql", "postgre sql"],
        "related": {
            "sql": 0.85,
            "mysql": 0.75,
            "sqlite": 0.75,
            "sql server": 0.7,
            "database design": 0.6,
        },
    },
    "sqlite": {
        "display": "SQLite",
        "category": "Databases",
        "aliases": ["sqlite", "sqlite3"],
        "related": {
            "sql": 0.85,
            "mysql": 0.75,
            "postgresql": 0.75,
            "database design": 0.55,
        },
    },
    "sql server": {
        "display": "SQL Server",
        "category": "Databases",
        "aliases": ["sql server", "mssql", "ms sql", "microsoft sql server"],
        "related": {
            "sql": 0.85,
            "mysql": 0.7,
            "postgresql": 0.7,
            "database design": 0.6,
        },
    },
    "oracle": {
        "display": "Oracle DB",
        "category": "Databases",
        "aliases": ["oracle", "oracle db", "oracle database"],
        "related": {
            "sql": 0.8,
            "postgresql": 0.65,
            "mysql": 0.65,
            "database design": 0.6,
        },
    },
    "database design": {
        "display": "Database Design",
        "category": "Databases",
        "aliases": [
            "database design",
            "db design",
            "relational database design",
            "schema design",
            "data modeling",
            "er modeling",
        ],
        "related": {
            "sql": 0.65,
            "mysql": 0.55,
            "postgresql": 0.55,
            "nosql": 0.5,
        },
    },
    "nosql": {
        "display": "NoSQL",
        "category": "Databases",
        "aliases": ["nosql", "no-sql"],
        "related": {
            "mongodb": 0.8,
            "redis": 0.65,
            "database design": 0.5,
        },
    },
    "mongodb": {
        "display": "MongoDB",
        "category": "Databases",
        "aliases": ["mongodb", "mongo"],
        "related": {
            "nosql": 0.85,
            "redis": 0.5,
        },
    },
    "redis": {
        "display": "Redis",
        "category": "Databases & Caching",
        "aliases": ["redis"],
        "related": {
            "nosql": 0.65,
            "mongodb": 0.5,
        },
    },
    "elasticsearch": {
        "display": "Elasticsearch",
        "category": "Databases & Search",
        "aliases": ["elasticsearch", "elastic search"],
        "related": {
            "nosql": 0.55,
        },
    },

    # ==================== Data Science & Analytics ====================
    "pandas": {
        "display": "Pandas",
        "category": "AI & Data Science",
        "aliases": ["pandas"],
        "related": {
            "numpy": 0.75,
            "python": 0.6,
            "data analysis": 0.7,
            "matplotlib": 0.6,
        },
    },
    "numpy": {
        "display": "NumPy",
        "category": "AI & Data Science",
        "aliases": ["numpy"],
        "related": {
            "pandas": 0.75,
            "python": 0.6,
            "scikit-learn": 0.55,
        },
    },
    "matplotlib": {
        "display": "Matplotlib",
        "category": "Data & Analytics",
        "aliases": ["matplotlib"],
        "related": {
            "seaborn": 0.8,
            "data visualization": 0.75,
            "pandas": 0.6,
        },
    },
    "seaborn": {
        "display": "Seaborn",
        "category": "Data & Analytics",
        "aliases": ["seaborn"],
        "related": {
            "matplotlib": 0.8,
            "data visualization": 0.75,
            "pandas": 0.6,
        },
    },
    "data visualization": {
        "display": "Data Visualization",
        "category": "Data & Analytics",
        "aliases": ["data visualization", "data viz", "visualizations"],
        "related": {
            "matplotlib": 0.7,
            "seaborn": 0.7,
            "power bi": 0.65,
            "tableau": 0.65,
        },
    },
    "data analysis": {
        "display": "Data Analysis",
        "category": "Data & Analytics",
        "aliases": ["data analysis", "data analytics", "exploratory data analysis", "eda"],
        "related": {
            "pandas": 0.7,
            "sql": 0.65,
            "excel": 0.6,
            "data visualization": 0.6,
        },
    },
    "power bi": {
        "display": "Power BI",
        "category": "Data & Analytics",
        "aliases": ["power bi", "powerbi"],
        "related": {
            "tableau": 0.75,
            "data visualization": 0.7,
            "excel": 0.6,
            "sql": 0.5,
        },
    },
    "tableau": {
        "display": "Tableau",
        "category": "Data & Analytics",
        "aliases": ["tableau"],
        "related": {
            "power bi": 0.75,
            "data visualization": 0.7,
            "sql": 0.5,
        },
    },
    "excel": {
        "display": "Excel",
        "category": "Data & Analytics",
        "aliases": ["excel", "microsoft excel", "ms excel"],
        "related": {
            "data analysis": 0.55,
            "power bi": 0.55,
        },
    },
    "statistics": {
        "display": "Statistics",
        "category": "Data & Analytics",
        "aliases": ["statistics", "probability and statistics", "statistical analysis"],
        "related": {
            "machine learning": 0.6,
            "data analysis": 0.65,
        },
    },
    "spark": {
        "display": "Apache Spark",
        "category": "Data Engineering",
        "aliases": ["spark", "apache spark", "pyspark"],
        "related": {
            "etl": 0.65,
            "sql": 0.55,
            "python": 0.5,
        },
    },
    "etl": {
        "display": "ETL",
        "category": "Data Engineering",
        "aliases": ["etl", "data pipelines", "data pipeline"],
        "related": {
            "sql": 0.6,
            "spark": 0.65,
        },
    },

    # ==================== AI & Machine Learning ====================
    "machine learning": {
        "display": "Machine Learning",
        "category": "AI & Data Science",
        "aliases": ["machine learning", "ml", "predictive modeling"],
        "related": {
            "scikit-learn": 0.85,
            "deep learning": 0.75,
            "pandas": 0.55,
            "numpy": 0.55,
            "statistics": 0.6,
        },
    },
    "scikit-learn": {
        "display": "Scikit-learn",
        "category": "AI & Data Science",
        "aliases": ["scikit-learn", "scikit learn", "sklearn"],
        "related": {
            "machine learning": 0.85,
            "python": 0.6,
            "pandas": 0.6,
            "numpy": 0.6,
        },
    },
    "deep learning": {
        "display": "Deep Learning",
        "category": "AI & Data Science",
        "aliases": ["deep learning", "neural networks", "dl"],
        "related": {
            "machine learning": 0.8,
            "tensorflow": 0.85,
            "pytorch": 0.85,
            "nlp": 0.6,
            "computer vision": 0.6,
        },
    },
    "tensorflow": {
        "display": "TensorFlow",
        "category": "AI & Data Science",
        "aliases": ["tensorflow", "tf", "keras"],
        "related": {
            "deep learning": 0.85,
            "pytorch": 0.75,
            "machine learning": 0.7,
        },
    },
    "pytorch": {
        "display": "PyTorch",
        "category": "AI & Data Science",
        "aliases": ["pytorch", "torch"],
        "related": {
            "deep learning": 0.85,
            "tensorflow": 0.75,
            "machine learning": 0.7,
        },
    },
    "nlp": {
        "display": "Natural Language Processing (NLP)",
        "category": "AI & Data Science",
        "aliases": ["nlp", "natural language processing"],
        "related": {
            "machine learning": 0.65,
            "deep learning": 0.65,
            "llm": 0.7,
        },
    },
    "computer vision": {
        "display": "Computer Vision",
        "category": "AI & Data Science",
        "aliases": ["computer vision", "opencv", "cv"],
        "related": {
            "deep learning": 0.7,
            "machine learning": 0.65,
        },
    },
    "llm": {
        "display": "Large Language Models (LLMs)",
        "category": "AI & Data Science",
        "aliases": ["llm", "llms", "large language models", "generative ai"],
        "related": {
            "nlp": 0.75,
            "deep learning": 0.6,
        },
    },

    # ==================== Cloud & DevOps ====================
    "aws": {
        "display": "AWS",
        "category": "Cloud & DevOps",
        "aliases": ["aws", "amazon web services", "ec2", "s3", "lambda"],
        "related": {
            "microsoft azure": 0.7,
            "google cloud": 0.7,
            "cloud computing": 0.8,
            "terraform": 0.55,
        },
    },
    "microsoft azure": {
        "display": "Microsoft Azure",
        "category": "Cloud & DevOps",
        "aliases": ["azure", "microsoft azure"],
        "related": {
            "aws": 0.7,
            "google cloud": 0.7,
            "cloud computing": 0.8,
        },
    },
    "google cloud": {
        "display": "Google Cloud",
        "category": "Cloud & DevOps",
        "aliases": ["gcp", "google cloud", "google cloud platform"],
        "related": {
            "aws": 0.7,
            "microsoft azure": 0.7,
            "cloud computing": 0.8,
        },
    },
    "cloud computing": {
        "display": "Cloud Computing",
        "category": "Cloud & DevOps",
        "aliases": ["cloud computing", "cloud infrastructure", "cloud architecture"],
        "related": {
            "aws": 0.75,
            "microsoft azure": 0.75,
            "google cloud": 0.75,
            "serverless": 0.6,
        },
    },
    "serverless": {
        "display": "Serverless",
        "category": "Cloud & DevOps",
        "aliases": ["serverless", "serverless computing"],
        "related": {
            "cloud computing": 0.7,
            "aws": 0.65,
        },
    },
    "docker": {
        "display": "Docker",
        "category": "Cloud & DevOps",
        "aliases": ["docker", "containerization", "docker-compose", "docker compose"],
        "related": {
            "kubernetes": 0.75,
            "ci/cd": 0.55,
            "linux": 0.5,
        },
    },
    "kubernetes": {
        "display": "Kubernetes",
        "category": "Cloud & DevOps",
        "aliases": ["kubernetes", "k8s"],
        "related": {
            "docker": 0.8,
            "cloud computing": 0.55,
            "ci/cd": 0.5,
        },
    },
    "ci/cd": {
        "display": "CI/CD",
        "category": "Cloud & DevOps",
        "aliases": ["ci/cd", "cicd", "ci cd", "continuous integration", "continuous deployment"],
        "related": {
            "github actions": 0.8,
            "jenkins": 0.8,
            "docker": 0.55,
            "git": 0.5,
        },
    },
    "github actions": {
        "display": "GitHub Actions",
        "category": "Cloud & DevOps",
        "aliases": ["github actions"],
        "related": {
            "ci/cd": 0.85,
            "git": 0.6,
            "jenkins": 0.65,
        },
    },
    "jenkins": {
        "display": "Jenkins",
        "category": "Cloud & DevOps",
        "aliases": ["jenkins"],
        "related": {
            "ci/cd": 0.85,
            "github actions": 0.65,
        },
    },
    "terraform": {
        "display": "Terraform",
        "category": "Cloud & DevOps",
        "aliases": ["terraform", "infrastructure as code", "iac"],
        "related": {
            "ansible": 0.65,
            "aws": 0.55,
            "cloud computing": 0.6,
        },
    },
    "ansible": {
        "display": "Ansible",
        "category": "Cloud & DevOps",
        "aliases": ["ansible"],
        "related": {
            "terraform": 0.65,
            "linux": 0.6,
        },
    },
    "linux": {
        "display": "Linux",
        "category": "Operating Systems & Tools",
        "aliases": ["linux", "ubuntu", "unix", "bash", "shell scripting"],
        "related": {
            "docker": 0.5,
            "nginx": 0.55,
            "ansible": 0.55,
        },
    },
    "nginx": {
        "display": "Nginx",
        "category": "Cloud & DevOps",
        "aliases": ["nginx", "reverse proxy"],
        "related": {
            "linux": 0.6,
            "docker": 0.5,
        },
    },

    # ==================== Tools, Testing & CS Fundamentals ====================
    "git": {
        "display": "Git",
        "category": "Version Control & Tools",
        "aliases": ["git", "github", "gitlab", "version control"],
        "related": {
            "github actions": 0.5,
            "ci/cd": 0.5,
        },
    },
    "postman": {
        "display": "Postman",
        "category": "Developer Tools",
        "aliases": ["postman", "api testing"],
        "related": {
            "rest api": 0.7,
            "graphql": 0.5,
        },
    },
    "unit testing": {
        "display": "Unit Testing",
        "category": "Developer Tools",
        "aliases": ["unit testing", "unittest", "automated testing", "software testing"],
        "related": {
            "pytest": 0.8,
        },
    },
    "pytest": {
        "display": "Pytest",
        "category": "Developer Tools",
        "aliases": ["pytest"],
        "related": {
            "unit testing": 0.85,
            "python": 0.6,
        },
    },
    "data structures": {
        "display": "Data Structures",
        "category": "CS Fundamentals",
        "aliases": ["data structures", "dsa", "algorithms", "data structures and algorithms"],
        "related": {
            "problem solving": 0.55,
        },
    },
    "object-oriented programming (oop)": {
        "display": "Object-Oriented Programming (OOP)",
        "category": "CS Fundamentals",
        "aliases": ["oop", "oops", "object oriented programming", "object-oriented programming", "object-oriented programming (oop)"],
        "related": {
            "java": 0.55,
            "c++": 0.55,
            "c#": 0.55,
            "python": 0.5,
        },
    },
    "agile / scrum": {
        "display": "Agile / Scrum",
        "category": "Project Methodologies",
        "aliases": ["agile", "scrum", "sprints", "kanban", "agile / scrum"],
        "related": {
            "jira": 0.65,
        },
    },
    "jira": {
        "display": "Jira",
        "category": "Developer Tools",
        "aliases": ["jira"],
        "related": {
            "agile / scrum": 0.7,
        },
    },
    "problem solving": {
        "display": "Problem Solving",
        "category": "Soft Skills",
        "aliases": ["problem solving", "analytical thinking", "critical thinking", "troubleshooting"],
        "related": {
            "data structures": 0.5,
        },
    },
    "team collaboration": {
        "display": "Team Collaboration",
        "category": "Soft Skills",
        "aliases": ["team collaboration", "teamwork", "cross-functional collaboration", "communication skills"],
        "related": {
            "agile / scrum": 0.5,
        },
    },
}


# Build fast immutable lookup tables at module import time
_EXACT_ALIAS_MAP = {}
_FOLDED_ALIAS_MAP = {}
_COMPACT_ALIAS_MAP = {}


def _fold_separators(text):
    folded = re.sub(r"[-_./]+", " ", text)
    return re.sub(r"\s+", " ", folded).strip()


def _compact_key(text):
    return re.sub(r"[\s\-_./]+", "", text)


def _build_lookup_tables():
    for canonical, entry in SKILL_TAXONOMY.items():
        canon_clean = re.sub(r"\s+", " ", canonical.strip().lower())
        all_aliases = [canon_clean]
        all_aliases.extend(entry.get("aliases", []))
        all_aliases.extend(entry.get("exact_only_aliases", []))
        display = entry.get("display", "")
        if display:
            all_aliases.append(display)

        for alias in all_aliases:
            if not alias or not isinstance(alias, str):
                continue
            cleaned = re.sub(r"\s+", " ", alias.strip().lower())
            if not cleaned:
                continue
            _EXACT_ALIAS_MAP.setdefault(cleaned, canon_clean)

            folded = _fold_separators(cleaned)
            if folded:
                _FOLDED_ALIAS_MAP.setdefault(folded, canon_clean)

            compact = _compact_key(cleaned)
            if compact:
                _COMPACT_ALIAS_MAP.setdefault(compact, canon_clean)


_build_lookup_tables()


def normalize_skill(skill_name):
    """
    Normalize a skill name across all SkillSync input sources.

    - Trims whitespace and collapses internal spaces
    - Converts to lowercase
    - Handles common formatting differences (dots, hyphens, underscores, spaces)
    - Resolves aliases to canonical skill names from SKILL_TAXONOMY
    - Handles unknown or empty inputs safely
    """
    if not skill_name or not isinstance(skill_name, str):
        return ""

    cleaned = re.sub(r"\s+", " ", skill_name.strip())
    if not cleaned:
        return ""

    lowered = cleaned.lower()

    if lowered in _EXACT_ALIAS_MAP:
        return _EXACT_ALIAS_MAP[lowered]

    # Strip trailing sentence punctuation (e.g., "Python," or "SQL.") while keeping ".net" intact
    stripped_punct = lowered.rstrip(",;:")
    if stripped_punct in _EXACT_ALIAS_MAP:
        return _EXACT_ALIAS_MAP[stripped_punct]

    folded = _fold_separators(stripped_punct)
    if folded in _FOLDED_ALIAS_MAP:
        return _FOLDED_ALIAS_MAP[folded]

    compact = _compact_key(stripped_punct)
    if compact in _COMPACT_ALIAS_MAP:
        return _COMPACT_ALIAS_MAP[compact]

    return stripped_punct


def get_skill_display_name(skill_name):
    """
    Return the human-readable display name for a skill (e.g., 'javascript' -> 'JavaScript').
    For unknown skills, returns the trimmed cleaned string preserving reasonable casing.
    """
    if not skill_name or not isinstance(skill_name, str):
        return ""
    cleaned = re.sub(r"\s+", " ", skill_name.strip())
    if not cleaned:
        return ""
    canonical = normalize_skill(cleaned)
    entry = SKILL_TAXONOMY.get(canonical)
    if entry and entry.get("display"):
        return entry["display"]
    return cleaned


def get_skill_category(skill_name):
    """Return the taxonomy category for a skill, or a safe default."""
    canonical = normalize_skill(skill_name)
    entry = SKILL_TAXONOMY.get(canonical)
    if entry and entry.get("category"):
        return entry["category"]
    return "Software Engineering"


def get_related_skills(skill_name, min_strength=RELATED_SKILL_THRESHOLD):
    """Return dict of {related_canonical: strength} meeting min_strength."""
    canonical = normalize_skill(skill_name)
    entry = SKILL_TAXONOMY.get(canonical, {})
    related = entry.get("related", {})
    return {
        normalize_skill(rel_name): float(strength)
        for rel_name, strength in related.items()
        if float(strength) >= min_strength
    }


def normalize_skill_level(level, default=DEFAULT_USER_LEVEL):
    """
    Normalize a proficiency / required level to (TitleName, NumericValue).
    Beginner=1, Intermediate=2, Advanced=3.
    """
    if isinstance(level, (int, float)) and not isinstance(level, bool):
        int_lvl = int(level)
        if int_lvl in LEVEL_NAMES:
            return LEVEL_NAMES[int_lvl], int_lvl
    if isinstance(level, str):
        cleaned = level.strip().lower()
        if cleaned in SKILL_LEVELS:
            num = SKILL_LEVELS[cleaned]
            return LEVEL_NAMES[num], num
    default_num = SKILL_LEVELS.get(str(default).strip().lower(), 2)
    return LEVEL_NAMES[default_num], default_num


def get_score_label(score):
    """
    Map match score percentage to user-facing readiness label:
    - Below 40%: Just getting started
    - 40% to 70% inclusive: Getting there
    - Above 70%: Almost ready
    """
    if score is None:
        return "Just getting started"
    if score < 40:
        return "Just getting started"
    if score <= 70:
        return "Getting there"
    return "Almost ready"


def _round_score_half_up(value):
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _parse_user_skills(user_skills):
    """
    Normalize user_skills into dict: {canonical: {'display': str, 'level_name': str, 'level_num': int}}.
    Accepts dict ({skill: level}), list of dicts ({'name': ..., 'proficiency'/'level': ...}), or list of strings.
    """
    parsed = {}
    if not user_skills:
        return parsed

    if isinstance(user_skills, dict):
        items = [{"name": k, "proficiency": v} for k, v in user_skills.items()]
    elif isinstance(user_skills, (list, tuple, set)):
        items = list(user_skills)
    else:
        return parsed

    for item in items:
        if isinstance(item, dict):
            raw_name = item.get("name") or item.get("skill") or ""
            raw_level = item.get("proficiency") or item.get("level") or DEFAULT_USER_LEVEL
        elif isinstance(item, str):
            raw_name = item
            raw_level = DEFAULT_USER_LEVEL
        else:
            continue

        canon = normalize_skill(raw_name)
        if not canon:
            continue

        display = get_skill_display_name(raw_name)
        level_name, level_num = normalize_skill_level(raw_level, default=DEFAULT_USER_LEVEL)

        existing = parsed.get(canon)
        if not existing or level_num > existing["level_num"]:
            parsed[canon] = {
                "canonical": canon,
                "display": display,
                "level_name": level_name,
                "level_num": level_num,
            }

    return parsed


def _parse_required_skills(required_skills):
    """
    Normalize required_skills into ordered list of dicts:
    [{'canonical': str, 'display': str, 'level_name': str, 'level_num': int}].
    """
    parsed = {}
    order = []
    if not required_skills:
        return []

    if isinstance(required_skills, dict):
        items = [{"name": k, "level": v} for k, v in required_skills.items()]
    elif isinstance(required_skills, (list, tuple)):
        items = list(required_skills)
    else:
        return []

    for item in items:
        if isinstance(item, dict):
            raw_name = item.get("name") or item.get("skill") or ""
            raw_level = item.get("level") or item.get("required_level") or item.get("proficiency") or DEFAULT_REQUIRED_LEVEL
        elif isinstance(item, str):
            raw_name = item
            raw_level = DEFAULT_REQUIRED_LEVEL
        else:
            continue

        canon = normalize_skill(raw_name)
        if not canon:
            continue

        display = get_skill_display_name(raw_name)
        level_name, level_num = normalize_skill_level(raw_level, default=DEFAULT_REQUIRED_LEVEL)

        if canon not in parsed:
            parsed[canon] = {
                "canonical": canon,
                "display": display,
                "level_name": level_name,
                "level_num": level_num,
            }
            order.append(canon)
        elif level_num > parsed[canon]["level_num"]:
            parsed[canon]["level_name"] = level_name
            parsed[canon]["level_num"] = level_num

    return [parsed[c] for c in order]


def _build_related_explanation(user_display, user_canon, req_display, req_canon):
    """Build a clear, encouraging explanation for a partly covered related skill."""
    req_cat = get_skill_category(req_canon).lower()
    user_cat = get_skill_category(user_canon).lower()

    if "framework" in req_cat or "librar" in req_cat:
        if "language" in user_cat:
            return (
                f"Partly covered by {user_display}. "
                f"You already have the programming foundation needed to learn {req_display}."
            )
    return (
        f"Partly covered by {user_display}. "
        f"Learning {req_display}-specific features will help you complete this skill."
    )


def calculate_skill_match(user_skills, required_skills):
    """
    Central reusable skill matching engine independent of target role source.

    Returns structured results for every required skill and overall score metrics:
    - Direct match (>= required level): 100%, status 'have'
    - Direct match (< required level): 60%, status 'needs improvement'
    - Related skill match (strength >= RELATED_SKILL_THRESHOLD): 50%, status 'partly covered'
    - No match: 0%, status 'to learn'
    """
    user_map = _parse_user_skills(user_skills)
    req_list = _parse_required_skills(required_skills)

    results = []
    have_skills = []
    needs_improvement_skills = []
    to_learn_skills = []

    matched_canonicals = set()
    total_coverage = 0

    for req in req_list:
        req_canon = req["canonical"]
        req_display = req["display"]
        req_level_name = req["level_name"]
        req_level_num = req["level_num"]

        if req_canon in user_map:
            matched_canonicals.add(req_canon)
            u_info = user_map[req_canon]
            u_level_name = u_info["level_name"]
            u_level_num = u_info["level_num"]

            if u_level_num >= req_level_num:
                coverage = 100
                status = "have"
                group = "have"
                short_reason = f"Your level: {u_level_name}"
                explanation = (
                    f"You have {req_display} at {u_level_name} level "
                    f"(requires {req_level_name})."
                )
            else:
                coverage = 60
                status = "needs improvement"
                group = "needs_improvement"
                short_reason = f"Your level: {u_level_name} (needs {req_level_name})"
                explanation = (
                    f"Your current {req_display} level is {u_level_name}. "
                    f"This role requires {req_level_name}."
                )

            item = {
                "required_skill": req_display,
                "required_skill_canonical": req_canon,
                "required_level": req_level_name,
                "required_level_num": req_level_num,
                "user_skill": u_info["display"],
                "user_skill_canonical": req_canon,
                "user_level": u_level_name,
                "user_level_num": u_level_num,
                "coverage": coverage,
                "status": status,
                "group": group,
                "short_reason": short_reason,
                "explanation": explanation,
                "relationship_strength": 1.0,
            }
        else:
            # Find the strongest sufficiently related skill from user's profile
            best_related = None
            for u_canon, u_info in user_map.items():
                rel_map = get_related_skills(u_canon, min_strength=RELATED_SKILL_THRESHOLD)
                strength = rel_map.get(req_canon, 0.0)
                if strength >= RELATED_SKILL_THRESHOLD:
                    candidate_rank = (strength, u_info["level_num"], u_canon)
                    if best_related is None or candidate_rank > best_related["rank"]:
                        best_related = {
                            "rank": candidate_rank,
                            "strength": strength,
                            "user_info": u_info,
                        }

            if best_related is not None:
                u_info = best_related["user_info"]
                coverage = 50
                status = "partly covered"
                group = "needs_improvement"
                short_reason = f"Partly covered by {u_info['display']}"
                explanation = _build_related_explanation(
                    u_info["display"], u_info["canonical"], req_display, req_canon
                )
                item = {
                    "required_skill": req_display,
                    "required_skill_canonical": req_canon,
                    "required_level": req_level_name,
                    "required_level_num": req_level_num,
                    "user_skill": u_info["display"],
                    "user_skill_canonical": u_info["canonical"],
                    "user_level": u_info["level_name"],
                    "user_level_num": u_info["level_num"],
                    "coverage": coverage,
                    "status": status,
                    "group": group,
                    "short_reason": short_reason,
                    "explanation": explanation,
                    "relationship_strength": best_related["strength"],
                }
            else:
                coverage = 0
                status = "to learn"
                group = "to_learn"
                short_reason = "Not yet on your profile"
                explanation = f"You do not have {req_display} or a closely related skill yet."
                item = {
                    "required_skill": req_display,
                    "required_skill_canonical": req_canon,
                    "required_level": req_level_name,
                    "required_level_num": req_level_num,
                    "user_skill": None,
                    "user_skill_canonical": None,
                    "user_level": None,
                    "user_level_num": None,
                    "coverage": coverage,
                    "status": status,
                    "group": group,
                    "short_reason": short_reason,
                    "explanation": explanation,
                    "relationship_strength": 0.0,
                }

        results.append(item)
        total_coverage += item["coverage"]
        if item["group"] == "have":
            have_skills.append(item)
        elif item["group"] == "needs_improvement":
            needs_improvement_skills.append(item)
        else:
            to_learn_skills.append(item)

    total_required = len(req_list)
    if total_required == 0:
        match_percentage = None
        score_label = None
    else:
        match_percentage = _round_score_half_up(total_coverage / total_required)
        score_label = get_score_label(match_percentage)

    req_canon_set = {r["canonical"] for r in req_list}
    surplus_skills = sorted(
        u_info["display"]
        for u_canon, u_info in user_map.items()
        if u_canon not in req_canon_set
    )

    return {
        "results": results,
        "have_skills": have_skills,
        "needs_improvement_skills": needs_improvement_skills,
        "to_learn_skills": to_learn_skills,
        "total_required_count": total_required,
        "have_count": len(have_skills),
        "needs_improvement_count": len(needs_improvement_skills),
        "to_learn_count": len(to_learn_skills),
        "match_percentage": match_percentage,
        "score_label": score_label,
        "available_skills": sorted(u_info["display"] for u_info in user_map.values()),
        "user_skill_levels": {
            u_canon: u_info["level_name"] for u_canon, u_info in user_map.items()
        },
        "required_skills": [r["display"] for r in req_list],
        "matched_skills": sorted(item["required_skill"] for item in have_skills),
        "missing_skills": sorted(
            item["required_skill"]
            for item in (needs_improvement_skills + to_learn_skills)
        ),
        "matched_count": len(have_skills),
        "missing_count": len(needs_improvement_skills) + len(to_learn_skills),
        "surplus_skills": surplus_skills,
    }
