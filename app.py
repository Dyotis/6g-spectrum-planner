"""
6G Spectrum Band Planner - Streamlit GUI.

A front-end over the existing toolkit: it imports the same compute functions the
CLI uses (propagation / radio / bands / syslevel / mu_mimo) and wires them to
sliders, tabs, KPI tiles and interactive charts. No physics lives here - this is
purely the UI layer.

Run:  streamlit run app.py
"""

from datetime import date

import pandas as pd
import streamlit as st
import altair as alt

from bands import BANDS, build_scenarios
from propagation import MODELS, gaseous_atten_db_per_km, rain_atten_db_per_km
from radio import evaluate
from syslevel import simulate, stats
from mu_mimo import sweep, summarise, pc_ceiling_db

alt.data_transformers.disable_max_rows()
st.set_page_config(page_title="6G Spectrum Band Planner", layout="wide")

# Reclaim the empty strip Streamlit reserves for the (now-hidden) header toolbar.
st.markdown(
    "<style>"
    "[data-testid='stHeader']{height:0rem;}"
    "[data-testid='stMainBlockContainer'],.block-container"
    "{padding-top:2rem;padding-bottom:1.5rem;}"
    "</style>", unsafe_allow_html=True)

BAND_LABELS = {k: v["label"] for k, v in BANDS.items()}
LABEL_TO_KEY = {v: k for k, v in BAND_LABELS.items()}


# ----------------------------------------------------------------- helpers
def scenario_for(band_key, service, ov_items):
    scn = next(s for s in build_scenarios(service)
               if s.fc_ghz == BANDS[band_key]["fc_ghz"])
    for k, v in ov_items:
        if v is not None and hasattr(scn, k):
            setattr(scn, k, v)
    return scn


@st.cache_data(show_spinner=False)
def compute_bands(service, ov_items, area):
    rows = []
    for key in BANDS:
        scn = scenario_for(key, service, ov_items)
        rows.append(evaluate(scn, deploy_area_km2=area))
    return rows


@st.cache_data(show_spinner=False)
def compute_pathloss(service, ov_items, dmax_m=8000.0, n=120):
    recs = []
    for key in BANDS:
        scn = scenario_for(key, service, ov_items)
        extra = (gaseous_atten_db_per_km(scn.fc_ghz)
                 + rain_atten_db_per_km(scn.fc_ghz, scn.rain_rate_mmph))
        for i in range(n):
            d = 10.0 + (dmax_m - 10.0) * i / (n - 1)
            pl = MODELS[scn.model](d, scn.fc_ghz, **scn.geom) + extra * (d / 1000.0)
            recs.append({"Distance (km)": d / 1000.0, "Path loss (dB)": pl,
                         "Band": BAND_LABELS[key]})
    return pd.DataFrame(recs)


@st.cache_data(show_spinner=False)
def compute_syslevel(band_key, service, ov_items, isd, bf_iso, grid):
    scn = scenario_for(band_key, service, ov_items)
    sites, heat, centre, span = simulate(scn, isd, grid=grid, bf_isolation_db=bf_iso)
    return sites, heat, centre, span, stats(scn, centre), scn.required_sinr_db


@st.cache_data(show_spinner=False)
def compute_mumimo(band_key, service, ov_items, isd, bf_iso, grid, kmax, mu_eff, pilot_reuse):
    scn = scenario_for(band_key, service, ov_items)
    _sites, _heat, centre, _span = simulate(scn, isd, grid=grid, bf_isolation_db=bf_iso)
    rows = sweep(scn, centre, kmax, mu_eff, pc_ceiling_db(pilot_reuse))
    su, best, gain, per_user = summarise(scn, rows)
    return rows, su, best, gain, per_user, scn.n_elements, scn.n_layers


@st.cache_data(show_spinner="Building PDF report…")
def cached_report(service, isd, bf_iso, mu_eff, rain, area, kmax,
                  tx_power, elem_gain, ue_gain, penetration, pilot_reuse, date_str):
    from report import build_report_bytes
    return build_report_bytes(
        service=service, isd=isd, bf_iso=bf_iso, mu_eff=mu_eff, rain=rain,
        area=area, kmax=kmax, tx_power=tx_power, elem_gain=elem_gain,
        ue_gain=ue_gain, penetration=penetration, pilot_reuse=pilot_reuse,
        date_str=date_str)


