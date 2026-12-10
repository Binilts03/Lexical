from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = (
    REPO_ROOT / "backend/app/templates/llp_icai_template.xlsx",
    REPO_ROOT / "docs/handoff/75640asb61187a.xlsx",
)


@pytest.mark.parametrize("template", TEMPLATES, ids=["llp", "nce"])
def test_template_contains_no_cached_external_workbooks(template: Path) -> None:
    with ZipFile(template) as archive:
        assert archive.testzip() is None
        assert not any(name.startswith("xl/externalLinks/") for name in archive.namelist())
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        assert not any(
            element.tag.rsplit("}", 1)[-1] in {"externalReference", "absPath"}
            for element in workbook.iter()
        )
        relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        assert not any(
            element.get("Type", "").endswith("/externalLink") for element in relationships
        )
        properties = ElementTree.fromstring(archive.read("docProps/core.xml"))
        assert not any(
            element.tag.rsplit("}", 1)[-1] in {"creator", "lastModifiedBy"}
            and (element.text or "").strip()
            for element in properties
        )
