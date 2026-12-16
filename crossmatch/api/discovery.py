"""Bodies of the status and describe endpoints (R30, R22, R23; KTD16).

``service_status`` builds ``GET api/status``: whether the database answers,
the service and contract versions, and whether TNS-name resolution is
available, judged by the snapshot-currency helper the resolver itself uses
(``TnsSnapshotMeta.current_epoch``). ``check_database`` runs the status checks
and raises on a database error; the view turns that into ``database:
unavailable`` so the endpoint always answers 200.

``describe_service`` builds ``GET api/describe``: the vocabulary and limits an
agent must respect, from the provenance builder (``core/provenance.py``), the
filter registry (``api/filters.py``), and the settings ceilings, all read at
call time. It needs no database, and it never opens a LSDB/HATS catalog: the
coverage-map resolution it reports is the configured ``footprint_moc_order``.
It also names the public MCP endpoint (``mcp_endpoint``), so an agent reading
it learns that a chat assistant can connect to the same lookups.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from django.conf import settings
from django.db import connection
from django.urls import reverse

from api.filters import (
    GENERIC_FILTERS,
    RESPONSE_COUNT,
    RESPONSE_MODES,
    RESPONSE_OBJECTS,
    FilterField,
    filter_fields,
    filter_parameters,
)
from api.guard import current_guard, sql_phase
from api.service import DEFAULT_DETAIL, DETAIL_LEVELS
from core import provenance
from core.db import set_statement_timeout
from core.models import TnsSnapshotMeta

#: Statement timeout of the status checks, seconds. A database that cannot
#: answer a trivial query this fast is reported unavailable.
STATUS_CHECK_TIMEOUT_SECONDS = 1.0

#: ``database`` values of the status body.
DATABASE_OK = 'ok'
DATABASE_UNAVAILABLE = 'unavailable'
DATABASE_STATES = (DATABASE_OK, DATABASE_UNAVAILABLE)

#: ``tns_resolution`` values of the status body.
TNS_AVAILABLE = 'available'
TNS_UNAVAILABLE = 'unavailable'
TNS_RESOLUTION_STATES = (TNS_AVAILABLE, TNS_UNAVAILABLE)

#: What each detail level returns; levels are cumulative.
DETAIL_LEVEL_DESCRIPTIONS = {
    'ids': (
        'diaObjectId, status, and the crossmatch block (per-catalog search '
        'outcomes and recorded provenance).'
    ),
    'position': (
        'ids plus the object position (ra, dec, degrees), reliability, '
        'ingest_time, event_time, and delivering brokers.'
    ),
    'matches': (
        'position plus the coincident sources: catalog_name, '
        'catalog_source_id, and separation_arcsec.'
    ),
    'full': (
        'matches plus each source as published on Hopskotch: the catalog '
        'payload columns (lowercased keys) and the TNS enrichment.'
    ),
}

#: What each ``response`` mode returns (KTD10).
RESPONSE_MODE_DESCRIPTIONS = {
    RESPONSE_OBJECTS: 'The listing of results and objects (default).',
    RESPONSE_COUNT: (
        'Counts by input status, object status, and qualifies for the same '
        'inputs and filters, without objects and uncapped by the listing limits.'
    ),
}

#: What ``catalog_source_id`` means, per catalog in service by default. A
#: catalog not listed here is described from its configured source-id column.
_SOURCE_ID_MEANINGS = {
    'gaia_dr3': (
        'The Gaia DR3 source_id: the unique identifier of the Gaia source, a '
        '64-bit integer served as a decimal string.'
    ),
    'gaia_dr4': (
        'The Gaia DR4 source_id: the unique identifier of the Gaia source, a '
        '64-bit integer served as a decimal string. Many Gaia DR4 sources keep '
        'their Gaia DR3 source_id and some do not (new, merged or split '
        'sources), so an equal source_id in gaia_dr3 and gaia_dr4 is not '
        "guaranteed to name the same source; Gaia's dr3_neighbourhood table "
        'maps Gaia DR3 sources to Gaia DR4.'
    ),
    'des_y6_gold': (
        'The DES Y6 Gold COADD_OBJECT_ID: the unique identifier of the coadd '
        'object in the DES Y6 Gold catalog, served as a decimal string.'
    ),
    'delve_dr3_gold': (
        'The DELVE DR3 Gold COADD_OBJECT_ID: the unique identifier of the coadd '
        'object in the DELVE DR3 Gold catalog, served as a decimal string. Do not '
        'assume it names the same source as an equal DES COADD_OBJECT_ID.'
    ),
    'skymapper_dr4': (
        'The SkyMapper DR4 object_id: the unique identifier of the object in '
        'the SkyMapper DR4 master table, served as a decimal string.'
    ),
    'euclid_dr1_mer_deep': (
        'The Euclid MER object_id: the unique identifier of the source in the '
        'Euclid DR1 MER Deep survey catalogue, served as a decimal string.'
    ),
    'euclid_dr1_mer_wide': (
        'The Euclid MER object_id: the unique identifier of the source in the '
        'Euclid DR1 MER Wide survey catalogue, served as a decimal string.'
    ),
    'euclid_dr1_mer_deep_mode': (
        'The Euclid MER object_id: the unique identifier of the source in the '
        'Euclid DR1 MER Deep Mode catalogue, served as a decimal string.'
    ),
    'euclid_dr1_mer_wide_mode': (
        'The Euclid MER object_id: the unique identifier of the source in the '
        'Euclid DR1 MER Wide Mode catalogue, served as a decimal string.'
    ),
    'roman_rapid_rally': (
        "The Roman RAPID diaObjectId: Roman's identifier for a difference-imaging "
        "transient object, a 64-bit integer served as a decimal string, unrelated "
        "to Rubin's diaObjectId. The catalog is preliminary and unvetted Roman "
        'Rally output: it covers only the Roman Rally fields (for Rubin, the '
        'COSMOS and Euclid Deep Field South deep drilling fields), and it may be '
        'rebuilt upstream, so a stored diaObjectId can stop existing at RAPID. '
        'RAPID often splits one source into several diaObjects, most with a '
        'single detection; only the nearest is kept, so check its ndiasources.'
    ),
}

#: Which catalog sources the crossmatch keeps, by each catalog's match_mode
#: (``matching/catalog.py``). Shared by describe, the OpenAPI document, and the
#: agent-facing docs (``api/docs.py``).
NEAREST_SOURCE_RULE = (
    'For each object, a catalog whose match_mode is nearest keeps only the '
    'nearest catalog source within the crossmatch radius; other sources '
    'inside the radius are not reported. A catalog whose match_mode is all '
    'keeps every catalog source within the crossmatch radius, up to its '
    'max_matches per object, so an object can have several coincident '
    'sources from it. Matches are listed nearest first. A coincident source '
    'is not a host association.'
)

#: R9: what "not in this service" does not mean. Reliability filtering happens
#: before an alert is stored: at the broker, or at ingest for the cut this
#: service enforces itself (see ``reliability_cuts``).
NOT_IN_SERVICE_CAVEAT = (
    '"Not in this service" (status not_in_service, or no_rubin_object for a '
    'position) is not evidence that the object failed a reliability cut or '
    'does not exist in Rubin: reliability filtering happens before an alert '
    'is stored (at the broker, or at ingest for the cut this service enforces; '
    'see reliability_cuts), and the service holds only alerts its brokers '
    'delivered.'
)

#: R24: coincidence is not host association, and its absence says nothing
#: about a host.
COINCIDENCE_CAVEAT = (
    'A coincident source is a catalog source within the crossmatch radius of '
    'the object position; it is not a host association. The host galaxy of an '
    'offset supernova is generally not a coincident source, so the absence of '
    'a coincident source is not evidence of a hostless transient.'
)

#: A cursor pins which objects a walk returns, not their state.
PAGING_CAVEAT = (
    "A cursor pins the object set of a paged walk, not the objects' state: an "
    "object's status and coincident sources can advance between pages as "
    'crossmatching proceeds. as_of bounds ingest time, it is not a snapshot: '
    'ingest time is set before an ingest commits, so an object whose ingest '
    'commits during the walk can still appear on a later page if its ingest '
    'time is at or before as_of.'
)

#: What is known about each catalog's published position, keyed by catalog
#: name; asserted only where the repo's catalog references confirm it.
_POSITION_NOTES = {
    'gaia_dr3': (
        'gaia_dr3 positions are at the reference epoch in the ref_epoch payload '
        'column (J2016.0 for Gaia DR3).'
    ),
    'gaia_dr4': (
        'gaia_dr4 positions are at the reference epoch in the ref_epoch payload '
        'column (J2017.5 for Gaia DR4).'
    ),
    'skymapper_dr4': (
        'skymapper_dr4 coordinate columns carry a J2000 suffix (raj2000, '
        'dej2000) and are published under those names; see the SkyMapper DR4 '
        'documentation for their epoch.'
    ),
}


def check_database() -> datetime | None:
    """Run the status checks: a trivial query and TNS snapshot currency.

    Runs under the active request guard, with the statement timeout lowered to
    ``STATUS_CHECK_TIMEOUT_SECONDS`` (or the time remaining, if less).

    Returns:
        The TNS snapshot epoch when the snapshot is current, else ``None``.

    Raises:
        django.db.DatabaseError: If the database cannot be reached or does not
            answer in time.
    """
    with sql_phase():
        guard = current_guard()
        timeout = STATUS_CHECK_TIMEOUT_SECONDS
        if guard is not None:
            timeout = min(timeout, guard.remaining())
        set_statement_timeout(timeout)
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        return TnsSnapshotMeta.current_epoch()


def service_status(*, database_ok: bool, snapshot_epoch: datetime | None) -> dict[str, Any]:
    """The ``api/status`` body (R30).

    Args:
        database_ok: Whether the database answered the status checks.
        snapshot_epoch: The current TNS snapshot epoch, or ``None`` when the
            snapshot is stale, absent, or could not be read.

    Returns:
        A JSON-native dict with ``provenance``, ``database``,
        ``service_version``, ``contract_version``, ``tns_resolution``, and
        ``tns_snapshot_epoch``.
    """
    available = database_ok and snapshot_epoch is not None
    return {
        'provenance': provenance.service_provenance(),
        'database': DATABASE_OK if database_ok else DATABASE_UNAVAILABLE,
        'service_version': provenance.service_version(),
        'contract_version': provenance.CONTRACT_VERSION,
        'tns_resolution': TNS_AVAILABLE if available else TNS_UNAVAILABLE,
        'tns_snapshot_epoch': snapshot_epoch.isoformat() if available else None,
    }


def healpix_resolution_arcmin(order: int) -> float:
    """The mean side of a HEALPix pixel at ``order``, in arcmin.

    Args:
        order: The HEALPix order (0..29).

    Returns:
        ``sqrt(4 pi / (12 * 4**order))`` in arcmin, rounded to 0.1.
    """
    radians = math.sqrt(4 * math.pi / (12 * 4 ** order))
    return round(math.degrees(radians) * 60, 1)


def _coverage_map(order: int | None) -> dict[str, Any]:
    """A catalog's coverage-map resolution and what it means for ``searched``."""
    if order is None:
        note = (
            'The coverage-map resolution of this catalog is not configured. '
            'Searched means the position was inside the catalog footprint as '
            'given by its HATS coverage map; objects in footprint holes or near '
            'edges may be recorded as searched.'
        )
        return {'footprint_moc_order': None, 'resolution_arcmin': None, 'note': note}
    resolution = healpix_resolution_arcmin(order)
    note = (
        f'Searched means the position was inside the catalog footprint at the '
        f'resolution of its HATS coverage map (HEALPix order {order}, pixels '
        f'about {resolution:g} arcmin across). Objects in footprint holes or '
        f'near edges smaller than that may be recorded as searched even though '
        f'the catalog has no data there.'
    )
    return {
        'footprint_moc_order': order,
        'resolution_arcmin': resolution,
        'note': note,
    }


