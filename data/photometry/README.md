# Photometric files

Manufacturer IES LM-63 files used by `calcs/lighting.py` for the point-by-point illuminance check. Downloaded
from the Leotek resource library (leotek.com, "IES Files GCM J Series" and "IES Files GCL J Series", 4000K sets)
on 2026-12-10 and copied here unchanged under short names.

| File | Leotek catalog number | Use in this project | Source data |
|---|---|---|---|
| `type3.ies` | GCM2-60J-MV-40K-3R-XX-155 | 24 light standards: LED Type III, 100 W, 14,786 lm (670.01101302) | Scaled by Leotek from its NVLAP LM-79 test of GCM3-60J-MV-40K-3R-XX-190 |
| `first_type3.ies` | GCL1-80J-MV-40K-3R-XX-255 | 9 light standards: LED Type III, 172 W, 25,836 lm (670.01111302) | LM-79 test by UL Verification Services |
| `type2.ies` | GCM1-60J-MV-40K-2R-XX-095 | 2 underdeck luminaires (U1, U2): the Type II distribution scaled to 4,500 lm, 27 W (670.00910011) | LM-79 test by UL Verification Services, 12/4/2019 (9,709 lm, 58.7 W) |

The plans specify the luminaires by NYSDOT pay item; these files are the photometry basis, "or approved equal"
(sheet 11, special note 2). The photometric data belongs to Leotek.
