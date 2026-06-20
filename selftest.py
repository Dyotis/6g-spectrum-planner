"""
Self-checks for the propagation/link-budget code. No external deps.

Validates the implementation against physics anchors so the numbers can be
defended:
  1. UMa LOS near-in should track free-space path loss (FSPL) within ~1 dB.
  2. Path loss must be monotone increasing with distance.
  3. NLOS >= LOS at every distance.
  4. Higher frequency => higher path loss (same geometry).
  5. 128-element array gain ~= single element + 21 dB.
  6. ext_los follows the free-space 20 dB/decade slope and is monotone.
  7. Pilot-contamination ceiling caps high SINR but leaves low SINR ~unchanged.
"""

import math
from propagation import TR38901, ext_los, d3d
from radio import array_gain_dbi
from mu_mimo import pc_ceiling_db, _apply_ceiling


def fspl_db(d_m, fc_ghz):
    # 20log10(d_km) + 20log10(f_MHz) + 32.44778
    return (20 * math.log10(d_m / 1000.0) + 20 * math.log10(fc_ghz * 1000.0)
            + 32.44778)


def check(name, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    return cond


def main():
    ok = True

    # 1. UMa LOS ~ FSPL near-in (100 m), several bands
    for fc in (0.66, 6.775, 7.75):
        pl = TR38901.uma_los(100.0, fc)
        fs = fspl_db(100.0, fc)
        ok &= check(f"UMa LOS vs FSPL @100m {fc} GHz "
                    f"(PL={pl:.1f} FSPL={fs:.1f})", abs(pl - fs) < 1.5)

    # 2. monotonic in distance
    prev = -1e9
    mono = True
    for d in range(20, 5000, 50):
        v = TR38901.uma_nlos(d, 6.775)
        mono &= v >= prev
        prev = v
    ok &= check("UMa NLOS monotone increasing with distance", mono)

    # 3. NLOS >= LOS
    nlos_ge = all(TR38901.uma_nlos(d, 6.775) >= TR38901.uma_los(d, 6.775)
                  for d in range(50, 5000, 100))
    ok &= check("UMa NLOS >= LOS at all distances", nlos_ge)

    # 4. higher freq => higher loss
    hf = TR38901.uma_nlos(500, 7.75) > TR38901.uma_nlos(500, 0.66)
    ok &= check("Higher frequency => higher path loss", hf)

    # 5. array gain
    g = array_gain_dbi(128, 6.0)
    ok &= check(f"128-elem array gain ~ +21 dB (={g:.1f} dBi)",
                abs(g - (6.0 + 21.07)) < 0.3)

    # 6a. ext_los follows the free-space 20 dB/decade slope (10x distance => +20 dB)
    slope = ext_los(2000.0, 7.75) - ext_los(200.0, 7.75)
    ok &= check(f"ext_los free-space slope ~20 dB/decade (={slope:.1f} dB)",
                abs(slope - 20.0) < 0.5)

    # 6b. ext_los is monotone increasing
    prev, mono2 = -1e9, True
    for d in range(50, 30000, 250):
        v = ext_los(d, 7.75)
        mono2 &= v >= prev
        prev = v
    ok &= check("ext_los monotone increasing with distance", mono2)

    # 6c. ext_los = FSPL(d3d) + clutter_db (12 dB default)
    diff = ext_los(3000.0, 6.775) - fspl_db(d3d(3000.0, 35.0, 10.0), 6.775)
    ok &= check(f"ext_los = FSPL + 12 dB clutter (diff={diff:.1f})",
                abs(diff - 12.0) < 0.1)

    # 7a. pilot reuse: more reuse => higher (cleaner) ceiling; 0 disables
    ok &= check("pilot ceiling rises with reuse; reuse=0 disables",
                pc_ceiling_db(3) > pc_ceiling_db(1) and pc_ceiling_db(0) is None)

    # 7b. ceiling caps high SINR (40 dB -> ~ceiling) but spares low SINR
    capped = _apply_ceiling(40.0, 15.0)
    spared = _apply_ceiling(-10.0, 15.0)
    ok &= check(f"ceiling caps high SINR (40->{capped:.1f}<15) & spares low "
                f"(-10->{spared:.1f})", capped < 15.0 and abs(spared - (-10.0)) < 0.5)

    print("\nALL PASS" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
