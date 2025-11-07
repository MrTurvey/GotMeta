# GotMeta

A Python tool for discovering, downloading, and extracting metadata from publicly available files on target domains. Useful for OSINT.

## Features

- **File Finder** - Find publicly available files on target domains
- **Metadata Extraction** - Extract all metadata using exiftool
- **Multi-threaded Downloads** - Fast concurrent file downloads (default 5 threads)
- **Proxy Support** - Route through Burp Suite or other proxies to bypass anti-bot protection
- **URL List Mode** - Skip API search and download from manual file list.

## Screenshots
![Example 1](/screens/screenshot1.png)

## What Metadata Can Reveal


- **Usernames** - Author, Creator, LastModifiedBy
- **Email addresses** - Company
- **Software versions** - Application, Producer
- **Internal file paths** - SourceFile paths may reveal folder structure
- **Computer names** - May appear in various fields
- **Creation dates** - Document timeline
- **GPS coordinates** - Photos/images (if targeting image files)

## Installation

```bash
# Clone the repository
   git clone https://github.com/MrTurvey/GotMeta.git
   cd GotMeta

# Install dependencies
   pip install requests

# Download exiftool for metadata extraction
   Windows: https://exiftool.org/
   Linux: sudo apt-get install exiftool
   Mac: brew install exiftool
```

## Quick Start

### Google API Setup

Step 1: Create Google Cloud Project
- Go to Google Cloud Console (https://cloud.google.com/)
- Login with a Google account
- Click "Select a project" → "New Project"
- Enter a project name (e.g., "GotMeta")
- Click "Create"

Step 2: Enable Custom Search API
- In your project, go to "APIs & Services" → "Library"
- Search for "Custom Search API"
- Click on it and press "Enable"

Step 3: Create API Key
- Go to "APIs & Services" → "Credentials"
- Click "Create Credentials" → "API Key"
- Copy your API key

Step 4: Create Custom Search Engine
- Go to Google Programmable Search Engine (https://programmablesearchengine.google.com)
- Click "Add a search engine"
 -Enter any name (e.g., "GotMeta Search")
 -For "Sites to search", select "Search the entire web"
- Click "Create"
- Copy your Search Engine ID (looks like: 94e6b2cd62344413c)

### Basic Usage

```bash
# Search and download files from a domain and extract all metadata
python -u GotMeta.py -d example.com -k YOUR_API_KEY -s YOUR_SEARCH_ENGINE_ID --download --extract-all metadata.csv

# Bypass Anti-Bot Protection via Proxy (see README section below)
python -u GotMeta.py -d example.com -k YOUR_API_KEY -s YOUR_SEARCH_ENGINE_ID --download --extract-all metadata.csv --proxy http://127.0.0.1:8080

# Use a pre-compiled URL list (no API required) to download and extract all metadata
python -u GotMeta.py --url-list urls.txt --download --extract-all metadata.csv

# Extract metadata from already downloaded files
python -u GotMeta.py --extract-only --files-dir ./downloads --extract-all metadata.csv
```

## Anti-Bot Protection

Some sites block automated downloads, such as those that use Cloudflare. To prevent this, **use a Proxy**

1. Open a proxied browser using BurpSuite / ZAP / whatever and browse to the target URL. 
2. Manually get through the WAF / Cloudflare / Other Bot protections. 
3. Use proxied commands:

   ```bash
   # Route through Burp Suite with authenticated session
   python -u GotMeta.py -d example.com -k YOUR_API_KEY -s YOUR_SEARCH_ENGINE_ID --download --extract-all metadata.csv --proxy http://127.0.0.1:8080
   ```

## Command-Line Options

| Option | Description |
|--------|-------------|
| `-d, --domain` | Target domain to search |
| `-k, --api-key` | Google Custom Search API key |
| `-s, --search-engine-id` | Google Custom Search Engine ID |
| `-t, --file-types` | File extensions to search (default: pdf,docx,xlsx,doc,xls,pptx,ppt) |
| `-m, --max-results` | Max results per file type (default: 100) |
| `-o, --output-file` | Save discovered URLs to file |
| `--output-dir, --files-dir` | Directory for downloaded files |
| `--download` | Auto-download without prompting |
| `--extract` | Auto-extract metadata (Author/Creator only) |
| `--extract-all CSV_FILE` | Extract all metadata to CSV |
| `-u, --user-agent` | Custom User-Agent string |
| `--url-list` | File with URLs to download (one per line) |
| `--proxy` | HTTP proxy URL (e.g., http://127.0.0.1:8080) |
| `--threads` | Concurrent download threads (default: 5) |
| `--extract-only` | Only extract metadata from existing files |


# Google API Quota
- Free tier: 100 queries/day
- Each file type search uses ~1-10 queries depending on results

If you run out of quota, use `--url-list` mode with manually collected URLs

## Credits

- Based on [PowerMeta](https://github.com/dafthack/PowerMeta) by Beau Bullock (@dafthack)
- Metadata extraction powered by [ExifTool](https://exiftool.org/) by Phil Harvey

