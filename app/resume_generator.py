import os
import re
import io
from datetime import datetime
from typing import Tuple, Optional

import openai

# =====================================================
# SETUP
# =====================================================
from dotenv import load_dotenv

# Load .env from project root first, then from config/ directory
load_dotenv()  # Try project root
load_dotenv(dotenv_path=os.path.join("config", ".env"))  # Try config/.env


# OpenRouter API Configuration
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# For newer OpenAI API (v1.0+), use client instead
try:
    from openai import OpenAI
    USE_NEW_API = True
except ImportError:
    USE_NEW_API = False

# Client will be initialized on first use
_client = None

def get_openai_client():
    """Get or create OpenRouter client (OpenAI-compatible), initializing it only when needed."""
    global _client
    if _client is None:
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            error_msg = (
                "OPENROUTER_API_KEY environment variable is not set.\n\n"
                "To fix this:\n"
                "1. Make sure your .env file is in the config/ directory (config/.env)\n"
                "2. Add the following line: OPENROUTER_API_KEY=your_api_key_here\n"
                "3. Get your API key from: https://openrouter.ai/keys\n"
                "4. Restart the Streamlit app\n\n"
                "Alternatively, set the environment variable before running:\n"
                "  Windows: set OPENROUTER_API_KEY=your_api_key_here\n"
                "  Linux/Mac: export OPENROUTER_API_KEY=your_api_key_here"
            )
            raise ValueError(error_msg)
        if USE_NEW_API:
            # Use OpenRouter with OpenAI-compatible client
            _client = OpenAI(
                api_key=api_key,
                base_url=OPENROUTER_BASE_URL
            )
        else:
            # Fallback: set the global api_key for old API
            openai.api_key = api_key
            openai.api_base = OPENROUTER_BASE_URL
            _client = True  # Mark as initialized (we use the global openai module)
    return _client

# Paths
BASE_RESUME_PATH = os.path.join("data", "base_resume.txt")
OUTPUT_DIR = os.path.join("data", "generated_documents")

# Ensure directories exist
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(os.path.dirname(BASE_RESUME_PATH), exist_ok=True)


