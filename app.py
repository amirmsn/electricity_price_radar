import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(
    page_title="Elbolag & Spotpris Jämförare",
    page_icon="⚡",
    layout="wide",
)

VAT_RATE = 1.25
PROVIDERS_CSV = Path(__file__).parent / "providers.csv"
ZONES_GEO_PATH = Path(__file__).parent / "assets" / "sweden_zones.json"
REQUIRED_COLS = {
    "Provider",
    "Markup_ore_excl_VAT",
    "Monthly_fee_kr_incl_VAT",
    "Promo_free_months",
}

ZONE_METADATA = {
    "SE1": {
        "title": "SE1 — Luleå (North)",
        "summary": "High hydro surplus, typically the lowest spot prices.",
        "color": "#0ea5e9",
        "fill": "rgba(14, 165, 233, 0.85)",
        "text_color": "#ffffff",
        "label_pos": (28.5, 81.0),
        "cities": [
            ("Kiruna", 29.91, 90.13, 46.5, 90.5, "right"),
            ("Luleå", 35.2, 72.5, 46.5, 72.0, "right"),
        ],
    },
    "SE2": {
        "title": "SE2 — Sundsvall (North-Central)",
        "summary": "Hydro and wind surplus with relatively low prices.",
        "color": "#10b981",
        "fill": "rgba(16, 185, 129, 0.85)",
        "text_color": "#ffffff",
        "label_pos": (21.0, 62.5),
        "cities": [
            ("Umeå", 30.5, 58.9, 39.5, 60.5, "right"),
            ("Östersund", 12.12, 54.16, -1.5, 55.0, "left"),
            ("Sundsvall", 21.2, 48.6, 35.5, 48.0, "right"),
        ],
    },
    "SE3": {
        "title": "SE3 — Stockholm (Central)",
        "summary": "Highest consumption zone; covers Stockholm, Västerås & Gothenburg.",
        "color": "#f59e0b",
        "fill": "rgba(245, 158, 11, 0.85)",
        "text_color": "#0f172a",
        "label_pos": (11.5, 34.5),
        "cities": [
            ("Västerås", 19.37, 28.65, 33.5, 34.5, "right"),
            ("Stockholm", 24.26, 26.77, 33.5, 25.5, "right"),
            ("Gothenburg", 3.6, 16.0, -3.5, 15.5, "left"),
        ],
    },
    "SE4": {
        "title": "SE4 — Malmö (South)",
        "summary": "Highest demand/import share, typically the highest spot prices.",
        "color": "#ef4444",
        "fill": "rgba(239, 68, 68, 0.85)",
        "text_color": "#ffffff",
        "label_pos": (10.5, 8.2),
        "cities": [
            ("Jönköping", 10.45, 16.19, -3.5, 17.5, "left"),
            ("Kalmar", 17.6, 9.3, 27.0, 9.3, "right"),
            ("Malmö", 7.2, 2.1, -3.5, 1.6, "left"),
        ],
    },
}


