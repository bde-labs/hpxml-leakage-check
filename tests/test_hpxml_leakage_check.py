import contextlib
import io
import os
import sys
import unittest
import xml.etree.ElementTree as ET
from typing import Any, List, Optional, Union

from hpxml_leakage_check import rules
from hpxml_leakage_check.checks import render, run_checks
from hpxml_leakage_check.cli import main
from hpxml_leakage_check.model import parse_hpxml, parse_number

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NS = rules.NAMESPACE


def ach(unit: str = "ACH", value: str = "5", pressure: Optional[str] = "50", extra: str = "") -> str:
    p = "" if pressure is None else "<HousePressure>%s</HousePressure>" % pressure
    u = "" if unit == "" else "<UnitofMeasure>%s</UnitofMeasure>" % unit
    return "<AirInfiltrationMeasurement>%s<BuildingAirLeakage>%s<AirLeakage>%s</AirLeakage></BuildingAirLeakage>%s</AirInfiltrationMeasurement>" % (p, u, value, extra)


def duct(side: str = "supply", units: Optional[str] = "CFM25", value: str = "60", where: Optional[str] = "to outside") -> str:
    parts = ["<DuctType>%s</DuctType>" % side] if side else []
    inner = ""
    if units is not None:
        inner += "<Units>%s</Units>" % units
    inner += "<Value>%s</Value>" % value if value != "" else ""
    if where is not None:
        inner += "<TotalOrToOutside>%s</TotalOrToOutside>" % where
    return "<DuctLeakageMeasurement>%s<DuctLeakage>%s</DuctLeakage></DuctLeakageMeasurement>" % ("".join(parts), inner)


def system(kind: str, *measures: str) -> str:
    return "<AirDistribution><AirDistributionType>%s</AirDistributionType>%s</AirDistribution>" % (kind, "".join(measures))


CLEAN_DUCTS = system("regular velocity", duct("supply"), duct("return", value="40"))


def doc(measures: Optional[List[str]] = None, facility: str = "single-family detached", year: Optional[str] = "1995", ducts: Optional[List[str]] = None, ident: Optional[str] = "house-a", namespace: str = NS) -> str:
    items = [ach()] if measures is None else measures
    systems = [CLEAN_DUCTS] if ducts is None else ducts
    year_xml = "" if year is None else "<YearBuilt>%s</YearBuilt>" % year
    building_id = "" if ident is None else '<BuildingID id="%s"/>' % ident
    return (
        '<HPXML xmlns="%s" schemaVersion="5.0"><Building>%s<BuildingDetails>'
        "<BuildingSummary><BuildingConstruction><ResidentialFacilityType>%s</ResidentialFacilityType>%s</BuildingConstruction></BuildingSummary>"
        "<Enclosure><AirInfiltration>%s</AirInfiltration></Enclosure>"
        "<Systems><HVAC><HVACDistribution><DistributionSystemType>%s</DistributionSystemType></HVACDistribution></HVAC></Systems>"
        "</BuildingDetails></Building></HPXML>"
    ) % (namespace, building_id, facility, year_xml, "".join(items), "".join(systems))


def parsed(text: str) -> ET.Element:
    root, problem = parse_hpxml(text.encode("utf-8"))
    assert root is not None, problem
    return root


def found(text: str) -> List[str]:
    return [f.check for f in run_checks(parsed(text))]


def messages(text: str) -> str:
    return " | ".join(f.message for f in run_checks(parsed(text)))


def run(argv: List[str], stdin: Optional[Union[str, bytes]] = None) -> List[Any]:
    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdin
    if stdin is not None:
        raw = stdin if isinstance(stdin, bytes) else stdin.encode("utf-8")
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
    finally:
        sys.stdin = saved
    return [code, out.getvalue(), err.getvalue()]


