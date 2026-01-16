# TIC Archiver

A robust, high-fidelity archival tool for the TIC Ticket System. This tool scrapes tickets, attachments, and canned responses, preserving them in a static HTML archive that can be viewed offline.

## Features
- **Incremental Archiving**: Only downloads new or updated tickets to save time.
- **Split View UI**: Browsable interface with a list sidebar and reading pane.
- **Full Fidelity**: Preserves formatting, inline images, and attachments.
- **PDF Export**: Generates PDF backups of every ticket.
- **Snapshots**: Easy creation of timestamped zip archives.

## Setup

1.  **Install Dependencies**
    Ensure you have Python 3.8+ installed.
    ```bash
    pip install -r requirements.txt
    ```

2.  **Environment Variables**
    Create a `.env` file in the project root with your credentials:
    ```ini
    USERNAME=your_username
    PASSWORD=your_password
    ```

## Usage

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