@st.cache_data(ttl=900, show_spinner=False)
def fetch_spot_prices(zone: str, date_str: str) -> pd.DataFrame:
    """Fetch 15-minute Nord Pool spot prices from elprisetjustnu.se."""
    year, month, day = date_str.split("-")
    url = f"https://www.elprisetjustnu.se/api/v1/prices/{year}/{month}-{day}_{zone}.json"
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    df = pd.DataFrame(response.json())
    df["time_start"] = pd.to_datetime(df["time_start"])
    df["öre_per_kwh"] = df["SEK_per_kWh"] * 100
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def load_providers() -> pd.DataFrame:
    """Load provider fees from the local providers.csv file."""
    df = pd.read_csv(PROVIDERS_CSV)
    df.columns = df.columns.str.strip()

    missing = REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in providers.csv: {', '.join(sorted(missing))}")

    for col in ["Markup_ore_excl_VAT", "Monthly_fee_kr_incl_VAT", "Promo_free_months"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


@st.cache_data(show_spinner=False)
def load_sweden_zones() -> dict[str, list[list[list[float]]]]:
    """Load normalized polygon coordinates for Sweden's four electricity zones."""
    return json.loads(ZONES_GEO_PATH.read_text(encoding="utf-8"))


def _point_in_polygon(x: float, y: float, poly: list[list[float]]) -> bool:
    """Return True if point (x, y) lies inside polygon ring using ray casting."""
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


@st.cache_data(show_spinner=False)
def compute_zone_hit_points() -> dict[str, tuple[list[float], list[float]]]:
    """Precompute interior clickable grid points for each zone (including islands)."""
    zones_geo = load_sweden_zones()
    hit_points: dict[str, tuple[list[float], list[float]]] = {}
    for z, polys in zones_geo.items():
        xs: list[float] = []
        ys: list[float] = []
        # Include each polygon's centroid so small islands (e.g. Gotland, Öland) are clickable
        for poly in polys:
            xs.append(round(sum(p[0] for p in poly) / len(poly), 2))
            ys.append(round(sum(p[1] for p in poly) / len(poly), 2))

        gx = 0.5
        while gx <= 43.0:
            gy = 0.5
            while gy <= 100.0:
                if any(_point_in_polygon(gx, gy, poly) for poly in polys):
                    xs.append(round(gx, 2))
                    ys.append(round(gy, 2))
                gy += 2.2
            gx += 2.2
        hit_points[z] = (xs, ys)
    return hit_points


def build_sweden_zone_map(
    selected_zone: str,
    display_spot: float,
    include_vat: bool,
) -> go.Figure:
    """Build an interactive Sweden map highlighting and selecting electricity zones."""
    zones_geo = load_sweden_zones()
    hit_points = compute_zone_hit_points()
    fig = go.Figure()
    vat_label = "incl." if include_vat else "excl."

    # Draw unselected zones first, then the selected zone on top for crisp borders.
    draw_order = [z for z in ["SE1", "SE2", "SE3", "SE4"] if z != selected_zone] + [selected_zone]
    for z in draw_order:
        meta = ZONE_METADATA[z]
        is_selected = z == selected_zone
        city_names = ", ".join(name for name, *_ in meta["cities"])
        hover_text = f"<b>{meta['title']}</b><br>Cities: {city_names}"
        if is_selected:
            hover_text += f"<br>Today's avg spot ({vat_label} VAT): <b>{display_spot:.1f} öre/kWh</b>"
        else:
            hover_text += "<br><i>Click to select this zone</i>"

        for poly in zones_geo[z]:
            xs = [pt[0] for pt in poly] + [poly[0][0]]
            ys = [pt[1] for pt in poly] + [poly[0][1]]
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=ys,
                    mode="lines",
                    fill="toself",
                    fillcolor=meta["fill"] if is_selected else "rgba(148, 163, 184, 0.22)",
                    line=dict(
                        color=meta["color"] if is_selected else "rgba(148, 163, 184, 0.65)",
                        width=2.5 if is_selected else 1.0,
                    ),
                    text=hover_text,
                    hoverinfo="text",
                    hoveron="fills",
                    showlegend=False,
                )
            )

        # Transparent interior points allow clicking anywhere inside a zone polygon
        hx, hy = hit_points[z]
        fig.add_trace(
            go.Scatter(
                x=hx,
                y=hy,
                mode="markers",
                customdata=[z] * len(hx),
                marker=dict(size=24, color="rgba(0,0,0,0.001)"),
                selected=dict(marker=dict(opacity=0.001)),
                unselected=dict(marker=dict(opacity=0.001)),
                hovertext=[hover_text] * len(hx),
                hoverinfo="text",
                showlegend=False,
            )
        )

    # Zone code labels
    for z, meta in ZONE_METADATA.items():
        is_selected = z == selected_zone
        lx, ly = meta["label_pos"]
        fig.add_trace(
            go.Scatter(
                x=[lx],
                y=[ly],
                mode="text",
                text=[f"<b>{z}</b>" if is_selected else z],
                textfont=dict(
                    size=18 if is_selected else 13,
                    color=meta["text_color"] if is_selected else "rgba(100, 116, 139, 0.9)",
                ),
                hoverinfo="skip",
                showlegend=False,
            )
        )

    # City markers and outside callout labels with thread lines for the selected zone
    for z, meta in ZONE_METADATA.items():
        is_selected = z == selected_zone
        c_names = [c[0] for c in meta["cities"]]
        c_xs = [c[1] for c in meta["cities"]]
        c_ys = [c[2] for c in meta["cities"]]

        if is_selected:
            for name, cx, cy, lx, ly, side in meta["cities"]:
                elbow_x = lx - 2.5 if side == "right" else lx + 2.5
                text_x = lx + 0.8 if side == "right" else lx - 0.8
                text_pos = "middle right" if side == "right" else "middle left"

                # Thread line from city location on the map to the outside label
                fig.add_trace(
                    go.Scatter(
                        x=[cx, elbow_x, lx],
                        y=[cy, ly, ly],
                        mode="lines",
                        line=dict(color=meta["color"], width=1.4),
                        hoverinfo="skip",
                        showlegend=False,
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=[text_x],
                        y=[ly],
                        mode="text",
                        text=[f"<b>{name}</b>"],
                        textposition=text_pos,
                        textfont=dict(size=12),
                        hoverinfo="skip",
                        showlegend=False,
                    )
                )

        fig.add_trace(
            go.Scatter(
                x=c_xs,
                y=c_ys,
                mode="markers",
                customdata=[z] * len(c_xs),
                marker=dict(
                    size=8 if is_selected else 5,
                    color="#ffffff" if is_selected else "rgba(100, 116, 139, 0.6)",
                    line=dict(color=meta["color"], width=1.8) if is_selected else dict(width=0),
                ),
                selected=dict(marker=dict(opacity=1.0)),
                unselected=dict(marker=dict(opacity=1.0)),
                hovertext=[f"{name} ({z})" for name in c_names],
                hoverinfo="text",
                showlegend=False,
            )
        )

    fig.update_layout(
        height=540,
        margin=dict(l=4, r=4, t=4, b=4),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        clickmode="event+select",
        xaxis=dict(visible=False, fixedrange=True, range=[-20, 60]),
        yaxis=dict(visible=False, fixedrange=True, scaleanchor="x", scaleratio=1, range=[-3, 103]),
    )
    return fig


