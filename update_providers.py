"""Update providers.csv from a configured electricity provider pricing API."""

from datetime import date
import os
from pathlib import Path
from typing import Any

import pandas as pd
import requests

PROVIDERS_CSV = Path(__file__).parent / "providers.csv"
REQUIRED_COLUMNS = [
    "Provider",
    "Markup_ore_excl_VAT",
    "Monthly_fee_kr_incl_VAT",
    "Promo_free_months",
    "Last_updated",
    "Notes",
]
NUMERIC_COLUMNS = [
    "Markup_ore_excl_VAT",
    "Monthly_fee_kr_incl_VAT",
    "Promo_free_months",
]

# ---------------------------------------------------------------------------
# API Configuration (plug in your chosen provider API, e.g., Selectra / Boio El)
# ---------------------------------------------------------------------------
PROVIDER_API_KEY = os.getenv("PROVIDER_API_KEY", "").strip()
PROVIDER_API_URL = os.getenv("PROVIDER_API_URL", "").strip()
REQUEST_TIMEOUT_SECONDS = 15


def load_existing_providers(csv_path: Path = PROVIDERS_CSV) -> pd.DataFrame:
    """Load and validate the existing providers.csv file."""
    df = pd.read_csv(csv_path)
    df.columns = df.columns.str.strip()
    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"Existing CSV is missing required columns: {', '.join(sorted(missing))}")
    return df


def fetch_provider_data(api_url: str, api_key: str) -> Any:
    """Fetch raw provider pricing data from the configured HTTP API."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }
    response = requests.get(api_url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def map_api_response(payload: Any, today_iso: str) -> pd.DataFrame:
    """Map raw API JSON response into the providers.csv schema.

    Adjust the field names below to match your chosen API (e.g. Selectra or Boio El).
    Expected output columns:
      - Provider
      - Markup_ore_excl_VAT
      - Monthly_fee_kr_incl_VAT
      - Promo_free_months
      - Last_updated
      - Notes
    """
    records = payload.get("providers", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("Expected API response to be a list of provider records or {'providers': [...]}.")

    rows = []
    for item in records:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "Provider": item.get("provider") or item.get("name"),
                "Markup_ore_excl_VAT": item.get("markup_ore_excl_vat") or item.get("markup"),
                "Monthly_fee_kr_incl_VAT": item.get("monthly_fee_kr_incl_vat") or item.get("monthly_fee"),
                "Promo_free_months": item.get("promo_free_months", 0),
                "Last_updated": today_iso,
                "Notes": item.get("notes", ""),
            }
        )
    return pd.DataFrame(rows, columns=REQUIRED_COLUMNS)


def validate_providers_df(df: pd.DataFrame, today_iso: str) -> pd.DataFrame:
    """Validate required columns, parse numeric types, and stamp Last_updated."""
    out = df.copy()
    out.columns = out.columns.str.strip()

    missing = set(REQUIRED_COLUMNS) - set(out.columns)
    if missing:
        raise ValueError(f"Updated data is missing required columns: {', '.join(sorted(missing))}")

    out = out[REQUIRED_COLUMNS].copy()
    out["Provider"] = out["Provider"].astype(str).str.strip()
    out = out[out["Provider"].ne("") & out["Provider"].ne("nan")]

    if out.empty:
        raise ValueError("Updated provider dataset is empty after validation.")

    for col in NUMERIC_COLUMNS:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    if out["Markup_ore_excl_VAT"].isna().any() or out["Monthly_fee_kr_incl_VAT"].isna().any():
        raise ValueError("Numeric parsing failed for Markup_ore_excl_VAT or Monthly_fee_kr_incl_VAT.")

    out["Promo_free_months"] = out["Promo_free_months"].fillna(0).astype(int)
    out["Last_updated"] = today_iso
    out["Notes"] = out["Notes"].fillna("").astype(str).str.strip()
    return out.reset_index(drop=True)


def write_providers_atomically(df: pd.DataFrame, csv_path: Path = PROVIDERS_CSV) -> None:
    """Write updated provider data via a temp file so providers.csv is never corrupted."""
    tmp_path = csv_path.with_suffix(".csv.tmp")
    df.to_csv(tmp_path, index=False)
    tmp_path.replace(csv_path)


def main() -> int:
    """Run the provider update pipeline."""
    existing_df = load_existing_providers(PROVIDERS_CSV)
    print(f"Loaded {len(existing_df)} existing providers from {PROVIDERS_CSV.name}.")

    if not PROVIDER_API_KEY or not PROVIDER_API_URL:
        print(
            "PROVIDER_API_KEY and/or PROVIDER_API_URL is not configured yet. "
            "Skipping update and leaving providers.csv unchanged."
        )
        return 0

    today_iso = date.today().isoformat()
    payload = fetch_provider_data(PROVIDER_API_URL, PROVIDER_API_KEY)
    mapped_df = map_api_response(payload, today_iso)
    validated_df = validate_providers_df(mapped_df, today_iso)
    write_providers_atomically(validated_df, PROVIDERS_CSV)
    print(f"Updated {len(validated_df)} providers in {PROVIDERS_CSV.name} (Last_updated={today_iso}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
