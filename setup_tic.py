#!/usr/bin/env python3
import getpass
import os

def main():
    print("Welcome to the TIC Archiver Setup Wizard!")
    print("This will help you configure the tool for your SupportSystem/osTicket instance.")
    print("-" * 60)

    # 1. Base URL
    default_url = "https://utahbiology.supportsystem.com"
    base_url = input(f"SupportSystem URL [Default: {default_url}]: ").strip()
    if not base_url:
        base_url = default_url
    
    # 2. Key/Username
    username = input("Username/Email: ").strip()
    while not username:
        print("Username is required.")
        username = input("Username/Email: ").strip()

    # 3. Password
    password = getpass.getpass("Password: ").strip()
    while not password:
        print("Password is required.")
        password = getpass.getpass("Password: ").strip()

    # 4. Write .env
    env_content = f"""# TIC Archiver Configuration
TIC_BASE_URL={base_url}
USERNAME={username}
PASSWORD={password}
"""
    
    with open(".env", "w") as f:
        f.write(env_content)
    
    print("-" * 60)
    print(f"Configuration saved to .env!")
    print(f"Target URL: {base_url}")
    print("\nYou can now run the archiver:")
    print("  python -m tic_scraper.main update")

if __name__ == "__main__":
    main()