def _filterable_field(field: FilterField) -> dict[str, Any]:
    """One filterable catalog property and its filter parameter names."""
    return {
        'name': field.name,
        'unit': field.unit,
        'description': field.description,
        'column': field.column,
        'derived_from': (
            {'numerator': field.numerator, 'denominator': field.denominator}
            if field.column is None else None
        ),
        'parameters': [
            f'{field.catalog}.{field.name}_min', f'{field.catalog}.{field.name}_max',
        ],
    }


def _catalogs() -> list[dict[str, Any]]:
    """Each catalog in service, in configured order."""
    releases = {c['name']: c['release'] for c in provenance.catalog_releases()}
    fields_by_catalog: dict[str, list[dict[str, Any]]] = {}
    for field in filter_fields():
        fields_by_catalog.setdefault(field.catalog, []).append(_filterable_field(field))
    meanings = catalog_source_id_meanings()
    result = []
    for cat in settings.CROSSMATCH_CATALOGS:
        name = str(cat['name'])
        result.append({
            'name': name,
            'release': releases[name],
            'catalog_source_id': {
                'column': str(cat['source_id_column']),
                'description': meanings[name],
            },
            'filterable_fields': fields_by_catalog.get(name, []),
            'coverage_map': _coverage_map(cat.get('footprint_moc_order')),
            'match_mode': cat.get('match_mode', 'nearest'),
            'max_matches': cat.get('max_matches'),
        })
    return result


