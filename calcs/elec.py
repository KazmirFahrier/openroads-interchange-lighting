"""Electrical tables and helpers (NEC 2023) used by calcs/network.py.

Conductor resistance: NEC Chapter 9 Table 8, uncoated copper, ohms per 1,000 ft at 75 C.
Conductor areas: NEC Chapter 9 Table 5, THWN-2 / XHHW-2 (sq in.).
Raceway areas: NEC Chapter 9 Table 4, PVC Schedule 40 / HDPE (same internal area for the sizes used), sq in.
Ampacity: NEC 310.16, 75 C copper column.
"""
from __future__ import annotations

R_CU = {"14": 3.14, "12": 1.98, "10": 1.24, "8": 0.778, "6": 0.491, "4": 0.308, "3": 0.245,
        "2": 0.194, "1": 0.154, "1/0": 0.122, "2/0": 0.0967, "3/0": 0.0766, "4/0": 0.0608}
AMP_75 = {"14": 20, "12": 25, "10": 35, "8": 50, "6": 65, "4": 85, "3": 100, "2": 115, "1": 130,
          "1/0": 150, "2/0": 175, "3/0": 200, "4/0": 230}
# XHHW-2 areas (Table 5); THWN-2 is smaller in the small sizes, XHHW-2 is what NYSDOT 670 single conductor cable
# is usually supplied as (cross-linked, wet rated), so the fill check uses the larger of the two.
AREA = {"14": 0.0139, "12": 0.0181, "10": 0.0243, "8": 0.0437, "6": 0.0590, "4": 0.0814, "3": 0.0962,
        "2": 0.1146, "1": 0.1534, "1/0": 0.1825, "2/0": 0.2190, "3/0": 0.2642, "4/0": 0.3197}
AREA_BARE = {"8": 0.017, "6": 0.027, "4": 0.042}   # Ch. 9 Table 8, bare stranded copper, sq in.
RACEWAY = {"1": 0.864, "1-1/4": 1.496, "1-1/2": 2.036, "2": 3.291, "2-1/2": 4.695, "3": 7.268, "4": 12.554}
SIZES = list(R_CU)


def vd_two_wire(amps: float, feet: float, awg: str) -> float:
    """Voltage drop (V) on a single-phase two-wire 240 V branch: 2 x I x R x L (resistive, unity pf)."""
    return 2.0 * amps * R_CU[awg] * feet / 1000.0


def fill(conductors: list[tuple[str, int]], raceway: str, bare: list[tuple[str, int]] = ()) -> float:
    area = sum(AREA[a] * n for a, n in conductors) + sum(AREA_BARE[a] * n for a, n in bare)
    return area / RACEWAY[raceway]


def fill_limit(n_conductors: int) -> float:
    """NEC Chapter 9 Table 1: 53% for one, 31% for two, 40% for over two conductors."""
    return 0.53 if n_conductors == 1 else 0.31 if n_conductors == 2 else 0.40
