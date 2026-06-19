"""
Large-scale propagation models for 6G spectrum band studies.

Models implemented (standard, citeable):
  - 3GPP TR 38.901 v17 path loss: UMa (urban macro) and RMa (rural macro),
    LOS and NLOS. Valid 0.5-100 GHz, which covers all candidate trial bands
    (0.6 GHz n105, 6.425-7.125 GHz, 7.1-8.4 GHz).
  - ITU-R P.676 gaseous (oxygen + water vapour) attenuation - simplified.
  - ITU-R P.838 rain specific attenuation gamma_R = k * R^alpha.

All distances in metres unless noted. Frequencies in GHz unless noted.
Nothing here is band-specific magic: the same formulas are evaluated at each
candidate centre frequency so the bands can be compared on equal footing.
"""

import math

C = 2.99792458e8  # speed of light, m/s


def d3d(d2d, h_bs, h_ut):
    """3-D Tx-Rx separation from 2-D ground distance and antenna heights."""
    return math.sqrt(d2d * d2d + (h_bs - h_ut) ** 2)


class TR38901:
    """3GPP TR 38.901 large-scale path loss (dB)."""

    # ---- Urban Macro ----
    @staticmethod
    def uma_los(d2d, fc_ghz, h_bs=25.0, h_ut=1.5):
        d = d3d(d2d, h_bs, h_ut)
        h_e = 1.0  # effective environment height (UMa default)
        d_bp = 4.0 * (h_bs - h_e) * (h_ut - h_e) * (fc_ghz * 1e9) / C
        if d2d <= d_bp:
            return 28.0 + 22.0 * math.log10(d) + 20.0 * math.log10(fc_ghz)
        return (28.0 + 40.0 * math.log10(d) + 20.0 * math.log10(fc_ghz)
                - 9.0 * math.log10(d_bp ** 2 + (h_bs - h_ut) ** 2))

    @staticmethod
    def uma_nlos(d2d, fc_ghz, h_bs=25.0, h_ut=1.5):
        d = d3d(d2d, h_bs, h_ut)
        pl_nlos = (13.54 + 39.08 * math.log10(d) + 20.0 * math.log10(fc_ghz)
                   - 0.6 * (h_ut - 1.5))
        return max(TR38901.uma_los(d2d, fc_ghz, h_bs, h_ut), pl_nlos)

    # ---- Rural Macro ----
    @staticmethod
    def rma_los(d2d, fc_ghz, h_bs=35.0, h_ut=1.5, h=5.0, w=20.0):
        d = d3d(d2d, h_bs, h_ut)
        d_bp = 2.0 * math.pi * h_bs * h_ut * (fc_ghz * 1e9) / C

        def pl1(dist):
            return (20.0 * math.log10(40.0 * math.pi * dist * fc_ghz / 3.0)
                    + min(0.03 * h ** 1.72, 10.0) * math.log10(dist)
                    - min(0.044 * h ** 1.72, 14.77)
                    + 0.002 * math.log10(h) * dist)

        if d2d <= d_bp:
            return pl1(d)
        return pl1(d_bp) + 40.0 * math.log10(d / d_bp)

    @staticmethod
    def rma_nlos(d2d, fc_ghz, h_bs=35.0, h_ut=1.5, h=5.0, w=20.0):
        d = d3d(d2d, h_bs, h_ut)
        pl_nlos = (161.04 - 7.1 * math.log10(w) + 7.5 * math.log10(h)
                   - (24.37 - 3.7 * (h / h_bs) ** 2) * math.log10(h_bs)
                   + (43.42 - 3.1 * math.log10(h_bs)) * (math.log10(d) - 3.0)
                   + 20.0 * math.log10(fc_ghz)
                   - (3.2 * (math.log10(11.75 * h_ut)) ** 2 - 4.97))
        return max(TR38901.rma_los(d2d, fc_ghz, h_bs, h_ut, h, w), pl_nlos)


# Registry so callers can pick a model by name.
MODELS = {
    "uma_los": TR38901.uma_los,
    "uma_nlos": TR38901.uma_nlos,
    "rma_los": TR38901.rma_los,
    "rma_nlos": TR38901.rma_nlos,
}

# TR 38.901 stated 2-D distance validity (m). Ranges beyond these are
# extrapolation and must be flagged, not reported as if measured.
MODEL_VALIDITY_M = {
    "uma_los": 5000.0,
    "uma_nlos": 5000.0,
    "rma_los": 10000.0,
    "rma_nlos": 5000.0,
}


def gaseous_atten_db_per_km(fc_ghz):
    """
    Simplified ITU-R P.676 gaseous (O2 + H2O) specific attenuation at sea
    level, ~15 C, 7.5 g/m^3 water vapour. Accurate enough below ~10 GHz, where
    the value is tiny. Returned in dB/km. At 0.6-8 GHz this is < 0.02 dB/km and
    practically negligible over a cell - it is kept in the model only so the
    same code scales honestly toward mmWave/THz where it dominates.
    """
    f = fc_ghz
    return 0.004 + 0.0007 * f  # monotone small fit, dB/km


# ITU-R P.838 k, alpha (horizontal polarisation) at a few anchor frequencies.
_RAIN_KA = {
    0.6: (3.87e-5, 0.912),
    6.0: (1.75e-3, 1.308),
    7.0: (3.01e-3, 1.332),
    8.0: (4.54e-3, 1.327),
    10.0: (1.01e-2, 1.276),
}


def rain_atten_db_per_km(fc_ghz, rain_rate_mmph):
    """ITU-R P.838 specific rain attenuation gamma_R = k * R^alpha (dB/km)."""
    if rain_rate_mmph <= 0:
        return 0.0
    anchor = min(_RAIN_KA, key=lambda f: abs(f - fc_ghz))
    k, alpha = _RAIN_KA[anchor]
    return k * (rain_rate_mmph ** alpha)
