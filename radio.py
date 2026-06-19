"""
Link budget, massive-MIMO array gain and coverage solver.

Given a Scenario (band + deployment + antenna config), compute:
  - BS effective array gain for a 128T128R (or other) panel
  - Maximum Allowable Path Loss (MAPL) for downlink and uplink
  - Cell range by inverting the TR 38.901 path-loss model (incl. gaseous +
    rain attenuation), then site density.

The uplink is frequently the coverage-limiting link, so the planner reports
both and takes the smaller range as the achievable cell.
"""

import math
from dataclasses import dataclass, field

from propagation import (MODELS, MODEL_VALIDITY_M,
                         gaseous_atten_db_per_km, rain_atten_db_per_km)


def thermal_noise_dbm(bw_hz, nf_db):
    """kTB noise floor + receiver noise figure, dBm. -174 dBm/Hz at ~290 K."""
    return -174.0 + 10.0 * math.log10(bw_hz) + nf_db


def array_gain_dbi(n_elements, element_gain_dbi):
    """
    Coherent array gain of an N-element panel beamformed toward one user:
    element gain + 10*log10(N). For 128 elements this adds ~21 dB over a
    single element (the headline benefit of 128T128R massive MIMO).
    """
    return element_gain_dbi + 10.0 * math.log10(n_elements)


@dataclass
class Scenario:
    name: str
    fc_ghz: float
    bw_hz: float
    model: str                       # key into propagation.MODELS

    # Base station
    bs_tx_power_dbm: float = 49.0     # total conducted power across the array
    n_elements: int = 128             # 128T128R massive MIMO
    element_gain_dbi: float = 6.0
    bs_feeder_loss_db: float = 0.5    # low for active antenna systems
    bs_nf_db: float = 3.5
    eirp_cap_dbm: float = None        # regulatory EIRP ceiling, if any

    # User equipment / CPE
    ue_tx_power_dbm: float = 23.0
    ue_gain_dbi: float = 0.0          # ~0 dBi handset, higher for FWA CPE
    ue_nf_db: float = 7.0

    # Margins (dB)
    shadow_margin_db: float = 7.0     # log-normal, ~50% cell-edge -> area
    penetration_db: float = 0.0       # building/vehicle entry loss
    body_interference_db: float = 3.0 # body loss + interference margin
    rain_rate_mmph: float = 0.0       # 0 = clear air; set for rain-fade study
    required_sinr_db: float = -3.0    # cell-edge target (coverage MCS)

    # Capacity model
    n_layers: int = 4                 # spatial streams (SU-MIMO) to the user
    overhead: float = 0.14            # control/reference/CP overhead fraction
    se_max_per_layer: float = 7.4     # link-adaptation ceiling, ~256-QAM r=5/6

    # Geometry passed to the propagation model
    geom: dict = field(default_factory=dict)

    # ---- derived ----
    def bs_array_gain(self):
        return array_gain_dbi(self.n_elements, self.element_gain_dbi)

    def bs_eirp_dbm(self):
        eirp = self.bs_tx_power_dbm + self.bs_array_gain() - self.bs_feeder_loss_db
        if self.eirp_cap_dbm is not None:
            eirp = min(eirp, self.eirp_cap_dbm)
        return eirp

    def total_margin_db(self):
        return self.shadow_margin_db + self.penetration_db + self.body_interference_db

    # ---- MAPL ----
    def mapl_downlink(self):
        noise = thermal_noise_dbm(self.bw_hz, self.ue_nf_db)
        rx_required = noise + self.required_sinr_db
        return (self.bs_eirp_dbm() + self.ue_gain_dbi
                - rx_required - self.total_margin_db())

    def mapl_uplink(self):
        # UE transmits; BS array provides receive beamforming gain.
        noise = thermal_noise_dbm(self.bw_hz, self.bs_nf_db)
        rx_required = noise + self.required_sinr_db
        ue_eirp = self.ue_tx_power_dbm + self.ue_gain_dbi
        return (ue_eirp + self.bs_array_gain() - self.bs_feeder_loss_db
                - rx_required - self.total_margin_db())


def _path_loss_fn(scn):
    pl_model = MODELS[scn.model]
    gas = gaseous_atten_db_per_km(scn.fc_ghz)
    rain = rain_atten_db_per_km(scn.fc_ghz, scn.rain_rate_mmph)

    def total_pl(d2d):
        return (pl_model(d2d, scn.fc_ghz, **scn.geom)
                + (gas + rain) * (d2d / 1000.0))

    return total_pl, gas, rain


