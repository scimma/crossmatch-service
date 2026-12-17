"""Catalog source URLs: DES and DELVE read from their public S3 mirrors; SkyMapper
stays on data.lsdb.io HTTPS (no S3 mirror); Gaia is unchanged.

Guards the reliability fix that moved DES Y6 Gold and DELVE DR3 Gold off the
degraded data.lsdb.io CDN onto the anonymous stpubdata S3 mirrors (R1, R4).
"""

from django.conf import settings


def _hats_url(name: str) -> str:
    return next(
        c["hats_url"] for c in settings.CROSSMATCH_CATALOGS if c["name"] == name
    )


def test_des_reads_from_s3():
    url = _hats_url("des_y6_gold")
    assert url.startswith("s3://"), url
    assert "data.lsdb.io" not in url


def test_delve_reads_from_s3():
    url = _hats_url("delve_dr3_gold")
    assert url.startswith("s3://"), url
    assert "data.lsdb.io" not in url


def test_skymapper_stays_on_https():
    # No public S3 mirror exists for SkyMapper DR4; it stays on data.lsdb.io by
    # decision (its residual exposure is accepted; see the plan's KD3).
    assert "data.lsdb.io" in _hats_url("skymapper_dr4")


def test_gaia_unchanged():
    assert _hats_url("gaia_dr3").startswith("s3://stpubdata")


# --- Euclid DR1 MER --------------------------------------------------------------

import json
import os
import subprocess
import sys
from pathlib import Path

from matching.catalog import _ALERT_COLUMNS
from tests.switched_catalogs import catalogs_switched_on

APP_ROOT = Path(__file__).resolve().parent.parent
EUCLID = ("euclid_dr1_mer_deep", "euclid_dr1_mer_wide")


def _catalog(name: str) -> dict:
    return next(c for c in settings.CROSSMATCH_CATALOGS if c["name"] == name)


def _settings_in_subprocess(env: dict) -> subprocess.CompletedProcess:
    code = (
        "import json, project.settings as s; "
        "print(json.dumps([[c['name'], c['hats_url']] for c in s.CROSSMATCH_CATALOGS]))"
    )
    return subprocess.run(
        [sys.executable, "-c", code], cwd=APP_ROOT,
        env={**os.environ, **env}, capture_output=True, text=True,
    )


def test_euclid_catalogs_read_irsa_s3_and_keep_every_source():
    for name in EUCLID:
        cat = _catalog(name)
        assert cat["hats_url"].startswith("s3://nasa-irsa-euclid-dr1/"), name
        assert (cat["match_mode"], cat["max_matches"]) == ("all", 10), name
        assert (cat["ra_column"], cat["dec_column"]) == ("ra", "dec"), name
        assert cat["source_id_column"] == "object_id", name


def test_euclid_payload_columns_cover_photometry_classification_and_shape():
    for name in EUCLID:
        payload = set(_catalog(name)["payload_columns"])
        assert {"ra", "dec", "flux_vis_psf", "flux_h_templfit", "point_like_prob",
                "spurious_flag", "det_quality_flag", "ellipticity", "kron_radius",
                "fwhm", "mu_max", "has_spectrum"} <= payload, name
        assert not payload & _ALERT_COLUMNS, name


def test_euclid_hats_url_can_be_overridden_from_the_environment():
    result = _settings_in_subprocess({"EUCLID_DR1_MER_WIDE_HATS_URL": "s3://elsewhere/w"})
    assert result.returncode == 0, result.stderr
    urls = dict(json.loads(result.stdout))
    assert urls["euclid_dr1_mer_wide"] == "s3://elsewhere/w"


def test_disabling_euclid_wide_leaves_it_out_and_keeps_deep():
    result = _settings_in_subprocess({"EUCLID_DR1_MER_WIDE_ENABLED": "false"})
    assert result.returncode == 0, result.stderr
    names = [name for name, _ in json.loads(result.stdout)]
    assert "euclid_dr1_mer_wide" not in names
    assert "euclid_dr1_mer_deep" in names
    assert "gaia_dr3" in names


def test_unparseable_euclid_switch_is_refused():
    result = _settings_in_subprocess({"EUCLID_DR1_MER_DEEP_ENABLED": "maybe"})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "EUCLID_DR1_MER_DEEP_ENABLED" in result.stderr


# --- Catalog URL lists -------------------------------------------------------------


def _urls_in_subprocess(env: dict) -> subprocess.CompletedProcess:
    code = (
        "import json, project.settings as s; "
        "print(json.dumps({c['name']: [c['hats_url'], c['hats_urls']] "
        "for c in s.CROSSMATCH_CATALOGS}))"
    )
    return subprocess.run(
        [sys.executable, "-c", code], cwd=APP_ROOT,
        env={**os.environ, **env}, capture_output=True, text=True,
    )


