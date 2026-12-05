# hpxml-leakage-check

Check one HPXML file for air-leakage and duct-leakage values a home-energy model can use.

[![Checks](https://github.com/bde-labs/hpxml-leakage-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/hpxml-leakage-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/hpxml-leakage-check hpxml-leakage-check path/to/input

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/hpxml-leakage-check
hpxml-leakage-check path/to/input

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/hpxml-leakage-check.git && cd hpxml-leakage-check
python3 -B -m hpxml_leakage_check samples/clean.xml
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, the bundled sample prints:

```
findings: 0 (infil-one-value 0, ach-pressure 0, unit-test-type 0, duct-leak-pair 0)
```

A small offline tool that reads one HPXML 5.0 file (the XML format home-energy tools use to pass a house description around) and lists the air-leakage and duct-leakage entries that lack a needed partner, use the wrong kind of number, or would be refused by the OpenStudio-HPXML energy-modelling workflow even though the file is valid against the XML Schema. It reads the file only. It never runs a simulation, never writes a file and never connects to anything.

**What a clean result means.** This checks how leakage inputs are written against one tool's published rules (OpenStudio-HPXML at commit `c1b86919fa32f067f50d2acdc8fd57a86ce23d36`, validator file `EPvalidator.sch`), not whether a house meets any energy code. The code-limit numbers and tables are not included. A clean result does not mean OpenStudio-HPXML will run the file, because other rules exist. The validator was read, not run.

## Run

From this folder: `python3 -B -m hpxml_leakage_check HPXML_FILE` (use `-` to read standard input). `bash check` runs the unit tests and the committed samples, offline.

## Input

One XML file of at most 1,000,000 bytes whose root is `HPXML` in the namespace `http://hpxmlonline.com/2025/12`. Each `Building/BuildingDetails` is checked on its own. A file that cannot be read, is too large, is not well-formed, contains a DOCTYPE (which could expand entities), or has another root or namespace exits 2 with one stderr line and nothing on stdout.

## Output and exit codes

One line per finding, `CHECK-ID BUILDING: message`, where BUILDING is the `id` of `BuildingID` or `building-N` (N counts the `Building` elements from 1). Then `findings: N (infil-one-value A, ach-pressure B, unit-test-type C, duct-leak-pair D)`. Exit 1 if there is any finding, 0 if there is none, 2 for unusable input and bad usage.

## Rules

- `infil-one-value`: exactly one `AirInfiltrationMeasurement` under `Enclosure/AirInfiltration` carries a leakage value (`BuildingAirLeakage/AirLeakage`, `EffectiveLeakageArea`, `SpecificLeakageArea` or `LeakinessDescription`); none or several is reported. A value that is not a plain number above 0 is reported. A `LeakinessDescription` must be `very tight`, `tight`, `average`, `leaky` or `very leaky` and needs `BuildingSummary/BuildingConstruction/YearBuilt`.
- `ach-pressure`: `BuildingAirLeakage/UnitofMeasure` must be `CFM`, `CFMnatural`, `ACH` or `ACHnatural`. With `ACH` or `CFM` the measurement also needs a `HousePressure` that is a number above 0 (the pressure the number was taken at, 50 Pa for a typical blower-door test). The natural units need no pressure.
- `unit-test-type`: when `ResidentialFacilityType` is `single-family attached` or `apartment unit`, each measurement with a leakage value needs `TypeOfInfiltrationLeakage` of `unit total` or `unit exterior only`, and `extension/Aext`, when present, must be above 0.
- `duct-leak-pair`: for each `AirDistribution` of type `regular velocity` or `gravity`, exactly one `DuctLeakageMeasurement` with `DuctType` `supply` and exactly one with `return`; a `fan coil` system allows at most one of each. In those systems each measurement needs `DuctLeakage/Units` of `CFM25`, `CFM50` or `Percent` (`CFM per Std 152` is reported as refused), `TotalOrToOutside` of `to outside` (a missing one and `total` are reported separately; `total` is valid in the schema but refused by the rules), and a numeric `Value` that is not negative (a `Percent` value must be below 1).

## Not checked

XSD validation, any other HPXML element, simulation, energy-code limits, unit conversion, other HPXML versions, and other duct system types. Whether older OpenStudio-HPXML releases accepted `CFM per Std 152` is unknown, and other HPXML consumers may apply different rules. The samples are written fresh for this project: generic ids, no addresses, no real homes, and no files, rule text or code copied from OpenStudio-HPXML.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/hpxml-leakage-check/issues) or start a [discussion](https://github.com/bde-labs/hpxml-leakage-check/discussions). Run `bash check` from the repository root to verify all tests offline.
