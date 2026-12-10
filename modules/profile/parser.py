import os
import re
import json
import logging
from pypdf import PdfReader
from docx import Document
from skills_taxonomy import SKILL_TAXONOMY

logger = logging.getLogger(__name__)

CAREER_ROLES_PATH = os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', '..', 'data', 'career_roles.json')

def load_skills_taxonomy():
    """Load the central skills taxonomy as a list of skill dicts for UI/extraction."""
    items = []
    for canonical, entry in SKILL_TAXONOMY.items():
        items.append({
            'canonical': entry.get('display', canonical),
            'key': canonical,
            'category': entry.get('category', 'Software Engineering'),
            'aliases': list(entry.get('aliases', [])),
        })
    return items

def load_career_roles():
    """Load curated predefined career roles from JSON."""
    try:
        with open(CAREER_ROLES_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load career roles: {e}")
        return []

def extract_text_from_file(file_path):
    """
    Extract text content from an uploaded PDF, DOCX, or TXT file.
    Returns string of cleaned text.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = os.path.splitext(file_path)[1].lower()

    if ext == '.pdf':
        return _extract_from_pdf(file_path)
    elif ext in ('.docx', '.doc'):
        return _extract_from_docx(file_path)
    elif ext == '.txt':
        return _extract_from_txt(file_path)
    else:
        raise ValueError(f"Unsupported file format: {ext}. Only PDF, DOCX, and TXT are supported.")

def _extract_from_txt(file_path):
    """Extract text from TXT file with utf-8 or latin-1 fallback."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except UnicodeDecodeError:
        with open(file_path, 'r', encoding='latin-1') as f:
            return f.read().strip()
    except Exception as e:
        logger.error(f"Error parsing TXT file {file_path}: {e}")
        raise RuntimeError(f"Could not read TXT file: {str(e)}")

def _extract_from_pdf(file_path):
    """Extract text from PDF using pypdf."""
    text_content = []
    try:
        reader = PdfReader(file_path)
        for page_idx, page in enumerate(reader.pages):
            page_text = page.extract_text()
            if page_text:
                text_content.append(page_text)
    except Exception as e:
        logger.error(f"Error parsing PDF file {file_path}: {e}")
        raise RuntimeError(f"Could not read PDF file: {str(e)}")

    return "\n".join(text_content).strip()

def _extract_from_docx(file_path):
    """Extract text from DOCX using python-docx."""
    text_content = []
    try:
        doc = Document(file_path)
        # Extract paragraph text
        for p in doc.paragraphs:
            if p.text.strip():
                text_content.append(p.text.strip())
        
        # Extract text from tables if any
        for table in doc.tables:
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells:
                    text_content.append(" | ".join(row_cells))
    except Exception as e:
        logger.error(f"Error parsing DOCX file {file_path}: {e}")
        raise RuntimeError(f"Could not read DOCX file: {str(e)}")

    return "\n".join(text_content).strip()

def extract_skills_from_text(text):
    """
    Extract skills using central SKILL_TAXONOMY keyword-and-alias matching.
    Matches aliases case-insensitively with boundary awareness.
    Returns a sorted list of matched canonical display skill names.
    """
    if not text:
        return []

    matched_skills = set()

    # Pre-clean text for uniform searching
    normalized_text = f" {text} "

    for canonical, entry in SKILL_TAXONOMY.items():
        display_name = entry.get('display', canonical)
        aliases = entry.get('aliases', [])

        # Check all configured text-safe aliases for this skill
        for alias in aliases:
            clean_alias = alias.strip()
            if not clean_alias:
                continue
            escaped_alias = re.escape(clean_alias)

            # Boundary pattern: ensures alias isn't part of a longer word
            # e.g., 'c++' won't match inside something else, 'go' won't match inside 'good'
            pattern = rf"(?<![a-zA-Z0-9_#+]){escaped_alias}(?![a-zA-Z0-9_#+])"

            if re.search(pattern, normalized_text, re.IGNORECASE):
                matched_skills.add(display_name)
                break  # Matched this skill, continue to next taxonomy entry

    return sorted(list(matched_skills))
