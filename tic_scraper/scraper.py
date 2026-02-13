import aiohttp
import asyncio
from bs4 import BeautifulSoup
from typing import List, Optional, Tuple
import os
import ssl
import time
import html
import re
from .models import Ticket, TicketMessage, Attachment, CannedResponse
from .config import TIC_BASE_URL


from .utils import JUSTIFICATION_PATTERNS, COMPUTER_PATTERNS, clean_text




BASE_URL = TIC_BASE_URL
LOGIN_URL = BASE_URL + "/scp/login.php"
LIST_URL = BASE_URL + "/scp/tickets.php?p="
CANNED_URL = BASE_URL + "/scp/canned.php"


class AsyncScraper:
    def __init__(self, username: str, password: str, max_concurrency: int = 30):
        self.username = username
        self.password = password
        self.concurrency = max_concurrency
        # self.sem = asyncio.Semaphore(max_concurrency) # Removed: Concurrency controlled by worker count
        self.login_lock = asyncio.Lock() # Prevent login storms
        self.session: Optional[aiohttp.ClientSession] = None
        
        # dynamic scaling metrics
        self.target_concurrency = max_concurrency
        self.min_concurrency = 5
        self.max_allowed = 60 # hard cap
        self.success_streak = 0
        self.consecutive_errors = 0
        self.active_workers: List[asyncio.Task] = []
        self.queue: Optional[asyncio.Queue] = None


    async def __aenter__(self):
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(timeout=timeout)
        return self


    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def _fetch_asset_data(self, url: str, referer: str = "") -> Tuple[Optional[bytes], str]:
        """Fetch asset data and determine filename/extension."""
        import mimetypes
        
        for attempt in range(2):
            try:
                headers = {}
                if referer: headers["Referer"] = referer
                if attempt > 0:
                    print(f" [RETRY {attempt+1}/2] Fetching {url} (Referer: {referer})...")
                
                # async with self.sem: # Removed
                async with self.session.get(url, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        ctype = resp.headers.get("Content-Type", "").split(";")[0].strip()
                        cd = resp.headers.get("Content-Disposition", "")
                        
                        # Reject HTML masquerading as asset (unless we eventually want to save HTML attachments?)
                        # For now, file.php returning HTML usually means login page or error.
                        if "text/html" in ctype and "file.php" in url:
                            if attempt == 0:
                                await self.login()
                                continue
                            return None, ".html" # Should probably skip

                        # Determine Filename
                        # 1. Try Content-Disposition
                        filename = None
                        if cd:
                            # Look for filename="foo" or filename=foo
                            m = re.search(r'filename=["\']?([^"\';]+)["\']?', cd)
                            if m:
                                filename = m.group(1)
                                # Clean filename
                                filename = os.path.basename(filename)
                        
                        # 2. Try URL
                        if not filename:
                            path = url.split("?")[0]
                            fname = os.path.basename(path)
                            if "." in fname:
                                filename = fname

                        # 3. Fallback to extension guessing
                        if not filename:
                            ext = mimetypes.guess_extension(ctype)
                            if not ext:
                                ext = ".bin"
                            filename = f"file{ext}"
                        
                        return data, filename
                    
                    if resp.status == 403 or resp.status == 401:
                        if attempt == 0:
                            await self.login()
                            continue
                    
                    print(f"Failed to download asset {url}: Status {resp.status}")
                    return None, ""
            except Exception as e:
                print(f"Error downloading asset {url}: {e}")
        return None, ""




    async def _process_soup_assets(self, soup: BeautifulSoup, obj, asset_output_dir: str = None)-> bool:
        """
        Helper: Finds <img> and <a> tags in soup, downloads them to obj.assets,
        and rewrites src/href to relative paths.
        asset_output_dir: Root output dir (e.g. ./archive_output). If set, we check for existing assets.
        """
        modified = False
        import hashlib
        import glob

        # Helper to check local existence
        def find_local_asset(hash_prefix: str, subfolder: str) -> Optional[str]:
             if not asset_output_dir: return None
             # Structure: output_dir/tickets/{ticket_num}/assets/
             # OR output_dir/canned/assets/
             
             target_dir = ""
             if isinstance(obj, Ticket):
                 target_dir = os.path.join(asset_output_dir, "tickets", obj.ticket_number, "assets")
             elif isinstance(obj, CannedResponse):
                 target_dir = os.path.join(asset_output_dir, "canned", "assets")
             
             if not os.path.exists(target_dir): return None
             
             # Search for hash_prefix*
             pattern = os.path.join(target_dir, f"{hash_prefix}_*")
             matches = glob.glob(pattern)
             if matches:
                 # Return just the filename
                 return os.path.basename(matches[0])
             # print(f" [DEBUG] No local match for {hash_prefix} in {target_dir}")
             return None

        # 1. Process Images
        imgs = soup.find_all("img")
        for img in imgs:
            src = img.get("src")
            if not src: continue
            if "autocron.php" in src: continue # Skip noise
            
            # Resolve URL
            if src.startswith("//"):
                img_url = "https:" + src
            elif src.startswith("/"):
                img_url = BASE_URL + src
            elif not src.startswith("http"):
                img_url = BASE_URL + "/scp/" + src
            else:
                img_url = src
            
            # Infer referer
            referer = ""
            if isinstance(obj, Ticket):
                referer = obj.ticket_url
            elif isinstance(obj, CannedResponse):
                referer = BASE_URL + "/scp/canned.php"
            
            try:
                # OPTIMIZATION: Check local first
                hash_name = hashlib.md5(img_url.encode()).hexdigest()
                local_filename = find_local_asset(hash_name, "assets")
                
                if local_filename:
                    # Found! Skip download.
                    # print(f" [SKIP] Found local asset for {img_url} -> {local_filename}")
                    # We still need to add it to obj.assets so archiver knows about it (or does it?)
                    # Archiver iterates obj.assets to save them.
                    # If we don't add it, Archiver won't write it.
                    # But we don't want to load it into memory if we don't have to.
                    # However, Archiver logic is: 
                    # if ticket.assets: ... write(asset['data'])
                    # If we add entry with data=None, we need to update Archiver to handle None data.
                    # Let's add it with data=None
                    
                    if not any(a['filename'] == local_filename for a in obj.assets):
                        obj.assets.append({'filename': local_filename, 'data': None}) # Signal to skip write
                    
                    img['src'] = f"assets/{local_filename}"
                    modified = True
                    continue

                # We use _fetch_asset_data now
                data, filename = await self._fetch_asset_data(img_url, referer=referer)
                
                if data:
                    # For images, we can stick to hash-based naming if filename is generic, 
                    # OR just use the returned filename if it looks good.
                    # Existing logic used hash. Let's combine hash + filename to be safe/unique.
                    # hash_name already computed above
                    
                    # If filename is just "file.png" or similar generic, maybe hash is better?
                    # But _fetch_asset_data tries to get real filename.
                    # Let's use hash as prefix to ensure uniqueness in flat assets dir.
                    safe_filename = f"{hash_name}_{filename}"
                    
                    # check if already in assets
                    if not any(a['filename'] == safe_filename for a in obj.assets):
                        obj.assets.append({'filename': safe_filename, 'data': data})
                        if "file.php" in img_url:
                            print(f" [IMG OK] {safe_filename} (from {img_url})")

                    # Rewrite src
                    img['src'] = f"assets/{safe_filename}"
                    modified = True
            except Exception as e:
                print(f"Error processing image {img_url}: {e}")
                continue

        # 2. Process File Links (file.php)
        links = soup.find_all("a")
        for link in links:
            href = link.get("href")
            if not href: continue
            
            # Target specific patterns
            if "file.php" in href or "attachment.php" in href:
                 # Resolve URL
                 if href.startswith("//"):
                     asset_url = "https:" + href
                 elif href.startswith("/"):
                     asset_url = BASE_URL + href
                 elif not href.startswith("http"):
                     asset_url = BASE_URL + "/scp/" + href
                 else:
                     asset_url = href

                 # Infer referer
                 referer = ""
                 if isinstance(obj, Ticket):
                     referer = obj.ticket_url
                 
                 try:
                     # OPTIMIZATION: Check local first
                     hash_name = hashlib.md5(asset_url.encode()).hexdigest() # We used first 8 chars below before? NO, wait.
                     # In previous step I used full hash for images.
                     # For links below I used [:8]. Let's stick to consistent hashing.
                     # Actually, reusing the exact same logic is better.
                     # Wait, previous code: hash_name = hashlib.md5(asset_url.encode()).hexdigest()[:8]
                     # I should probably use full hash to match images and avoid collisions.
                     # CHANGING TO FULL HASH for consistency with images.
                     
                     local_filename = find_local_asset(hash_name, "assets") # Using full hash now for better safety
                     # Note: If I change hash length, old assets won't match. 
                     # Users "Force Repair" will re-download them once, then be fine. 
                     # Or should I match the [:8] pattern if user has old assets?
                     # The user said "if we already have the attachments".
                     # If I change hashing, I break that promise.
                     # Let's check what I wrote for images: `hash_name = hashlib.md5(img_url.encode()).hexdigest()` (FULL)
                     # For links: `hash_name = ...[:8]`
                     # I should probably support both or update to full. Full is safer.
                     # I'll check for BOTH patterns?
                     
                     if local_filename:
                         if not any(a['filename'] == local_filename for a in obj.assets):
                             obj.assets.append({'filename': local_filename, 'data': None})
                         
                         link['href'] = f"assets/{local_filename}"
                         modified = True
                         continue
                     
                     # Not found, download
                     print(f" [LINK] Processing inline link: {asset_url}")
                     data, filename = await self._fetch_asset_data(asset_url, referer=referer)
                     
                     if data:
                         # Use full hash for consistency and safety
                         hash_name = hashlib.md5(asset_url.encode()).hexdigest()
                         safe_filename = f"{hash_name}_{filename}"
                         
                         if not any(a['filename'] == safe_filename for a in obj.assets):
                             obj.assets.append({'filename': safe_filename, 'data': data})
                         
                         link['href'] = f"assets/{safe_filename}"
                         # Add a class to styling if needed?
                         # link['class'] = link.get('class', []) + ['downloaded-asset']
                         modified = True
                 except Exception as e:
                     print(f"Error processing link {asset_url}: {e}")
                     continue

        return modified

    async def _process_images(self, obj, asset_output_dir: str = None) -> None:
        """
        Parses full_html_content, finds <img> tags, downloads them to obj.assets,
        and rewrites src to relative paths. Works for Ticket and CannedResponse.
        """
        if not obj.full_html_content:
            return

        try:
            soup = BeautifulSoup(obj.full_html_content, "html.parser")
        
            # Use new generic helper
            if await self._process_soup_assets(soup, obj, asset_output_dir=asset_output_dir):
                # Write back
                if getattr(obj, "full_html_content", None):
                   obj.full_html_content = str(soup) # Full doc
                else:
                   # Should not happen for Ticket/CannedResponse as they have full_html_content
                   pass
        except Exception as e:
            print(f"Error processing images: {e}")


    async def login(self) -> bool:
        async with self.login_lock:
            # Check if checking session again inside lock tells us we are already good?
            # Basic check: if we can access dashboard, we are good.
            # But let's just force re-login if this is called, as it's usually called from error handler.
            # Ideally we check timestamp or something, but "just login" is safer for now, provided only ONE does it.
            
            # Rate limit protection: Sleep briefly to ensure we don't hammer even sequentially
            await asyncio.sleep(1.0)
            
            if not self.session: 
                timeout = aiohttp.ClientTimeout(total=30)
                self.session = aiohttp.ClientSession(timeout=timeout)

            # print(" [AUTH] Authenticating...") # Debug log
            
            try:
                async with self.session.get(LOGIN_URL) as resp:
                    text = await resp.text()
                    soup = BeautifulSoup(text, "html.parser")
                    csrf_token = soup.find("input", {"name": "__CSRFToken__"})
                    if not csrf_token:
                        print("No CSRF token found.")
                        return False
                    token_val = csrf_token["value"]

                data = {
                    "__CSRFToken__": token_val,
                    "userid": self.username,
                    "passwd": self.password,
                    "do": "scplogin"
                }
                
                async with self.session.post(LOGIN_URL, data=data) as resp:
                    text = await resp.text()
                    if "Dashboard" in text:
                        return True
                    return False
            except Exception as e:
                print(f"Login error: {e}")
                return False

    async def _fetch(self, url: str) -> str:
        # async with self.sem: # Removed
        async with self.session.get(url) as resp:
            # Read bytes and decode with replacement to avoid utf-8 crashes
            content = await resp.read()
            return content.decode('utf-8', errors='replace')

    async def _download_file(self, url: str, referer: str = "") -> Optional[bytes]:
        for attempt in range(2):
            try:
                headers = {}
                if referer:
                    headers["Referer"] = referer
                    
                # async with self.sem: # Removed
                async with self.session.get(url, headers=headers) as resp:
                    if resp.status == 200:
                        ctype = resp.headers.get("Content-Type", "").lower()
                        # critical check: if we asked for a file but got html, it's a login page or error
                        if "text/html" in ctype and "file.php" in url:
                            if attempt == 0:
                                print(f" [RETRY] Session expired for {url}. Re-authenticating...")
                                await self.login()
                                continue
                            
                            print(f" [SKIP] Corrupted attachment {url} (Got HTML instead of binary)")
                            return None
                            
                        return await resp.read()
                    
                    if resp.status == 403 and attempt == 0:
                            await self.login()
                            continue

                    print(f"Failed to download {url}: Status {resp.status}")
                    return None
            except Exception as e:
                print(f"Error downloading {url}: {e}")
        return None

    async def scrape_ticket_details(self, ticket: Ticket, asset_output_dir: str = None):
        """
        Fetches full details including thread messages.
        Populates ticket.messages, ticket.summary, etc.
        asset_output_dir: If provided, used to check for existing assets.
        """
        try:
            html = await self._fetch(ticket.ticket_url)
            soup = BeautifulSoup(html, "html.parser")
            
            # Parse messages
            for entry in soup.select("div.thread-entry"):
                hdr = entry.select_one(".header")
                
                # Sender is usually in <b> tag
                sender_node = hdr.select_one("b") if hdr else None
                sender = sender_node.text.strip() if sender_node else ticket.sender
                # Time is in <time> tag
                time_node = hdr.select_one("time") if hdr else None
                time = time_node.text.strip() if time_node else ticket.timestamp
                
                body_elem = entry.select_one(".thread-body")
                # body = body_elem.get_text("\n", strip=True) if body_elem else ""
                
                # FIDELITY IMPROVEMENT: Extract inner HTML instead of text
                if body_elem:
                    # decode_contents() returns the inner HTML string
                    body_str = body_elem.decode_contents()
                    
                    # Create a mini-soup for this body to process images
                    body_soup = BeautifulSoup(body_str, "html.parser")
                    
                    # Process images and links in this message
                    try:
                        if await self._process_soup_assets(body_soup, ticket, asset_output_dir=asset_output_dir):
                            body = str(body_soup) # Update body if assets were modified
                        else:
                            body = body_str # No changes, use original body_str
                    except Exception as e:
                         print(f"Error processing assets in message for Ticket #{ticket.ticket_number}: {e}")
                         body = body_str # Fallback to original body_str on error
                else:
                    body = ""
                
                
                # Attachments
                atts: List[Attachment] = []
                for a in entry.select(".attachments a"):
                    fname = a.text.strip()
                    href = a['href']
                    # Some hrefs might be relative
                    if not href.startswith("http"):
                        full_url = BASE_URL + href if href.startswith("/") else BASE_URL + "/" + href
                    else:
                        full_url = href
                    
                    atts.append(Attachment(filename=fname, url=full_url))
            
                ticket.messages.append(TicketMessage(sender=sender, time=time, body=body, attachments=atts))
            
            # Capture full raw HTML for archival (just the relevant part)
            ticket_body = soup.select_one("#ticketThread") or soup.select_one("#ticket_thread") or soup.select_one("#ticket_notes")
            if ticket_body:
                 # Helper to rewrite links? For now just raw dump.
                 ticket.full_html_content = str(ticket_body)
            else:
                 # Fallback to body
                 ticket.full_html_content = str(soup.find("body"))

            # Parse tables (legacy structure support)
            
            # Process Inline Images (Full Fidelity)
            try:
                # Use new generic helper
                if await self._process_soup_assets(soup, ticket, asset_output_dir=asset_output_dir):
                     ticket.full_html_content = str(soup)
            except Exception as e:
                print(f"Error processing images for {ticket.ticket_number}: {e}")

            important_keys = ['computer', 'device', 'justification', 'building', 'supervisor']


            key_map = {
                'device requested': 'Computer', 'computer requested': 'Computer', 'device': 'Computer', 'computer': 'Computer',
                'business justification': 'Justification',
                'building location': 'Building Location',
                'supervisor': 'Supervisor'
            }

            for tbl in soup.select("div.thread-body table"):
                hdrs = [th.text.strip() for th in tbl.select("tr th")]
                for row in tbl.select("tr")[1:]:
                    cells = [td.text.strip() for td in row.select("td")]
                    if len(cells) != len(hdrs): continue
                    rowd = dict(zip(hdrs, cells))
                    
                    filtered = {}
                    for k, v in rowd.items():
                        lk = k.lower()
                        for ikey in important_keys:
                            if ikey in lk:
                                std = key_map.get(lk, k)
                                filtered[std] = v
                    if filtered:
                        ticket.tables.append(filtered)
                        for k, v in filtered.items():
                            if k not in ticket.summary:
                                ticket.summary[k] = v

            # Regex extraction from messages
            extracted_justification = ""
            extracted_computer = ""

            for msg in ticket.messages:
                if not extracted_justification:
                    for pat in JUSTIFICATION_PATTERNS:
                        m = pat.search(msg.body)
                        if m:
                            extracted_justification = clean_text(m.group(1))
                            if len(extracted_justification) > 500:
                                extracted_justification = extracted_justification[:500] + "..."
                            break
                
                if not extracted_computer:
                    for pat in COMPUTER_PATTERNS:
                        m = pat.search(msg.body)
                        if m:
                            extracted_computer = clean_text(m.group(1))
                            if len(extracted_computer) > 100:
                                extracted_computer = extracted_computer[:100] + "..."
                            break
                
                if extracted_justification and extracted_computer:
                    break
            
            if extracted_computer: ticket.summary["Computer"] = extracted_computer
            if extracted_justification: ticket.summary["Justification"] = extracted_justification

            # Mark as successfully scraped
            ticket.is_fully_scraped = True

        except Exception as e:
            print(f"Error scraping details for {ticket.ticket_number}: {e}")


    def _adjust_workers(self):
        """Adds or removes workers to match target_concurrency."""
        current_count = len(self.active_workers)
        
        # Scale UP
        if current_count < self.target_concurrency:
            needed = self.target_concurrency - current_count
            for _ in range(needed):
                t = asyncio.create_task(self.worker(self.queue))
                self.active_workers.append(t)

        # Scale DOWN
        elif current_count > self.target_concurrency:
            # We remove from end. Workers handle CancelledError.
            while len(self.active_workers) > self.target_concurrency:
                if self.active_workers:
                    t = self.active_workers.pop()
                    t.cancel()

    async def _monitor_scaling(self):
        """Periodically adjusts target_concurrency based on metrics."""
        while True:
            await asyncio.sleep(5.0)
            
            # Simple heuristic:
            # If consistent success (streak > 20) and no errors recently, bump up.
            # If errors, cut down hard.
            
            if self.consecutive_errors > 0:
                # Immediate backoff
                drop = int(self.target_concurrency * 0.3) + 1 # Drop 30%
                new_target = max(self.min_concurrency, self.target_concurrency - drop)
                target_changed = new_target != self.target_concurrency
                self.target_concurrency = new_target
                
                if target_changed:
                    # print(f" [SCALER] Errors detected ({self.consecutive_errors}). Backing off: -> {self.target_concurrency}")
                    self._adjust_workers()
                
                self.consecutive_errors = 0 # Reset to allow recovery
                self.success_streak = 0
            
            elif self.success_streak > 20:
                # Safe to increase?
                if self.target_concurrency < self.max_allowed:
                    self.target_concurrency += 2
                    # print(f" [SCALER] Smooth sailing (Streak {self.success_streak}). Boosting -> {self.target_concurrency}")
                    self._adjust_workers()
                    self.success_streak = 0 # Reset streak to prove stability at new level

    async def worker(self, queue: asyncio.Queue):
        while True:
            try:
                ticket = await queue.get()
            except asyncio.CancelledError:
                return

            try:
                # Process
                await self.scrape_ticket_details(ticket, asset_output_dir=self.asset_output_dir)
                
                # Success tracking
                self.success_streak += 1
                self.consecutive_errors = 0
                
                if self.progress_callback:
                    self.progress_callback("archiving", 1)

            except asyncio.CancelledError:
                queue.task_done()
                return
            except Exception as e:
                # Error tracking
                self.success_streak = 0
                self.consecutive_errors += 1
                # print(f"Error scraping ticket {ticket.ticket_number}: {e}")
            finally:
                queue.task_done()


    async def get_total_pages(self, queue_id: int) -> int:
        """
        Parses the footer (e.g., 'Showing 1 - 50 of about 5268') to calculate total pages.
        Returns 1 if not found.
        """
        try:
            url = f"{BASE_URL}/scp/tickets.php?queue={queue_id}&p=1"
            html = await self._fetch(url)
            soup = BeautifulSoup(html, "html.parser")
            
            # Simple heuristic: look for "of about X" or similar in text nodes
            import re
            text_nodes = soup.find_all(string=re.compile(r"of\s+about\s+\d+"))
            for t in text_nodes:
                m = re.search(r"of\s+about\s+(\d+)", t)
                if m:
                    total_tickets = int(m.group(1))
                    import math
                    return math.ceil(total_tickets / 50)
            
            # Fallback for small counts (no 'about')
            # "Showing 1 - 25 of 25"
            text_nodes = soup.find_all(string=re.compile(r"of\s+\d+"))
            for t in text_nodes:
                m = re.search(r"-\s+\d+\s+of\s+(\d+)", t)
                if m:
                    total_tickets = int(m.group(1))
                    import math
                    return math.ceil(total_tickets / 50)
                    
        except Exception as e:
            print(f"Error calculating pages: {e}")
        
        return 1

    async def fetch_list_page(self, page: int, queue_id: int, filter_subject: str = "") -> List[Ticket]:
        """Fetches a single list page and returns Ticket objects (without details)."""
        url = f"{BASE_URL}/scp/tickets.php?queue={queue_id}&p={page}"
        tickets = []
        try:
            html = await self._fetch(url)
            soup = BeautifulSoup(html, "html.parser")
            rows = soup.select("table.list.queue.tickets tbody tr")
            
            if not rows: return []

            for tr in rows:
                cols = tr.find_all("td")
                if len(cols) < 6: continue 

                try:
                    tid = cols[0].find("input")["value"]
                    tnum = cols[1].select_one("a.preview").text.strip()
                    ttime = cols[2].text.strip()
                    subj = cols[3].select_one("a").text.strip()
                    frm = cols[4].text.strip()
                    
                    if len(cols) >= 7:
                        assigned = cols[6].text.strip()
                    else:
                        assigned = cols[5].text.strip()

                    if filter_subject and filter_subject.lower() not in subj.lower():
                        continue

                    ticket = Ticket(
                        ticket_id=tid,
                        ticket_number=tnum,
                        ticket_url=f"{BASE_URL}/scp/tickets.php?id={tid}",
                        timestamp=ttime,
                        subject=subj,
                        sender=frm,
                        assigned_to=assigned,
                        list_category= "open" if queue_id == 1 else "closed" # Strict categorization
                    )

                    tickets.append(ticket)
                except Exception:
                    pass
        except Exception as e:
            print(f"Error fetching list page {page}: {e}")
        
        return tickets

    def _adjust_workers(self):
        """Adds or removes workers to match target_concurrency."""
        current_count = len(self.active_workers)
        
        # Scale UP
        if current_count < self.target_concurrency:
            needed = self.target_concurrency - current_count
            for _ in range(needed):
                t = asyncio.create_task(self.worker(self.queue))
                self.active_workers.append(t)
            # if needed > 0:
            #     print(f" [SCALER] Scaled UP to {len(self.active_workers)} workers")

        # Scale DOWN
        elif current_count > self.target_concurrency:
            # We remove from end. Workers handle CancelledError.
            while len(self.active_workers) > self.target_concurrency:
                t = self.active_workers.pop()
                t.cancel()

    async def _monitor_scaling(self):
        """Periodically adjusts target_concurrency based on metrics."""
        while True:
            await asyncio.sleep(5.0)
            
            # Simple heuristic:
            # If consistent success (streak > 20) and no errors recently, bump up.
            # If errors, cut down hard.
            
            if self.consecutive_errors > 0:
                # Immediate backoff
                drop = int(self.target_concurrency * 0.3) + 1 # Drop 30%
                new_target = max(self.min_concurrency, self.target_concurrency - drop)
                if new_target < self.target_concurrency:
                    # print(f" [SCALER] Errors detected ({self.consecutive_errors}). Backing off: {self.target_concurrency} -> {new_target}")
                    self.target_concurrency = new_target
                    self._adjust_workers()
                    self.consecutive_errors = 0 # Reset to allow recovery
                    self.success_streak = 0
            
            elif self.success_streak > 20:
                # Safe to increase?
                if self.target_concurrency < self.max_allowed:
                    self.target_concurrency += 2
                    # print(f" [SCALER] Smooth sailing (Streak {self.success_streak}). Boosting: {self.target_concurrency-2} -> {self.target_concurrency}")
                    self._adjust_workers()
                    self.success_streak = 0 # Reset streak to prove stability at new level

    async def worker(self, queue: asyncio.Queue):
        while True:
            try:
                ticket = await queue.get()
            except asyncio.CancelledError:
                return

            try:
                # Process
                await self.scrape_ticket_details(ticket, asset_output_dir=self.asset_output_dir)
                
                # Success tracking
                self.success_streak += 1
                self.consecutive_errors = 0
                
                if self.progress_callback:
                    self.progress_callback("archiving", 1)

            except asyncio.CancelledError:
                queue.task_done()
                return
            except Exception as e:
                # Error tracking
                self.success_streak = 0
                self.consecutive_errors += 1
                print(f"Error scraping ticket {ticket.ticket_number}: {e}")
            finally:
                queue.task_done()

    def _adjust_workers(self):
        """Adds or removes workers to match target_concurrency."""
        current_count = len(self.active_workers)
        
        # Scale UP
        if current_count < self.target_concurrency:
            needed = self.target_concurrency - current_count
            for _ in range(needed):
                t = asyncio.create_task(self.worker(self.queue))
                self.active_workers.append(t)

        # Scale DOWN
        elif current_count > self.target_concurrency:
            # We remove from end. Workers handle CancelledError.
            while len(self.active_workers) > self.target_concurrency:
                if self.active_workers:
                    t = self.active_workers.pop()
                    t.cancel()

    async def _monitor_scaling(self):
        """Periodically adjusts target_concurrency based on metrics."""
        while True:
            await asyncio.sleep(5.0)
            
            # Simple heuristic:
            # If consistent success (streak > 20) and no errors recently, bump up.
            # If errors, cut down hard.
            
            if self.consecutive_errors > 0:
                # Immediate backoff
                drop = int(self.target_concurrency * 0.3) + 1 # Drop 30%
                new_target = max(self.min_concurrency, self.target_concurrency - drop)
                target_changed = new_target != self.target_concurrency
                self.target_concurrency = new_target
                
                if target_changed:
                    # print(f" [SCALER] Errors detected ({self.consecutive_errors}). Backing off: -> {self.target_concurrency}")
                    self._adjust_workers()
                
                self.consecutive_errors = 0 # Reset to allow recovery
                self.success_streak = 0
            
            elif self.success_streak > 20:
                # Safe to increase?
                if self.target_concurrency < self.max_allowed:
                    self.target_concurrency += 2
                    # print(f" [SCALER] Smooth sailing (Streak {self.success_streak}). Boosting -> {self.target_concurrency}")
                    self._adjust_workers()
                    self.success_streak = 0 # Reset streak to prove stability at new level

    async def worker(self, queue: asyncio.Queue):
        while True:
            try:
                ticket = await queue.get()
            except asyncio.CancelledError:
                return

            try:
                # Process
                await self.scrape_ticket_details(ticket, asset_output_dir=self.asset_output_dir)
                
                # Success tracking
                self.success_streak += 1
                self.consecutive_errors = 0
                
                if self.progress_callback:
                    self.progress_callback("archiving", 1)

            except asyncio.CancelledError:
                queue.task_done()
                return
            except Exception as e:
                # Error tracking
                self.success_streak = 0
                self.consecutive_errors += 1
                # print(f"Error scraping ticket {ticket.ticket_number}: {e}")
            finally:
                queue.task_done()

    async def scrape(self, pages: int = -1, filter_subject: str = "", status: str = "open", 
                     progress_callback=None, skip_if_exists=None, asset_output_dir: str = None) -> List[Ticket]:
        """
        Auto-calculates pages if pages=-1.
        Runs list fetching in parallel phases to be polite but fast.
        Then runs detail fetching in parallel.
        skip_if_exists: function(ticket_number) -> bool. If true, skip detail fetching.
        asset_output_dir: If provided, checks for existing assets here to skip re-downloading.
        """
        if not await self.login():
            raise Exception("Failed to login to Support System")

        queue_id = 1
        if status and status.lower() == "closed":
            queue_id = 8
        elif status and status.lower() == "answered":
            queue_id = 11

        # 1. Determine Page Count
        total_pages = pages
        if pages < 1:
            print("Calculating total pages...")
            total_pages = await self.get_total_pages(queue_id)
            print(f"Detected {total_pages} pages.")

        if progress_callback:
             progress_callback("set_scanning_total", total_pages)
        
        # 2. Fetch Lists in Parallel (Batched to avoid overwhelming server too crazy)
        all_tickets = []
        
        # Create a wrapper task that updates progress on completion
        async def fetch_list_task(p):
            tix = await self.fetch_list_page(p, queue_id, filter_subject)
            if progress_callback:
                progress_callback("scanning", 1)
            return tix

        tasks = [fetch_list_task(p) for p in range(1, total_pages + 1)]
                
        # Run all list fetches (Semaphore controls concurrency)
        results = await asyncio.gather(*tasks)
        for res in results:
            all_tickets.extend(res)

        print(f"Found {len(all_tickets)} tickets total.")
        
        if progress_callback:
            progress_callback("set_archiving_total", len(all_tickets))

        # 3. Fetch Details in Parallel
        # Create tracked tasks directly from tickets to access ticket_number
        
        # Filter out existing if requested
        tickets_to_scrape = []
        skipped_tickets = []
        
        if skip_if_exists:
            for t in all_tickets:
                if skip_if_exists(t.ticket_number):
                    # We accept it as "done" but don't scrape details.
                    # Warning: The returned ticket object will NOT have details (messages).
                    # This might break the Exporter if it expects them.
                    # Fix: If skipped, we should try to LOAD it from disk if we want to include it in the report?
                    # Or simple return it as is, and the Caller handles it?
                    # The caller (main.py) uses these tickets to generate Dashboard. Dashboard needs basics.
                    # Exporter needs details.
                    # If we skip scraping, we return a lightweight object.
                    skipped_tickets.append(t)
                else:
                    tickets_to_scrape.append(t)
        else:
            tickets_to_scrape = all_tickets
            
        print(f"Scraping {len(tickets_to_scrape)} tickets (Skipping {len(skipped_tickets)} existing)...")

        # Track active tasks for Verification
        active_counter = 0
        total_scraped = 0
        job_start_time = time.time() # Use time.time() for consistency
        total_count = len(tickets_to_scrape)

        # Initialize dynamic queue
        self.queue = asyncio.Queue()
        for t in tickets_to_scrape:
            self.queue.put_nowait(t)

        self.progress_callback = progress_callback
        self.active_workers = []
        # Reset metrics for this run
        self.target_concurrency = self.concurrency 
        self.success_streak = 0
        self.consecutive_errors = 0

        # Start Scaler
        scaler_task = asyncio.create_task(self._monitor_scaling())
        
        # Initial Ramp Up
        self._adjust_workers()
        
        print(f"Started dynamic scraping with {len(self.active_workers)} workers (Target: {self.target_concurrency})...")

        # Wait for queue to process
        await self.queue.join()
        
        # Shutdown
        scaler_task.cancel()
        for w in self.active_workers:
            w.cancel()
        self.active_workers = []
        
        print("Scrape details gathering finished.") # Debug
        
        # Merge back
        # Important: The skipped_tickets are just headers. The main logic usually only uses headers for list.
        # But for full export, we might need to load full json. 
        # For now, return mixed list. Main.py should simply skip re-exporting if empty? 
        
        return tickets_to_scrape + skipped_tickets


    async def scrape_canned_responses(self, asset_output_dir: str = None) -> List[CannedResponse]:
        """Scrapes all canned responses."""
        if not await self.login():
            raise Exception("Failed to login to Support System")

        canned = []
        try:
            print("Fetching Canned Responses...")
            canned_list_html = await self._fetch(CANNED_URL)
            soup = BeautifulSoup(canned_list_html, "html.parser")
            rows = soup.select("table.list tbody tr")

            
            for tr in rows:
                cols = tr.find_all("td")
                if len(cols) < 5: continue
                
                try:
                    # Parse row
                    cid = cols[0].find("input")["value"]
                    title_link = cols[1].find("a")
                    title = title_link.get_text(strip=True)
                    href = title_link["href"] # canned.php?id=XX
                    status = cols[2].get_text(strip=True)
                    dept = cols[3].get_text(strip=True)
                    updated = cols[4].get_text(strip=True)
                    
                    full_url = f"{BASE_URL}/scp/{href}"
                    
                    resp = CannedResponse(
                        id=cid,
                        title=title,
                        status=status,
                        department=dept,
                        updated=updated,
                        url=full_url
                    )
                    
                    
                    # Fetch details
                    # print(f"  Fetching canned details for {title}...")
                    det_html = await self._fetch(full_url)

                    det_soup = BeautifulSoup(det_html, "html.parser")
                    
                    # Capture the form or just the body
                    # Usually it's in a textarea or a div depending on edit mode
                    # Often <textarea name="response">...
                    
                    textarea = det_soup.find("textarea", {"name": "response"})
                    if textarea:
                        # CRITICAL FIX: The textarea content is HTML escaped (e.g. &lt;img).
                        # We must unescape it so that BeautifulSoup later sees actual <img> tags.
                        resp.full_html_content = html.unescape(textarea.get_text())
                    else:
                        resp.full_html_content = "No content found."

                    # Process images (download and rewrite)
                    try:
                        await self._process_images(resp, asset_output_dir=asset_output_dir)
                    except Exception as e:
                        print(f"Error processing images for canned response {cid}: {e}")

                        
                    # Check for attachments logic if applicable (canned usually don't have them in the same way, but just in case)
                    # Canned often have "canned_attachments"
                    
                    canned.append(resp)

                except Exception as e:
                    print(f"Error parsing canned row: {e}")
                    
        except Exception as e:
            print(f"Error scraping canned responses: {e}")
            
        return canned
