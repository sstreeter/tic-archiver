#!/usr/bin/env python3

import os
import sys
import subprocess
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

console = Console()

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def print_menu():
    clear_screen()
    console.print(Panel.fit(
        "[bold cyan]TIC Archiver Control Panel[/bold cyan]\n"
        "[dim]Manage your Ticket Archive with ease[/dim]",
        border_style="cyan"
    ))
    console.print("\n[bold]Select an option:[/bold]")
    console.print("  [1] [green]Update Archive[/green] (Incremental)")
    console.print("  [2] [yellow]Force Repair[/yellow] (Fresh Scrape)")
    console.print("  [3] [blue]Create Snapshot[/blue] (Backup)")
    console.print("  [4] [magenta]Open Dashboard[/magenta] (View Archive)")
    console.print("  [q] Quit\n")

def run_command(command, description):
    console.print(f"\n[bold]{description}...[/bold]")
    try:
        # Use the current python interpreter
        interpreter = sys.executable
        if command.startswith("python"):
            command = command.replace("python", interpreter, 1)
            
        subprocess.run(command, shell=True, check=True)
        console.print(f"\n[bold green]✓ {description} Completed![/bold green]")
    except subprocess.CalledProcessError:
        console.print(f"\n[bold red]✗ {description} Failed![/bold red]")
    except Exception as e:
        console.print(f"\n[bold red]Error:[/bold red] {e}")
    
    Prompt.ask("\n[dim]Press Enter to continue...[/dim]")

def open_dashboard():
    dashboard_path = os.path.abspath(os.path.join("archive_output", "index.html"))
    if not os.path.exists(dashboard_path):
        console.print(f"[bold red]Error:[/bold red] Dashboard file not found at {dashboard_path}")
        console.print("Run an update first.")
        Prompt.ask("\n[dim]Press Enter to continue...[/dim]")
        return

    console.print(f"\n[bold]Opening Dashboard...[/bold]")
    try:
        if sys.platform == 'darwin':
            subprocess.run(['open', dashboard_path], check=True)
        elif sys.platform == 'win32':
            os.startfile(dashboard_path)
        else: # linux
            subprocess.run(['xdg-open', dashboard_path], check=True)
    except Exception as e:
        console.print(f"[bold red]Failed to open dashboard:[/bold red] {e}")
        Prompt.ask("\n[dim]Press Enter to continue...[/dim]")

def main():
    while True:
        print_menu()
        choice = Prompt.ask("Enter choice", choices=["1", "2", "3", "4", "q"], default="1")

        if choice == "1":
            run_command("python -m tic_scraper.main update", "Updating Archive")
        elif choice == "2":
            run_command("python -m tic_scraper.main update --force", "Force Repairing Archive")
        elif choice == "3":
            run_command("python -m tic_scraper.main snapshot", "Creating Snapshot")
        elif choice == "4":
            open_dashboard()
        elif choice == "q":
            console.print("\n[bold]Goodbye![/bold]")
            break

if __name__ == "__main__":
    main()
