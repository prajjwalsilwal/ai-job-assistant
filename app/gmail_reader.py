import os
import re
import base64
import pickle
from datetime import datetime
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# Import status detector
try:
    from .status_detector import detect_status
except ImportError:
    # Handle direct execution or when running from different directory
    import sys
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    from status_detector import detect_status

# ==============================
# CONFIGURATION
# ==============================
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CREDENTIALS_PATH = os.path.join("config", "credentials.json")
TOKEN_PATH = os.path.join("config", "token.json")


# ==============================
# GMAIL AUTHENTICATION
# ==============================
def get_gmail_service():
    """Authenticate Gmail and return an API service."""
    creds = None
    if os.path.exists(TOKEN_PATH):
        try:
            with open(TOKEN_PATH, "rb") as token:
                creds = pickle.load(token)
        except Exception:
            # sometimes token is stored as JSON, not pickle
            creds = None

    if not creds or not getattr(creds, "valid", False):
        if creds and getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, "wb") as token:
            pickle.dump(creds, token)

    return build("gmail", "v1", credentials=creds)

# ==============================
# TEXT CLEANING + HELPERS
# ==============================
def clean_text(text):
    """Normalize and strip excessive whitespace."""
    if not text:
        return ""
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_company(name: str) -> str:
    """Normalize for deduplication."""
    if not name:
        return ""
    name = name.lower()
    name = re.sub(r"\b(inc|llc|corp|co|ltd|company)\b\.?", "", name)
    return re.sub(r"[^a-z0-9]+", "", name).strip()


def detect_source(from_addr: str, subject: str = "", body: str = "") -> str:
    """Determine whether email came from LinkedIn, Company, Recruiter, ATS, etc."""
    f = (from_addr or "").lower()
    s = (subject or "").lower()
    b = (body or "").lower()
    combined = f + " " + s + " " + b
    
    # ATS Platforms (check first as they're most specific)
    if any(x in combined for x in ["greenhouse.io", "greenhouse"]):
        return "Greenhouse"
    if any(x in combined for x in ["lever.co", "hire.lever.co", "jobs.lever.co"]):
        return "Lever"
    if "workday" in combined:
        return "Workday"
    if "smartrecruiters" in combined or "smartrecruiters.com" in combined:
        return "SmartRecruiters"
    if "icims" in combined or "icims.com" in combined:
        return "iCIMS"
    if "jobvite" in combined or "jobvite.com" in combined:
        return "Jobvite"
    if "taleo" in combined or "taleo.net" in combined:
        return "Taleo"
    if "bamboohr" in combined or "bamboohr.com" in combined:
        return "BambooHR"
    if "recruiterbox" in combined or "recruiterbox.com" in combined:
        return "Recruiterbox"
    
    # Job Boards
    if "linkedin" in f or "linkedin.com" in f or "noreply@linkedin" in f:
        return "LinkedIn"
    if "indeed" in f or "indeed.com" in f:
        return "Indeed"
    if "ziprecruiter" in f or "ziprecruiter.com" in f:
        return "ZipRecruiter"
    if "glassdoor" in f or "glassdoor.com" in f:
        return "Glassdoor"
    if "monster" in f or "monster.com" in f:
        return "Monster"
    if "dice.com" in f:
        return "Dice"
    
    # Recruiters (check for recruiter names, staffing agencies, etc.)
    if any(x in combined for x in ["recruiter", "recruiting", "talent acquisition", "headhunter", "staffing"]):
        # Check if it's a third-party recruiter vs internal
        if any(x in f for x in ["@", "recruiting@", "talent@", "careers@", "hr@"]):
            # Internal recruiter
            return "Recruiter"
        else:
            # Could be external recruiter
            return "Recruiter"
    
    # Company emails
    if any(x in f for x in ["recruiting@", "hr@", "careers@", "talent@", "hiring@", "jobs@", "apply@"]):
        return "Company"
    
    # Default fallback
    return "Company"


