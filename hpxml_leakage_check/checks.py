import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import Dict, List, NamedTuple, Optional

from . import rules
from .model import below, kid, kids, parse_number, show, text_of


class Finding(NamedTuple):
    check: str
    building: str
    message: str


def building_name(building: ET.Element, index: int) -> str:
    ident = kid(building, "BuildingID")
    value = ident.get("id") if ident is not None else None
    return show(value) if value else "building-%d" % index


def number_problem(label: str, text: Optional[str], floor: Decimal) -> Optional[str]:
    """Return a reason when text is not a number above floor, else None."""
    number = parse_number(text)
    if number is None:
        return "%s is missing" % label if text is None else "%s is %s, not a number" % (label, show(text))
    if number <= floor:
        return "%s is %s, which is not above %s" % (label, text, floor)
    return None


def leak_value_names(measurement: ET.Element) -> List[str]:
    names = []
    if below(measurement, "BuildingAirLeakage", "AirLeakage"):
        names.append("AirLeakage")
    for name in ("EffectiveLeakageArea", "SpecificLeakageArea", "LeakinessDescription"):
        if kid(measurement, name) is not None:
            names.append(name)
    return names


def check_infiltration(details: ET.Element, name: str) -> List[Finding]:
    out: List[Finding] = []
    measurements = below(details, "Enclosure", "AirInfiltration", "AirInfiltrationMeasurement")
    with_value = [m for m in measurements if leak_value_names(m)]
    if len(with_value) == 0:
        out.append(Finding("infil-one-value", name, "no AirInfiltrationMeasurement has AirLeakage, EffectiveLeakageArea, SpecificLeakageArea or LeakinessDescription (exactly one is needed)"))
    elif len(with_value) > 1:
        out.append(Finding("infil-one-value", name, "%d AirInfiltrationMeasurement entries carry a leakage value (exactly one is allowed)" % len(with_value)))
    year = below(details, "BuildingSummary", "BuildingConstruction", "YearBuilt")
    for m in with_value:
        pairs = [("AirLeakage", below(m, "BuildingAirLeakage", "AirLeakage")), ("EffectiveLeakageArea", kids(m, "EffectiveLeakageArea")), ("SpecificLeakageArea", kids(m, "SpecificLeakageArea"))]
        for label, found in pairs:
            for elem in found:
                problem = number_problem(label, text_of(elem), Decimal(0))
                if problem:
                    out.append(Finding("infil-one-value", name, problem))
        for elem in kids(m, "LeakinessDescription"):
            if text_of(elem) not in rules.LEAKINESS:
                out.append(Finding("infil-one-value", name, "LeakinessDescription is %s, not one of: %s" % (show(text_of(elem) or ""), ", ".join(rules.LEAKINESS))))
            if not year or not text_of(year[0]):
                out.append(Finding("infil-one-value", name, "LeakinessDescription needs BuildingSummary/BuildingConstruction/YearBuilt"))
    return out


def check_pressure(details: ET.Element, name: str) -> List[Finding]:
    out: List[Finding] = []
    for m in below(details, "Enclosure", "AirInfiltration", "AirInfiltrationMeasurement"):
        for leak in kids(m, "BuildingAirLeakage"):
            unit = text_of(kid(leak, "UnitofMeasure"))
            if unit not in rules.LEAK_UNITS:
                out.append(Finding("ach-pressure", name, "BuildingAirLeakage/UnitofMeasure is %s, not one of: %s" % ("missing" if unit is None else show(unit), ", ".join(rules.LEAK_UNITS))))
            elif unit in rules.NEEDS_PRESSURE:
                pressure = kid(m, "HousePressure")
                problem = number_problem("HousePressure", text_of(pressure), Decimal(0))
                if problem:
                    out.append(Finding("ach-pressure", name, "%s needs the pressure it was measured at: %s" % (unit, problem)))
    return out


