# Grounding: Roman data on data.lsdb.io (issue #148)

Gathered 2026-12-13 for the ce-brainstorm on scimma/crossmatch-service#148
("Investigate use of LSDB Roman data").

## What exists

Source: astronomy-commons/data.lsdb.io repo, `data/Roman/**/catalog.json` (16 entries).
Every entry has two copies: UW `https://data.lsdb.io/hats/<id>` and SLAC
`http://slac.data.lsdb.io:10942/lsdb/roman/<id>`. Each is a HATS collection with a
10 arcsec margin. All rebuilt 2026-12-10.

Two families:

1. **Commissioning prompt catalogs** (13 programs, `roman_commissioning_prompt_r0NNNN`).
   Per-visit Level 4 source catalogs, romancal 1.2.0, "one row per detection per visit
   and skycell". 91 columns (ra/dec, PSF/Kron/aperture fluxes, kron_abmag, is_extended,
   flags, visit, filter, mjd). STScI warning: commissioning data is for familiarization
   and workflow testing; detection tuned on pre-launch simulations.
2. **RAPID "Rally" alerts** (Roman difference-imaging transients), "preliminary,
   unvetted output of 2026-12-10":
   - `roman_rapid_rally_dia_object`: 7.8M rows, one row per Roman diaObject with nested
     diaSource/diaForcedSource light curves, per-filter flux stats, photoZ. Fields of
     programs 1049 (COSMOS), 1062 (EDFS), 1043 and 1087 (Kepler).
   - `roman_rapid_rally_dia_source`: 13.8M rows, one per detection; carries its own
     Gaia/NED/LVS/ref-star/ref-galaxy/solar-system matches.
   - Injected test sets (EDFS only) for both.

## Sky positions (from HATS ra/dec column stats)

| Field | Program(s) | RA | Dec |
|---|---|---|---|
| COSMOS | 1049, RAPID | 149.6-150.9 | +1.7..+2.9 |
| Euclid Deep Field South | 1062, RAPID | 58.0-59.8 | -49.9..-48.8 |
| LMC | 1006, 1018 | ~79-82 | ~-70..-68.7 |
| Galactic bulge | 1054 | 264.3-269.5 | -31.3..-26.9 |
| NGC 1316 | 1060 | 50.1-51.3 | -37.8..-36.8 |
| Abell 3128 | 1061 | 52.1-53.3 | -53.1..-52.1 |
| NGC 300 / NGC 1433 | 1089 | ~13.7 / ~55.5 | ~-37.7 / ~-47.2 |
| Kepler field, NGC 6811 | 1087, 1043, 1007, RAPID | 268-302 | +36..+67 |
| M13 | 1055 | 249.8-251.3 | +36.0..+36.9 |

Each field is only a few square degrees (a handful of WFI pointings).

## Overlap with Rubin alerts the service has seen (PROD, read-only query)

PROD `core_alert`: 1,098,377 objects, 2025-10-25..2026-12-09; northernmost Dec +9.7.
Objects inside each field's RA/Dec box: COSMOS 5,503; EDFS 1,182; every other field 0.
The two overlapping fields are both Rubin Deep Drilling Fields. Northern fields
(Kepler, M13) can never overlap Rubin alerts.

Real crossmatch of those 6,685 objects (lsdb, SLAC copy):

| Catalog | radius | objects matched | rows | median rows/object | max |
|---|---|---|---|---|---|
| prompt r01049 (COSMOS) | 1" | 1,845 | 8,466 | 4 | 24 |
| prompt r01062 (EDFS) | 1" | 613 | 12,007 | 18 | 96 |
| RAPID dia_object | 1" | 1,796 | 10,065 | 3 | 44 |
| RAPID dia_object | 2" | 2,201 | 20,043 | 3 | 100 |

So ~37% of DDF objects (~0.2% of all PROD objects) coincide with a Roman source.
Prompt catalogs repeat each source once per visit; RAPID dia_object also has several
diaObjects at one position (up to 44 within 1").

## Service facts that bear on this

- `CROSSMATCH_CATALOGS` in `crossmatch/project/settings.py`; `CROSSMATCH_RADIUS_ARCSEC`
  default 1.0.
- `match_mode: 'all'` + `max_matches` (Euclid uses 10) keeps several sources per object,
  nearest first, logging when the cap is hit (`matching/catalog.py`).
- Multi-URL failover (v0.21.0) and per-catalog `_env_enabled` switches (Euclid, Gaia DR4)
  exist; SLAC-first ordering was chosen for Gaia DR4 because UW servers have been flaky.
- No existing Roman code, docs, or plan in the repo.
