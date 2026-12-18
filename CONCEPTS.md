# Concepts

Shared domain vocabulary for this project — entities, named processes, and status
concepts with project-specific meaning. Seeded with core domain vocabulary, then
accretes as ce-compound captures and refreshes learnings; direct edits are
fine. Glossary only, not a spec or catch-all.

## Crossmatch domain

### Crossmatch
The core operation, and the service itself: matching each incoming Alert's sky position
against astronomical source catalogs to find known sources nearby. The match is purely
positional — coordinates within a fixed angular radius — not based on brightness, color,
or time.

### Alert
A transient-source detection ingested from a Broker, carrying a sky position (right
ascension and declination, in degrees) and a Rubin object identifier. Alerts are the
input stream the service crossmatches and publishes results for. The service keeps
one Alert per Rubin object, not per detection: repeat detections of the same object, and
repeat deliveries from the same Broker, add nothing, so counts of Alerts are counts of
objects.

An Alert moves through a status lifecycle as the pipeline processes it: *ingested* on
arrival, *queued* when selected into a crossmatch batch, *matched* once that batch's
crossmatch has run, and *notified* once its results have been published. The queued
state is the unit of recovery: a batch whose worker is killed mid-run leaves its alerts
stranded *queued* — a recovery timer later reverts them to *ingested* for re-dispatch
rather than losing them, and an overrunning batch reverts itself the same way.

### Batch
The unit of crossmatch work: a set of *ingested* Alerts accumulated and dispatched
together so a single crossmatch runs against the catalogs for the whole set rather than
one crossmatch per Alert.

A Batch fills until it either reaches a maximum size or a maximum wait timer elapses,
whichever comes first — under low alert volume the timer is what closes it. On dispatch
its Alerts become *queued*, then *matched* once the Batch's crossmatch completes; the
*queued* state carries the recovery semantics described under Alert.

