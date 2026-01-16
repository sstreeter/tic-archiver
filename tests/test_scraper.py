import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from tic_scraper.scraper import AsyncScraper
from tic_scraper.models import Ticket

@pytest.fixture
def mock_session():
    with patch('aiohttp.ClientSession', new_callable=MagicMock) as mock:
        yield mock

@pytest.mark.asyncio
async def test_login_success(mock_session):
    # Mock response for login page (GET)
    mock_get_resp = AsyncMock()
    mock_get_resp.text.return_value = '<html><input name="__CSRFToken__" value="123"></html>'
    
    # Context manager for GET
    mock_get_cm = AsyncMock()
    mock_get_cm.__aenter__.return_value = mock_get_resp
    mock_get_cm.__aexit__.return_value = None
    
    # Mock response for login post (POST)
    mock_post_resp = AsyncMock()
    mock_post_resp.text.return_value = '<html>Dashboard</html>'
    
    # Context manager for POST
    mock_post_cm = AsyncMock()
    mock_post_cm.__aenter__.return_value = mock_post_resp
    mock_post_cm.__aexit__.return_value = None

    # Use MagicMock for session because session.get is not a coroutine, it returns a CM
    session_instance = MagicMock()
    session_instance.get.return_value = mock_get_cm
    session_instance.post.return_value = mock_post_cm
    mock_session.return_value = session_instance

    scraper = AsyncScraper("user", "pass")
    success = await scraper.login()
    assert success is True

@pytest.mark.asyncio
async def test_scrape_ticket_extraction():
    # Test regex extraction logic without network
    scraper = AsyncScraper("u", "p")
    ticket = Ticket(
        ticket_id="1", ticket_number="100", ticket_url="url",
        timestamp="now", subject="subj", sender="sender", assigned_to="me"
    )
    
    # Manually populate messages to test extraction
    # Using a pattern that matches utils.py regex
    # Pattern: re.compile(r"need a new\s*(.*?)\s*(?:machine|device)", re.IGNORECASE)
    from tic_scraper.models import TicketMessage
    msg = TicketMessage(
        sender="sender", time="now", 
        body="I need a new MacBook Pro 16 inch machine. business justification: My old one is broken.",
        attachments=[]
    )
    ticket.messages.append(msg)
    
    # Mock _fetch to avoid actual network call and return dummy HTML
    # We populate messages manually above, so we just need _fetch to return valid HTML 
    # so BeautifulSoup doesn't crash, but scrape_ticket_details will append *more* messages from HTML.
    # We want to test that the existing messages (or new ones) are parsed for regex.
    # scrape_ticket_details calls _fetch, then parses HTML to add messages.
    # So we should return HTML that produces the message we want to test.
    
    with patch.object(scraper, '_fetch', new_callable=AsyncMock) as mock_fetch:
        mock_fetch.return_value = """
        <div class="thread-entry">
            <div class="thread-header">
                <span class="from">sender</span>
                <span class="date">now</span>
            </div>
            <div class="thread-body">
                I need a new MacBook Pro 16 inch machine.
                business justification: My old one is broken.
            </div>
        </div>
        """
        
        # Reset ticket messages because scrape_ticket_details adds to them
        ticket.messages = [] 
        
        await scraper.scrape_ticket_details(ticket)
        
        assert "Computer" in ticket.summary
        assert "MacBook Pro 16 inch" in ticket.summary["Computer"]
        assert "Justification" in ticket.summary
        assert "My old one is broken" in ticket.summary["Justification"]