def calculate_monthly_costs(
    df: pd.DataFrame,
    avg_spot_ore_excl_vat: float,
    monthly_kwh: float,
    include_vat: bool,
    apply_first_year_promo: bool,
) -> pd.DataFrame:
    out = df.copy()
    vat_mult = VAT_RATE if include_vat else 1.0

    # Fixed monthly fee in the sheet is stored incl. VAT
    base_fee = (
        out["Monthly_fee_kr_incl_VAT"]
        if include_vat
        else out["Monthly_fee_kr_incl_VAT"] / VAT_RATE
    )

    if apply_first_year_promo:
        promo_months = out["Promo_free_months"].fillna(0).clip(0, 12)
        out["Fixed Fee (kr/mo)"] = base_fee * ((12 - promo_months) / 12)
    else:
        out["Fixed Fee (kr/mo)"] = base_fee

    out["Spot Cost (kr/mo)"] = (avg_spot_ore_excl_vat * vat_mult * monthly_kwh) / 100
    out["Markup Cost (kr/mo)"] = (out["Markup_ore_excl_VAT"] * vat_mult * monthly_kwh) / 100
    out["Total (kr/mo)"] = (
        out["Spot Cost (kr/mo)"] + out["Markup Cost (kr/mo)"] + out["Fixed Fee (kr/mo)"]
    )
    out["Avg Price (öre/kWh)"] = (out["Total (kr/mo)"] / monthly_kwh) * 100
    return out.sort_values("Total (kr/mo)").reset_index(drop=True)


# --- Header ---
st.title("⚡ Swedish Electricity Provider Comparator")
st.caption(
    "All Swedish providers buy from the same Nord Pool spot market. "
    "Compare what actually differs: **påslag (markup)** and **monthly fee**."
)

# --- Sidebar Controls ---
if "zone" not in st.session_state:
    st.session_state["zone"] = "SE3"

