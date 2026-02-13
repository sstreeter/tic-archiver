import asyncio
import click
import os
from dotenv import load_dotenv
from .scraper import AsyncScraper
from .exporter import Exporter
from .archiver import Archiver
from .config import Config
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeRemainingColumn
from concurrent.futures import ProcessPoolExecutor
import functools
import logging

# Silence noisy libraries
logging.getLogger("xhtml2pdf").setLevel(logging.CRITICAL)
logging.getLogger("reportlab").setLevel(logging.CRITICAL)

# Helper for multiprocessing (must be top-level)

def archive_worker(ticket, output_dir, skip_pdf=False):
    try:
        archiver = Archiver(output_dir)
        # Setup not needed per ticket if dirs exist, but safe to call
        # archiver.setup() # Avoid race conditions on mkdir, do in main
        # But we need archiver instance
        archiver.archive_ticket(ticket, skip_pdf=skip_pdf)
        return True
    except Exception as e:
        return f"Error archiving {ticket.ticket_number}: {e}"




console = Console()


# Load environment variables
load_dotenv()

@click.group()
def cli():
    """TIC Scraper CLI tool."""
    pass

@cli.command()
@click.option("--pages", default=1, help="Number of pages to scrape.")
@click.option("--filter", "subject_filter", default="", help="Filter tickets by subject.")
@click.option("--user", envvar="USERNAME", help="Username for login.")
@click.option("--password", envvar="PASSWORD", help="Password for login.")
@click.option("--output", default=".", help="Output directory for exported files.")
@click.option("--concurrency", default=30, help="Max concurrent requests.")
@click.option("--status", default="open", type=click.Choice(['open', 'closed', 'answered', 'overdue'], case_sensitive=False), help="Ticket status (open, closed, etc.).")
def scrape(pages, subject_filter, user, password, output, concurrency, status):
    """Scrape tickets and export data."""
    if not user or not password:
        click.echo("Error: Credentials not provided. Set USERNAME/PASSWORD env vars or use options.")
        return

    # Create output directory if it doesn't exist
    if not os.path.exists(output):
        os.makedirs(output)

    # Load config
    config = Config.load()

    # Run scraper
    scraper = AsyncScraper(user, password, max_concurrency=concurrency)
    
    async def run():
        try:
            console.print(f"[bold green]Starting scrape[/bold green]: Pages={pages}, Filter='{subject_filter}', Status='{status}'")
            
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                TimeRemainingColumn(),
                console=console
            ) as progress:
                scan_task = progress.add_task("[cyan]Scanning tickets...", total=None)
                
                def update_progress(action, count=1):
                    if action == "scanning":
                        progress.update(scan_task, advance=count, total=None) # We don't know total easily in scanner yet for list fetching
                    elif action == "archiving":
                        # We won't use this in simple scrape command much
                        pass

                async with scraper:
                    tickets = await scraper.scrape(pages=pages, filter_subject=subject_filter, status=status, progress_callback=update_progress)
            
            console.print(f"[bold green]Success![/bold green] Scraped {len(tickets)} tickets.")
            
            # Export
            with console.status("[bold green]Exporting files...[/bold green]"):
                exporter = Exporter(output)
                exporter.export_csv(tickets)
                exporter.export_xlsx(tickets)
                exporter.export_docx(tickets)
                exporter.export_html(tickets)
                exporter.export_pdf(tickets, config)
            
        except Exception as e:
            console.print(f"[bold red]Error:[/bold red] {e}")

    asyncio.run(run())

