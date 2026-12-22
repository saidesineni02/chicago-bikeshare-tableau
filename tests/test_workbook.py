"""Checks that every field the workbook uses exists. Opening it in Tableau is a manual step."""

import re
import zipfile

from lxml import etree

from bikeflow.config import ROOT


def load():
    with zipfile.ZipFile(ROOT / "tableau" / "chicago_bikeshare.twbx") as archive:
        return archive.namelist(), etree.fromstring(archive.read("chicago_bikeshare.twb"))


def test_extracts_are_packaged():
    names, book = load()
    wanted = {c.get("dbname") for c in book.iterfind(".//connection[@class='hyper']")}
    assert wanted and wanted <= set(names)


def test_every_sheet_declares_the_fields_it_uses():
    _, book = load()
    for sheet in book.iterfind("worksheets/worksheet"):
        declared = {i.get("name") for i in sheet.iterfind(".//column-instance")}
        text = etree.tostring(sheet, encoding="unicode")
        used = set(re.findall(r"\[federated\.\w+\]\.(\[\w+:\w+:\w+\])", text))
        assert used <= declared, sheet.get("name")


def test_dashboards_only_show_existing_sheets():
    _, book = load()
    sheets = {s.get("name") for s in book.iterfind("worksheets/worksheet")}
    shown = {z.get("name") for z in book.iterfind("dashboards//zone") if z.get("name")}
    assert shown == sheets