### Provenance
The record of the rules a crossmatch ran under (the match radius, the catalog releases
searched, and each **Broker**'s reliability cut and who enforces it), stored with every
object a **Batch** crossmatched, so a **Match** can be read against the rules that produced it.

Provenance is read from the service's configuration when the Batch runs, not when its Alerts
were ingested. Changing any of those settings, a Broker switch included, therefore applies to
Alerts already ingested or queued: switching a Broker off before its queued Alerts are matched
records them without that Broker's cut. Objects with no recorded provenance
are shown a best-guess provenance built from the current configuration, labeled as such.

### Reliability
The LSST real/bogus score for a detection: a 0-to-1 estimate of the probability that a
diaSource is a genuine astrophysical transient rather than an imaging artifact. A
minimum-reliability filter is applied before delivery, so delivered Alerts carry a score
above that floor: ANTARES and Lasair enforce it in their own broker-side filters, while
the Pitt-Google subscription and the Babamul and Fink consumers enforce the service's own
configured minimum. It is the ranking basis for "most likely transient" queries. The value
is per-diaSource and, where the read model persists it, is captured once, from the
object's first delivery: the delivering broker's score at that time (for Lasair, its
latest detection's score).

### Template instrument
The instrument whose images built the reference template a detection was differenced
against (Rubin's own camera, or another survey's camera standing in where Rubin has no
template yet), together with whether that template mixed instruments. The service only
reports it, on every published **Payload**, and never acts on it. Unlike **Reliability**,
it is not strictly first-seen: the two values are taken together from the first
**Delivery** that carries both, a later Delivery fills them only while both are still
empty, and nothing overwrites them, because some **Brokers** never carry them.

### Observing night
A Rubin night of observation, named by its dayObs date: the calendar date in UTC minus
12 hours, so one night never straddles two names. An Alert belongs to a night by its stored
observation time, not by when the service ingested it; "last night" means the most recent
night whose observing has begun (the date rolls over at 12:00 UTC, but a night counts as
begun only from about 23:00 UTC, when observing starts in Chile). Any night can still gain
Alerts when a broker first delivers an object detected earlier; a recent night is flagged
provisional while most of that growth is still expected. A night is *observed* when
Alerts belong to it by observation time; on a night Rubin did not observe, a Broker's
silence is expected, not a fault.

### Observation-time basis
How an Alert's stored observation time was obtained, recorded at its first delivery:
*first detection* (an object-level first-detection time or the earliest detection in the
delivered history), *later detection* (only the detection that triggered delivery was
available), *broker receive* (the broker's own receive time), or *ingest time* (no
observation time at all). Alerts ingested before the basis was recorded have none. Only a
first-detection basis guarantees the Alert sits in the night of its first detection; the
others may place it in a later night.

### Delivery
The record that one **Broker** delivered one **Alert**: an Alert has at most one Delivery
per Broker, however often that Broker repeats it. Per-broker arrival counts, and the
check that a Broker has gone silent, count Deliveries rather than Alerts.

### Broker
An upstream service that delivers the Vera C. Rubin Observatory alert stream — ANTARES,
Lasair, Pitt-Google, Babamul, and Fink. Pitt-Google, Babamul, and Fink are switched on or
off per cluster. Only enabled Brokers
are named as *current* Brokers: the Brokers page, the reliability cuts, the chat connector. A switched-off
Broker's past **Deliveries** still count in summaries and lookups.
Each Broker has its own ingestion and normalization path that
maps its wire format onto the common Alert shape.

### HATS catalog
A large astronomical source catalog stored in HATS (Hierarchical Adaptive Tiling Scheme)
format and queried via LSDB on the Dask cluster — Gaia DR3, DES Y6 Gold, DELVE DR3 Gold,
SkyMapper DR4, Euclid DR1 MER Deep, Euclid DR1 MER Wide, and, on clusters that switch them on,
Gaia DR4 (a separate catalog from Gaia DR3; many, not all, of its source_id values match DR3's),
Euclid DR1 MER Deep Mode and Wide Mode (Euclid sky the Deep and Wide catalogs do not cover,
chiefly the COSMOS field for Deep Mode), and Roman RAPID Rally (preliminary Roman difference-imaging transients in the Roman Rally
fields; for Rubin, the COSMOS and Euclid Deep Field South deep drilling fields). Column naming is inconsistent across catalogs: some lowercase, some
uppercase, and SkyMapper coordinates carry a J2000 suffix.

### Catalog copy
One URL at which a **HATS catalog** is served; a catalog may have several copies at
different hosts, treated as identical and listed in preference order. The *current* copy is
the one that last served reads; the service moves off it only when it fails. A copy
unreachable longer than a configured threshold is *long-failed*: batches stop trying it
until a periodic probe finds it answering. A catalog becomes a **Skipped catalog** for a
Batch only when no usable copy can be read.

### Match
A catalog source found within the crossmatch radius of an Alert, together with its
angular separation. The Match is the unit of result the service produces. Each catalog's
matching mode decides how many: *nearest* keeps only the nearest source in the radius,
*all* keeps every source in the radius up to a per-catalog cap (the Euclid catalogs),
so an Alert can have several Matches from one catalog. It is a
coincident source at the Alert's position, not a host-galaxy association: offset hosts
generally fall outside the radius, so the absence of a Match does not mean hostless.

### Skipped catalog
A catalog that a Batch's crossmatch could not read from any usable **Catalog copy**
even after retrying transient read failures (dropped connections to the catalog's host,
or error responses from it), or whose fallback copy turned out not to match the
configured catalog. The
Batch still completes for the other catalogs, and the Payloads it publishes are marked
partial.

A Batch reverts its Alerts to *ingested* only when every catalog failed; an error that is
not a transient read failure still fails the whole Batch. A skipped catalog is distinct
from a catalog that was searched and held no Match, and from an Alert outside a catalog's
sky footprint.

### Payload
The per-Match JSON record published to the public astronomy community over Hopskotch. It
is built from a per-catalog selection of catalog columns, with values coerced from
catalog/dataframe types to JSON-native ones and keys normalized to a stable form. Beside
those catalog columns it carries per-object values that every Match of an object shares,
such as the **Template instrument**.

### diaObjectId
The Rubin identifier of an Alert's source object: a 64-bit integer that must be carried
as int64 end to end and coerced explicitly before JSON, never allowed to round-trip
through a float.

### Hopskotch
The SCiMMA Kafka-based distribution service over which the service publishes Payloads to
the public astronomy community.

### Replay
Re-running a fixed sample of historical Alerts through the same crossmatch computation
production uses, without persisting or publishing anything, to validate a change to the
crossmatch stack (typically a dependency upgrade) when no live alerts are available. A
replay produces a *snapshot* (the Matches and Payloads it computed, plus the versions and
configuration it ran under); two snapshots are compared, and every difference must be
explained before the change is trusted in PROD. Samples come from PROD history; replays
run on DEV.

### Cluster alignment
The requirement that the service and the Dask cluster it sends crossmatch work to run the
same versions of the packages whose objects cross between them. A mismatch can break
serialization silently, so the service refuses to start its workers against a misaligned
cluster. A *cluster-aligned upgrade* changes those versions on both sides together and
rolls the Dask cluster first, so the service never runs ahead of it; a Replay brackets
the rollout.

## Auth gate (operator surfaces)

### Operator surface
An internal, ops-facing web UI exposed for running the service — the Grafana monitoring
dashboards, the Alertmanager and Prometheus UIs, and the Flower Celery dashboard. Operator surfaces are gated behind per-user
authentication; they are not public and are not part of the science data path.

### Gate
The per-user authentication layer in front of the operator surfaces: a single
oauth2-proxy acting as an OIDC client of CILogon, enforced at the edge by Traefik
forwardAuth. "Behind the gate" means a request must carry a valid, authorized session
to reach the surface.

### Auth host
The dedicated hostname that serves the oauth2-proxy sign-in, callback, and auth-check
endpoints for the Gate. It is a distinct host from the surfaces it protects, so one
oauth2-proxy and one OIDC client can front several surfaces.

### Roster
The allowlist of people authorized to pass the Gate, expressed as a list of CILogon
subject identifiers. Authorization keys on the subject (the stable CILogon User
Identifier) and never on email, which upstream federations can reassign. Authentication
succeeds for any CILogon user; the Roster is what grants access.

## Flagged ambiguities

- "Transient" means an astrophysical transient source (what an Alert reports) in domain
  prose. In the crossmatch code a "transient read error" is a retryable catalog-read
  failure; the two are unrelated.
- "diaObjectId" alone means Rubin's identifier (the **diaObjectId** entry). Roman's RAPID
  pipeline also names its transient objects diaObjects with a `diaObjectId`; that value is
  a Roman identifier carried inside a Roman RAPID **Match**, unrelated to the Rubin one.
- "Alert" alone means a Rubin transient alert (the **Alert** entry). An operator
  notification from the service's own monitoring, such as a Broker going silent or
  publishing stalling, is a *pipeline alert*; the two are unrelated, and a pipeline alert
  can fire while no Rubin Alerts arrive at all.