@cli.command()
@click.option("--pages", default=1, help="Number of pages to scrape.")
@click.option("--user", envvar="USERNAME", help="Username for login.")
@click.option("--password", envvar="PASSWORD", help="Password for login.")
@click.option("--output", default="archive_output", help="Output directory for archive.")
@click.option("--concurrency", default=30, help="Max concurrent requests (Scraping).")
@click.option("--pdf-workers", default=None, type=int, help="Max parallel workers for PDF generation. Defaults to CPU count.")
@click.option("--status", default="open", type=click.Choice(['open', 'closed', 'canned'], case_sensitive=False), help="Ticket status (open, closed, canned).")
@click.option("--skip-pdf", is_flag=True, default=True, help="Skip PDF generation for faster archival.")
@click.option("--force", is_flag=True, default=False, help="Force refresh of all tickets (ignore existing archive).")
def archive(pages, user, password, output, concurrency, pdf_workers, status, skip_pdf, force):
    """Full fidelity archival of tickets. PDFs disabled by default."""

    # Settings
    Config.USERNAME = user
    Config.PASSWORD = password
    
    # Determine workers
    if pdf_workers is None:
        pdf_workers = os.cpu_count() or 4
    
    # Initialize
    scraper = AsyncScraper(user, password, max_concurrency=concurrency) # Changed back to AsyncScraper to match import
    archiver = Archiver(output)

    async def run():
        try:
            console.print(f"[bold cyan]TIC Archiver[/bold cyan]")
            console.print(f"Settings: Pages={pages}, Output={output}, Status='{status}', PDF Workers={pdf_workers}")


            
            tickets = []
            canned_responses = []
            
            
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                TimeRemainingColumn(),
                console=console
            ) as progress:
                
                scan_task = progress.add_task("[green]Scanning pages...", total=pages if pages > 0 else None)
                archive_task = progress.add_task(f"[cyan]Fetching tickets ({concurrency} workers)...", total=None) 
                
                # Callback to handle updates from scraper
                def scrape_callback(action, count=1):
                    if action == "scanning":
                        progress.update(scan_task, advance=count)
                    elif action == "set_scanning_total":
                         progress.update(scan_task, total=count)
                    elif action == "set_archiving_total":
                         progress.update(archive_task, total=count)
                    elif action == "archiving":
                        progress.update(archive_task, advance=count)


                async with scraper:
                    # 1. Scrape Tickets (skip if only doing canned)
                    if status != 'canned':
                        # To implement incremental logic effectively with pagination, we still need to scan the list pages 
                        # to know what tickets exist. 
                        # So we let scraper scan lists. BUT we filter which ones we fetch details for.
                        
                        # We need to inject the incremental filter into the scraper OR handle it here by passing a list of IDs to ignore?
                        # Scraper.scrape() does everything. 
                        # Let's modify Scraper.scrape to accept a "ignore_existing_callback" or similar, 
                        # OR better: The user wants optimization. If we scan list and see Ticket 123, check if output/tickets/123/metadata.json exists.
                        
                        def check_exists(t_num):
                            if force: return False
                            return os.path.exists(os.path.join(output, "tickets", t_num, "metadata.json"))

                        tickets = await scraper.scrape(
                            pages=pages, 
                            status=status, 
                            progress_callback=scrape_callback,
                            skip_if_exists=check_exists,
                            asset_output_dir=output 
                        )

                    
                    # 2. Scrape Canned Responses
                    # Only scrape canned if status is 'canned' (exclusive) OR if we want to include them in a general run?
                    # User requested separation. So let's make it strict.
                    # If status == 'canned', we did it above (and skipped tickets).
                    # If status != 'canned', we currently do it anyway.
                    # CHANGE: ONLY do it if status == 'canned'. 
                    # Wait, if user runs 'archive' (default status=open), they might expect everything?
                    # User said: "I need commands to run open, closed and canned seperately"
                    
                    if status == 'canned':
                        pass # Already handled or we moved logic? 
                        # Wait, logic above was:
                        # if status != 'canned': do tickets.
                        # then do canned.
                        
                        # We should change it to:
                        # if status == 'open': do open tickets
                        # if status == 'closed': do closed tickets
                        # if status == 'canned': do canned
                        # But wait, canned logic below was unconditional.
                        pass
                    
                    # New Logic:
                    if status == 'canned':
                         canned_task = progress.add_task("[magenta]Fetching canned responses...", total=None)
                         if not force and os.path.exists(os.path.join(output, "canned", "canned_responses.html")):
                              pass
                         canned_responses = await scraper.scrape_canned_responses(asset_output_dir=output)
                         progress.update(canned_task, completed=100)
            
            console.print(f"[bold green]Scraped {len(tickets)} tickets and {len(canned_responses)} canned responses.[/bold green]")
            
            # Additional step: Download attachments
            console.print("[bold yellow]Downloading attachments...[/bold yellow]")
            
            async with scraper:
                download_tasks = []
                total_atts = sum(len(msg.attachments) for t in tickets for msg in t.messages)
                
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                    TimeRemainingColumn(),
                    console=console
                ) as dl_progress:
                    dl_task = dl_progress.add_task("[blue]Downloading...", total=total_atts)
                    
                    for t in tickets:
                        for msg in t.messages:
                            for att in msg.attachments:
                                async def download_and_save(att, ticket_id):
                                    content = await scraper._download_file(att.url)
                                    if content:
                                        safe_name = os.path.basename(att.filename)
                                        rel_path = f"tickets/{ticket_id}/attachments/{safe_name}"
                                        abs_path = os.path.join(output, "tickets", ticket_id, "attachments", safe_name)
                                        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                                        with open(abs_path, "wb") as f:
                                            f.write(content)
                                        att.local_path = rel_path
                                    dl_progress.update(dl_task, advance=1)
                                
                                download_tasks.append(download_and_save(att, t.ticket_number))
                    
                    if download_tasks:
                        await asyncio.gather(*download_tasks)

            # Generate static files
            console.print("[bold purple]Generating static site & PDFs (Parallel)...[/bold purple]")
            
            # Setup directories first
            archiver.setup()
            
            # Use ProcessPool for CPU-bound PDF generation
            
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                TimeRemainingColumn(),
                console=console
            ) as pdf_progress:
                 total_tasks = len(tickets) + len(canned_responses) if not skip_pdf else 0
                 # If skipping PDF, we still do standard archival? 
                 # Wait, archive_ticket creates HTML AND PDF. 
                 # We should modify worker to respect skip_pdf or just run it and let archiver handle?
                 # Archiver doesn't know about skip_pdf.
                 # Let's pass skip_pdf to worker.
                 
                 pdf_task = pdf_progress.add_task(f"[purple]Archiving ({pdf_workers} CPU workers)...", total=len(tickets) + len(canned_responses))
                 
                 
                 # 1. Archive Tickets (Parallel)
                 
                 # Only archive tickets that are fully scraped (have details).
                 # Skipped tickets (duplicates) are not fully scraped, so we skip re-archiving them to avoid overwriting with empty data.
                 tickets_to_archive = [t for t in tickets if t.is_fully_scraped]
                 skipped_count = len(tickets) - len(tickets_to_archive)
                 
                 if skipped_count > 0:
                     console.print(f"[yellow]Skipping archival for {skipped_count} already existing tickets (incremental).[/yellow]")

                 # Adjust workers based on user input
                 with ProcessPoolExecutor(max_workers=pdf_workers) as executor:
                     # Create partial or just lambda
                     futures = [executor.submit(archive_worker, t, output, skip_pdf) for t in tickets_to_archive]

                     
                     from concurrent.futures import as_completed
                     
                     for future in as_completed(futures):
                         res = future.result()
                         if res is not True:
                             console.print(f"[red]{res}[/red]")
                         pdf_progress.update(pdf_task, advance=1)
                 
                 # Manually advance progress for skipped items so bar completes
                 if skipped_count > 0:
                     pdf_progress.update(pdf_task, advance=skipped_count)

                 # 2. Archive Canned Responses
                 for cr in canned_responses:
                     archiver.archive_canned_response(cr)
                     # if not skip_pdf: ? Canned responses don't have PDF generation in previous code?
                     # Let's check archiver.archive_canned_response. It generates HTML. 
                     # I think we can generate PDF for canned too later? 
                     # For now just HTML.
                     pdf_progress.update(pdf_task, advance=1)
                
                 # 3. Dashboard
                 open_tickets = [t for t in tickets] if status.lower() == 'open' else []
                 closed_tickets = [t for t in tickets] if status.lower() == 'closed' else []
                 archiver.generate_dashboard(open_tickets, closed_tickets, canned_responses)
            
            console.print(f"[bold green]Archive complete![/bold green] Open [link=file://{os.path.abspath(output)}/index.html]{output}/index.html[/link]")


        except Exception as e:
            console.print(f"[bold red]Error during archival:[/bold red] {e}")
            import traceback
            traceback.print_exc()

    asyncio.run(run())


