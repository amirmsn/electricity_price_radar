# ⚡ Swedish Electricity Provider Comparator (*Elbolag & Spotpris Jämförare*)

A Streamlit web application for comparing Swedish variable-rate electricity providers (*elbolag*). Because every provider buys electricity from the same Nord Pool spot market, this tool focuses on the two costs that actually differ between contracts: **markup (*påslag*)** and **fixed monthly fee**.

## Features

- **Live Spot Prices**: Fetches today's 15-minute Nord Pool spot prices for Swedish electricity zones (`SE1`, `SE2`, `SE3`, `SE4`) in `Europe/Stockholm` time from the [elprisetjustnu.se API](https://www.elprisetjustnu.se/elpris-api) (cached for 15 minutes, with a manual fallback of `100 öre/kWh` excl. VAT if unavailable).
- **Local CSV Data + Automated Updates**: Reads provider fees directly from `providers.csv` (cached for 1 hour), updated weekly via `update_providers.py` and GitHub Actions.
- **Interactive Controls**:
  - Electricity zone selector (`SE1`–`SE4`, default `SE3`).
  - Consumption presets (`200`, `500`, `1,500 kWh/mo`) plus a custom `50–3,000 kWh/mo` slider.
  - Toggle for **25% VAT** (*moms*).
  - Toggle for **1st-year fee promos** (amortizes `Promo_free_months` across 12 months).
- **Editable Provider Table**: Add custom offers or adjust fees directly in the UI using the interactive table editor.
- **Visualizations**:
  - **Interactive Zone Map**: Dynamic map of Sweden on the dashboard where clicking any zone (`SE1`–`SE4`) selects and highlights it, displaying key cities with outside callout labels and today's average spot price on hover.
  - **Cost Comparison**: Stacked horizontal bar chart and detailed breakdown table (`Spot Cost`, `Markup Cost`, `Fixed Fee`, `Total`, and `Avg Price`).
  - **Break-even Curve**: Line chart showing total monthly cost across `100–2,500 kWh/mo` with a marker at your selected usage.
  - **Today's 15-min Spot Price**: Stepped area time-series chart of today's intraday spot prices for the selected zone, highlighting the daily average, low/peak intervals, and current time.

## Swedish Electricity Zones (*Elområden*)

Sweden is divided into four electricity bidding zones (`SE1`–`SE4`) from north to south to reflect transmission bottlenecks between power-rich northern regions and high-demand southern regions:

![Map of Sweden's Electricity Bidding Zones (SE1–SE4)](assets/sweden_electricity_zones.jpg)

- **SE1 (Luleå — North):** High hydro surplus, typically the lowest spot prices.
- **SE2 (Sundsvall — North-Central):** Hydro and wind surplus.
- **SE3 (Stockholm — Central):** Includes Stockholm, Västerås, and Gothenburg (default zone in the app).
- **SE4 (Malmö — South):** Higher demand and import share, typically the highest spot prices.

> **Why aren't providers filtered by zone?**
> In Sweden's deregulated electricity market, all electricity retail providers (*elhandelsbolag*) operate **nationwide across `SE1`–`SE4`** — even regionally rooted companies like `Luleå Energi`, `Jämtkraft`, `Mälarenergi`, `Göteborg Energi`, or `Öresundskraft`. Only your physical **grid operator** (*elnätsbolag*) is tied to your address (and grid fees are excluded here). Selecting a zone updates the **Nord Pool spot price** and highlights that region on the map while keeping all providers available to compare.

## Project Structure

```text
.
├── .github/
│   └── workflows/
│       └── update_providers.yml        # Weekly GitHub Actions job to refresh providers.csv
├── app.py                              # Main Streamlit application
├── update_providers.py                 # API updater script for providers.csv
├── providers.csv                       # Electricity provider fee dataset
├── requirements.txt                    # Python dependencies
└── assets/
    ├── sweden_electricity_zones.jpg    # Map of Sweden's electricity zones (SE1–SE4)
    └── sweden_zones.json               # Normalized zone polygons rendered on the dashboard
```

## Getting Started

### Prerequisites

- Python 3.9+ (uses `zoneinfo` from the standard library)

### Installation

1. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

### Running the App

```bash
streamlit run app.py
```

## Automated Provider Updates

Provider fees are stored in `providers.csv` and read directly by `app.py` (cached with `ttl=3600` and refreshable via the **Refresh live data** button in the sidebar).

To automate weekly updates via `.github/workflows/update_providers.yml` (runs Mondays at `06:00 UTC` or manually via `workflow_dispatch`):

1. Configure `PROVIDER_API_KEY` as a repository secret and `PROVIDER_API_URL` as a repository variable (or customize `map_api_response()` in `update_providers.py` for your chosen provider API).
2. Run `python update_providers.py` locally to test; if no API key/URL is configured, it exits cleanly without modifying `providers.csv`.

### CSV Schema (`providers.csv`)

| Column | Required | Description |
| :--- | :---: | :--- |
| `Provider` | Yes | Electricity provider name |
| `Markup_ore_excl_VAT` | Yes | Variable markup in öre/kWh (excl. VAT) |
| `Monthly_fee_kr_incl_VAT` | Yes | Fixed monthly fee in SEK (incl. VAT) |
| `Promo_free_months` | Yes | Number of fee-free promo months for new customers |
| `Last_updated` | No | Date the fee data was last verified |
| `Notes` | No | Additional contract notes |

## Disclaimer

Cost estimates exclude grid fees (*elnätsavgift*), energy tax (*energiskatt*), and any provider-specific variable balancing fees (*rörliga kostnader*). Always verify current contract terms on each provider's website.