with st.sidebar:
    st.header("Your Settings")
    zone = st.selectbox(
        "Electricity Zone",
        ["SE1", "SE2", "SE3", "SE4"],
        key="zone",
        help="SE3 covers Västerås & Stockholm (or click a zone on the map)",
    )
    preset = st.radio(
        "Quick usage preset",
        ["Apartment (200 kWh/mo)", "Small house (500 kWh/mo)", "Villa / EV (1,500 kWh/mo)", "Custom"],
        index=0,
    )
    preset_map = {
        "Apartment (200 kWh/mo)": 200,
        "Small house (500 kWh/mo)": 500,
        "Villa / EV (1,500 kWh/mo)": 1500,
    }
    default_kwh = preset_map.get(preset, 500)
    monthly_kwh = st.slider("Monthly consumption (kWh)", 50, 3000, default_kwh, step=50)
    include_vat = st.toggle("Include VAT (25%)", value=True)
    apply_promo = st.toggle("Include 1st-year fee promos", value=False)

    st.divider()
    if st.button("🔄 Refresh live data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.caption(
        "Spot prices from [elprisetjustnu.se](https://www.elprisetjustnu.se/elpris-api) "
        "(15-min intervals). Provider fees are read from `providers.csv` and "
        "updated weekly via GitHub Actions."
    )

# --- Load Data ---
today_se = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
try:
    spot_df = fetch_spot_prices(zone, today_se)
    avg_spot_ore = float(spot_df["öre_per_kwh"].mean())
    spot_loaded = True
except Exception as e:
    st.warning(f"Could not fetch live spot prices ({e}). Using manual fallback of 100 öre/kWh excl. VAT.")
    spot_df = pd.DataFrame()
    avg_spot_ore = 100.0
    spot_loaded = False

providers_df = load_providers()
last_updated_values = (
    providers_df["Last_updated"].dropna().astype(str).str.strip()
    if "Last_updated" in providers_df.columns
    else pd.Series(dtype=str)
)
latest_updated = (
    last_updated_values[last_updated_values != ""].max()
    if not last_updated_values[last_updated_values != ""].empty
    else "N/A"
)

# --- KPI Strip & Zone Map ---
display_spot = avg_spot_ore * (VAT_RATE if include_vat else 1.0)
zone_info = ZONE_METADATA[zone]

info_col, map_col = st.columns([1.25, 1], vertical_alignment="center")

with info_col:
    k1, k2 = st.columns(2)
    k1.metric("Zone", zone)
    k2.metric(
        f"Today's Avg Spot ({'incl.' if include_vat else 'excl.'} VAT)",
        f"{display_spot:.1f} öre/kWh",
    )
    k3, k4 = st.columns(2)
    k3.metric("Your Monthly Usage", f"{monthly_kwh:,} kWh")
    k4.metric("Provider Fees Updated", latest_updated)

    st.info(f"**{zone_info['title']}** — {zone_info['summary']}")
    st.caption(f"Provider fee data loaded from `providers.csv` (latest update: {latest_updated}).")

with map_col:
    map_key = f"zone_map_{zone}"

    def _on_map_select(widget_key: str = map_key) -> None:
        sel = st.session_state.get(widget_key, {}).get("selection", {})
        points = sel.get("points", [])
        if not points:
            return
        clicked = points[-1].get("customdata")
        if isinstance(clicked, list) and clicked:
            clicked = clicked[0]
        if clicked in ZONE_METADATA:
            st.session_state["zone"] = clicked

    st.plotly_chart(
        build_sweden_zone_map(zone, display_spot, include_vat),
        key=map_key,
        on_select=_on_map_select,
        selection_mode="points",
        use_container_width=True,
        config={"displayModeBar": False},
    )
    st.markdown(
        "<p style='text-align: center; font-size: 0.875rem; opacity: 0.7; margin-top: -0.5rem;'>"
        "Click any zone on the map to select it.</p>",
        unsafe_allow_html=True,
    )

# --- Editable Provider Table ---
st.subheader("1. Providers & Fees (editable — add your own offer!)")
edited_providers = st.data_editor(
    providers_df,
    num_rows="dynamic",
    use_container_width=True,
    hide_index=True,
    column_config={
        "Markup_ore_excl_VAT": st.column_config.NumberColumn(
            "Markup (öre/kWh, excl. VAT)", format="%.2f", min_value=0.0
        ),
        "Monthly_fee_kr_incl_VAT": st.column_config.NumberColumn(
            "Monthly Fee (kr, incl. VAT)", format="%.0f", min_value=0.0
        ),
        "Promo_free_months": st.column_config.NumberColumn(
            "Free Promo Months", min_value=0, max_value=24, step=1
        ),
        "Last_updated": st.column_config.TextColumn("Last Updated"),
        "Notes": st.column_config.TextColumn("Notes"),
    },
)

