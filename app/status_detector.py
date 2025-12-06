"""
Status Detection Module
Intelligently detects application status from email content using NLP heuristics.
"""

import re
from typing import Dict, List, Tuple


# ==============================
# STATUS DETECTION KEYWORDS & PATTERNS
# ==============================

# Strong, specific phrases that indicate an interview invitation
INTERVIEW_PHRASES = [
    r"interview\s+(?:invitation|request|scheduled|opportunity)",
    r"schedule\s+(?:an?\s+)?interview",
    r"would\s+like\s+to\s+(?:schedule|conduct|arrange)\s+(?:an?\s+)?interview",
    r"invite\s+you\s+for\s+(?:an?\s+)?interview",
    r"interview\s+(?:with|at|on)",
    r"phone\s+(?:screen|interview)",
    r"video\s+(?:interview|call)",
    r"technical\s+interview",
    r"behavioral\s+interview",
    r"panel\s+interview",
    r"first\s+round\s+(?:interview|of\s+interviews)",
    r"second\s+round\s+(?:interview|of\s+interviews)",
    r"final\s+round\s+(?:interview|of\s+interviews)",
    r"onsite\s+interview",
    r"on-site\s+interview",
    r"virtual\s+interview",
    r"zoom\s+(?:interview|meeting)",
    r"teams\s+(?:interview|meeting)",
    r"interview\s+process",
    r"next\s+step.*interview",
    r"moving\s+forward.*interview",
]

# Strong, specific phrases that indicate a job offer
OFFER_PHRASES = [
    r"we\s+(?:are\s+)?(?:pleased|excited|thrilled)\s+to\s+offer",
    r"we\s+would\s+like\s+to\s+offer",
    r"we\s+are\s+offering\s+you",
    r"job\s+offer",
    r"employment\s+offer",
    r"offer\s+letter",
    r"offer\s+you\s+the\s+(?:position|role|job)",
    r"congratulations.*offer",
    r"offer.*congratulations",
    r"welcome\s+to\s+the\s+team",
    r"excited\s+to\s+offer",
    r"pleased\s+to\s+offer",
    r"offer\s+details",
    r"offer\s+package",
    r"compensation\s+package",
    r"accept\s+this\s+offer",
    r"joining\s+(?:our\s+)?team",
    r"onboarding\s+(?:process|information)",
]

# Strong, specific phrases that indicate rejection
REJECTION_PHRASES = [
    r"unfortunately",
    r"regret\s+to\s+inform",
    r"we\s+regret",
    r"not\s+moving\s+forward",
    r"not\s+selected",
    r"not\s+chosen",
    r"decided\s+to\s+move\s+forward\s+with\s+(?:other\s+)?candidates",
    r"other\s+candidates",
    r"better\s+fit",
    r"not\s+the\s+right\s+fit",
    r"position\s+has\s+been\s+filled",
    r"no\s+longer\s+available",
    r"we['']?ve\s+decided",
    r"we\s+have\s+decided",
    r"not\s+proceeding",
    r"will\s+not\s+be\s+moving\s+forward",
    r"not\s+moving\s+forward\s+with\s+your\s+application",
    r"rejection",
    r"declined",
    r"not\s+selected\s+for",
    r"we\s+won['']?t\s+be",
    r"we\s+will\s+not\s+be",
    r"position\s+has\s+been\s+closed",
    r"at\s+this\s+time.*(?:not|unable)",
    r"unable\s+to\s+move\s+forward",
]

# Phrases that indicate application confirmation (Applied status)
APPLIED_PHRASES = [
    r"thank\s+you\s+for\s+applying",
    r"thanks\s+for\s+applying",
    r"application\s+received",
    r"we\s+received\s+your\s+application",
    r"your\s+application\s+was\s+(?:sent|submitted|received)",
    r"application\s+submitted",
    r"application\s+confirmation",
    r"application\s+has\s+been\s+received",
    r"we\s+have\s+received\s+your\s+application",
    r"application\s+successfully\s+submitted",
    r"confirmation\s+of\s+application",
    r"we['']?ve\s+received\s+your\s+(?:application|resume)",
    r"received\s+your\s+resume",
]

# Negative patterns - exclude these contexts
NEGATIVE_PATTERNS = [
    r"not\s+(?:offering|making\s+an?\s+offer)",
    r"no\s+(?:offer|interview)",
    r"unable\s+to\s+offer",
    r"cannot\s+offer",
    r"will\s+not\s+be\s+offering",
    r"not\s+able\s+to\s+offer",
    r"no\s+interview\s+(?:at\s+this\s+time|scheduled)",
    r"not\s+conducting\s+interviews",
    r"interview\s+not\s+(?:required|scheduled)",
    r"application\s+for\s+(?:a|an)\s+offer",  # "application for an offer" = not an offer
    r"apply\s+for",  # "apply for" = not an offer
    r"job\s+posting",  # Job posting mentions "offer" but not an actual offer
    r"job\s+description",  # Job description mentions "offer" but not an actual offer
]