def _join_or(names: list[str]) -> str:
    """Join names as 'a, b or c'.

    Args:
        names: One or more names.

    Returns:
        The names as one phrase.
    """
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} or {names[-1]}"


def catalog_source_id_meanings() -> dict[str, str]:
    """What ``catalog_source_id`` means for each catalog in service (R23).

    Returns:
        ``{catalog name: description}`` in configured order, read live. A
        catalog without a curated meaning is described from its configured
        source-id column.
    """
    releases = {c['name']: c['release'] for c in provenance.catalog_releases()}
    euclid = [
        str(c['name'])
        for c in settings.CROSSMATCH_CATALOGS
        if str(c['name']).startswith('euclid_dr1_mer_')
    ]
    meanings = {}
    for cat in settings.CROSSMATCH_CATALOGS:
        name = str(cat['name'])
        column = str(cat['source_id_column'])
        meaning = _SOURCE_ID_MEANINGS.get(name) or (
            f'The {releases[name]} {column} column: the identifier of the source '
            'in that catalog, served as a string.'
        )
        others = [other for other in euclid if other != name]
        if name in euclid and others:
            meaning += (
                f' The same galaxy can also appear in {_join_or(others)} under a '
                'different object_id.'
            )
        meanings[name] = f'{meaning} Identifiers are unique only within one catalog_name.'
    return meanings