# ==============================
# APPLICATION DETECTION
# ==============================
_CONFIRM_PHRASES = [
    "thank you for applying",
    "thanks for applying",
    "we received your application",
    "your application was sent",
    "application received",
    "we've received your resume",
    "we wanted to let you know we received",
    "application submitted",
    "application confirmation",
    "your application has been received",
    "we have received your application",
    "application successfully submitted",
    "confirmation of application",
    "application for",
    "applied for",
    "submitted your application",
    "received your application for",
    "application to",
    "your resume has been received",
    "we received your resume",
    "application status",
    "application update",
]
_SUGGESTION_PHRASES = [
    "might be a good fit",
    "could be a great foundation",
    "recommended job",
    "we think you'd be a great fit",
    "opportunity you might like",
    "based on your profile",
    "job recommendations",
    "jobs you might be interested in",
    "new opportunities",
    "similar positions",
    "recommended for you",
    "we found a job",
    "job alert",
    "new job matches",
    "positions you may like",
    "opportunities matching",
    "we thought you might be interested",
    "job suggestions",
    "recommended positions",
    "you might be interested in",
    "based on your skills",
    "job opportunities",
    "new job postings",
]
_EXCLUSION_PHRASES = [
    "unsubscribe",
    "manage your email preferences",
    "update your preferences",
    "click here to unsubscribe",
    "view this email in your browser",
]


def is_real_application(text, subject: str = ""):
    """Filter out job recommendations and keep only actual applications."""
    t = (text or "").lower()
    s = (subject or "").lower()
    combined = t + " " + s
    
    # First, check for exclusion phrases (marketing emails, etc.)
    if any(p in combined for p in _EXCLUSION_PHRASES):
        # But don't exclude if it also has confirmation phrases
        if not any(p in combined for p in _CONFIRM_PHRASES):
            return False
    
    # Strong exclusion: job recommendation emails
    if any(p in combined for p in _SUGGESTION_PHRASES):
        return False
    
    # Check for confirmation phrases
    if any(p in combined for p in _CONFIRM_PHRASES):
        return True
    
    # Additional heuristics: look for application-related keywords
    application_keywords = [
        "application", "applied", "submitted", "received your", "confirmation",
        "position at", "role at", "job at", "application for"
    ]
    keyword_count = sum(1 for kw in application_keywords if kw in combined)
    
    # If multiple application keywords present, likely a real application
    if keyword_count >= 2:
        return True
    
    return False


