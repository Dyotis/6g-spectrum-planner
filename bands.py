"""
Candidate 6G spectrum bands and deployment presets.

Bands under study for 6G (WRC-23 / WRC-27 candidate bands):
  - n105  ~600 MHz  : low-band coverage layer (FDD)
  - Upper 6 GHz     : 6425-7125 MHz, centre 6.775 GHz (IMT-identified, WRC-23)
  - 7-8 GHz         : 7.1-8.4 GHz, centre 7.75 GHz   (under study, WRC-27 AI 1.7)

Services modelled:
  - "mobile"   : urban macro (UMa NLOS), handset UE
  - "fwa"      : rural macro (RMa LOS), rooftop CPE  (Fixed Wireless Access)
  - "fwa_long" : extended-range LOS (ext_los) for FWA beyond RMa's 10 km cap

Antenna config reflects physics: 128T128R is realistic at 6-8 GHz where the
panel is small; at 600 MHz the wavelength is ~0.45 m, so a modest 8T8R panel is
assumed instead. Override any field per trial as needed.
"""

from radio import Scenario

# centre frequency (GHz), channel BW (Hz), label
BANDS = {
    "n105_600MHz": dict(fc_ghz=0.660, bw_hz=20e6,  label="n105 ~600 MHz (FDD)"),
    "upper6GHz":   dict(fc_ghz=6.775, bw_hz=100e6, label="6425-7125 MHz"),
    "band7_8GHz":  dict(fc_ghz=7.750, bw_hz=100e6, label="7.1-8.4 GHz"),
}

# elements per band (massive-MIMO panel feasible at higher bands only)
_ELEMENTS = {"n105_600MHz": 8, "upper6GHz": 128, "band7_8GHz": 128}

# SU-MIMO spatial streams to a single user (more antennas -> more layers)
_LAYERS = {"n105_600MHz": 2, "upper6GHz": 4, "band7_8GHz": 4}


def _mobile(key):
    b = BANDS[key]
    return Scenario(
        name=f"{b['label']} / mobile (UMa NLOS)",
        fc_ghz=b["fc_ghz"], bw_hz=b["bw_hz"], model="uma_nlos",
        bs_tx_power_dbm=49.0,
        n_elements=_ELEMENTS[key], element_gain_dbi=6.0,
        n_layers=_LAYERS[key],
        ue_tx_power_dbm=23.0, ue_gain_dbi=0.0, ue_nf_db=7.0,
        shadow_margin_db=7.0, penetration_db=18.0,  # outdoor-to-indoor
        body_interference_db=3.0, required_sinr_db=-3.0,
        geom=dict(h_bs=25.0, h_ut=1.5),
    )


def _fwa(key):
    b = BANDS[key]
    return Scenario(
        name=f"{b['label']} / FWA (RMa LOS)",
        fc_ghz=b["fc_ghz"], bw_hz=b["bw_hz"], model="rma_los",
        bs_tx_power_dbm=49.0,
        n_elements=_ELEMENTS[key], element_gain_dbi=6.0,
        n_layers=_LAYERS[key],
        ue_tx_power_dbm=26.0, ue_gain_dbi=14.0, ue_nf_db=6.0,  # rooftop CPE
        shadow_margin_db=6.0, penetration_db=0.0,              # outdoor CPE
        body_interference_db=3.0, required_sinr_db=-1.0,
        geom=dict(h_bs=35.0, h_ut=10.0, h=5.0, w=20.0),
    )


def _fwa_long(key):
    b = BANDS[key]
    return Scenario(
        name=f"{b['label']} / FWA long-range (ext-LOS)",
        fc_ghz=b["fc_ghz"], bw_hz=b["bw_hz"], model="ext_los",
        bs_tx_power_dbm=49.0,
        n_elements=_ELEMENTS[key], element_gain_dbi=6.0,
        n_layers=_LAYERS[key],
        ue_tx_power_dbm=26.0, ue_gain_dbi=16.0, ue_nf_db=6.0,  # high-gain CPE
        shadow_margin_db=6.0, penetration_db=0.0,
        body_interference_db=3.0, required_sinr_db=-1.0,
        geom=dict(h_bs=35.0, h_ut=10.0, clutter_db=12.0),
    )


def build_scenarios(service="mobile"):
    builder = {"mobile": _mobile, "fwa": _fwa, "fwa_long": _fwa_long}[service]
    return [builder(k) for k in BANDS]