def test_every_catalog_has_a_url_list_headed_by_its_url():
    for cat in settings.CROSSMATCH_CATALOGS:
        assert cat["hats_urls"], cat["name"]
        assert cat["hats_urls"][0] == cat["hats_url"], cat["name"]


def test_unset_url_env_gives_the_single_default_url():
    result = _urls_in_subprocess({})
    assert result.returncode == 0, result.stderr
    first, urls = json.loads(result.stdout)["gaia_dr3"]
    assert urls == [first]
    assert first.startswith("s3://stpubdata")


def test_comma_separated_urls_become_an_ordered_list():
    result = _urls_in_subprocess({"GAIA_HATS_URL": "https://a.example/g, https://b.example/g"})
    assert result.returncode == 0, result.stderr
    first, urls = json.loads(result.stdout)["gaia_dr3"]
    assert urls == ["https://a.example/g", "https://b.example/g"]
    assert first == "https://a.example/g"


def test_blank_entries_are_dropped():
    result = _urls_in_subprocess({"DES_HATS_URL": "s3://x/des,, ,"})
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["des_y6_gold"][1] == ["s3://x/des"]


def test_an_all_blank_url_list_is_refused():
    result = _urls_in_subprocess({"DES_HATS_URL": " , "})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "des_y6_gold" in result.stderr


def test_a_duplicate_url_is_refused():
    result = _urls_in_subprocess({"SKYMAPPER_HATS_URL": "https://a/s,https://a/s"})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "skymapper_dr4" in result.stderr


def test_probe_interval_and_long_failed_threshold_defaults():
    assert settings.CROSSMATCH_CATALOG_PROBE_INTERVAL_SECONDS == 3600
    assert settings.CROSSMATCH_CATALOG_LONG_FAILED_SECONDS == 86400



# --- Gaia DR4 ----------------------------------------------------------------------

GAIA_DR4_SLAC = "http://slac.data.lsdb.io:10942/lsdb/gaia_dr4"
GAIA_DR4_UW = "https://data.lsdb.io/hats/gaia_dr4"
# The Gaia DR3 payload columns that Gaia DR4 still has (all but
# astrometric_excess_noise_sig), plus DR4's variability and reliability columns.
GAIA_DR4_EXPECTED_COLUMNS = {
    "phot_g_mean_mag",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "phot_g_mean_flux_over_error",
    "phot_bp_mean_flux_over_error",
    "phot_rp_mean_flux_over_error",
    "ra",
    "dec",
    "ra_error",
    "dec_error",
    "parallax",
    "parallax_error",
    "parallax_over_error",
    "pmra",
    "pmra_error",
    "pmdec",
    "pmdec_error",
    "ref_epoch",
    "classprob_dsc_combmod_star",
    "classprob_dsc_combmod_galaxy",
    "classprob_dsc_combmod_quasar",
    "ruwe",
    "astrometric_excess_noise",
    "phot_variable_flag",
    "phot_variable_best_class",
    "phot_variable_score",
    "unreliable_astrometry",
    "unreliable_g_photometry",
}


def _gaia_dr4_settings(env: dict) -> subprocess.CompletedProcess:
    """Import settings with ``env`` applied and GAIA_DR4_* otherwise unset."""
    code = (
        "import json, project.settings as s; "
        "print(json.dumps([{k: c.get(k) for k in ('name', 'release', 'hats_url', "
        "'hats_urls', 'footprint_moc_order', 'source_id_column', 'ra_column', "
        "'dec_column', 'match_mode', 'payload_columns', 'key_columns', "
        "'filter_columns', 'derived_filter_columns', 'skip_point_map')} "
        "for c in s.CROSSMATCH_CATALOGS]))"
    )
    base = {k: v for k, v in os.environ.items() if not k.startswith("GAIA_DR4_")}
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=APP_ROOT,
        env={**base, **env},
        capture_output=True,
        text=True,
    )


def _dr4_on(extra: dict | None = None) -> list[dict]:
    result = _gaia_dr4_settings({"GAIA_DR4_ENABLED": "true", **(extra or {})})
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_gaia_dr4_is_off_by_default():
    result = _gaia_dr4_settings({})
    assert result.returncode == 0, result.stderr
    names = [c["name"] for c in json.loads(result.stdout)]
    assert "gaia_dr4" not in names
    assert "gaia_dr3" in names


