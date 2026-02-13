# TIC Archiver

A robust, high-fidelity archival tool for the TIC Ticket System. This tool scrapes tickets, attachments, and canned responses, preserving them in a static HTML archive that can be viewed offline.

## Features
- **Incremental Archiving**: Only downloads new or updated tickets to save time.
- **Split View UI**: Browsable interface with a list sidebar and reading pane.
- **Full Fidelity**: Preserves formatting, inline images, and attachments.
- **Dynamic Scaling**: Auto-adjusts concurrency (30-60 workers) based on server health.
- **Interactive Menu**: dedicated `tic_menu.py` for easy operation.
- **PDF Export**: Generates PDF backups of every ticket.
- **Snapshots**: Easy creation of timestamped zip archives.

## Compatibility
This tool has been developed and strictly tested on **macOS Tahoe 26.0.1 (Apple Silicon)**.

While the core logic is written in standard **Python 3**, users on Windows or Linux may experience minor differences, particularly with:
-   File path separators (handled by `os.path` but worth noting).
-   PDF generation dependencies (specific binary requirements for `xhtml2pdf` or `reportlab`).
-   Terminal colors/formatting.

## Setup

### 1. Install Dependencies
Ensure you have Python 3.8+ installed.
```bash
pip install -r requirements.txt
```

### 2. Configuration
Run the setup wizard to configure your account:
```bash
python setup_tic.py
```
This will prompt you for your:
-   **SupportSystem URL** (e.g., `https://yourcompany.supportsystem.com`)
-   **Username/Email**
-   **Password**

It will save these to a `.env` file for you.

## Quick Start
    
The easiest way to run the tool is with the interactive menu:
```bash
python3 tic_menu.py
```
This will give you options to:
1.  **Update Archive** (Standard incremental update)
2.  **Force Repair** (Re-download everything to fix issues)
3.  **Create Snapshot** (Zip backup)
4.  **Open Dashboard** (View in browser)

## Advanced Usage

### 1. Unified Update (Recommended)
This command intelligently updates Open tickets, Closed tickets, and Canned responses in one go.

**Incremental Update** (Fast - skips existing)
```bash
python -m tic_scraper.main update
```

**Full Refresh** (Re-downloads everything)
```bash
python -m tic_scraper.main update --force
```

### 2. Individual Commands
If you prefer granular control:

**Update Open Tickets Only**
```bash
python -m tic_scraper.main archive --status open --pages -1 --concurrency 20
```

**Update Closed Tickets Only**
```bash
python -m tic_scraper.main archive --status closed --pages -1 --concurrency 20
```

**Update Canned Responses Only**
```bash
python -m tic_scraper.main archive --status canned
```

### 2. Force Refresh
If you need to re-download everything (e.g., to fix rendering issues or update templates), add the `--force` flag:
```bash
python -m tic_scraper.main archive --status open --pages -1 --force
```

### 3. Creating Snapshots (Backups)
To create a compressed, dated backup of your current archive (useful for "archiving in time"):
```bash
python -m tic_scraper.main snapshot
```
This will create a zip file in the `snapshots/` directory, e.g., `snapshots/tic_archive_2026-01-16_0930.zip`.

### 4. Viewing the Archive
Just open `archive_output/index.html` in your web browser.

## Maintenance
- **Files**: The archive is stored in `archive_output/`.
- **Tickets**: stored in `archive_output/tickets/`.
- **Canned Responses**: stored in `archive_output/canned/`.
- **Snapshots**: stored in `snapshots/`.

## Troubleshooting
- **Missing Images?** Run a `--force` update on the affected status.
- **Old UI?** Hard refresh your browser (Cmd+Shift+R) to clear the cache.