def check_unit_test(details: ET.Element, name: str) -> List[Finding]:
    out: List[Finding] = []
    facility = below(details, "BuildingSummary", "BuildingConstruction", "ResidentialFacilityType")
    kind = text_of(facility[0]) if facility else None
    if kind not in rules.ATTACHED_TYPES:
        return out
    for m in below(details, "Enclosure", "AirInfiltration", "AirInfiltrationMeasurement"):
        if leak_value_names(m):
            test = text_of(kid(m, "TypeOfInfiltrationLeakage"))
            if test not in rules.UNIT_TEST_TYPES:
                out.append(Finding("unit-test-type", name, "%s needs TypeOfInfiltrationLeakage of unit total or unit exterior only; found %s" % (kind, "none" if test is None else show(test))))
        for aext in below(m, "extension", "Aext"):
            problem = number_problem("extension/Aext", text_of(aext), Decimal(0))
            if problem:
                out.append(Finding("unit-test-type", name, problem))
    return out


def check_duct(measure: ET.Element, name: str, side_counts: Dict[str, int]) -> List[Finding]:
    out: List[Finding] = []
    side = text_of(kid(measure, "DuctType"))
    if side in rules.DUCT_SIDES:
        side_counts[side or ""] += 1
    else:
        out.append(Finding("duct-leak-pair", name, "DuctType is %s, not supply or return" % ("missing" if side is None else show(side))))
    leak = kid(measure, "DuctLeakage")
    if leak is None:
        return out + [Finding("duct-leak-pair", name, "%s DuctLeakageMeasurement has no DuctLeakage" % (side or "a"))]
    label = side or "a"
    units = text_of(kid(leak, "Units"))
    if units == rules.DUCT_UNITS_REFUSED:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage Units %s is valid in the schema but the OpenStudio-HPXML rules refuse it" % (label, units)))
    elif units not in rules.DUCT_UNITS:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage Units is %s, not one of: %s" % (label, "missing" if units is None else show(units), ", ".join(rules.DUCT_UNITS))))
    where = text_of(kid(leak, "TotalOrToOutside"))
    if where is None:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage has no TotalOrToOutside (it must be to outside)" % label))
    elif where == rules.TOTAL:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage TotalOrToOutside total is valid in the schema but the OpenStudio-HPXML rules refuse it (it must be to outside)" % label))
    elif where != rules.TO_OUTSIDE:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage TotalOrToOutside is %s, not to outside" % (label, show(where))))
    number = parse_number(text_of(kid(leak, "Value")))
    if number is None:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage Value is missing or not a number" % label))
    elif number < 0:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage Value %s is negative" % (label, number)))
    elif units == "Percent" and number >= 1:
        out.append(Finding("duct-leak-pair", name, "%s duct leakage Percent Value %s is 1 or more (write a fraction below 1)" % (label, number)))
    return out


def check_ducts(details: ET.Element, name: str) -> List[Finding]:
    out: List[Finding] = []
    for system in details.iter("{%s}AirDistribution" % rules.NAMESPACE):
        kind = text_of(kid(system, "AirDistributionType"))
        if kind not in rules.FULL_DUCT_TYPES + rules.SINGLE_DUCT_TYPES:
            continue
        counts = {"supply": 0, "return": 0}
        for measure in kids(system, "DuctLeakageMeasurement"):
            out.extend(check_duct(measure, name, counts))
        for side in rules.DUCT_SIDES:
            if kind in rules.FULL_DUCT_TYPES and counts[side] != 1:
                out.append(Finding("duct-leak-pair", name, "%s system needs exactly one %s DuctLeakageMeasurement; found %d" % (kind, side, counts[side])))
            elif kind in rules.SINGLE_DUCT_TYPES and counts[side] > 1:
                out.append(Finding("duct-leak-pair", name, "%s system allows at most one %s DuctLeakageMeasurement; found %d" % (kind, side, counts[side])))
    return out


def run_checks(root: ET.Element) -> List[Finding]:
    out: List[Finding] = []
    for index, building in enumerate(kids(root, "Building"), 1):
        name = building_name(building, index)
        for details in kids(building, "BuildingDetails"):
            out.extend(check_infiltration(details, name))
            out.extend(check_pressure(details, name))
            out.extend(check_unit_test(details, name))
            out.extend(check_ducts(details, name))
    return out


def render(found: List[Finding]) -> str:
    lines = ["%s %s: %s" % (f.check, f.building, f.message) for f in found]
    counts = ", ".join("%s %d" % (c, len([f for f in found if f.check == c])) for c in rules.CHECK_IDS)
    lines.append("findings: %d (%s)" % (len(found), counts))
    return chr(10).join(lines) + chr(10)