def test_gaia_dr4_switched_on_follows_gaia_dr3():
    catalogs = _dr4_on()
    names = [c["name"] for c in catalogs]
    assert names[names.index("gaia_dr3") + 1] == "gaia_dr4"
    dr4 = catalogs[names.index("gaia_dr4")]
    assert dr4["release"] == "Gaia DR4"
    assert dr4["footprint_moc_order"] == 8
    assert (dr4["source_id_column"], dr4["ra_column"], dr4["dec_column"]) == (
        "source_id",
        "ra",
        "dec",
    )
    assert dr4["match_mode"] == "nearest"
    assert not dr4["skip_point_map"]


def test_gaia_dr4_reads_slac_first_then_uw_by_default():
    dr4 = next(c for c in _dr4_on() if c["name"] == "gaia_dr4")
    assert dr4["hats_urls"] == [GAIA_DR4_SLAC, GAIA_DR4_UW]
    assert dr4["hats_url"] == GAIA_DR4_SLAC


def test_gaia_dr4_url_can_be_overridden_with_a_single_copy():
    dr4 = next(
        c
        for c in _dr4_on({"GAIA_DR4_HATS_URL": GAIA_DR4_UW})
        if c["name"] == "gaia_dr4"
    )
    assert dr4["hats_urls"] == [GAIA_DR4_UW]


def test_gaia_dr4_payload_carries_dr3_columns_plus_variability_and_reliability():
    dr4 = next(c for c in _dr4_on() if c["name"] == "gaia_dr4")
    payload = dr4["payload_columns"]
    assert set(payload) == GAIA_DR4_EXPECTED_COLUMNS
    assert len(payload) == len(set(payload))
    assert "astrometric_excess_noise_sig" not in payload
    assert not set(payload) & _ALERT_COLUMNS


def test_gaia_dr4_filters_native_parallax_over_error_and_variability_score():
    catalogs = _dr4_on()
    dr4 = next(c for c in catalogs if c["name"] == "gaia_dr4")
    dr3 = next(c for c in catalogs if c["name"] == "gaia_dr3")
    assert dr4["filter_columns"]["phot_variable_score"] == "probability"
    assert dr4["filter_columns"]["parallax_over_error"] == "dimensionless"
    assert not dr4["derived_filter_columns"]
    assert set(dr3["filter_columns"]) <= set(dr4["filter_columns"])
    assert dr4["key_columns"] == dr3["key_columns"]
    # Gaia DR3 keeps its parallax_over_error derived from parallax / parallax_error.
    assert "parallax_over_error" in dr3["derived_filter_columns"]


def test_unparseable_gaia_dr4_switch_is_refused():
    result = _gaia_dr4_settings({"GAIA_DR4_ENABLED": "maybe"})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "GAIA_DR4_ENABLED" in result.stderr


def test_euclid_switches_still_default_to_on():
    base = {k: v for k, v in os.environ.items() if not k.startswith("EUCLID_DR1_MER_")}
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, project.settings as s; "
            "print(json.dumps([c['name'] for c in s.CROSSMATCH_CATALOGS]))",
        ],
        cwd=APP_ROOT,
        env=base,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    names = json.loads(result.stdout)
    assert {"euclid_dr1_mer_deep", "euclid_dr1_mer_wide"} <= set(names)


# --- Roman RAPID Rally -------------------------------------------------------------

ROMAN_SLAC = "http://slac.data.lsdb.io:10942/lsdb/roman/roman_rapid_rally_dia_object"
ROMAN_UW = "https://data.lsdb.io/hats/roman_rapid_rally_dia_object"
ROMAN_FILTERS = ("F062", "F087", "F106", "F129", "F146", "F158", "F184", "F213")
# Roman's per-object summary, photo-z, and the mean PSF flux and its error in each
# of the eight WFI filters. No nested light curve (diaSource / diaForcedSource).
ROMAN_EXPECTED_COLUMNS = {
    "ra",
    "dec",
    "dataset",
    "nDiaSources",
    "nAlerts",
    "firstDiaSourceMjd",
    "lastDiaSourceMjd",
    "photoZ",
    "photoZErr",
    *(f"{band}PsfFluxMean" for band in ROMAN_FILTERS),
    *(f"{band}PsfFluxMeanErr" for band in ROMAN_FILTERS),
}


