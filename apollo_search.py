"""
Apollo.io Lead Search Tool
==========================
Search for leads by job title and export contact details to CSV.

Usage:
    python apollo_search.py --title "VP of Sales" --limit 25
    python apollo_search.py --title "CTO" --company "Acme Corp" --limit 10
    python apollo_search.py --title "Director of Marketing" --location "California, US" --enrich

Setup:
    pip install requests python-dotenv
    Add your Apollo API key to a .env file: APOLLO_API_KEY=your_key_here
"""

import os
import csv
import time
import argparse
import requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────

API_KEY         = os.getenv("APOLLO_API_KEY", "")
BASE_URL        = "https://api.apollo.io/api/v1"
SEARCH_ENDPOINT = f"{BASE_URL}/mixed_people/api_search"
ENRICH_ENDPOINT = f"{BASE_URL}/people/match"

HEADERS = {
    "accept":       "application/json",
    "content-type": "application/json",
    "x-api-key":    API_KEY,
    "cache-control": "no-cache",
}

# ── Search ────────────────────────────────────────────────────────────────────

def search_people(title: str, company: str = None, location: str = None,
                  limit: int = 25, page: int = 1) -> dict:
    """
    Search Apollo's database by job title (and optional filters).
    This step is FREE — no credits consumed.
    """
    params = {
        "person_titles[]": title,
        "page":            page,
        "per_page":        min(limit, 100),   # Apollo max is 100 per page
    }

    if company:
        params["q_organization_name"] = company

    if location:
        params["person_locations[]"] = location

    response = requests.post(SEARCH_ENDPOINT, headers=HEADERS, params=params)
    response.raise_for_status()
    return response.json()


def fetch_all_people(title: str, company: str = None, location: str = None,
                     limit: int = 25) -> list[dict]:
    """
    Paginate through search results up to `limit` records.
    """
    results   = []
    page      = 1
    per_page  = min(limit, 100)

    print(f"\n🔍  Searching for: \"{title}\"")
    if company:  print(f"    Company filter : {company}")
    if location: print(f"    Location filter: {location}")
    print(f"    Target records : {limit}\n")

    while len(results) < limit:
        data    = search_people(title, company, location, per_page, page)
        people  = data.get("people", [])

        if not people:
            break

        results.extend(people)
        total_found = data.get("pagination", {}).get("total_entries", "?")
        print(f"  Page {page}: fetched {len(people)} records "
              f"(total in Apollo: {total_found})")

        if len(people) < per_page:
            break   # no more pages

        page += 1
        time.sleep(0.5)   # be polite to the API

    return results[:limit]


# ── Enrich ────────────────────────────────────────────────────────────────────

def enrich_person(person: dict) -> dict:
    """
    Enrich a single person to get their email and phone number.
    ⚠️  This CONSUMES CREDITS on your Apollo plan.
    """
    params = {
        "id":                     person.get("id"),
        "reveal_personal_emails": True,
        "reveal_phone_number":    True,
    }

    # Pass name + domain as a fallback if no Apollo ID
    if not params["id"]:
        params["first_name"]        = person.get("first_name")
        params["last_name"]         = person.get("last_name")
        params["organization_name"] = person.get("organization_name")

    response = requests.post(ENRICH_ENDPOINT, headers=HEADERS, params=params)

    if response.status_code == 200:
        return response.json().get("person", {})

    print(f"    ⚠️  Enrichment failed for {person.get('name')} "
          f"({response.status_code})")
    return {}


# ── Format ────────────────────────────────────────────────────────────────────