def solve_range_m(scn, mapl, dmin=10.0, dmax=None):
    """Invert the (monotone) total path loss to find cell range at MAPL.

    dmax defaults to the model's TR 38.901 validity limit; a result at that
    limit means the link could reach further but the model no longer applies.
    """
    if dmax is None:
        dmax = MODEL_VALIDITY_M[scn.model]
    total_pl, _, _ = _path_loss_fn(scn)
    if total_pl(dmin) > mapl:
        return 0.0
    if total_pl(dmax) < mapl:
        return dmax
    lo, hi = dmin, dmax
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if total_pl(mid) < mapl:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def hex_site_area_km2(range_km):
    """3-sector hexagonal site area = (9*sqrt(3)/8) * R^2 ~= 1.95 * R^2."""
    return 1.9486 * range_km * range_km


def downlink_sinr_db(scn, d2d):
    """
    Median downlink SINR at distance d2d. Shadow margin is excluded (it is a
    coverage-probability buffer, not a median loss); penetration and the
    interference margin are applied. Good enough for first-order band ranking.
    """
    total_pl, _, _ = _path_loss_fn(scn)
    rx_dbm = (scn.bs_eirp_dbm() + scn.ue_gain_dbi - total_pl(d2d)
              - scn.penetration_db - scn.body_interference_db)
    noise = thermal_noise_dbm(scn.bw_hz, scn.ue_nf_db)
    return rx_dbm - noise


def downlink_rate_mbps(scn, d2d):
    """Throughput from SINR via capped Shannon x layers x (1-overhead)."""
    sinr_lin = 10.0 ** (downlink_sinr_db(scn, d2d) / 10.0)
    se = min(math.log2(1.0 + sinr_lin), scn.se_max_per_layer)
    rate_bps = se * scn.n_layers * scn.bw_hz * (1.0 - scn.overhead)
    return rate_bps / 1e6


def peak_rate_mbps(scn):
    """Cell-centre peak: link adaptation saturated at the SE ceiling."""
    rate_bps = (scn.se_max_per_layer * scn.n_layers * scn.bw_hz
                * (1.0 - scn.overhead))
    return rate_bps / 1e6


def evaluate(scn, deploy_area_km2=None):
    """Run the full link-budget + coverage calc for one scenario."""
    mapl_dl = scn.mapl_downlink()
    mapl_ul = scn.mapl_uplink()
    r_dl = solve_range_m(scn, mapl_dl)
    r_ul = solve_range_m(scn, mapl_ul)
    limiting = "UL" if r_ul < r_dl else "DL"
    r_cell = min(r_dl, r_ul)
    r_km = r_cell / 1000.0
    site_area = hex_site_area_km2(r_km)
    _, gas, rain = _path_loss_fn(scn)
    validity_m = MODEL_VALIDITY_M[scn.model]
    capped = r_cell >= 0.999 * validity_m
    # capacity at the cell edge (use 90% of range to stay inside the cell)
    edge_d = max(r_cell * 0.9, 10.0)
    sinr_edge = downlink_sinr_db(scn, edge_d)
    rate_edge = downlink_rate_mbps(scn, edge_d)
    rate_peak = peak_rate_mbps(scn)
    out = {
        "scenario": scn.name,
        "fc_ghz": scn.fc_ghz,
        "bw_mhz": scn.bw_hz / 1e6,
        "model": scn.model,
        "bs_array_gain_dbi": scn.bs_array_gain(),
        "bs_eirp_dbm": scn.bs_eirp_dbm(),
        "mapl_dl_db": mapl_dl,
        "mapl_ul_db": mapl_ul,
        "range_dl_m": r_dl,
        "range_ul_m": r_ul,
        "limiting_link": limiting,
        "cell_range_m": r_cell,
        "range_capped_at_model_validity": capped,
        "model_validity_m": validity_m,
        "n_layers": scn.n_layers,
        "sinr_edge_db": sinr_edge,
        "rate_edge_mbps": rate_edge,
        "rate_peak_mbps": rate_peak,
        "site_area_km2": site_area,
        "sites_per_100km2": (100.0 / site_area) if site_area > 0 else float("inf"),
        "gaseous_db_per_km": gas,
        "rain_db_per_km": rain,
    }
    if deploy_area_km2:
        out["sites_for_area"] = math.ceil(deploy_area_km2 / site_area) if site_area > 0 else float("inf")
        out["deploy_area_km2"] = deploy_area_km2
    return out
