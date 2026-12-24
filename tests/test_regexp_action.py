import pydicom
import pytest
from pydicom.tag import Tag

from dicomanonymizer import anonymize_dataset
from dicomanonymizer.simpledicomanonymizer import regexp


@pytest.mark.parametrize(
    "keyword, value, find, replace_by, expected",
    [
        ("PatientName", "Doe^John", "John", "X", "Doe^X"),
        ("ImageType", ["ORIGINAL", "PRIMARY"], "^ORIGINAL$", "X", ["X", "PRIMARY"]),
        ("ImageType", ["ORIGINAL", "PRIMARY"], "other", "X", ["ORIGINAL", "PRIMARY"]),
        ("OtherPatientNames", ["Doe^A", "Doe^B"], "Doe", "X", ["X^A", "X^B"]),
        ("PixelSpacing", [0.5, 0.25], "5$", "4", [0.4, 0.24]),
        # An empty date or number is None in pydicom and must stay empty
        ("PatientBirthDate", None, "0701$", "0000", ""),
        ("SliceThickness", None, "5", "4", ""),
        ("PatientID", "", "^$", "EMPTY", "EMPTY"),
    ],
)
def test_regexp_value(keyword, value, find, replace_by, expected):
    ds = pydicom.Dataset()
    setattr(ds, keyword, value)
    tag = Tag(keyword)

    anonymize_dataset(ds, {(tag.group, tag.element): regexp([find, replace_by])})

    assert ds[keyword].value == expected