# -------------------------------------------------------------- sidebar UI
st.sidebar.title("6G Spectrum Band Planner")
st.sidebar.caption("TR 38.901 + ITU-R models. Estimates, not a field trial.")

service = st.sidebar.selectbox(
    "Service", ["mobile", "fwa", "fwa_long"],
    format_func=lambda s: {"mobile": "Mobile (UMa)", "fwa": "FWA (RMa)",
                           "fwa_long": "FWA long-range (ext-LOS)"}[s])
band_label = st.sidebar.selectbox("Band (map / MU-MIMO tabs)", list(BAND_LABELS.values()),
                                  index=1)
band_key = LABEL_TO_KEY[band_label]

with st.sidebar.expander("Deployment", expanded=True):
    isd = st.slider("Inter-site distance (m)", 100, 3000, 500, 50)
    area = st.slider("Deployment area (km²)", 100, 5000, 1000, 100)

with st.sidebar.expander("Base station"):
    tx_power = st.slider("Tx power (dBm)", 30, 55, 49, 1)
    antennas = st.select_slider("Antennas (single-band tabs)",
                                options=[4, 8, 16, 32, 64, 128, 256], value=128)
    elem_gain = st.slider("Element gain (dBi)", 3, 10, 6, 1)

with st.sidebar.expander("UE / CPE & margins"):
    ue_gain = st.slider("UE antenna gain (dBi)", 0, 20, 0 if service == "mobile" else 14, 1)
    penetration = st.slider("Penetration loss (dB)", 0, 30, 18 if service == "mobile" else 0, 1)

with st.sidebar.expander("Environment"):
    rain = st.slider("Rain rate (mm/h)", 0, 100, 0, 5)

with st.sidebar.expander("⚙ Calibration knobs (tune to trial data)", expanded=True):
    st.caption("These are NOT physics constants — calibrate against measurements.")
    bf_iso = st.slider("bf_isolation (dB): 0=reuse-1 … 21=ideal", 0, 21, 12, 1)
    mu_eff = st.slider("MU-MIMO efficiency", 0.4, 1.0, 0.75, 0.05)
    kmax = st.slider("Max MU layers (K)", 2, 32, 16, 1)
    pilot_reuse = st.slider("Pilot reuse (contamination): 0=off … higher=cleaner",
                            0, 7, 3, 1)

grid = st.sidebar.select_slider("Map resolution", options=[41, 61, 81], value=61)

# override bundles (hashable tuples for the cache)
ov_global = (("bs_tx_power_dbm", float(tx_power)), ("element_gain_dbi", float(elem_gain)),
             ("ue_gain_dbi", float(ue_gain)), ("penetration_db", float(penetration)),
             ("rain_rate_mmph", float(rain)))
ov_single = ov_global + (("n_elements", int(antennas)),)


# --------------------------------------------------------------- main tabs
st.title("6G Spectrum Band Planner")
tab_cmp, tab_map, tab_mu, tab_rep = st.tabs(
    ["📊 Band comparison", "🗺 Coverage map", "📡 MU-MIMO capacity", "📄 Report"])