@cli.command()
@click.argument("key", required=False)
@click.argument("value", required=False)
def config(key, value):
    """View or update configuration."""
    cfg = Config.load()
    if key and value:
        if key == "pdf.group_by":
            cfg.pdf.group_by = value
            cfg.save()
            click.echo(f"Updated pdf.group_by to {value}")
        elif key == "pdf.custom_field":
            cfg.pdf.custom_field = value
            cfg.save()
            click.echo(f"Updated pdf.custom_field to {value}")
        else:
            click.echo(f"Unknown config key: {key}")
    else:
        click.echo(f"Current Config: {cfg}")

@click.command()
@click.option("--output", default="archive_output", help="Directory to archive.")
@click.option("--dest", default="snapshots", help="Destination directory for snapshots.")
def snapshot(output, dest):
    """Create a compressed, dated snapshot of the archive."""
    import zipfile
    from datetime import datetime
    
    if not os.path.exists(output):
        console.print(f"[bold red]Error:[/bold red] Output directory '{output}' does not exist.")
        return

    os.makedirs(dest, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    zip_filename = os.path.join(dest, f"tic_archive_{timestamp}.zip")
    
    console.print(f"[bold green]Creating snapshot...[/bold green]")
    console.print(f"Source: [cyan]{output}[/cyan]")
    console.print(f"Destination: [cyan]{zip_filename}[/cyan]")
    
    # 1. Count files for progress
    file_count = 0
    total_size = 0
    files_to_zip = []
    
    with console.status("[bold yellow]Scanning files...[/bold yellow]"):
        for root, dirs, files in os.walk(output):
            for file in files:
                file_path = os.path.join(root, file)
                # Ensure the archive root is clean (e.g., archive_output/index.html)
                # Calculate relative path from the PARENT of output directory
                parent_dir = os.path.dirname(output)
                if not parent_dir:
                    parent_dir = "."
                arcname = os.path.relpath(file_path, parent_dir)
                
                files_to_zip.append((file_path, arcname))
                file_count += 1
                total_size += os.path.getsize(file_path)
    
    console.print(f"Found {file_count} files ({total_size / 1024 / 1024:.2f} MB)")

    try:
        with zipfile.ZipFile(zip_filename, 'w', zipfile.ZIP_DEFLATED) as zipf:
             with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                TimeRemainingColumn(),
                console=console
            ) as progress:
                # We can track by file count or bytes. File count is easier for zip.
                task = progress.add_task("[green]Zipping...", total=file_count)
                
                for file_path, arcname in files_to_zip:
                    zipf.write(file_path, arcname)
                    progress.update(task, advance=1)
                    
        console.print(f"[bold green]Snapshot created successfully![/bold green]")
        
    except Exception as e:
        console.print(f"[bold red]Snapshot failed:[/bold red] {e}")