def position_conventions() -> str:
    """Units, frames, and epochs of the positions in responses (R23), read live.

    Rubin object positions are ICRS degrees. A catalog source position is the
    catalog's own, from its configured coordinate columns: the crossmatch
    compares positions as stored, with no proper motion or epoch propagation.

    Returns:
        One paragraph naming each configured catalog's coordinate columns and
        any confirmed epoch note.
    """
    columns = '; '.join(
        f"{cat['name']}: {cat['ra_column']}, {cat['dec_column']}"
        for cat in settings.CROSSMATCH_CATALOGS
    ) or 'none configured'
    notes = ' '.join(
        _POSITION_NOTES[str(cat['name'])]
        for cat in settings.CROSSMATCH_CATALOGS
        if str(cat['name']) in _POSITION_NOTES
    )
    text = (
        'Rubin object positions (ra, dec, and searched positions) are ICRS '
        'right ascension and declination in degrees; radii and separations are '
        'in arcsec. A coincident source position is the catalog\'s own, in '
        'degrees, read from its coordinate columns '
        f'({columns}), in the frame and epoch the catalog publishes: the '
        'crossmatch compares positions as stored, with no proper motion '
        'applied and no epoch propagation.'
    )
    return f'{text} {notes}' if notes else text


def _limits() -> dict[str, Any]:
    """The per-request maximums and budget (KTD12), read live."""
    return {
        'request_budget_seconds': float(settings.API_REQUEST_BUDGET_SECONDS),
        'max_ids': int(settings.API_MAX_IDS),
        'max_positions': int(settings.API_MAX_POSITIONS),
        'max_cone_radius_arcsec': float(settings.API_MAX_CONE_RADIUS_ARCSEC),
        'max_objects_per_position': int(settings.API_MAX_OBJECTS_PER_POSITION),
        'max_objects_per_request': int(settings.API_MAX_OBJECTS_PER_REQUEST),
        'recent_crossmatches': {
            'default_page_size': int(settings.RECENT_CROSSMATCH_DEFAULT_PAGE_SIZE),
            'max_page_size': int(settings.RECENT_CROSSMATCH_MAX_PAGE_SIZE),
            'max_window_hours': int(settings.RECENT_CROSSMATCH_MAX_WINDOW_HOURS),
        },
        'max_summary_nights': int(settings.SUMMARY_MAX_NIGHTS),
    }