# ---- Tab 1: band comparison
with tab_cmp:
    rows = compute_bands(service, ov_global, area)
    best = max(rows, key=lambda r: r["rate_peak_mbps"])
    longest = max(rows, key=lambda r: r["cell_range_m"])
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Best peak rate", f"{best['rate_peak_mbps']/1000:.1f} Gbps",
              best["scenario"].split(" /")[0], delta_color="off")
    k2.metric("Longest reach", f"{longest['cell_range_m']/1000:.2f} km",
              longest["scenario"].split(" /")[0], delta_color="off")
    k3.metric("Limiting link", rows[0]["limiting_link"])
    k4.metric("Bands compared", str(len(rows)))

    df = pd.DataFrame([{
        "Band": r["scenario"].split(" /")[0],
        "fc (GHz)": round(r["fc_ghz"], 3),
        "BW (MHz)": round(r["bw_mhz"]),
        "Array gain (dBi)": round(r["bs_array_gain_dbi"], 1),
        "Range (km)": round(r["cell_range_m"] / 1000, 2),
        "Edge SINR (dB)": round(r["sinr_edge_db"], 1),
        "Edge Mbps": round(r["rate_edge_mbps"]),
        "Peak Mbps": round(r["rate_peak_mbps"]),
        "Sites/100km²": round(r["sites_per_100km2"], 1),
        "Sites/area": r.get("sites_for_area", "—"),
        "Capped*": "yes" if r["range_capped_at_model_validity"] else "",
    } for r in rows])
    st.dataframe(df, width="stretch", hide_index=True)
    if any(r["range_capped_at_model_validity"] for r in rows):
        st.caption("*range capped at TR 38.901 validity (UMa 5 km / RMa 10 km) — "
                   "true reach larger; needs P.1812/field data.")

    c1, c2 = st.columns(2)
    with c1:
        pl_df = compute_pathloss(service, ov_global)
        chart = alt.Chart(pl_df).mark_line().encode(
            x="Distance (km):Q", y=alt.Y("Path loss (dB):Q", scale=alt.Scale(zero=False)),
            color="Band:N", tooltip=["Band", "Distance (km)", "Path loss (dB)"]
        ).properties(height=320, title="Path loss vs distance")
        st.altair_chart(chart, width="stretch")
    with c2:
        rng_df = pd.DataFrame([{"Band": r["scenario"].split(" /")[0],
                                "Range (km)": r["cell_range_m"] / 1000} for r in rows])
        bar = alt.Chart(rng_df).mark_bar().encode(
            x="Band:N", y="Range (km):Q", color="Band:N",
            tooltip=["Band", "Range (km)"]).properties(height=320, title="Cell range by band")
        st.altair_chart(bar, width="stretch")


# ---- Tab 2: coverage map
with tab_map:
    sites, heat, centre, span, st_stats, req_sinr = compute_syslevel(
        band_key, service, ov_single, isd, bf_iso, grid)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Coverage", f"{st_stats['coverage_pct']:.1f}%", f"SINR ≥ {req_sinr:.0f} dB")
    k2.metric("Median SINR", f"{st_stats['sinr_p50_db']:.1f} dB")
    k3.metric("Cell-edge SINR", f"{st_stats['sinr_p5_db']:.1f} dB")
    k4.metric("Edge rate", f"{st_stats['rate_edge_mbps']:.0f} Mbps")

    c1, c2 = st.columns([3, 2])
    with c1:
        hdf = pd.DataFrame([{"x": x / 1000, "y": y / 1000, "SINR (dB)": s}
                            for (x, y, s, _serv) in heat])
        heatmap = alt.Chart(hdf).mark_rect().encode(
            x=alt.X("x:Q", bin=alt.Bin(maxbins=grid), title="x (km)"),
            y=alt.Y("y:Q", bin=alt.Bin(maxbins=grid), title="y (km)"),
            color=alt.Color("mean(SINR (dB)):Q",
                            scale=alt.Scale(scheme="turbo", domain=[-10, 30])),
            tooltip=[alt.Tooltip("mean(SINR (dB)):Q", format=".1f")])
        sdf = pd.DataFrame([{"x": sx / 1000, "y": sy / 1000} for (sx, sy) in sites])
        marks = alt.Chart(sdf).mark_point(color="white", filled=True, size=55,
                                          stroke="black").encode(x="x:Q", y="y:Q")
        st.altair_chart((heatmap + marks).properties(height=460,
                        title=f"Downlink SINR — {band_label} ({service})"),
                        width="stretch")
    with c2:
        n = len(centre)
        cdf_df = pd.DataFrame({"SINR (dB)": sorted(centre),
                               "CDF": [(i + 1) / n for i in range(n)]})
        cdf = alt.Chart(cdf_df).mark_line(color="#1f6feb").encode(
            x="SINR (dB):Q", y=alt.Y("CDF:Q", axis=alt.Axis(format="%")),
            tooltip=["SINR (dB)", alt.Tooltip("CDF:Q", format=".0%")]
        ).properties(height=460, title="Centre-cell SINR CDF")
        st.altair_chart(cdf, width="stretch")
    st.caption(f"19-site network, ISD={isd} m. Interferers at array_gain − "
               f"{bf_iso} dB (bf_isolation). Median SINR, no shadow fading.")


