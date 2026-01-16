import re

# Refined regex patterns based on original script
JUSTIFICATION_PATTERNS = [
    re.compile(r"business justification:\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"justification:\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"purpose of this request:\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"the justification for this is\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"reason for this request is\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"I need this for (.*?)\.", re.IGNORECASE | re.DOTALL),
    re.compile(r"This .*? is required for (.*?)\.", re.IGNORECASE | re.DOTALL),
    re.compile(r"This .*? will be used for (.*?)\.", re.IGNORECASE | re.DOTALL),
    re.compile(r"Justification[: ]?\s*(.*?)(\.|\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"This computer serves as (.*?)Replacement of the calorimeter with its modern replacement", re.IGNORECASE | re.DOTALL),
    re.compile(r"The computer is (absolutely essential|not connected to the campus network|required for).*?(?:cost is|replacement cost is|replacement would cost|\.|\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"The instrument is needed for (.*?)(?:cost is|\.|\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"Device #1.*?This system controls (.*?)(?:cost is|\.|\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"^(.{50,}?)(?:replacement cost is|replacement would cost|\.|\n|$)", re.IGNORECASE | re.DOTALL)
]

COMPUTER_PATTERNS = [
    re.compile(r"(?:computer|device) requested:\s*(.*?)(?:\n|$)", re.IGNORECASE | re.DOTALL),
    re.compile(r"requesting a new\s*(.*?)\s*(?:computer|laptop|desktop|workstation)", re.IGNORECASE),
    re.compile(r"need a new\s*(.*?)\s*(?:machine|device)", re.IGNORECASE),
    re.compile(r"current (?:computer|laptop|desktop|workstation) is (.*?) and needs replacing", re.IGNORECASE),
    re.compile(r"I need a (.*?) computer for", re.IGNORECASE),
    re.compile(r"This computer serves as a (.*?)instrument design", re.IGNORECASE | re.DOTALL),
    re.compile(r"This computer serves as a (.*?) for an (.*?) calorimeter", re.IGNORECASE | re.DOTALL),
]

def clean_text(text: str) -> str:
    """Cleans whitespace from text."""
    if not text:
        return ""
    return text.strip().replace('\xa0', ' ')