def _roman_settings(env: dict) -> subprocess.CompletedProcess:
    """Import settings with ``env`` applied and ROMAN_RAPID_RALLY_* otherwise unset."""
    code = (
        "import json, project.settings as s; "
        "print(json.dumps([{k: c.get(k) for k in ('name', 'release', 'hats_url', "
        "'hats_urls', 'footprint_moc_order', 'source_id_column', 'ra_column', "
        "'dec_column', 'match_mode', 'max_matches', 'payload_columns', "
        "'key_columns', 'filter_columns', 'derived_filter_columns', "
        "'skip_point_map', 'credit')} for c in s.CROSSMATCH_CATALOGS]))"
    )
    base = {
        k: v for k, v in os.environ.items() if not k.startswith("ROMAN_RAPID_RALLY_")
    }
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=APP_ROOT,
        env={**base, **env},
        capture_output=True,
        text=True,
    )


def _roman_on(extra: dict | None = None) -> list[dict]:
    result = _roman_settings({"ROMAN_RAPID_RALLY_ENABLED": "true", **(extra or {})})
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _roman(catalogs: list[dict]) -> dict:
    return next(c for c in catalogs if c["name"] == "roman_rapid_rally")


def test_roman_rapid_rally_is_off_by_default():
    off = _roman_settings({})
    assert off.returncode == 0, off.stderr
    names_off = [c["name"] for c in json.loads(off.stdout)]
    assert "roman_rapid_rally" not in names_off
    names_on = [c["name"] for c in _roman_on()]
    # Switching it on adds exactly this catalog and changes nothing else.
    assert names_on == names_off + ["roman_rapid_rally"]


def test_roman_rapid_rally_switched_on_is_last_and_nearest_only():
    roman = _roman(_roman_on())
    assert roman["release"] == "Roman RAPID Rally (preliminary)"
    assert roman["footprint_moc_order"] == 11
    assert (roman["source_id_column"], roman["ra_column"], roman["dec_column"]) == (
        "diaObjectId",
        "ra",
        "dec",
    )
    assert roman["match_mode"] == "nearest"
    assert roman["max_matches"] is None
    assert not roman["skip_point_map"]
    assert roman["credit"]["text"]


def test_roman_rapid_rally_reads_slac_first_then_uw_by_default():
    roman = _roman(_roman_on())
    assert roman["hats_urls"] == [ROMAN_SLAC, ROMAN_UW]
    assert roman["hats_url"] == ROMAN_SLAC


def test_roman_rapid_rally_url_can_be_overridden_with_a_single_copy():
    roman = _roman(_roman_on({"ROMAN_RAPID_RALLY_HATS_URL": ROMAN_UW}))
    assert roman["hats_urls"] == [ROMAN_UW]


def test_roman_rapid_rally_payload_is_summary_and_mean_fluxes_without_light_curve():
    payload = _roman(_roman_on())["payload_columns"]
    assert set(payload) == ROMAN_EXPECTED_COLUMNS
    assert len(payload) == len(set(payload)) == 25
    assert not {"diaSource", "diaForcedSource"} & set(payload)
    assert not [c for c in payload if "." in c]
    assert "diaObjectId" not in payload
    assert not set(payload) & _ALERT_COLUMNS


def test_roman_rapid_rally_filters_on_detection_count_and_photo_z():
    roman = _roman(_roman_on())
    assert roman["filter_columns"] == {
        "nDiaSources": "count",
        "photoZ": "dimensionless",
    }
    assert not roman["derived_filter_columns"]
    assert roman["key_columns"] == [
        "nDiaSources",
        "firstDiaSourceMjd",
        "lastDiaSourceMjd",
        "dataset",
        "photoZ",
    ]


def test_unparseable_roman_rapid_rally_switch_is_refused():
    result = _roman_settings({"ROMAN_RAPID_RALLY_ENABLED": "maybe"})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "ROMAN_RAPID_RALLY_ENABLED" in result.stderr


# --- Euclid DR1 MER Deep Mode and Wide Mode ----------------------------------------

EUCLID_MODES = {
    "euclid_dr1_mer_deep_mode": (
        "EUCLID_DR1_MER_DEEP_MODE",
        "Euclid DR1 MER Deep Mode",
        "s3://nasa-irsa-euclid-dr1/contributed/dr1/hats/reformatted_catalogs/"
        "mer_catalogue_deep_mode",
        "https://doi.org/10.26131/IRSA676",
    ),
    "euclid_dr1_mer_wide_mode": (
        "EUCLID_DR1_MER_WIDE_MODE",
        "Euclid DR1 MER Wide Mode",
        "s3://nasa-irsa-euclid-dr1/contributed/dr1/hats/reformatted_catalogs/"
        "mer_catalogue_wide_mode",
        "https://doi.org/10.26131/IRSA674",
    ),
}