def extract_company_and_position(subject: str, body_text: str, from_addr: str = ""):
    """Extract company + position intelligently from email content."""
    text = clean_text((subject or "") + " " + (body_text or ""))
    company, position = "Unknown", "Unknown"
    
    # Try to extract from subject first (often more structured)
    subject_text = clean_text(subject or "")
    
    # Common job title patterns to help identify positions
    job_title_keywords = [
        r"software\s+engineer", r"data\s+analyst", r"product\s+manager", r"data\s+scientist",
        r"business\s+analyst", r"project\s+manager", r"marketing\s+manager", r"sales\s+representative",
        r"developer", r"engineer", r"analyst", r"manager", r"specialist", r"coordinator",
        r"director", r"executive", r"assistant", r"associate", r"intern", r"internship"
    ]
    
    # Pattern 1: "Application for [Position] at [Company]" - most common
    m = re.search(
        r"(?:application|applied|applying)(?:\s+for)?\s+(?:the\s+)?([A-Z][A-Za-z0-9 /&\-\+\(\)]{3,}?)\s+(?:position|role|job)?\s+at\s+([A-Z][A-Za-z0-9 &.\-]+?)(?:[.!,]|$)",
        text,
        re.IGNORECASE,
    )
    if m:
        position = m.group(1).strip()
        company = m.group(2).strip()
    
    # Pattern 2: "[Position] at [Company]" (without "application for")
    if position == "Unknown" or company == "Unknown":
        m2 = re.search(
            r"([A-Z][A-Za-z0-9 /&\-\+\(\)]{3,}?)\s+(?:position|role|job|opening)\s+at\s+([A-Z][A-Za-z0-9 &.\-]+?)(?:[.!,]|$)",
            text,
            re.IGNORECASE,
        )
        if m2:
            position = m2.group(1).strip()
            company = m2.group(2).strip()
    
    # Pattern 3: Subject line patterns like "[Company] - [Position]" or "[Company]: [Position]"
    if (company == "Unknown" or position == "Unknown") and subject_text:
        # Try Company - Position format
        m4 = re.search(
            r"([A-Z][A-Za-z0-9 &.\-]{2,}?)\s*[-:]\s*([A-Z][A-Za-z0-9 /&\-\+\(\)]{3,}?)(?:[.!,]|$)",
            subject_text,
            re.IGNORECASE,
        )
        if m4:
            potential_company = m4.group(1).strip()
            potential_position = m4.group(2).strip()
            # Check if potential_position looks like a job title
            looks_like_position = any(re.search(keyword, potential_position.lower()) for keyword in job_title_keywords)
            # Check if potential_company looks like a company (not too long, no job title keywords)
            looks_like_company = (len(potential_company.split()) <= 4 and 
                                 not any(re.search(keyword, potential_company.lower()) for keyword in job_title_keywords))
            
            if looks_like_company and company == "Unknown":
                company = potential_company
            if looks_like_position and position == "Unknown":
                position = potential_position
    
    # Pattern 4: Extract position from subject line directly (look for job titles)
    if position == "Unknown" and subject_text:
        # Look for common job title patterns in subject
        for keyword_pattern in job_title_keywords:
            pattern = rf"({keyword_pattern}(?:\s+[A-Z][A-Za-z]+)?)"
            m_pos = re.search(pattern, subject_text, re.IGNORECASE)
            if m_pos:
                potential = m_pos.group(1).strip()
                # Make sure it's not too short and looks like a title
                if len(potential) >= 5 and len(potential) < 50:
                    position = potential.title()
                    break
    
    # Pattern 5: "sent to [Company]" or "application to [Company]"
    if company == "Unknown":
        m3 = re.search(r"(?:sent\s+to|application\s+to)\s+([A-Z][A-Za-z0-9 &.\-]{2,}?)(?:[.!,]|$)", text, re.IGNORECASE)
        if m3:
            company = m3.group(1).strip()
    
    # Pattern 6: Extract from email domain if company still unknown
    if company == "Unknown" and from_addr:
        # Try to extract company from email domain
        domain_match = re.search(r"@([a-z0-9\-]+)\.(?:com|org|net|io|co|us|uk)", from_addr.lower())
        if domain_match:
            domain = domain_match.group(1)
            # Skip common domains
            if domain not in ["gmail", "yahoo", "hotmail", "outlook", "linkedin", "indeed", "ziprecruiter", "glassdoor", "monster"]:
                # Capitalize domain name
                company = domain.replace("-", " ").title()
    
    # Pattern 7: Look for company names after "at" or "with"
    if company == "Unknown":
        # Look for "at [Company Name]" or "with [Company Name]"
        m5 = re.search(r"(?:at|with)\s+([A-Z][A-Za-z0-9 &.\-]{2,}?)(?:[.!,]|$)", text, re.IGNORECASE)
        if m5:
            potential = m5.group(1).strip()
            # Filter out common false positives and job titles
            if (potential.lower() not in ["the", "this", "our", "their", "your"] and
                not any(re.search(keyword, potential.lower()) for keyword in job_title_keywords)):
                company = potential
    
    # Pattern 8: Extract position from body text patterns
    if position == "Unknown":
        # Look for "for [Position]" or "as [Position]"
        m6 = re.search(
            r"(?:for|as)\s+(?:a\s+|an\s+)?([A-Z][A-Za-z0-9 /&\-\+\(\)]{3,}?)(?:[.!,]|position|role|job|$)",
            text,
            re.IGNORECASE,
        )
        if m6:
            potential = m6.group(1).strip()
            # Filter out common false positives
            if (potential.lower() not in ["the", "this", "our", "their", "your", "position", "role", "job"] and
                len(potential) >= 3 and len(potential) < 50):
                position = potential
    
    # Clean up extracted values
    company = re.sub(r"\s{2,}", " ", company).strip()
    position = re.sub(r"\s{2,}", " ", position).strip()
    
    # Remove trailing punctuation
    company = re.sub(r"[.!,]+$", "", company).strip()
    position = re.sub(r"[.!,]+$", "", position).strip()
    
    # Final validation: ensure we have reasonable values
    if len(company) < 2:
        company = "Unknown"
    if len(position) < 2:
        position = "Unknown"
    
    return company, position