@cli.command()
@click.option("--pages", default=-1, help="Number of pages to scrape (default all).")
@click.option("--concurrency", default=30, help="Max concurrent requests.")
@click.option("--force", is_flag=True, default=False, help="Force refresh of all data.")
@click.option("--user", envvar="USERNAME", help="Username for login.")
@click.option("--password", envvar="PASSWORD", help="Password for login.")
@click.option("--output", default="archive_output", help="Output directory.")
@click.pass_context
def update(ctx, pages, concurrency, force, user, password, output):
    """Run a complete update (Open, Closed, and Canned)."""
    
    # We can invoke the archive command programmatically using click's context
    # But invoking internal functions might be cleaner if we refactored, 
    # but invoking the click command is easiest to keep cli logic.
    
    console.print(f"[bold magenta]Starting {'FULL' if force else 'INCREMENTAL'} Update of Everything...[/bold magenta]")
    
    # 1. Open Tickets
    console.print("\n[bold cyan]1/3: Updating Open Tickets...[/bold cyan]")
    ctx.invoke(archive, pages=pages, concurrency=concurrency, status='open', force=force, user=user, password=password, output=output, skip_pdf=True, pdf_workers=None)
    
    # 2. Closed Tickets
    console.print("\n[bold cyan]2/3: Updating Closed Tickets...[/bold cyan]")
    ctx.invoke(archive, pages=pages, concurrency=concurrency, status='closed', force=force, user=user, password=password, output=output, skip_pdf=True, pdf_workers=None)
    
    # 3. Canned Responses
    console.print("\n[bold cyan]3/3: Updating Canned Responses...[/bold cyan]")
    ctx.invoke(archive, pages=pages, concurrency=concurrency, status='canned', force=force, user=user, password=password, output=output, skip_pdf=True, pdf_workers=None)
    
    console.print("\n[bold green]ALL UPDATES COMPLETE![/bold green]")

if __name__ == "__main__":
    cli()
