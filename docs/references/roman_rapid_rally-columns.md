# roman_rapid_rally — column reference

- Configured URL: `http://slac.data.lsdb.io:10942/lsdb/roman/roman_rapid_rally_dia_object`
- Resolved catalog root: `http://slac.data.lsdb.io:10942/lsdb/roman/roman_rapid_rally_dia_object/roman_rapid_rally_dia_object`
- Total columns: **87**
- Note: Preliminary, unvetted RAPID output for the Roman Rally fields. `diaSource` and `diaForcedSource` are nested light curves (one list per object) and are not published; `diaObjectId` is Roman's identifier, unrelated to Rubin's.
- Note: `photoZ` is empty for every object in the 2026-12-11 build, and each `<filter>PsfFluxMean` is set only where that filter observed the object.

| # | Column | Arrow dtype |
| - | ------ | ----------- |
| 1 | `_healpix_29` | `int64` |
| 2 | `diaObjectId` | `int64` |
| 3 | `ra0` | `double` |
| 4 | `dec0` | `double` |
| 5 | `ra` | `double` |
| 6 | `dec` | `double` |
| 7 | `raSigma` | `float` |
| 8 | `decSigma` | `float` |
| 9 | `nDiaSources` | `int32` |
| 10 | `nCoverage` | `int32` |
| 11 | `firstDiaSourceMjd` | `double` |
| 12 | `lastDiaSourceMjd` | `double` |
| 13 | `photoZ` | `float` |
| 14 | `photoZErr` | `float` |
| 15 | `F062PsfFluxMean` | `float` |
| 16 | `F062PsfFluxMeanErr` | `float` |
| 17 | `F062PsfFluxSigma` | `float` |
| 18 | `F062PsfFluxNdata` | `int32` |
| 19 | `F062PsfFluxMin` | `float` |
| 20 | `F062PsfFluxMax` | `float` |
| 21 | `F062PsfFluxMaxSlope` | `float` |
| 22 | `F062PsfFluxErrMean` | `float` |
| 23 | `F087PsfFluxMean` | `float` |
| 24 | `F087PsfFluxMeanErr` | `float` |
| 25 | `F087PsfFluxSigma` | `float` |
| 26 | `F087PsfFluxNdata` | `int32` |
| 27 | `F087PsfFluxMin` | `float` |
| 28 | `F087PsfFluxMax` | `float` |
| 29 | `F087PsfFluxMaxSlope` | `float` |
| 30 | `F087PsfFluxErrMean` | `float` |
| 31 | `F106PsfFluxMean` | `float` |
| 32 | `F106PsfFluxMeanErr` | `float` |
| 33 | `F106PsfFluxSigma` | `float` |
| 34 | `F106PsfFluxNdata` | `int32` |
| 35 | `F106PsfFluxMin` | `float` |
| 36 | `F106PsfFluxMax` | `float` |
| 37 | `F106PsfFluxMaxSlope` | `float` |
| 38 | `F106PsfFluxErrMean` | `float` |
| 39 | `F129PsfFluxMean` | `float` |
| 40 | `F129PsfFluxMeanErr` | `float` |
| 41 | `F129PsfFluxSigma` | `float` |
| 42 | `F129PsfFluxNdata` | `int32` |
| 43 | `F129PsfFluxMin` | `float` |
| 44 | `F129PsfFluxMax` | `float` |
| 45 | `F129PsfFluxMaxSlope` | `float` |
| 46 | `F129PsfFluxErrMean` | `float` |
| 47 | `F146PsfFluxMean` | `float` |
| 48 | `F146PsfFluxMeanErr` | `float` |
| 49 | `F146PsfFluxSigma` | `float` |
| 50 | `F146PsfFluxNdata` | `int32` |
| 51 | `F146PsfFluxMin` | `float` |
| 52 | `F146PsfFluxMax` | `float` |
| 53 | `F146PsfFluxMaxSlope` | `float` |
| 54 | `F146PsfFluxErrMean` | `float` |
| 55 | `F158PsfFluxMean` | `float` |
| 56 | `F158PsfFluxMeanErr` | `float` |
| 57 | `F158PsfFluxSigma` | `float` |
| 58 | `F158PsfFluxNdata` | `int32` |
| 59 | `F158PsfFluxMin` | `float` |
| 60 | `F158PsfFluxMax` | `float` |
| 61 | `F158PsfFluxMaxSlope` | `float` |
| 62 | `F158PsfFluxErrMean` | `float` |
| 63 | `F184PsfFluxMean` | `float` |
| 64 | `F184PsfFluxMeanErr` | `float` |
| 65 | `F184PsfFluxSigma` | `float` |
| 66 | `F184PsfFluxNdata` | `int32` |
| 67 | `F184PsfFluxMin` | `float` |
| 68 | `F184PsfFluxMax` | `float` |
| 69 | `F184PsfFluxMaxSlope` | `float` |
| 70 | `F184PsfFluxErrMean` | `float` |
| 71 | `F213PsfFluxMean` | `float` |
| 72 | `F213PsfFluxMeanErr` | `float` |
| 73 | `F213PsfFluxSigma` | `float` |
| 74 | `F213PsfFluxNdata` | `int32` |
| 75 | `F213PsfFluxMin` | `float` |
| 76 | `F213PsfFluxMax` | `float` |
| 77 | `F213PsfFluxMaxSlope` | `float` |
| 78 | `F213PsfFluxErrMean` | `float` |
| 79 | `dataset` | `string` |
| 80 | `alertDiaSourceId` | `int64` |
| 81 | `alertMidpointMjd` | `double` |
| 82 | `alertTimeProcessedMjd` | `double` |
| 83 | `nAlerts` | `int32` |
| 84 | `nSources` | `int32` |
| 85 | `nForcedSources` | `int32` |
| 86 | `diaSource` | `struct<diaSourceId: list<element: int64>, expId: list<element: int64>, detector: list<element: int32>, midpointMjd: list<element: double>, timeProcessedMjd: list<element: double>, exposureTime: list<element: float>, ra: list<element: double>, dec: list<element: double>, x: list<element: float>, y: list<element: float>, xErr: list<element: float>, yErr: list<element: float>, raErr: list<element: float>, decErr: list<element: float>, band: list<element: string>, psfFlux: list<element: float>, psfFluxErr: list<element: float>, snr: list<element: float>, isNegative: list<element: bool>, apFlux: list<element: float>, apFluxErr: list<element: float>, zeroPoint: list<element: float>, pixelAreaFactor: list<element: float>, scienceFlux: list<element: float>, scienceFluxErr: list<element: float>, refFlux: list<element: float>, refFluxErr: list<element: float>, diffimglimmag: list<element: float>, psfQfit: list<element: float>, psfCfit: list<element: float>, psfRChi2: list<element: float>, psfNdata: list<element: int32>, sharpness: list<element: float>, roundness1: list<element: float>, roundness2: list<element: float>, elongation: list<element: float>, peak: list<element: float>, extendedness: list<element: float>, reliability: list<element: float>, reliabilityThreshold: list<element: float>, reliabilityVersion: list<element: string>, ixx: list<element: float>, iyy: list<element: float>, ixy: list<element: float>, ixxErr: list<element: float>, iyyErr: list<element: float>, ixyErr: list<element: float>, psfFitFlags: list<element: int64>, isSSCandidate: list<element: bool>, firstRefMjd: list<element: double>, lastRefMjd: list<element: double>, refMayContainObject: list<element: bool>, field: list<element: int32>, hp6: list<element: int32>, hp9: list<element: int32>, diffImageId: list<element: int64>, observationId: list<element: string>, program: list<element: int32>, plan: list<element: int32>, pass: list<element: int32>, segment: list<element: int32>, observation: list<element: int32>, visit: list<element: int32>, exposure: list<element: int32>, survey: list<element: string>, programCategory: list<element: string>, isTrigger: list<element: bool>, alertTimeProcessedMjd: list<element: double>, schemaVersion: list<element: string>, pipelineVersion: list<element: string>>` |
| 87 | `diaForcedSource` | `struct<diaForcedSourceId: list<element: int64>, expId: list<element: int64>, detector: list<element: int32>, ra: list<element: double>, dec: list<element: double>, band: list<element: string>, psfFlux: list<element: float>, psfFluxErr: list<element: float>, scienceFlux: list<element: float>, scienceFluxErr: list<element: float>, zeroPoint: list<element: float>, pixelAreaFactor: list<element: float>, psfFitFlags: list<element: int64>, midpointMjd: list<element: double>, timeProcessedMjd: list<element: double>>` |
