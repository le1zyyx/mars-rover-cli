# mars-rover-cli

Resilient Python CLI client for the NASA Mars Rover Photos API with retry backoff, secret masking, and strict URL validation.

## Overview

`mars-rover-cli` downloads Mars rover photos from the NASA Mars Rover Photos API. I built it as a small, hardened command line tool with predictable behavior for scripting and local use.

## Security & Reliability Features

- Reads `NASA_API_KEY` from the environment by default, with optional `--key` override and `DEMO_KEY` fallback.
- Masks API key values in logs and console output.
- Validates rover names, camera codes, and date input before making requests.
- Uses `requests.Session` with explicit timeouts and retry backoff for `429` and transient `5xx` responses.
- Enforces HTTPS and trusted NASA host validation before downloading image content.
- Verifies image integrity with Pillow before saving files.
- Supports non-interactive execution with `--limit` and `--show` flags.

## Setup

Requirements:
- Python 3.11 or 3.12

Install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Environment Variables

Copy `.env.example` to `.env` if you want a local file, or export the variable in your shell:

```bash
export NASA_API_KEY="your_nasa_api_key"
```

If `NASA_API_KEY` is not set and `--key` is not provided, the CLI uses `DEMO_KEY`.

## CLI Usage Examples

Show help:

```bash
python3 nasa_mars_api.py --help
```

Download photos using the environment variable:

```bash
export NASA_API_KEY="your_nasa_api_key"
python3 nasa_mars_api.py --earth-date 20200603 --camera FHAZ --rover curiosity --limit 3 --output-dir ./downloads
```

Download photos with an explicit key and open the first image:

```bash
python3 nasa_mars_api.py --earth-date 20200603 --camera FHAZ --rover curiosity --key "$NASA_API_KEY" --limit 1 --show
```

## Testing

Run the test suite locally:

```bash
pytest -v
```