def sample(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


class HpxmlLeakageTests(unittest.TestCase):
    def test_clean_sample_exits_0(self) -> None:
        code, out, err = run([sample("clean.xml")])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "findings: 0 (infil-one-value 0, ach-pressure 0, unit-test-type 0, duct-leak-pair 0)" + chr(10))

    def test_clean_document_has_no_findings(self) -> None:
        self.assertEqual(found(doc()), [])

    def test_two_measurements_reported(self) -> None:
        self.assertEqual(found(doc([ach(), ach(value="6")])), ["infil-one-value"])
        self.assertIn("2 AirInfiltrationMeasurement", messages(doc([ach(), ach(value="6")])))

    def test_no_measurement_reported(self) -> None:
        self.assertEqual(found(doc([])), ["infil-one-value"])
        self.assertEqual(found(doc(["<AirInfiltrationMeasurement><HousePressure>50</HousePressure></AirInfiltrationMeasurement>"])), ["infil-one-value"])

    def test_value_must_be_a_number_above_zero(self) -> None:
        for bad in ("0", "-3", "abc", "", "1e2"):
            self.assertEqual(found(doc([ach(value=bad)])), ["infil-one-value"], bad)
        area = "<AirInfiltrationMeasurement><EffectiveLeakageArea>0</EffectiveLeakageArea></AirInfiltrationMeasurement>"
        self.assertEqual(found(doc([area])), ["infil-one-value"])
        spec = "<AirInfiltrationMeasurement><SpecificLeakageArea>0.00035</SpecificLeakageArea></AirInfiltrationMeasurement>"
        self.assertEqual(found(doc([spec])), [])

    def test_leakiness_description_values_and_year(self) -> None:
        good = "<AirInfiltrationMeasurement><LeakinessDescription>tight</LeakinessDescription></AirInfiltrationMeasurement>"
        bad = "<AirInfiltrationMeasurement><LeakinessDescription>airy</LeakinessDescription></AirInfiltrationMeasurement>"
        self.assertEqual(found(doc([good])), [])
        self.assertEqual(found(doc([bad])), ["infil-one-value"])
        self.assertEqual(found(doc([good], year=None)), ["infil-one-value"])
        self.assertIn("YearBuilt", messages(doc([good], year=None)))

    def test_unit_of_measure_must_be_known(self) -> None:
        self.assertEqual(found(doc([ach(unit="ELA")])), ["ach-pressure"])
        self.assertEqual(found(doc([ach(unit="")])), ["ach-pressure"])

    def test_ach_without_pressure_reported(self) -> None:
        self.assertEqual(found(doc([ach(pressure=None)])), ["ach-pressure"])
        self.assertIn("HousePressure is missing", messages(doc([ach(pressure=None)])))

    def test_cfm_without_pressure_reported(self) -> None:
        self.assertEqual(found(doc([ach(unit="CFM", value="900", pressure=None)])), ["ach-pressure"])

    def test_pressure_must_be_a_number_above_zero(self) -> None:
        for bad in ("0", "-50", "fifty"):
            self.assertEqual(found(doc([ach(pressure=bad)])), ["ach-pressure"], bad)
        self.assertEqual(found(doc([ach(unit="CFM", value="900", pressure="25")])), [])

    def test_natural_units_need_no_pressure(self) -> None:
        self.assertEqual(found(doc([ach(unit="ACHnatural", value="0.4", pressure=None)])), [])
        self.assertEqual(found(doc([ach(unit="CFMnatural", value="300", pressure=None)])), [])

    def test_attached_unit_building_total_reported(self) -> None:
        text = doc([ach(extra="<TypeOfInfiltrationLeakage>building total</TypeOfInfiltrationLeakage>")], facility="apartment unit")
        self.assertEqual(found(text), ["unit-test-type"])

    def test_attached_unit_interior_only_reported(self) -> None:
        text = doc([ach(extra="<TypeOfInfiltrationLeakage>unit interior only</TypeOfInfiltrationLeakage>")], facility="single-family attached")
        self.assertEqual(found(text), ["unit-test-type"])

    def test_attached_unit_missing_type_reported(self) -> None:
        self.assertEqual(found(doc(facility="apartment unit")), ["unit-test-type"])
        self.assertIn("found none", messages(doc(facility="apartment unit")))

    def test_attached_unit_good_types_and_aext(self) -> None:
        for good in ("unit total", "unit exterior only"):
            extra = "<TypeOfInfiltrationLeakage>%s</TypeOfInfiltrationLeakage><extension><Aext>0.7</Aext></extension>" % good
            self.assertEqual(found(doc([ach(extra=extra)], facility="apartment unit")), [], good)
        bad = "<TypeOfInfiltrationLeakage>unit total</TypeOfInfiltrationLeakage><extension><Aext>0</Aext></extension>"
        self.assertEqual(found(doc([ach(extra=bad)], facility="apartment unit")), ["unit-test-type"])

    def test_detached_house_needs_no_test_type(self) -> None:
        self.assertEqual(found(doc(facility="single-family detached")), [])
        extra = "<TypeOfInfiltrationLeakage>building total</TypeOfInfiltrationLeakage>"
        self.assertEqual(found(doc([ach(extra=extra)])), [])

    def test_duct_missing_return_reported(self) -> None:
        text = doc(ducts=[system("regular velocity", duct("supply"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("exactly one return", messages(text))

    def test_duct_two_supply_reported(self) -> None:
        text = doc(ducts=[system("gravity", duct("supply"), duct("supply"), duct("return"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("exactly one supply DuctLeakageMeasurement; found 2", messages(text))

    def test_duct_std152_reported(self) -> None:
        text = doc(ducts=[system("regular velocity", duct("supply", units="CFM per Std 152"), duct("return"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("refuse it", messages(text))

    def test_duct_total_reported(self) -> None:
        text = doc(ducts=[system("regular velocity", duct("supply", where="total"), duct("return"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("TotalOrToOutside total", messages(text))

    def test_duct_missing_total_or_to_outside_reported(self) -> None:
        text = doc(ducts=[system("regular velocity", duct("supply"), duct("return", where=None))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("no TotalOrToOutside", messages(text))

    def test_duct_percent_1_5_reported(self) -> None:
        text = doc(ducts=[system("regular velocity", duct("supply", units="Percent", value="1.5"), duct("return", units="Percent", value="0.1"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("Percent Value 1.5", messages(text))

    def test_duct_negative_and_bad_values_reported(self) -> None:
        negative = doc(ducts=[system("regular velocity", duct("supply", value="-5"), duct("return"))])
        self.assertEqual(found(negative), ["duct-leak-pair"])
        self.assertIn("negative", messages(negative))
        missing = doc(ducts=[system("regular velocity", duct("supply", value=""), duct("return"))])
        self.assertEqual(found(missing), ["duct-leak-pair"])

    def test_duct_units_and_duct_type_must_be_known(self) -> None:
        self.assertEqual(found(doc(ducts=[system("regular velocity", duct("supply", units="CFM75"), duct("return"))])), ["duct-leak-pair"])
        self.assertEqual(found(doc(ducts=[system("regular velocity", duct("supply"), duct("return"), duct("side"))])), ["duct-leak-pair"])
        self.assertEqual(found(doc(ducts=[system("regular velocity", duct("supply", units="Percent", value="0.2"), duct("return", units="CFM50"))])), [])

    def test_fan_coil_without_entries_is_clean(self) -> None:
        self.assertEqual(found(doc(ducts=[system("fan coil")])), [])
        self.assertEqual(found(doc(ducts=[system("fan coil", duct("supply"))])), [])

    def test_fan_coil_allows_at_most_one_of_each(self) -> None:
        text = doc(ducts=[system("fan coil", duct("return"), duct("return"))])
        self.assertEqual(found(text), ["duct-leak-pair"])
        self.assertIn("at most one return", messages(text))

    def test_other_duct_types_are_not_read(self) -> None:
        self.assertEqual(found(doc(ducts=[system("high velocity")])), [])

    def test_buildings_are_checked_separately(self) -> None:
        one = doc()
        two = doc([ach(pressure=None)], ident="house-b")
        merged = one.replace("</HPXML>", "") + two[two.index("<Building>"):]
        names = [f.building for f in run_checks(parsed(merged))]
        self.assertEqual(names, ["house-b"])

    def test_building_name_falls_back_to_number(self) -> None:
        names = [f.building for f in run_checks(parsed(doc([ach(pressure=None)], ident=None)))]
        self.assertEqual(names, ["building-1"])

    def test_parse_number_is_strict(self) -> None:
        self.assertEqual(str(parse_number("1.50")), "1.50")
        for bad in (None, "", "-", ".5", "5.", "1e3", "nan", "1/2", "1 2", "1_0"):
            self.assertIsNone(parse_number(bad), str(bad))

    def test_render_lists_findings_then_counts(self) -> None:
        out = render(run_checks(parsed(doc([ach(pressure=None)], ident="house-b"))))
        self.assertEqual(out.splitlines()[0], "ach-pressure house-b: ACH needs the pressure it was measured at: HousePressure is missing")
        self.assertEqual(out.splitlines()[1], "findings: 1 (infil-one-value 0, ach-pressure 1, unit-test-type 0, duct-leak-pair 0)")

    def test_failing_sample_exits_1_and_reads_stdin(self) -> None:
        code, out, err = run([sample("ach_no_pressure.xml")])
        self.assertEqual((code, err), (1, ""))
        self.assertIn("ach-pressure house-a:", out)
        code2, out2, _ = run(["-"], stdin=doc([ach(pressure=None)]))
        self.assertEqual((code2, out2.splitlines()[-1][:12]), (1, "findings: 1 "))

    def test_doctype_exits_2(self) -> None:
        for text in ("<!DOCTYPE x><HPXML/>", '<!DOCTYPE HPXML [<!ENTITY a "b">]><HPXML xmlns="%s"/>' % NS):
            code, out, err = run(["-"], stdin=text)
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(err, "error: -: dtd-not-allowed (a DOCTYPE could expand entities)" + chr(10))

    def test_wrong_namespace_and_root_exit_2(self) -> None:
        code, out, err = run(["-"], stdin=doc(namespace="http://hpxmlonline.com/2023/09"))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: -: wrong-root (expected HPXML in the namespace http://hpxmlonline.com/2025/12)" + chr(10))
        self.assertEqual(run(["-"], stdin="<Other/>")[0], 2)

    def test_not_well_formed_and_too_large_exit_2(self) -> None:
        self.assertEqual(run(["-"], stdin="<HPXML>")[2], "error: -: not-well-formed" + chr(10))
        for bad_enc in (
            b'<?xml version="1.0" encoding="not-an-encoding"?><HPXML/>',
            b'<?xml version="1.0" encoding="UTF-32"?><HPXML/>',
        ):
            root, problem = parse_hpxml(bad_enc)
            self.assertEqual((root, problem), (None, "not-well-formed"))
            self.assertEqual(run(["-"], stdin=bad_enc), [2, "", "error: -: not-well-formed" + chr(10)])
        big = run(["-"], stdin=b"<" * (rules.MAX_BYTES + 1))
        self.assertEqual((big[0], big[1]), (2, ""))
        self.assertIn("too large", big[2])

    def test_usage_and_unreadable_file_exit_2(self) -> None:
        for argv in ([], ["a", "b"], ["--bogus"], [""]):
            self.assertEqual(run(argv), [2, "", rules.USAGE + chr(10)])
        code, out, err = run(["no" + chr(233) + "/missing.xml"])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: no?/missing.xml: cannot read the file" + chr(10))

    def test_samples_are_ascii_without_backslash(self) -> None:
        names = sorted(os.listdir(os.path.join(ROOT, "samples")))
        self.assertEqual(len(names), 12)
        for name in names:
            with open(sample(name), "rb") as fh:
                data = fh.read()
            self.assertTrue(data.endswith(chr(10).encode("ascii")), name)
            self.assertTrue(all(b < 128 for b in data) and bytes([92]) not in data, name)


if __name__ == "__main__":
    unittest.main()