# =====================================================
# BASE RESUME MANAGEMENT
# =====================================================
def load_base_resume() -> str:
    """Load the saved base resume from file."""
    if os.path.exists(BASE_RESUME_PATH):
        try:
            with open(BASE_RESUME_PATH, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            print(f"Error loading base resume: {e}")
            return ""
    return ""


def save_base_resume(content: str) -> bool:
    """Save the base resume content to file."""
    try:
        os.makedirs(os.path.dirname(BASE_RESUME_PATH), exist_ok=True)
        with open(BASE_RESUME_PATH, "w", encoding="utf-8") as f:
            f.write(content)
        return True
    except Exception as e:
        print(f"Error saving base resume: {e}")
        return False


# =====================================================
# TEXT EXTRACTION FUNCTIONS
# =====================================================
def extract_text_from_docx(file_bytes: bytes) -> str:
    """Extract text from DOCX file bytes."""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx is required. Install with: pip install python-docx")
    
    try:
        doc = Document(io.BytesIO(file_bytes))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n".join(paragraphs)
    except Exception as e:
        raise Exception(f"Error extracting text from DOCX: {str(e)}")


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract text from PDF file bytes."""
    # Try pdfplumber first (better extraction)
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            text_parts = []
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
            return "\n".join(text_parts)
    except ImportError:
        # Fallback to PyPDF2
        try:
            import PyPDF2
            pdf_reader = PyPDF2.PdfReader(io.BytesIO(file_bytes))
            text_parts = []
            for page in pdf_reader.pages:
                text_parts.append(page.extract_text())
            return "\n".join(text_parts)
        except ImportError:
            raise ImportError("PDF library required. Install with: pip install pdfplumber or pip install PyPDF2")
    except Exception as e:
        raise Exception(f"Error extracting text from PDF: {str(e)}")


# =====================================================
# HELPER FUNCTIONS FOR COVER LETTER
# =====================================================
def extract_company_name(job_description: str, provided_name: str = "") -> str:
    """Extract company name from job description."""
    if provided_name and provided_name.strip():
        return provided_name.strip()
    
    # Common patterns for company names in job descriptions
    patterns = [
        r"at\s+([A-Z][A-Za-z0-9\s&.\-]+?)(?:\s+is|\s+seeks|\s+is\s+looking|$)",
        r"([A-Z][A-Za-z0-9\s&.\-]+?)\s+is\s+(?:seeking|looking|hiring)",
        r"([A-Z][A-Za-z0-9\s&.\-]+?)\s+seeks",
        r"company[:\s]+([A-Z][A-Za-z0-9\s&.\-]+?)(?:\s|$)",
        r"([A-Z][A-Za-z0-9\s&.\-]{2,}?)\s+(?:Inc|LLC|Corp|Corporation|Ltd|Company)",
    ]
    
    text = job_description[:500]  # Check first 500 chars for efficiency
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            company = match.group(1).strip()
            # Filter out common false positives
            if company.lower() not in ["the", "a", "an", "this", "our", "their", "your"]:
                if len(company) > 2 and len(company) < 50:
                    return company
    
    return "the company"


def extract_company_location(job_description: str) -> str:
    """Extract company location from job description."""
    # Common patterns for locations
    patterns = [
        r"location[:\s]+([A-Z][A-Za-z0-9\s,.\-]+?)(?:\n|$|\.|,|;|\|)",
        r"based\s+in\s+([A-Z][A-Za-z0-9\s,.\-]+?)(?:\n|$|\.|,|;|\|)",
        r"located\s+in\s+([A-Z][A-Za-z0-9\s,.\-]+?)(?:\n|$|\.|,|;|\|)",
        r"([A-Z][A-Za-z]+,\s*[A-Z]{2})(?:\s|$|\.|,)",  # City, State format
        r"([A-Z][A-Za-z]+,\s*[A-Z][A-Za-z]+)",  # City, Country format
    ]
    
    text = job_description[:800]  # Check first 800 chars
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            location = match.group(1).strip()
            # Filter out common false positives
            if location.lower() not in ["the", "a", "an", "this", "our", "their", "your", "remote", "hybrid"]:
                if len(location) > 2 and len(location) < 100:
                    return location
    
    return ""


def extract_hiring_manager_name(job_description: str) -> str:
    """Extract hiring manager name from job description if available."""
    # Look for common patterns
    patterns = [
        r"Dear\s+([A-Z][a-z]+\s+[A-Z][a-z]+)",
        r"([A-Z][a-z]+\s+[A-Z][a-z]+)\s+(?:is|will|can)",
        r"contact\s+([A-Z][a-z]+\s+[A-Z][a-z]+)",
        r"([A-Z][a-z]+\s+[A-Z][a-z]+)\s+at\s+[A-Z]",
    ]
    
    text = job_description[:300]  # Check first 300 chars
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = match.group(1).strip()
            # Basic validation - should be two words, capitalized
            parts = name.split()
            if len(parts) == 2 and all(p[0].isupper() for p in parts if p):
                return name
    
    return "Hiring Team"


def get_formatted_date() -> str:
    """Get current date in full format (e.g., November 10, 2025)."""
    now = datetime.now()
    # Format: "November 10, 2025" (remove leading zero from day)
    day = now.day
    return now.strftime(f"%B {day}, %Y")


def extract_candidate_name(base_resume: str) -> str:
    """Extract candidate name from base resume (first line typically)."""
    lines = base_resume.strip().split('\n')
    if lines:
        # First line usually contains name
        first_line = lines[0].strip()
        # Remove common prefixes/suffixes
        first_line = re.sub(r'^(Mr\.|Ms\.|Mrs\.|Dr\.)\s+', '', first_line, flags=re.IGNORECASE)
        # Take first 50 chars (reasonable name length)
        name = first_line[:50].strip()
        if name:
            return name
    return "Your Name"


# =====================================================
# DOCUMENT GENERATION FUNCTIONS
# =====================================================
def save_docx(content: str, output_path: str, title: str = None, is_cover_letter: bool = False, 
              candidate_name: str = "", company_name: str = "", hiring_manager: str = "", date: str = "", location: str = ""):
    """Write content to a new DOCX file with professional formatting."""
    try:
        from docx import Document
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    except ImportError:
        raise ImportError("python-docx is required. Install with: pip install python-docx")
    
    doc = Document()
    
    # Set margins to 1 inch
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
    
    if is_cover_letter:
        # COVER LETTER FORMATTING
        # 1. Header with date, company name, and location (only include non-empty values)
        header_parts = []
        if date:
            header_parts.append(date)
        if company_name and company_name.strip() and company_name.lower() != "the company":
            header_parts.append(company_name.strip())
        if location and location.strip():
            header_parts.append(location.strip())
        
        # Only add header if we have at least the date
        if header_parts:
            header_text = "\n".join(header_parts)
            header_para = doc.add_paragraph()
            header_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = header_para.add_run(header_text)
            run.font.name = 'Calibri'
            run.font.size = Pt(11)
        
        doc.add_paragraph()  # Blank line
        
        # 2. Greeting (always "Dear Hiring Manager")
        greeting = "Dear Hiring Manager,"
        greeting_para = doc.add_paragraph()
        greeting_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = greeting_para.add_run(greeting)
        run.font.name = 'Calibri'
        run.font.size = Pt(11)
        
        doc.add_paragraph()  # Blank line
        
        # 4. Main body paragraphs
        paragraphs = [p.strip() for p in content.split('\n') if p.strip()]
        for para_text in paragraphs:
            # Skip if it's already a greeting or signature
            if para_text.lower().startswith('dear') or para_text.lower().startswith('sincerely'):
                continue
            
            body_para = doc.add_paragraph()
            body_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = body_para.add_run(para_text)
            run.font.name = 'Calibri'
            run.font.size = Pt(11)
            
            # Set paragraph spacing: 6pt before and after
            para_format = body_para.paragraph_format
            para_format.space_before = Pt(6)
            para_format.space_after = Pt(6)
            para_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        
        # 5. Signature block
        doc.add_paragraph()  # Blank line
        
        signature_para = doc.add_paragraph()
        signature_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = signature_para.add_run("Sincerely,")
        run.font.name = 'Calibri'
        run.font.size = Pt(11)
        
        doc.add_paragraph()  # Blank line
        doc.add_paragraph()  # Blank line for signature space
        
        if candidate_name:
            name_para = doc.add_paragraph()
            name_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = name_para.add_run(candidate_name)
            run.font.name = 'Calibri'
            run.font.size = Pt(11)
    
    else:
        # REGULAR DOCUMENT FORMATTING (resume)
        if title:
            title_para = doc.add_paragraph()
            title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = title_para.add_run(title)
            run.font.name = 'Calibri'
            run.font.size = Pt(14)
            run.bold = True
            doc.add_paragraph()
        
        # Split content into paragraphs and add to document
        for para in content.split("\n"):
            if para.strip():
                p = doc.add_paragraph()
                run = p.add_run(para.strip())
                run.font.name = 'Calibri'
                run.font.size = Pt(11)
                p.paragraph_format.space_after = Pt(6)
            else:
                doc.add_paragraph()  # Empty line
    
    doc.save(output_path)
    return output_path


def save_pdf(content: str, output_path: str, title: str = None, is_cover_letter: bool = False,
             candidate_name: str = "", company_name: str = "", hiring_manager: str = "", date: str = "", location: str = ""):
    """Write text content to a PDF file using reportlab with professional formatting."""
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        raise ImportError("reportlab is required. Install with: pip install reportlab")
    
    try:
        # Create PDF document with 1-inch margins
        doc = SimpleDocTemplate(
            output_path, 
            pagesize=letter,
            leftMargin=inch,
            rightMargin=inch,
            topMargin=inch,
            bottomMargin=inch
        )
        story = []
        styles = getSampleStyleSheet()
        
        if is_cover_letter:
            # COVER LETTER PDF FORMATTING
            # 1. Header with date, company name, and location (only include non-empty values)
            header_parts = []
            if date:
                header_parts.append(date.replace("&", "&amp;"))
            if company_name and company_name.strip() and company_name.lower() != "the company":
                header_parts.append(company_name.strip().replace("&", "&amp;"))
            if location and location.strip():
                header_parts.append(location.strip().replace("&", "&amp;"))
            
            # Only add header if we have at least the date
            if header_parts:
                header_text = "<br/>".join(header_parts)
                header_style = ParagraphStyle(
                    'Header',
                    parent=styles['Normal'],
                    fontSize=11,
                    fontName='Helvetica',
                    alignment=TA_LEFT,
                    spaceAfter=12
                )
                story.append(Paragraph(header_text, header_style))
            
            story.append(Spacer(1, 0.15*inch))
            
            # 2. Greeting (always "Dear Hiring Manager")
            greeting = "Dear Hiring Manager,"
            greeting_style = ParagraphStyle(
                'Greeting',
                parent=styles['Normal'],
                fontSize=11,
                fontName='Helvetica',
                alignment=TA_LEFT,
                spaceAfter=12
            )
            story.append(Paragraph(greeting.replace("&", "&amp;"), greeting_style))
            story.append(Spacer(1, 0.15*inch))
            
            # 4. Main body paragraphs
            body_style = ParagraphStyle(
                'Body',
                parent=styles['Normal'],
                fontSize=11,
                fontName='Helvetica',
                alignment=TA_LEFT,
                spaceBefore=6,
                spaceAfter=6,
                leading=13.2  # 1.2 line spacing for 11pt font
            )
            
            paragraphs = [p.strip() for p in content.split('\n') if p.strip()]
            for para_text in paragraphs:
                if para_text.lower().startswith('dear') or para_text.lower().startswith('sincerely'):
                    continue
                # Escape HTML entities
                para_text = para_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                story.append(Paragraph(para_text, body_style))
            
            # 5. Signature block
            story.append(Spacer(1, 0.2*inch))
            
            signature_style = ParagraphStyle(
                'Signature',
                parent=styles['Normal'],
                fontSize=11,
                fontName='Helvetica',
                alignment=TA_LEFT,
                spaceAfter=12
            )
            story.append(Paragraph("Sincerely,", signature_style))
            story.append(Spacer(1, 0.3*inch))
            
            if candidate_name:
                name_style = ParagraphStyle(
                    'Name',
                    parent=styles['Normal'],
                    fontSize=11,
                    fontName='Helvetica',
                    alignment=TA_LEFT
                )
                story.append(Paragraph(candidate_name.replace("&", "&amp;"), name_style))
        
        else:
            # REGULAR PDF FORMATTING (resume)
            if title:
                title_style = ParagraphStyle(
                    'CustomTitle',
                    parent=styles['Heading1'],
                    fontSize=16,
                    textColor='black',
                    spaceAfter=30,
                    alignment=TA_CENTER
                )
                story.append(Paragraph(title.replace("&", "&amp;"), title_style))
                story.append(Spacer(1, 0.2*inch))
            
            # Body style
            normal_style = ParagraphStyle(
                'Normal',
                parent=styles['Normal'],
                fontSize=11,
                fontName='Helvetica',
                leading=13.2,
                spaceAfter=6
            )
            
            # Add content paragraphs
            for para in content.split("\n"):
                if para.strip():
                    # Escape HTML entities and handle special characters
                    para_text = para.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    story.append(Paragraph(para_text, normal_style))
                else:
                    story.append(Spacer(1, 0.1*inch))
        
        # Build PDF
        doc.build(story)
        return output_path
    except Exception as e:
        raise Exception(f"Error creating PDF: {str(e)}")


# =====================================================
# AI-POWERED TAILORING FUNCTIONS
# =====================================================
def tailor_resume_content(base_resume: str, job_description: str) -> str:
    """
    Uses GPT to rewrite the base resume to align with the job description.
    Emphasizes relevant skills, uses professional phrasing, and remains factual.
    """
    prompt = f"""
You are a professional resume writer and career strategist.

TASK:
Rewrite and optimize the following resume so it aligns perfectly with the given job description.

RULES:
- Keep it factual (do NOT invent experiences or skills).
- Highlight relevant achievements using action verbs.
- Integrate keywords from the job description naturally.
- Maintain a concise, ATS-optimized layout.
- Remove unrelated roles or filler content only if they don't add value.
- Keep tone professional, confident, and concise.
- Preserve the original structure and sections.

JOB DESCRIPTION:
{job_description}

BASE RESUME:
{base_resume}

Output the improved resume as plain text, ready for saving in .docx format.
"""

    try:
        if USE_NEW_API:
            client = get_openai_client()
            response = client.chat.completions.create(
                model="openai/gpt-4o-mini",  # OpenRouter model format: provider/model
                messages=[
                    {"role": "system", "content": "You are a professional resume optimization assistant."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.6,
            )
            return response.choices[0].message.content.strip()
        else:
            # Fallback to old API
            api_key = os.getenv("OPENROUTER_API_KEY")
            if not api_key:
                raise ValueError("OPENROUTER_API_KEY environment variable is not set.")
            openai.api_key = api_key
            openai.api_base = OPENROUTER_BASE_URL
            response = openai.ChatCompletion.create(
                model="openai/gpt-4o-mini",  # OpenRouter model format
                messages=[
                    {"role": "system", "content": "You are a professional resume optimization assistant."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.6,
            )
            return response["choices"][0]["message"]["content"].strip()
    except Exception as e:
        raise Exception(f"Error calling OpenRouter API: {str(e)}")


def tailor_cover_letter(base_resume: str, job_description: str, company_name: str = "", 
                        hiring_manager: str = "Hiring Team", date: str = "") -> str:
    """
    Uses GPT to generate a personalized cover letter for the job based on resume and description.
    Returns body content only (without header, greeting, signature).
    """
    company_context = f"\nCOMPANY NAME: {company_name}" if company_name else ""
    
    prompt = f"""
You are an expert career coach and professional writer.

TASK:
Write the BODY CONTENT ONLY of a compelling one-page cover letter tailored for the job below.
Use information from the candidate's resume when relevant.

IMPORTANT:
- Write ONLY the main body paragraphs (3-4 paragraphs)
- Do NOT include greeting (Dear...), signature (Sincerely...), date, or company name
- Do NOT include placeholders like [Company Name] or [Date]
- Start directly with the first paragraph introducing yourself and the position
- End with the final paragraph expressing interest and call to action

STRUCTURE:
1. Opening paragraph: Confident introduction referencing the position and expressing interest
2. Middle paragraphs (1-2): Highlight 2–3 key achievements or skills that match the role, using specific examples from resume
3. Closing paragraph: Strong call to action, express enthusiasm, and mention next steps

TONE:
- Professional, confident, and engaging
- Use active voice and strong action verbs
- Be specific about achievements and skills
- Show genuine interest in the company/role
- Do NOT fabricate details or exaggerate experience

JOB DESCRIPTION:
{job_description}
{company_context}

CANDIDATE RESUME:
{base_resume}

Output ONLY the body paragraphs as plain text, one paragraph per line.
"""

    try:
        if USE_NEW_API:
            client = get_openai_client()
            response = client.chat.completions.create(
                model="openai/gpt-4o-mini",  # OpenRouter model format: provider/model
                messages=[
                    {"role": "system", "content": "You are a professional career assistant who writes excellent cover letters."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
            )
            return response.choices[0].message.content.strip()
        else:
            # Fallback to old API
            api_key = os.getenv("OPENROUTER_API_KEY")
            if not api_key:
                raise ValueError("OPENROUTER_API_KEY environment variable is not set.")
            openai.api_key = api_key
            openai.api_base = OPENROUTER_BASE_URL
            response = openai.ChatCompletion.create(
                model="openai/gpt-4o-mini",  # OpenRouter model format
                messages=[
                    {"role": "system", "content": "You are a professional career assistant who writes excellent cover letters."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
            )
            return response["choices"][0]["message"]["content"].strip()
    except Exception as e:
        raise Exception(f"Error calling OpenRouter API: {str(e)}")


# =====================================================
# MAIN ENTRY FUNCTIONS
# =====================================================
def generate_resume(base_resume: str, job_description: str, format_type: str = "docx") -> tuple[str, str]:
    """
    Generate an AI-tailored resume based on the base resume and job description.
    
    Args:
        base_resume: The base resume text content
        job_description: The job description to tailor for
        format_type: Output format ("docx" or "pdf")
    
    Returns:
        Tuple of (file_path, file_name)
    """
    if not base_resume.strip():
        raise ValueError("Base resume cannot be empty")
    if not job_description.strip():
        raise ValueError("Job description cannot be empty")
    
    # Generate tailored content
    improved_resume = tailor_resume_content(base_resume, job_description)
    
    # Generate filename with timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    format_ext = format_type.lower()
    if format_ext not in ["docx", "pdf"]:
        format_ext = "docx"
    
    file_name = f"Resume_{timestamp}.{format_ext}"
    output_path = os.path.join(OUTPUT_DIR, file_name)
    
    # Save in requested format
    if format_ext == "pdf":
        save_pdf(improved_resume, output_path, title="Tailored Resume", is_cover_letter=False)
    else:
        save_docx(improved_resume, output_path, title="Tailored Resume", is_cover_letter=False)
    
    return output_path, file_name


def generate_cover_letter(base_resume: str, job_description: str, company_name: str = "", format_type: str = "docx") -> tuple[str, str]:
    """
    Generate an AI-tailored cover letter for the given job description with professional formatting.
    
    Args:
        base_resume: The base resume text content
        job_description: The job description to tailor for
        company_name: Optional company name (will be auto-detected if not provided)
        format_type: Output format ("docx" or "pdf")
    
    Returns:
        Tuple of (file_path, file_name)
    """
    if not base_resume.strip():
        raise ValueError("Base resume cannot be empty")
    if not job_description.strip():
        raise ValueError("Job description cannot be empty")
    
    # Extract information for placeholders
    detected_company = extract_company_name(job_description, company_name)
    location = extract_company_location(job_description)
    date = get_formatted_date()
    candidate_name = extract_candidate_name(base_resume)
    
    # Generate tailored cover letter body content only
    # Note: hiring_manager parameter is no longer used, but kept for API compatibility
    tailored_body = tailor_cover_letter(base_resume, job_description, detected_company, "Hiring Manager", date)
    
    # Generate filename with timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    format_ext = format_type.lower()
    if format_ext not in ["docx", "pdf"]:
        format_ext = "docx"
    
    file_name = f"CoverLetter_{timestamp}.{format_ext}"
    output_path = os.path.join(OUTPUT_DIR, file_name)
    
    # Save in requested format with professional formatting
    if format_ext == "pdf":
        save_pdf(
            tailored_body, 
            output_path, 
            title=None,
            is_cover_letter=True,
            candidate_name=candidate_name,
            company_name=detected_company,
            hiring_manager="Hiring Manager",
            date=date,
            location=location
        )
    else:
        save_docx(
            tailored_body, 
            output_path, 
            title=None,
            is_cover_letter=True,
            candidate_name=candidate_name,
            company_name=detected_company,
            hiring_manager="Hiring Manager",
            date=date,
            location=location
        )
    
    return output_path, file_name


# =====================================================
# LEGACY COMPATIBILITY (for backward compatibility)
# =====================================================
def process_generation(job_description: str, doc_type: str) -> tuple[str, str]:
    """
    Helper for Streamlit: takes job description + document type,
    generates and returns (file_path, file_name).
    DEPRECATED: Use generate_resume or generate_cover_letter directly.
    """
    base_resume = load_base_resume()
    if not base_resume:
        raise FileNotFoundError("Base resume not found. Upload it first.")
    
    if doc_type.lower() == "resume":
        return generate_resume(base_resume, job_description)
    else:
        return generate_cover_letter(base_resume, job_description)


if __name__ == "__main__":
    # CLI testing
    base_resume = load_base_resume()
    if not base_resume:
        print("Error: Base resume not found. Please save a base resume first.")
        exit(1)
    
    jd = input("Paste job description:\n")
    choice = input("Generate (resume/cover_letter): ").strip().lower()
    format_choice = input("Format (docx/pdf) [default: docx]: ").strip().lower() or "docx"

    if choice == "resume":
        output_path, filename = generate_resume(base_resume, jd, format_choice)
    else:
        output_path, filename = generate_cover_letter(base_resume, jd, "", format_choice)

    print(f"\n✅ Generated file saved at: {output_path}")
    print(f"📄 Filename: {filename}")