# ---- Tab 3: MU-MIMO
with tab_mu:
    rows, su, best, gain, per_user, M, n_layers = compute_mumimo(
        band_key, service, ov_single, isd, bf_iso, grid, kmax, mu_eff, pilot_reuse)
    at_cap = best["k"] == rows[-1]["k"]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("SU baseline", f"{su['cell_tput_mbps']/1000:.2f} Gbps", f"K={su['k']}")
    k2.metric("MU best-in-cap" if at_cap else "MU optimum",
              f"{best['cell_tput_mbps']/1000:.2f} Gbps", f"K={best['k']}")
    k3.metric("MU-MIMO gain", f"{gain:.1f}×")
    k4.metric("Per-user rate", f"{per_user:.0f} Mbps")

    cap_df = pd.DataFrame([{"K (streams)": r["k"],
                            "Cell capacity (Gbps)": r["cell_tput_mbps"] / 1000,
                            "SINR/stream (dB)": r["median_sinr_mu_db"]} for r in rows])
    line = alt.Chart(cap_df).mark_line(point=True, color="#1f6feb").encode(
        x="K (streams):Q", y="Cell capacity (Gbps):Q",
        tooltip=["K (streams)", "Cell capacity (Gbps)", "SINR/stream (dB)"])
    rule_su = alt.Chart(pd.DataFrame({"k": [su["k"]]})).mark_rule(
        color="#cf222e", strokeDash=[4, 3]).encode(x="k:Q")
    rule_mu = alt.Chart(pd.DataFrame({"k": [best["k"]]})).mark_rule(
        color="#2da44e", strokeDash=[4, 3]).encode(x="k:Q")
    st.altair_chart((line + rule_su + rule_mu).properties(
        height=380, title=f"MU-MIMO cell capacity vs co-scheduled streams "
        f"(M={M}) — red=SU limit, green=MU best"), width="stretch")
    _pc = pc_ceiling_db(pilot_reuse)
    st.caption(f"Pilot-contamination ceiling: "
               f"{f'{_pc:.1f} dB (reuse {pilot_reuse})' if _pc else 'off'} — "
               "caps per-stream SINR no matter how many antennas.")
    if at_cap:
        st.info(f"Capacity still rising at K={best['k']} (the layer cap). With "
                f"M={M} antennas the cell is **MU-layer-limited**, not spatially "
                f"limited — real gNBs cap DL layers ~16. More layers raise cell "
                f"capacity but lower per-user rate.")


# ---- Tab 4: report
with tab_rep:
    st.subheader("Report / data pack")
    rows = compute_bands(service, ov_global, area)
    df = pd.DataFrame([{
        "Band": r["scenario"].split(" /")[0], "fc_GHz": round(r["fc_ghz"], 3),
        "BW_MHz": round(r["bw_mhz"]), "Range_km": round(r["cell_range_m"] / 1000, 2),
        "EdgeMbps": round(r["rate_edge_mbps"]), "PeakMbps": round(r["rate_peak_mbps"]),
        "Sites_per_100km2": round(r["sites_per_100km2"], 1),
        "Limiting_link": r["limiting_link"],
    } for r in rows])
    st.dataframe(df, width="stretch", hide_index=True)
    cdl, pdl = st.columns(2)
    cdl.download_button("⬇ Comparison CSV", df.to_csv(index=False),
                        file_name="6g_band_comparison.csv", mime="text/csv",
                        width="stretch")
    try:
        pdf_bytes = cached_report(service, isd, bf_iso, mu_eff, rain, area, kmax,
                                  float(tx_power), float(elem_gain), float(ue_gain),
                                  float(penetration), int(pilot_reuse),
                                  date.today().isoformat())
        pdl.download_button("⬇ Full PDF report", pdf_bytes,
                            file_name="6g_spectrum_report.pdf", mime="application/pdf",
                            width="stretch")
    except ModuleNotFoundError:
        pdl.warning("PDF needs fpdf2 — run: python -m pip install fpdf2")

    st.markdown(
        f"**Configuration:** service = `{service}`, ISD = {isd} m, "
        f"bf_isolation = {bf_iso} dB, mu_eff = {mu_eff}, rain = {rain} mm/h.\n\n"
        "**Reminder:** model estimates (3GPP TR 38.901, ITU-R P.676/P.838). "
        "Calibrate `bf_isolation` and `mu_eff` to field measurements before quoting.")
    st.caption("The PDF bundles the executive summary, all tables, native charts, "
               "assumptions and standards references — ready as a data pack.")

st.divider()
st.markdown(
    "<p style='text-align:center;color:#8a8a8a;font-size:0.85em'>"
    "Built by <a href='https://www.dyotis.com'>Dyotis Technologies</a> · "
    "www.dyotis.com</p>", unsafe_allow_html=True)