def extract_fields(person: dict, enriched: dict = None) -> dict:
    """
    Pull the fields we care about from the API response.
    Merges base search data with enriched contact data when available.
    """
    source = enriched if enriched else person

    # Email — try enriched first, fall back to search result
    email = (
        source.get("email")
        or next(iter(source.get("email_addresses", [{}])), {}).get("email")
        or person.get("email")
        or ""
    )

    # Phone — try enriched first
    phone = (
        source.get("sanitized_phone")
        or next(iter(source.get("phone_numbers", [{}])), {}).get("sanitized_number")
        or ""
    )

    org = person.get("organization") or {}

    return {
        "Name":         person.get("name", ""),
        "Title":        person.get("title", ""),
        "Company":      person.get("organization_name") or org.get("name", ""),
        "Email":        email,
        "Phone":        phone,
        "LinkedIn URL": person.get("linkedin_url", ""),
        "City":         person.get("city", ""),
        "State":        person.get("state", ""),
        "Country":      person.get("country", ""),
        "Seniority":    person.get("seniority", ""),
        "Apollo ID":    person.get("id", ""),
    }


# ── Export ────────────────────────────────────────────────────────────────────

def export_to_csv(records: list[dict], filename: str = None) -> str:
    """
    Write results to a timestamped CSV file.
    """
    if not filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename  = f"apollo_leads_{timestamp}.csv"

    if not records:
        print("  ⚠️  No records to export.")
        return ""

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)

    return filename


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Search Apollo.io for leads by job title."
    )
    parser.add_argument(
        "--title", "-t", required=True,
        help='Job title to search for (e.g. "VP of Sales", "CTO")'
    )
    parser.add_argument(
        "--company", "-c", default=None,
        help="Filter by company name (optional)"
    )
    parser.add_argument(
        "--location", "-l", default=None,
        help='Filter by location (e.g. "California, US")'
    )
    parser.add_argument(
        "--limit", "-n", type=int, default=25,
        help="Max number of results to return (default: 25)"
    )
    parser.add_argument(
        "--enrich", "-e", action="store_true",
        help="Enrich results to get emails + phone numbers (USES CREDITS)"
    )
    parser.add_argument(
        "--output", "-o", default=None,
        help="Output CSV filename (default: auto-generated)"
    )

    args = parser.parse_args()

    # ── Validate API key ──
    if not API_KEY:
        print("\n❌  No API key found.")
        print("    Create a .env file with:  APOLLO_API_KEY=your_key_here")
        print("    Get your key at: https://app.apollo.io/#/settings/integrations/api\n")
        return

    # ── Search ──
    people = fetch_all_people(
        title    = args.title,
        company  = args.company,
        location = args.location,
        limit    = args.limit,
    )

    if not people:
        print("\n  No results found. Try a broader title or remove filters.\n")
        return

    print(f"\n  ✅  Found {len(people)} people\n")

    # ── Enrich (optional, uses credits) ──
    records = []

    if args.enrich:
        print(f"💳  Enriching {len(people)} contacts for emails + phones "
              f"(this uses credits)...\n")

        for i, person in enumerate(people, 1):
            print(f"  [{i}/{len(people)}] {person.get('name')} — "
                  f"{person.get('title')} @ {person.get('organization_name')}")
            enriched = enrich_person(person)
            records.append(extract_fields(person, enriched))
            time.sleep(0.3)   # respect rate limits
    else:
        print("ℹ️   Skipping enrichment (no --enrich flag). "
              "Emails and phones will be empty.\n"
              "    Re-run with --enrich to fetch them (uses credits).\n")

        for person in people:
            records.append(extract_fields(person))

    # ── Preview ──
    print(f"\n{'─'*65}")
    print(f"{'NAME':<25} {'TITLE':<25} {'COMPANY'}")
    print(f"{'─'*65}")
    for r in records[:10]:
        print(f"{r['Name']:<25} {r['Title']:<25} {r['Company']}")
    if len(records) > 10:
        print(f"  ... and {len(records) - 10} more")
    print(f"{'─'*65}\n")

    # ── Export ──
    csv_file = export_to_csv(records, args.output)
    if csv_file:
        print(f"📁  Exported {len(records)} records → {csv_file}\n")


if __name__ == "__main__":
    main()
