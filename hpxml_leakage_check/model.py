import xml.etree.ElementTree as ET
from decimal import Decimal
from typing import List, Optional, Tuple

from .rules import MAX_BYTES, NAMESPACE


class DoctypeFound(Exception):
    pass


class NoDoctype(ET.TreeBuilder):
    def doctype(self, name: str, pubid: str, system: str) -> None:
        raise DoctypeFound()


def show(text: str, limit: int = 40) -> str:
    out = "".join(c if " " <= c <= "~" else "?" for c in text)
    if out == "":
        return "(empty)"
    return out if len(out) <= limit else out[:limit] + "..."


def parse_hpxml(blob: bytes) -> Tuple[Optional[ET.Element], Optional[str]]:
    """Return (root, None) or (None, reason). The root must be HPXML in the HPXML 5.0 namespace."""
    if len(blob) > MAX_BYTES:
        return None, "input is too large (limit is %d bytes)" % MAX_BYTES
    parser = ET.XMLParser(target=NoDoctype())
    try:
        parser.feed(blob)
        root = parser.close()
    except DoctypeFound:
        return None, "dtd-not-allowed (a DOCTYPE could expand entities)"
    except (ET.ParseError, LookupError, ValueError):
        return None, "not-well-formed"
    if root is None:
        return None, "not-well-formed"
    if root.tag != q("HPXML"):
        return None, "wrong-root (expected HPXML in the namespace %s)" % NAMESPACE
    return root, None


def q(name: str) -> str:
    return "{%s}%s" % (NAMESPACE, name)


def kids(elem: ET.Element, name: str) -> List[ET.Element]:
    return [c for c in elem if c.tag == q(name)]


def kid(elem: ET.Element, name: str) -> Optional[ET.Element]:
    found = kids(elem, name)
    return found[0] if found else None


def below(elem: ET.Element, *names: str) -> List[ET.Element]:
    """All elements reached by following the child names in order."""
    level = [elem]
    for name in names:
        level = [c for e in level for c in kids(e, name)]
    return level


def text_of(elem: Optional[ET.Element]) -> Optional[str]:
    return None if elem is None else (elem.text or "").strip()


def parse_number(text: Optional[str]) -> Optional[Decimal]:
    """A plain decimal number such as 5, -2 or 1.5. Anything else (empty, 1e3, nan, 1/2) gives None."""
    if text is None:
        return None
    body = text[1:] if text[:1] in ("+", "-") else text
    whole, dot, frac = body.partition(".")
    if whole == "" or not all(c in "0123456789" for c in whole + frac) or (dot and frac == ""):
        return None
    return Decimal(text)
