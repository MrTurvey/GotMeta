#!/usr/bin/env python3 -u
"""
GotMeta - Metadata Extraction Tool
"""

import argparse
import csv
import os
import sys
import time
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from requests.packages.urllib3.exceptions import InsecureRequestWarning

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

# Disable SSL warnings
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# Constants
VERSION = "1.0.0"
DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
DEFAULT_FILE_TYPES = "pdf,docx,xlsx,doc,xls,pptx,ppt"
DEFAULT_MAX_RESULTS = 100
DEFAULT_THREADS = 5
DOWNLOAD_TIMEOUT = 120
API_TIMEOUT = 120
RETRY_ATTEMPTS = 3


def check_exiftool_available():
    """
    Check if ExifTool is available on the system.
    Works across Windows, Linux, and macOS.

    Returns:
        tuple: (bool, str) - (is_available, path_or_message)
    """
    # Check current directory for exiftool.exe (Windows)
    if sys.platform == 'win32' and os.path.exists('exiftool.exe'):
        return True, os.path.abspath('exiftool.exe')

    # Check if exiftool is in PATH (all platforms)
    try:
        result = subprocess.run(
            ['exiftool', '-ver'],
            capture_output=True,
            timeout=5,
            text=True
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            return True, f"exiftool (version {version})"
    except FileNotFoundError:
        pass
    except Exception as e:
        pass

    return False, None


def display_exiftool_installation_guide():
    """
    Display platform-specific installation instructions for ExifTool.
    """
    print("\n" + "!" * 60)
    print("  ExifTool Not Found")
    print("!" * 60)
    print("\nExifTool is required for metadata extraction.")
    print("\nInstallation instructions:")
    print("\n  Windows:")
    print("    1. Download from: https://exiftool.org/")
    print("    2. Rename 'exiftool(-k).exe' to 'exiftool.exe'")
    print("    3. Place in current directory or add to PATH")
    print("\n  Linux (Debian/Ubuntu):")
    print("    sudo apt-get install libimage-exiftool-perl")
    print("\n  Linux (RHEL/CentOS/Fedora):")
    print("    sudo yum install perl-Image-ExifTool")
    print("\n  macOS (Homebrew):")
    print("    brew install exiftool")
    print("\n  macOS (MacPorts):")
    print("    sudo port install exiftool")
    print("\n" + "!" * 60 + "\n")


class GotMeta:
    def __init__(self, target_domain, api_key, search_engine_id, file_types=None,
                 max_results=100, output_file="", output_dir="", download=False,
                 extract=False, extract_all_to_csv="", user_agent=None,
                 url_list=None, proxy=None, threads=5):
        """
        Initialize GotMeta with configuration parameters.

        Args:
            target_domain: The target domain to search for files
            api_key: Google Custom Search API key
            search_engine_id: Google Custom Search Engine ID
            file_types: Comma-separated list of file extensions
            max_results: Maximum number of results per file type (default: 100)
            output_file: File to output the list of discovered links
            output_dir: Directory to store all downloaded files
            download: Auto-download files found
            extract: Auto-extract metadata from files
            extract_all_to_csv: Extract all metadata to CSV file
            user_agent: Custom User-Agent string
            url_list: File containing list of URLs to download (one per line)
            proxy: HTTP proxy URL (e.g., http://127.0.0.1:8080 for Burp Suite)
            threads: Number of concurrent download threads (default: 5)
        """
        self.target_domain = target_domain
        self.api_key = api_key
        self.search_engine_id = search_engine_id
        self.file_types = file_types or DEFAULT_FILE_TYPES
        self.max_results = max_results
        self.output_file = output_file
        self.output_dir = output_dir or datetime.now().strftime("%Y-%m-%d-%H%M%S")
        self.download = download
        self.extract = extract
        self.extract_all_to_csv = extract_all_to_csv
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self.url_list = url_list
        self.proxy = proxy
        self.threads = threads
        self.session = requests.Session()
        self.session.verify = False
        self.session.headers.update({'User-Agent': self.user_agent})

        # Configure proxy if provided
        if self.proxy:
            self.session.proxies = {
                'http': self.proxy,
                'https': self.proxy
            }
            print(f"[*] Using proxy: {self.proxy}", flush=True)

    def test_api_credentials(self):
        """
        Test if API credentials are valid.

        Returns:
            True if credentials are valid, False otherwise
        """
        try:
            print("  [*] Testing API credentials...", flush=True)
            test_url = (
                f"https://www.googleapis.com/customsearch/v1"
                f"?key={self.api_key}"
                f"&cx={self.search_engine_id}"
                f"&q=test"
                f"&num=1"
            )

            response = requests.get(test_url, timeout=API_TIMEOUT)
            response.raise_for_status()
            data = response.json()

            if 'searchInformation' in data:
                print("  [+] API credentials validated\n", flush=True)
                return True
            else:
                print("  [!] API response format unexpected\n", flush=True)
                return False

        except requests.exceptions.HTTPError as e:
            print(f"  [!] API credentials test failed: {e}", flush=True)
            if hasattr(e.response, 'text'):
                print(f"     Response: {e.response.text}", flush=True)
            return False
        except Exception as e:
            print(f"  [!] API credentials test failed: {str(e)}", flush=True)
            return False

    def search_files_on_domain(self, file_type):
        """
        Search for files of a specific type using Google Custom Search API.

        Args:
            file_type: File extension to search for

        Returns:
            List of file URLs found
        """
        try:
            print(f"\n  [SEARCH] Searching for .{file_type} files...", flush=True)

            results = []
            start_index = 1

            # Google Custom Search API allows max 10 results per request, so we need to paginate
            while len(results) < self.max_results:
                query = f"site:{self.target_domain} filetype:{file_type}"

                api_url = (
                    f"https://www.googleapis.com/customsearch/v1"
                    f"?key={self.api_key}"
                    f"&cx={self.search_engine_id}"
                    f"&q={quote(query)}"
                    f"&start={start_index}"
                )

                response = requests.get(api_url, timeout=API_TIMEOUT)
                response.raise_for_status()
                data = response.json()

                if 'items' in data and data['items']:
                    batch_count = 0

                    for item in data['items']:
                        url = item['link']

                        # Accept all results from the API since filetype: parameter should already filter correctly
                        results.append(url)
                        batch_count += 1

                    print(f"     [*] Found {batch_count} files (total: {len(results)})", flush=True)
                else:
                    break

                start_index += 10

                # Add small delay between API requests
                time.sleep(0.5)

                # Check if we've hit the limit
                if len(results) >= self.max_results:
                    break

            print(f"  [+] Found {len(results)} .{file_type} files", flush=True)
            return results

        except Exception as e:
            print(f"  [!] Error searching for {file_type} files: {str(e)}", flush=True)
            return []

    def _download_single_file(self, url, output_path, counter_start):
        """
        Download a single file with retry logic.

        Args:
            url: URL to download
            output_path: Path object for output directory
            counter_start: Starting counter for duplicate file handling

        Returns:
            Tuple of (success, message)
        """
        try:
            filename = url.split('/')[-1].split('?')[0]
            # Handle empty filenames
            if not filename or filename == '':
                filename = f"file_{counter_start}.pdf"

            file_path = output_path / filename

            # Handle duplicate filenames
            if file_path.exists():
                name_without_ext = file_path.stem
                ext = file_path.suffix
                filename = f"{name_without_ext}-{counter_start}{ext}"
                file_path = output_path / filename

            # Try download with retries and better headers
            for attempt in range(RETRY_ATTEMPTS):
                try:
                    # Create a fresh session for each download with browser-like headers
                    download_session = requests.Session()
                    download_session.verify = False

                    # Configure proxy if provided
                    if self.proxy:
                        download_session.proxies = {
                            'http': self.proxy,
                            'https': self.proxy
                        }

                    # Extract domain from URL for referrer
                    parsed_url = urlparse(url)
                    base_domain = f"{parsed_url.scheme}://{parsed_url.netloc}"

                    # More comprehensive browser headers
                    headers = {
                        'User-Agent': self.user_agent,
                        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
                        'Accept-Language': 'en-US,en;q=0.9',
                        'Accept-Encoding': 'gzip, deflate, br',
                        'Referer': base_domain + '/',  # Add referrer to appear as if coming from the site
                        'DNT': '1',
                        'Connection': 'keep-alive',
                        'Upgrade-Insecure-Requests': '1',
                        'Sec-Fetch-Dest': 'document',
                        'Sec-Fetch-Mode': 'navigate',
                        'Sec-Fetch-Site': 'same-origin',
                        'Sec-Fetch-User': '?1',
                        'Cache-Control': 'max-age=0',
                    }

                    response = download_session.get(url, headers=headers, timeout=DOWNLOAD_TIMEOUT, allow_redirects=True)
                    response.raise_for_status()

                    with open(file_path, 'wb') as f:
                        f.write(response.content)

                    return (True, f"  [+] {filename}")

                except requests.exceptions.HTTPError as e:
                    if attempt < 2:
                        time.sleep((attempt + 1) * 2)
                    else:
                        return (False, f"  [!] {filename}: {str(e)}")
                except Exception as e:
                    if attempt < 2:
                        time.sleep((attempt + 1) * 2)
                    else:
                        return (False, f"  [!] {filename}: {str(e)}")

            return (False, f"  [!] {filename}: Failed after 3 attempts")

        except Exception as e:
            return (False, f"  [!] Download failed: {str(e)}")

    def download_files(self, file_urls):
        """
        Download files from the provided URLs using multiple threads.

        Args:
            file_urls: List of URLs to download
        """
        print(f"\n{'-' * 60}", flush=True)
        print(f"[DOWNLOAD] DOWNLOADING {len(file_urls)} FILES", flush=True)
        print(f"{'-' * 60}", flush=True)
        print(f"  Threads: {self.threads}", flush=True)
        if self.proxy:
            print(f"  Proxy: {self.proxy}", flush=True)
        print(flush=True)

        # Create output directory if it doesn't exist
        output_path = Path(self.output_dir)
        if not output_path.exists():
            output_path.mkdir(parents=True, exist_ok=True)

        # Download files concurrently
        successful = 0
        failed = 0

        with ThreadPoolExecutor(max_workers=self.threads) as executor:
            # Submit all download tasks
            future_to_url = {
                executor.submit(self._download_single_file, url, output_path, i): url
                for i, url in enumerate(file_urls, start=1)
            }

            # Process completed downloads
            for future in as_completed(future_to_url):
                url = future_to_url[future]
                try:
                    success, message = future.result()
                    print(message, flush=True)
                    if success:
                        successful += 1
                    else:
                        failed += 1
                except Exception as e:
                    print(f"  [!] Unexpected error: {str(e)}", flush=True)
                    failed += 1

        print(f"\n{'-' * 60}", flush=True)
        print(f"[+] Download complete: {successful}/{len(file_urls)} successful", flush=True)
        if failed > 0:
            print(f"[!] Failed: {failed}/{len(file_urls)}", flush=True)
        print(f"[SAVED] Saved to: {output_path.absolute()}", flush=True)
        print(f"{'-' * 60}\n", flush=True)

    def extract_metadata(self):
        """
        Extract metadata from downloaded files using exiftool.
        """
        output_path = Path(self.output_dir)

        if not output_path.exists():
            print(f"  [!] Directory {self.output_dir} does not exist! Canceling metadata extraction.")
            return

        # Check if exiftool is available
        exiftool_path = self._find_exiftool()
        if not exiftool_path:
            print("\n" + "-" * 60)
            print("[WARNING]  EXIFTOOL NOT FOUND")
            print("-" * 60)
            print("  Exiftool is required for metadata extraction.")
            print("  Download: https://exiftool.org/")
            print("  Place exiftool.exe in the same directory as this script.")
            print("-" * 60 + "\n")
            return

        if self.extract_all_to_csv:
            # Extract all metadata to CSV
            print(f"\n{'-' * 60}")
            print(f"[SEARCH] EXTRACTING METADATA")
            print(f"{'-' * 60}")
            print(f"  Source: {self.output_dir}")
            print(f"  Output: {self.extract_all_to_csv}\n")
            try:
                cmd = [exiftool_path, str(output_path.absolute()), '-CSV']
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

                with open(self.extract_all_to_csv, 'w', encoding='utf-8') as f:
                    f.write(result.stdout)

                print(f"  [+] Metadata extracted successfully")
                print(f"  [FILES] Saved to: {self.extract_all_to_csv}")
                print(f"{'-' * 60}\n")
            except Exception as e:
                print(f"  [!] Error extracting metadata: {str(e)}\n")
        else:
            # Extract only Author and Creator metadata
            print(f"\n{'-' * 60}")
            print(f"[SEARCH] EXTRACTING AUTHOR/CREATOR METADATA")
            print(f"{'-' * 60}")
            print(f"  Source: {self.output_dir}\n")
            all_metadata = []

            for file_path in output_path.iterdir():
                if file_path.is_file():
                    try:
                        cmd = [exiftool_path, str(file_path.absolute()), '-CSV', '-Author', '-Creator']
                        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

                        # Parse CSV output
                        lines = result.stdout.strip().split('\n')
                        if len(lines) > 1:
                            reader = csv.DictReader(lines)
                            for row in reader:
                                if 'Author' in row and row['Author']:
                                    all_metadata.append(row['Author'])
                                if 'Creator' in row and row['Creator']:
                                    all_metadata.append(row['Creator'])
                    except Exception as e:
                        print(f"  [!] Error: {file_path.name}: {str(e)}")

            # Display unique metadata
            unique_metadata = sorted(set(filter(None, all_metadata)))
            print(f"{'-' * 60}")
            if unique_metadata:
                print(f"  Found {len(unique_metadata)} unique author(s)/creator(s):\n")
                for item in unique_metadata:
                    print(f"    - {item}")
            else:
                print("  No Author/Creator metadata found.")
            print(f"{'-' * 60}\n")

    def _find_exiftool(self):
        """
        Find exiftool executable.

        Returns:
            Path to exiftool or None if not found
        """
        # Check current directory
        if os.path.exists('exiftool.exe'):
            return os.path.abspath('exiftool.exe')

        # Check if exiftool is in PATH
        try:
            result = subprocess.run(['exiftool', '-ver'], capture_output=True, timeout=5)
            if result.returncode == 0:
                return 'exiftool'
        except:
            pass

        return None

    def run(self):
        """
        Main execution method.
        """
        # Print banner
        print("\n" + "=" * 60, flush=True)
        print("  ____       _   __  __      _        ", flush=True)
        print(" / ___| ___ | |_|  \\/  | ___| |_ __ _ ", flush=True)
        print("| |  _ / _ \\| __| |\\/| |/ _ \\ __/ _` |", flush=True)
        print("| |_| | (_) | |_| |  | |  __/ || (_| |", flush=True)
        print(" \\____|\\___/ \\__|_|  |_|\\___|\\__\\__,_|", flush=True)
        print("\n  Metadata Extraction Tool", flush=True)
        print("=" * 60 + "\n", flush=True)

        # Check if we're using a URL list instead of searching
        if self.url_list:
            print(f"[LOAD] Loading URL list: {self.url_list}", flush=True)
            try:
                with open(self.url_list, 'r', encoding='utf-8') as f:
                    unique_results = [line.strip() for line in f if line.strip()]

                print(f"  [+] Loaded {len(unique_results)} URLs\n", flush=True)
            except Exception as e:
                print(f"  [!] Error loading URL list: {str(e)}", flush=True)
                sys.exit(1)
        else:
            # Validate API credentials
            if not self.test_api_credentials():
                print("  [!] Invalid API credentials", flush=True)
                print("     Check your API key and Search Engine ID", flush=True)
                print("     See script documentation for setup instructions\n", flush=True)
                sys.exit(1)

            # Parse file types
            file_type_array = [ft.strip() for ft in self.file_types.split(',')]

            print(f"[TARGET] Target: {self.target_domain}", flush=True)
            print(f"[FILES] File Types: {', '.join(file_type_array)}", flush=True)
            print(f"[MAX] Max Results: {self.max_results} per type", flush=True)

            # Search for each file type
            all_results = []

            for file_type in file_type_array:
                results = self.search_files_on_domain(file_type)
                all_results.extend(results)

            # Remove duplicates and sort
            unique_results = sorted(set(all_results))

        print(f"\n{'-' * 60}", flush=True)
        print(f"[+] Found {len(unique_results)} unique file(s)", flush=True)
        print(f"{'-' * 60}\n", flush=True)

        # Display results
        if unique_results:
            if len(unique_results) <= 20:
                print("Files discovered:")
                for i, result in enumerate(unique_results, 1):
                    print(f"  {i:2d}. {result}")
                print()

            # Save to file if specified
            if self.output_file:
                try:
                    with open(self.output_file, 'w', encoding='utf-8') as f:
                        f.write('\n'.join(unique_results))
                    print(f"  [+] Saved URLs to: {self.output_file}\n")
                except Exception as e:
                    print(f"  [!] Error saving to file: {str(e)}\n")

            # Handle download functionality
            if self.download:
                self.download_files(unique_results)
            else:
                response = input("  Download all files? (y/n): ")
                if response.lower() in ['y', 'yes']:
                    self.download_files(unique_results)
                else:
                    print("  [SKIP] Skipping download\n")

            # Handle metadata extraction
            if self.extract or self.extract_all_to_csv:
                if not self.output_dir:
                    print("  [WARNING]  No output directory specified for metadata extraction\n")
                else:
                    self.extract_metadata()
            elif not self.download and os.path.exists(self.output_dir):
                response = input("  Extract metadata from downloaded files? (y/n): ")
                if response.lower() in ['y', 'yes']:
                    self.extract_metadata()
                else:
                    print(f"\n  [SKIP] Skipping metadata extraction")
                    print(f"  [TIP] To extract later, run:")
                    print(f'     python GotMeta.py --extract-only --files-dir "{self.output_dir}"\n')

        else:
            print("  [WARNING]  No files found for the specified criteria\n")


def main():
    """
    Main entry point with argument parsing.
    """
    parser = argparse.ArgumentParser(
        description='GotMeta - Metadata extraction and reconnaissance tool',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python GotMeta.py -d <domain> -k <api_key> -s <project_id> --download --extract-all metadata.csv --proxy http://127.0.0.1:8081 --threads 10
  python GotMeta.py --url-list urls.txt --download --extract-all metadata.csv --proxy http://127.0.0.1:8081 --threads 10
  python GotMeta.py --extract-only --files-dir /downloads --extract-all metadata.csv
        """
    )

    parser.add_argument('-d', '--domain', dest='target_domain',
                        help='The target domain to search for files (e.g., "example.com")')
    parser.add_argument('-k', '--api-key', dest='api_key',
                        help='Your Google Custom Search API key')
    parser.add_argument('-s', '--search-engine-id', dest='search_engine_id',
                        help='Your Google Custom Search Engine ID')
    parser.add_argument('-t', '--file-types', dest='file_types',
                        default=DEFAULT_FILE_TYPES,
                        help=f'Comma-separated list of file extensions (default: {DEFAULT_FILE_TYPES})')
    parser.add_argument('-m', '--max-results', dest='max_results', type=int, default=DEFAULT_MAX_RESULTS,
                        help=f'Maximum number of results per file type (default: {DEFAULT_MAX_RESULTS})')
    parser.add_argument('-o', '--output-file', dest='output_file', default='',
                        help='File to save the list of discovered URLs')
    parser.add_argument('--output-dir', '--files-dir', dest='output_dir', default='',
                        help='Directory to store downloaded files or directory containing files for --extract-only')
    parser.add_argument('--download', action='store_true',
                        help='Auto-download files without prompting')
    parser.add_argument('--extract', action='store_true',
                        help='Auto-extract metadata without prompting (shows Author/Creator only)')
    parser.add_argument('--extract-all', dest='extract_all_to_csv', metavar='CSV_FILE',
                        help='Extract all metadata fields to CSV file')
    parser.add_argument('-u', '--user-agent', dest='user_agent',
                        default=DEFAULT_USER_AGENT,
                        help='Custom User-Agent string')
    parser.add_argument('--url-list', dest='url_list', default='',
                        help='File containing list of URLs to download (one per line)')
    parser.add_argument('--proxy', dest='proxy', default='',
                        help='HTTP proxy URL (e.g., http://127.0.0.1:8080 for Burp Suite)')
    parser.add_argument('--threads', dest='threads', type=int, default=DEFAULT_THREADS,
                        help=f'Number of concurrent download threads (default: {DEFAULT_THREADS})')
    parser.add_argument('--extract-only', action='store_true',
                        help='Only extract metadata from existing files (requires --output-dir or --files-dir)')

    args = parser.parse_args()

    # Check if metadata extraction is requested
    needs_exiftool = args.extract_only or args.extract or args.extract_all_to_csv

    # Early check for ExifTool availability if metadata extraction is needed
    if needs_exiftool:
        is_available, exiftool_info = check_exiftool_available()
        if not is_available:
            display_exiftool_installation_guide()
            print("[!] Error: ExifTool is required but not found on your system.")
            print("[!] Please install ExifTool and try again.\n")
            sys.exit(1)
        else:
            print(f"[+] ExifTool found: {exiftool_info}\n")

    # Handle extract-only mode
    if args.extract_only:
        if not args.output_dir:
            print("[!] Error: --extract-only requires --output-dir or --files-dir to be specified")
            sys.exit(1)

        gm = GotMeta(
            target_domain='',
            api_key='',
            search_engine_id='',
            output_dir=args.output_dir,
            extract_all_to_csv=args.extract_all_to_csv
        )
        gm.extract_metadata()
        return

    # Handle URL list mode
    if args.url_list:
        if not os.path.exists(args.url_list):
            print(f"[!] Error: URL list file '{args.url_list}' not found")
            sys.exit(1)

        gm = GotMeta(
            target_domain='',
            api_key='',
            search_engine_id='',
            output_dir=args.output_dir,
            download=args.download,
            extract=args.extract,
            extract_all_to_csv=args.extract_all_to_csv,
            user_agent=args.user_agent,
            url_list=args.url_list,
            proxy=args.proxy if args.proxy else None,
            threads=args.threads
        )
        gm.run()
        return

    # Validate required arguments for search mode
    if not args.target_domain or not args.api_key or not args.search_engine_id:
        print("[!] Error: -d/--domain, -k/--api-key, and -s/--search-engine-id are required")
        print("   Or use --url-list to provide a list of URLs to download\n")
        parser.print_help()
        sys.exit(1)

    # Create GotMeta instance and run
    gm = GotMeta(
        target_domain=args.target_domain,
        api_key=args.api_key,
        search_engine_id=args.search_engine_id,
        file_types=args.file_types,
        max_results=args.max_results,
        output_file=args.output_file,
        output_dir=args.output_dir,
        download=args.download,
        extract=args.extract,
        extract_all_to_csv=args.extract_all_to_csv,
        user_agent=args.user_agent,
        proxy=args.proxy if args.proxy else None,
        threads=args.threads
    )

    gm.run()


if __name__ == '__main__':
    main()
