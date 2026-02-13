import aiohttp
import asyncio
from bs4 import BeautifulSoup
from typing import List, Optional, Tuple
import os
import ssl
import time
import html
from .models import Ticket, TicketMessage, Attachment, CannedResponse
from .config import TIC_BASE_URL


from .utils import JUSTIFICATION_PATTERNS, COMPUTER_PATTERNS, clean_text




BASE_URL = TIC_BASE_URL
LOGIN_URL = BASE_URL + "/scp/login.php"
LIST_URL = BASE_URL + "/scp/tickets.php?p="
CANNED_URL = BASE_URL + "/scp/canned.php"


class AsyncScraper:
    def __init__(self, username: str, password: str, max_concurrency: int = 10):
        self.username = username
        self.password = password
        self.sem = asyncio.Semaphore(max_concurrency)
        self.login_lock = asyncio.Lock() # Prevent login storms
        self.session: Optional[aiohttp.ClientSession] = None


    async def __aenter__(self):
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(timeout=timeout)
        return self


    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def _fetch_image_data(self, url: str, referer: str = "") -> Tuple[Optional[bytes], str]:
        """Fetch image data and guess extension from Content-Type."""
        for attempt in range(2):
            try:
                headers = {}
                if referer: headers["Referer"] = referer
                if attempt > 0:
                    print(f" [RETRY {attempt+1}/2] Fetching {url} (Referer: {referer})...")
                
                async with self.sem:
                    async with self.session.get(url, headers=headers) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            ctype = resp.headers.get("Content-Type", "").split(";")[0].strip()
                            
                            # Reject HTML masquerading as image
                            if "text/html" in ctype:
                                if attempt == 0:
                                    # Session likely expired
                                    # print(f" [RETRY] Session expired for image {url}. Re-logging in...")
                                    await self.login()
                                    continue
                                return None, ".png"

                            import mimetypes
                            ext = mimetypes.guess_extension(ctype)
                            if not ext:
                                # Fallback based on URL
                                ext = os.path.splitext(url.split("?")[0])[1]
                                if not ext or len(ext) > 5: ext = ".png"
                            # Correction for some common types if guess_extension is weird
                            if ctype == 'image/jpeg' and ext == '.jpe': ext = '.jpg'
                            return data, ext
                        
                        if resp.status == 403 or resp.status == 401:
                             if attempt == 0:
                                await self.login()
                                continue
                        
                        print(f"Failed to download img {url}: Status {resp.status}")
                        return None, ".png"
            except Exception as e:
                print(f"Error downloading img {url}: {e}")
        return None, ".png"




    async def _process_images(self, obj) -> None:
        """
        Parses full_html_content, finds <img> tags, downloads them to obj.assets,
        and rewrites src to relative paths. Works for Ticket and CannedResponse.
        """
        if not obj.full_html_content:
            return

        try:
            soup = BeautifulSoup(obj.full_html_content, "html.parser")
            imgs = soup.find_all("img")
            if not imgs:
                return

            modified = False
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
                
                # Generate unique secure filename
                import hashlib
                ext = os.path.splitext(src.split("?")[0])[1]
                if not ext or len(ext) > 5: ext = ".png" # Default fallback
                
                # Hash the URL to dedup (use original URL so we don't redownload same img)
                hash_name = hashlib.md5(img_url.encode()).hexdigest()
                
                # Download with extension detection (pass referer if possible)
                # Infer referer from object type
                referer = ""
                if isinstance(obj, Ticket):
                    referer = obj.ticket_url
                elif isinstance(obj, CannedResponse):
                    # Canned responses list is at /scp/canned.php
                    referer = BASE_URL + "/scp/canned.php"
                
                data, ext = await self._fetch_image_data(img_url, referer=referer)


                
                if data:
                    filename = f"{hash_name}{ext}"
                    
                    # check if already in assets
                    if not any(a['filename'] == filename for a in obj.assets):
                        obj.assets.append({'filename': filename, 'data': data})
                        if "file.php" in img_url:
                            print(f" [IMG OK] {filename} (from {img_url})")
                        # else: 
                        #     print(f" [IMG OK] {filename}")

                    
                    # Rewrite src
                    # The archiver will save assets to tickets/{id}/assets/

                    # So relative path depends on where the HTML is.
                    # Index is in tickets/{id}/index.html
                    # Assets in tickets/{id}/assets/
                    img['src'] = f"assets/{filename}"
                    modified = True

            
            if modified:
                obj.full_html_content = str(soup)
                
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
        async with self.sem:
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
                    
                async with self.sem:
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




    async def scrape_ticket_details(self, ticket: Ticket):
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
                body = body_elem.get_text("\n", strip=True) if body_elem else ""
                
                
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
                await asyncio.wait_for(self._process_images(ticket), timeout=60.0)
            except asyncio.TimeoutError:
                # print(f"Timeout processing images for {ticket.ticket_number}")
                pass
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

    async def scrape(self, pages: int = -1, filter_subject: str = "", status: str = "open", 
                     progress_callback=None, skip_if_exists=None) -> List[Ticket]:
        """
        Auto-calculates pages if pages=-1.
        Runs list fetching in parallel phases to be polite but fast.
        Then runs detail fetching in parallel.
        skip_if_exists: function(ticket_number) -> bool. If true, skip detail fetching.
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

        async def tracked_task(coro, t_num):
            nonlocal active_counter, total_scraped
            active_counter += 1
            import time
            start_t = time.time()
            # print(f"[DEBUG] START {t_num} | Active: {active_counter}")
            
            try:
                await coro
            finally:
                elapsed = time.time() - start_t
                total_scraped += 1
                
                if total_scraped % 5 == 0:
                     # Calculate speed and ETA
                     # Calculate speed and ETA
                     total_elapsed = time.time() - job_start_time
                     avg_speed = total_scraped / total_elapsed if total_elapsed > 0 else 0 # tickets/sec
                     remaining = total_count - total_scraped
                     eta_sec = remaining / avg_speed if avg_speed > 0 else 0
                     
                     elapsed_str = f"{int(total_elapsed // 60)}m {int(total_elapsed % 60)}s"
                     eta_str = f"{int(eta_sec // 60)}m {int(eta_sec % 60)}s"
                     
                     print(f" [DEBUG] Finished {t_num} ({elapsed:.2f}s) | Workers: {active_counter} | Done: {total_scraped}/{total_count} | Elapsed: {elapsed_str} | ETA: {eta_str}")
                
                active_counter -= 1
                if progress_callback:
                    # Send active count to UI if supported, otherwise just current logic
                    progress_callback("archiving", 1)

        tracked_tasks = [tracked_task(self.scrape_ticket_details(t), t.ticket_number) for t in tickets_to_scrape]


        await asyncio.gather(*tracked_tasks)
        
        print("Scrape details gathering finished.") # Debug
        
        # Merge back
        # Important: The skipped_tickets are just headers. The main logic usually only uses headers for list.
        # But for full export, we might need to load full json. 
        # For now, return mixed list. Main.py should simply skip re-exporting if empty? 
        
        return tickets_to_scrape + skipped_tickets


    async def scrape_canned_responses(self) -> List[CannedResponse]:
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
                        await self._process_images(resp)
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