clean_providers = edited_providers.dropna(
    subset=["Provider", "Markup_ore_excl_VAT", "Monthly_fee_kr_incl_VAT"]
)

if not clean_providers.empty:
    results = calculate_monthly_costs(
        clean_providers, avg_spot_ore, monthly_kwh, include_vat, apply_promo
    )

    best = results.iloc[0]
    worst = results.iloc[-1]
    savings = worst["Total (kr/mo)"] - best["Total (kr/mo)"]

    st.success(
        f"**Cheapest for {monthly_kwh:,} kWh/mo:** {best['Provider']} "
        f"(**{best['Total (kr/mo)']:.0f} kr/mo**) — saves **{savings:.0f} kr/mo** "
        f"({savings * 12:.0f} kr/yr) vs. {worst['Provider']}."
    )

    tab1, tab2, tab3 = st.tabs(
        ["📊 Cost Comparison", "📈 Break-even Curve", "⏱ Today's 15-min Spot Price"]
    )

    with tab1:
        chart_df = results.melt(
            id_vars="Provider",
            value_vars=["Spot Cost (kr/mo)", "Markup Cost (kr/mo)", "Fixed Fee (kr/mo)"],
            var_name="Component",
            value_name="SEK",
        )
        fig = px.bar(
            chart_df,
            x="SEK",
            y="Provider",
            color="Component",
            orientation="h",
            title=f"Estimated Monthly Cost Breakdown ({zone}, {monthly_kwh:,} kWh/mo)",
            color_discrete_map={
                "Spot Cost (kr/mo)": "#3b82f6",
                "Markup Cost (kr/mo)": "#f59e0b",
                "Fixed Fee (kr/mo)": "#ef4444",
            },
        )
        fig.update_layout(yaxis={"categoryorder": "total ascending"}, legend_title_text="")
        st.plotly_chart(fig, use_container_width=True)

        st.dataframe(
            results[
                [
                    "Provider",
                    "Spot Cost (kr/mo)",
                    "Markup Cost (kr/mo)",
                    "Fixed Fee (kr/mo)",
                    "Total (kr/mo)",
                    "Avg Price (öre/kWh)",
                ]
            ],
            use_container_width=True,
            hide_index=True,
            column_config={
                "Spot Cost (kr/mo)": st.column_config.NumberColumn(format="%.0f kr"),
                "Markup Cost (kr/mo)": st.column_config.NumberColumn(format="%.0f kr"),
                "Fixed Fee (kr/mo)": st.column_config.NumberColumn(format="%.0f kr"),
                "Total (kr/mo)": st.column_config.NumberColumn(format="%.0f kr"),
                "Avg Price (öre/kWh)": st.column_config.NumberColumn(format="%.1f öre"),
            },
        )

    with tab2:
        kwh_range = list(range(100, 2600, 100))
        rows = []
        for kwh in kwh_range:
            sim = calculate_monthly_costs(
                clean_providers, avg_spot_ore, kwh, include_vat, apply_promo
            )
            for _, r in sim.iterrows():
                rows.append(
                    {
                        "Monthly kWh": kwh,
                        "Provider": r["Provider"],
                        "Total (kr/mo)": r["Total (kr/mo)"],
                    }
                )
        breakeven_df = pd.DataFrame(rows)
        fig_be = px.line(
            breakeven_df,
            x="Monthly kWh",
            y="Total (kr/mo)",
            color="Provider",
            title="How Total Monthly Cost Scales with Usage",
        )
        fig_be.add_vline(
            x=monthly_kwh,
            line_dash="dash",
            line_width=2.5,
            line_color="#e11d48",
            annotation_text=f"You ({monthly_kwh:,} kWh)",
            annotation_position="top",
            annotation_font=dict(color="#ffffff", size=12),
            annotation_bgcolor="#e11d48",
            annotation_borderpad=4,
        )
        st.plotly_chart(fig_be, use_container_width=True)

    with tab3:
        if spot_loaded and not spot_df.empty:
            plot_spot = spot_df.sort_values("time_start").copy()
            plot_spot["Price"] = plot_spot["öre_per_kwh"] * (VAT_RATE if include_vat else 1.0)
            vat_label = "incl." if include_vat else "excl."
            zone_color = zone_info["color"]
            fill_rgba = zone_info["fill"].replace("0.85)", "0.18)")

            fig_spot = go.Figure()
            fig_spot.add_trace(
                go.Scatter(
                    x=plot_spot["time_start"],
                    y=plot_spot["Price"],
                    mode="lines",
                    name="Spot Price",
                    line=dict(color=zone_color, width=2.5, shape="hv"),
                    fill="tozeroy",
                    fillcolor=fill_rgba,
                    hovertemplate="%{x|%H:%M}: <b>%{y:.1f} öre/kWh</b><extra></extra>",
                )
            )

            # Highlight cheapest and peak 15-minute intervals
            min_row = plot_spot.loc[plot_spot["Price"].idxmin()]
            max_row = plot_spot.loc[plot_spot["Price"].idxmax()]
            fig_spot.add_trace(
                go.Scatter(
                    x=[min_row["time_start"], max_row["time_start"]],
                    y=[min_row["Price"], max_row["Price"]],
                    mode="markers+text",
                    text=[
                        f"Low: {min_row['Price']:.1f}",
                        f"Peak: {max_row['Price']:.1f}",
                    ],
                    textposition=["bottom center", "top center"],
                    marker=dict(size=9, color=["#10b981", "#e11d48"]),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )

            # Daily average reference line
            fig_spot.add_hline(
                y=display_spot,
                line_dash="dot",
                line_width=1.8,
                line_color="#64748b",
                annotation_text=f"Avg: {display_spot:.1f}",
                annotation_position="top right",
            )

            # Current Stockholm time marker (using a Scatter trace avoids Plotly datetime vline bugs)
            now_se = datetime.now(ZoneInfo("Europe/Stockholm"))
            day_end = plot_spot["time_start"].max() + pd.Timedelta(minutes=15)
            if plot_spot["time_start"].min() <= now_se < day_end:
                current_price = float(plot_spot.loc[plot_spot["time_start"] <= now_se].iloc[-1]["Price"])
                y_top = float(max(plot_spot["Price"].max(), display_spot) * 1.12)
                fig_spot.add_trace(
                    go.Scatter(
                        x=[now_se, now_se],
                        y=[0, y_top],
                        mode="lines",
                        name="Now",
                        line=dict(color="#e11d48", width=1.8, dash="dash"),
                        hoverinfo="skip",
                        showlegend=False,
                    )
                )
                fig_spot.add_trace(
                    go.Scatter(
                        x=[now_se],
                        y=[current_price],
                        mode="markers",
                        marker=dict(size=9, color="#e11d48", line=dict(color="#ffffff", width=1.5)),
                        hovertemplate=f"Now (%{{x|%H:%M}}): <b>{current_price:.1f} öre/kWh</b><extra></extra>",
                        showlegend=False,
                    )
                )
                fig_spot.add_annotation(
                    x=now_se,
                    y=y_top,
                    text=f"Now: {current_price:.1f}",
                    showarrow=False,
                    yanchor="bottom",
                    font=dict(color="#ffffff", size=11),
                    bgcolor="#e11d48",
                    borderpad=3,
                )

            fig_spot.update_layout(
                title=f"Today's 15-Minute Spot Price — {zone} ({today_se})",
                xaxis_title="Time (Europe/Stockholm)",
                yaxis_title=f"öre/kWh ({vat_label} VAT)",
                hovermode="x unified",
                showlegend=False,
                margin=dict(t=55, b=40),
            )
            fig_spot.update_xaxes(tickformat="%H:%M", showgrid=True)
            fig_spot.update_yaxes(rangemode="tozero", showgrid=True)
            st.plotly_chart(fig_spot, use_container_width=True)
        else:
            st.info("Live spot data is currently unavailable.")

st.caption(
    "Disclaimer: Excludes grid fees (*elnätsavgift*), energy tax (*energiskatt*), "
    "and any provider-specific monthly balancing fees (*rörliga kostnader*). "
    "Always verify current contract terms on each provider's website."
)