def _euclid_mode_settings(env: dict) -> subprocess.CompletedProcess:
    """Import settings with ``env`` applied and the Mode switches otherwise unset."""
    code = (
        "import json, project.settings as s; "
        "print(json.dumps(s.CROSSMATCH_CATALOGS))"
    )
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("EUCLID_DR1_MER_DEEP_MODE_", "EUCLID_DR1_MER_WIDE_MODE_"))
    }
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=APP_ROOT,
        env={**base, **env},
        capture_output=True,
        text=True,
    )


def _euclid_modes_on(env: dict | None = None) -> list[dict]:
    result = _euclid_mode_settings(
        env
        if env is not None
        else {
            "EUCLID_DR1_MER_DEEP_MODE_ENABLED": "true",
            "EUCLID_DR1_MER_WIDE_MODE_ENABLED": "true",
        }
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_euclid_mode_catalogs_are_off_by_default():
    names = [c["name"] for c in _euclid_modes_on({})]
    assert not set(EUCLID_MODES) & set(names)
    assert {"euclid_dr1_mer_deep", "euclid_dr1_mer_wide"} <= set(names)


def test_euclid_mode_catalogs_switched_on_follow_wide_and_precede_roman():
    catalogs = _euclid_modes_on(
        {
            "EUCLID_DR1_MER_DEEP_MODE_ENABLED": "true",
            "EUCLID_DR1_MER_WIDE_MODE_ENABLED": "true",
            "ROMAN_RAPID_RALLY_ENABLED": "true",
        }
    )
    names = [c["name"] for c in catalogs]
    start = names.index("euclid_dr1_mer_wide") + 1
    assert names[start : start + 3] == [
        "euclid_dr1_mer_deep_mode",
        "euclid_dr1_mer_wide_mode",
        "roman_rapid_rally",
    ]


def test_euclid_mode_catalogs_match_like_the_other_euclid_catalogs():
    catalogs = {c["name"]: c for c in _euclid_modes_on()}
    deep = catalogs["euclid_dr1_mer_deep"]
    for name, (_, release, url, _) in EUCLID_MODES.items():
        cat = catalogs[name]
        assert cat["hats_url"] == url, name
        assert cat["release"] == release, name
        assert cat["footprint_moc_order"] == 8, name
        assert (cat["match_mode"], cat["max_matches"]) == ("all", 10), name
        assert (cat["source_id_column"], cat["ra_column"], cat["dec_column"]) == (
            "object_id",
            "ra",
            "dec",
        ), name
        assert cat["payload_columns"] == deep["payload_columns"], name
        assert cat["key_columns"] == deep["key_columns"], name
        assert cat["filter_columns"] == {}, name


def test_euclid_mode_catalogs_link_their_own_doi_in_the_shared_credit():
    catalogs = {c["name"]: c for c in _euclid_modes_on()}
    deep_credit = catalogs["euclid_dr1_mer_deep"]["credit"]
    for name, (_, _, _, doi) in EUCLID_MODES.items():
        credit = catalogs[name]["credit"]
        assert credit["text"] == deep_credit["text"], name
        assert credit["url"] == doi, name
    assert deep_credit["url"].startswith("https://www.cosmos.esa.int/")


def test_each_euclid_mode_catalog_switches_on_alone():
    for name, (prefix, _, _, _) in EUCLID_MODES.items():
        names = [c["name"] for c in _euclid_modes_on({f"{prefix}_ENABLED": "true"})]
        assert name in names
        assert not (set(EUCLID_MODES) - {name}) & set(names)


def test_unparseable_euclid_mode_switch_is_refused():
    result = _euclid_mode_settings({"EUCLID_DR1_MER_WIDE_MODE_ENABLED": "maybe"})
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
    assert "EUCLID_DR1_MER_WIDE_MODE_ENABLED" in result.stderr


def test_every_catalog_carries_a_credit_line_with_a_link():
    # Every survey asks users of its data to acknowledge it, and /catalogs is
    # where the service does (#158). Off-by-default catalogs are switched on
    # so a new catalog cannot ship without a credit line.
    catalogs = catalogs_switched_on(
        "GAIA_DR4",
        "ROMAN_RAPID_RALLY",
        "EUCLID_DR1_MER_DEEP_MODE",
        "EUCLID_DR1_MER_WIDE_MODE",
    )
    names = {c["name"] for c in catalogs}
    assert {"gaia_dr3", "gaia_dr4", "des_y6_gold", "delve_dr3_gold"} <= names
    for cat in catalogs:
        credit = cat.get("credit") or {}
        assert credit.get("text", "").strip(), cat["name"]
        assert credit.get("url", "").startswith("https://"), cat["name"]