# Job recommendation patterns - these should NEVER be considered offers
JOB_RECOMMENDATION_PATTERNS = [
    r"might\s+be\s+(?:a\s+)?(?:good|great)\s+fit",
    r"you\s+might\s+be\s+(?:a\s+)?(?:good|great)\s+fit",
    r"we\s+think\s+you['']?d\s+be\s+(?:a\s+)?(?:good|great)\s+fit",
    r"could\s+be\s+(?:a\s+)?(?:good|great)\s+fit",
    r"recommended\s+job",
    r"job\s+recommendations?",
    r"jobs?\s+you\s+might\s+be\s+interested\s+in",
    r"opportunity\s+you\s+might\s+like",
    r"based\s+on\s+your\s+profile",
    r"recommended\s+for\s+you",
    r"we\s+found\s+(?:a\s+)?job",
    r"job\s+alert",
    r"new\s+job\s+matches?",
    r"positions?\s+you\s+may\s+like",
    r"opportunities?\s+matching",
    r"we\s+thought\s+you\s+might\s+be\s+interested",
    r"job\s+suggestions?",
    r"recommended\s+positions?",
    r"you\s+might\s+be\s+interested\s+in",
    r"based\s+on\s+your\s+skills",
    r"new\s+job\s+postings?",
    r"similar\s+positions?",
    r"new\s+opportunities?",
    r"apply\s+now",  # Job board recommendation
    r"view\s+(?:this\s+)?job",  # Job board recommendation
    r"see\s+(?:this\s+)?opportunity",  # Job board recommendation
]

# Context exclusions - words that should NOT trigger status if they appear with these
CONTEXT_EXCLUSIONS = {
    "offer": [
        r"application\s+for",
        r"apply\s+for",
        r"job\s+posting",
        r"job\s+description",
        r"position\s+offers",  # "position offers benefits" not "we offer you"
        r"might\s+be\s+(?:a\s+)?fit",  # Job recommendation
        r"recommended",  # Job recommendation
        r"job\s+alert",  # Job recommendation
        r"new\s+opportunities?",  # Job recommendation
    ],
    "interview": [
        r"interview\s+process\s+(?:is|will|may)",  # General process description
        r"during\s+the\s+interview",  # Talking about interview, not inviting
        r"interview\s+questions",  # Interview prep, not invitation
    ],
}


# ==============================
# STATUS DETECTION LOGIC
# ==============================
def detect_status(subject: str, body: str, snippet: str = "") -> str:
    """
    Detect application status from email content.
    Only returns "Applied" or "Rejected".
    
    Args:
        subject: Email subject line
        body: Email body text
        snippet: Email snippet (optional)
    
    Returns:
        Status string: "Rejected" or "Applied"
    """
    # Normalize text
    subject_lower = (subject or "").lower().strip()
    body_lower = (body or "").lower().strip()
    snippet_lower = (snippet or "").lower().strip()
    
    # Combine text (subject is more reliable, so weight it)
    full_text = f"{subject_lower} {body_lower} {snippet_lower}"
    
    # Check for REJECTION first (higher priority)
    rejection_matches = sum(1 for pattern in REJECTION_PHRASES if re.search(pattern, full_text, re.IGNORECASE))
    if rejection_matches > 0:
        # Subject line rejection is very reliable
        subject_rejection = sum(1 for pattern in REJECTION_PHRASES if re.search(pattern, subject_lower, re.IGNORECASE))
        if subject_rejection > 0:
            return "Rejected"
        # Body rejection needs strong indicators
        strong_rejection_patterns = [
            r"unfortunately",
            r"regret\s+to\s+inform",
            r"not\s+moving\s+forward",
            r"not\s+selected",
            r"position\s+has\s+been\s+filled",
            r"decided\s+to\s+move\s+forward\s+with\s+(?:other\s+)?candidates",
        ]
        if rejection_matches >= 2 or any(re.search(pattern, full_text, re.IGNORECASE) for pattern in strong_rejection_patterns):
            return "Rejected"
    
    # Default to Applied (all other emails are application confirmations)
    return "Applied"


def get_status_color(status: str) -> str:
    """Get color code for status badge."""
    colors = {
        "Applied": "#808080",      # Gray
        "Rejected": "#d62728",      # Red
    }
    return colors.get(status, "#808080")


def get_status_emoji(status: str) -> str:
    """Get emoji for status."""
    emojis = {
        "Applied": "📝",
        "Rejected": "❌",
    }
    return emojis.get(status, "📝")