#: What the MCP endpoint is, for ``api/describe`` and the docs (R14).
MCP_DESCRIPTION = (
    'A public, read-only Model Context Protocol (MCP) server over the same '
    'lookups as this API, for chat assistants such as Claude.ai and ChatGPT. '
    'Add its URL as a custom connector; no authentication is needed.'
)


def mcp_endpoint() -> dict[str, Any]:
    """The public MCP endpoint, as ``api/describe`` names it (R14; F2).

    Returns:
        A JSON-native dict: ``path`` (site-relative), ``method``,
        ``transport``, ``authentication``, ``description``, and ``tools`` (each
        tool's ``name`` and ``title``, in the order ``tools/list`` serves them).
    """
    # Imported here: the tools module imports this one for describe_service.
    from chat_mcp.tools import TOOLS

    return {
        'path': reverse('mcp'),
        'method': 'POST',
        'transport': 'streamable_http',
        'authentication': 'none',
        'description': MCP_DESCRIPTION,
        'tools': [{'name': tool.name, 'title': tool.title} for tool in TOOLS.values()],
    }


def describe_service() -> dict[str, Any]:
    """The ``api/describe`` body (KTD16; R22, R23).

    Returns:
        A JSON-native dict with ``provenance``, ``catalogs``, ``crossmatch``,
        ``tns``, ``limits``, ``detail_levels``, ``default_detail``,
        ``response_modes``, ``generic_filters``, ``reliability_cuts``,
        ``provenance_recording_release``, and ``mcp``.
    """
    generic = {p.name: p for p in filter_parameters() if p.name in GENERIC_FILTERS}
    return {
        'provenance': provenance.service_provenance(),
        'catalogs': _catalogs(),
        'crossmatch': {
            'radius_arcsec': provenance.crossmatch_radius_arcsec(),
            'nearest_source_per_catalog': all(
                cat.get('match_mode', 'nearest') == 'nearest'
                for cat in settings.CROSSMATCH_CATALOGS
            ),
            'description': NEAREST_SOURCE_RULE,
        },
        'tns': {
            'default_radius_arcsec': float(settings.TNS_MATCH_RADIUS_ARCSEC),
            'max_radius_arcsec': float(settings.API_MAX_CONE_RADIUS_ARCSEC),
        },
        'limits': _limits(),
        'detail_levels': [
            {'name': level, 'description': DETAIL_LEVEL_DESCRIPTIONS[level]}
            for level in DETAIL_LEVELS
        ],
        'default_detail': DEFAULT_DETAIL,
        'response_modes': [
            {'name': mode, 'description': RESPONSE_MODE_DESCRIPTIONS[mode]}
            for mode in RESPONSE_MODES
        ],
        'generic_filters': [
            {
                'name': param.name,
                'kind': param.kind,
                'bound': param.bound,
                'unit': param.unit,
                'is_match_filter': param.is_match_filter,
                'description': param.description,
            }
            for param in (generic[name] for name in GENERIC_FILTERS)
        ],
        'reliability_cuts': provenance.reliability_cuts(),
        'provenance_recording_release': provenance.PROVENANCE_RECORDING_RELEASE,
        'mcp': mcp_endpoint(),
    }