# ==============================
# EMAIL BODY PARSING
# ==============================
def extract_email_body(payload):
    """Extract text from email payload, handling multipart emails and simple emails."""
    body_text = ""
    body_html = ""
    
    def extract_from_part(part):
        """Recursively extract text from email parts."""
        nonlocal body_text, body_html
        
        mime_type = part.get("mimeType", "")
        body_data = part.get("body", {}).get("data", "")
        
        if mime_type == "text/plain" and body_data:
            try:
                decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", "ignore")
                if decoded:  # Only update if we got content
                    body_text = decoded
            except Exception:
                pass
        
        elif mime_type == "text/html" and body_data:
            try:
                decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", "ignore")
                if decoded:  # Only update if we got content
                    body_html = decoded
            except Exception:
                pass
        
        # Handle nested parts (multipart/alternative, multipart/mixed, etc.)
        nested_parts = part.get("parts", [])
        for nested_part in nested_parts:
            extract_from_part(nested_part)
    
    # Check if body is directly in payload (simple emails, not multipart)
    mime_type = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data", "")
    
    if mime_type == "text/plain" and body_data:
        try:
            decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", "ignore")
            body_text = decoded
        except Exception:
            pass
    elif mime_type == "text/html" and body_data:
        try:
            decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", "ignore")
            body_html = decoded
        except Exception:
            pass
    
    # If multipart, extract from parts
    if payload.get("parts"):
        extract_from_part(payload)
    
    # Prefer HTML if available (usually has more structured info), otherwise use plain text
    if body_html:
        try:
            soup = BeautifulSoup(body_html, "html.parser")
            # Remove script and style elements
            for script in soup(["script", "style"]):
                script.decompose()
            extracted = clean_text(soup.get_text())
            if extracted:
                return extracted
        except Exception:
            pass
    
    return clean_text(body_text) if body_text else ""


# ==============================
# FETCH APPLICATION EMAILS
# ==============================
def fetch_application_emails(max_results=100):
    """Fetches job application confirmation emails and extracts metadata."""
    service = get_gmail_service()

    # Improved Gmail query - broader search to catch more emails
    # Search for application-related terms in subject or body
    # Use OR logic to be more inclusive, filter later in code
    query = (
        "(subject:(application OR applied OR received OR submitted OR confirmation OR thank) "
        "OR body:(application OR applied OR received OR submitted OR confirmation OR \"thank you for applying\" "
        "OR \"we received your application\" OR \"application received\" OR \"application submitted\"))"
    )

    try:
        res = service.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
        messages = res.get("messages", [])
    except Exception as e:
        print(f"❌ Error fetching messages: {e}")
        return []

    applications = []
    processed_count = 0

    for m in messages:
        try:
            msg = service.users().messages().get(userId="me", id=m["id"], format="full").execute()
            headers = msg.get("payload", {}).get("headers", [])
            subject = next((h["value"] for h in headers if h["name"].lower() == "subject"), "")
            from_addr = next((h["value"] for h in headers if h["name"].lower() == "from"), "")
            snippet = clean_text(msg.get("snippet", ""))
            
            # Extract email date (internalDate is in milliseconds since epoch)
            internal_date = msg.get("internalDate")
            email_date = None
            if internal_date:
                try:
                    # Convert from milliseconds to datetime
                    email_date = datetime.fromtimestamp(int(internal_date) / 1000).strftime("%Y-%m-%d")
                except (ValueError, TypeError):
                    # Fallback to Date header if available
                    date_header = next((h["value"] for h in headers if h["name"].lower() == "date"), "")
                    if date_header:
                        try:
                            email_date = parsedate_to_datetime(date_header).strftime("%Y-%m-%d")
                        except:
                            pass
            
            # If still no date, use current date as fallback
            if not email_date:
                email_date = datetime.now().strftime("%Y-%m-%d")

            # Extract full email body (handles multipart emails)
            payload = msg.get("payload", {})
            body_text = extract_email_body(payload)
            
            # Combine all text for analysis
            full_text = clean_text(subject + " " + snippet + " " + body_text)

            # Skip irrelevant (recommendations / marketing)
            if not is_real_application(full_text, subject):
                continue

            # Extract company and position
            company, position = extract_company_and_position(subject, full_text, from_addr)
            
            # Detect source (pass subject and body for better detection)
            source = detect_source(from_addr, subject, body_text)
            
            # Auto-detect status from email content
            status = detect_status(subject, body_text, snippet)

            # Create email description (snippet or first part of body)
            email_description = snippet[:250] if snippet else body_text[:250] if body_text else ""
            
            # Database handles deduplication via message_id, so we don't need in-memory dedup
            applications.append({
                "company": company or "Unknown",
                "position": position or "Unknown",
                "source": source,
                "status": status,
                "snippet": email_description,
                "description": email_description,  # Brief email description
                "subject": subject,
                "message_id": msg.get("id"),
                "thread_id": msg.get("threadId"),
                "date_applied": email_date,  # Use email received date
            })
            
            processed_count += 1

        except Exception as e:
            print(f"⚠️ Error processing message {m.get('id', 'unknown')}: {e}")
            continue

    print(f"📬 Found {len(applications)} application emails (processed {processed_count} messages)")
    return applications
