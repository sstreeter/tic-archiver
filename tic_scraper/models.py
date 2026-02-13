from dataclasses import dataclass, field
from typing import List, Dict, Optional

@dataclass
class Attachment:
    filename: str
    url: str
    local_path: Optional[str] = None

@dataclass
class TicketMessage:
    sender: str
    time: str
    body: str
    attachments: List[Attachment] = field(default_factory=list)

@dataclass
class Ticket:
    ticket_id: str
    ticket_number: str
    ticket_url: str
    timestamp: str
    subject: str
    sender: str
    assigned_to: str
    # Full fidelity content
    full_html_content: Optional[str] = None
    is_fully_scraped: bool = False
    messages: List[TicketMessage] = field(default_factory=list)
    # Legacy extracted data (kept for backward compatibility/summary)
    tables: List[Dict[str, str]] = field(default_factory=list)
    summary: Dict[str, str] = field(default_factory=dict)
    list_category: str = "open" # 'open' or 'closed' (Source Queue)
    assets: List[Dict] = field(default_factory=list) # Inline images

    
    @property
    def computer(self) -> Optional[str]:
        return self.summary.get("Computer")

    @property
    def justification(self) -> Optional[str]:
        return self.summary.get("Justification")

@dataclass
class CannedResponse:
    id: str
    title: str
    status: str
    department: str
    updated: str
    url: str
    full_html_content: Optional[str] = None
    attachments: List[Attachment] = field(default_factory=list)
    assets: List[Dict] = field(default_factory=list)


