import copy
import warnings
from functools import cache
from pathlib import Path

import pydicom
import pytest
from pydicom import dcmread
from pydicom.config import IGNORE, settings
from pydicom.data import get_testdata_files

from dicomanonymizer.dicom_anonymization_databases import dicomfields_2023
from dicomanonymizer.simpledicomanonymizer import anonymize_dataset, keep

# Ignore warnings from pydicom validation
settings.writing_validation_mode = IGNORE
settings.reading_validation_mode = IGNORE

warnings.filterwarnings("ignore")


def get_all_failed():  # sourcery skip: inline-immediately-returned-variable
    # The following files are intended to fail dcmread
    # No point including them for anonymization testing
    dcmread_failed = [
        "ExplVR_BigEndNoMeta.dcm",
        "ExplVR_LitEndNoMeta.dcm",
        "no_meta.dcm",
        "rtstruct.dcm",
        "OT-PAL-8-face.dcm",
    ]

    return dcmread_failed


@cache
def get_passing_files():
    all_files = get_testdata_files("*.dcm")
    all_failed = get_all_failed()
    return [x for x in all_files if Path(x).name not in all_failed]


@pytest.fixture(scope="module", params=get_passing_files())
def orig_anon_dataset(request):
    orig_ds = dcmread(request.param, force=True)
    orig_ds.filename = (
        None  # Non-None value causes warnings in copy(). Not needed for this testing
    )
    anon_ds = copy.deepcopy(orig_ds)
    anonymize_dataset(anon_ds)
    return (orig_ds, anon_ds)


@pytest.fixture
def dataset_with_private_fields():
    fields = [
        {
            "id": (0x2001, 0x0010),
            "type": "LO",
            "value": "Tag creator",
        },
        {  # Replaced with empty value
            "id": (0x2001, 0x1001),
            "type": "FL",
            "value": 0,
        },
        {  # Replaced with empty value
            "id": (0x2001, 0x0011),
            "type": "LO",
            "value": "Tag creator 2",
        },
    ]

    data = pydicom.Dataset()

    for field in fields:  # sourcery skip: no-loop-in-tests
        data.add_new(field["id"], field["type"], field["value"])

    return data


def test_deleted_tags_are_removed(orig_anon_dataset):
    orig_ds, anon_ds = orig_anon_dataset
    deleted_tags = dicomfields_2023.X_TAGS

    for tt in deleted_tags:  # sourcery skip: no-loop-in-tests
        if (
            len(tt) == 2 and tt in orig_ds and orig_ds[tt].VR != "DA"
            # Date type are replaced instead of deleted. See README.md.
        ):  # sourcery skip: merge-nested-ifs, no-conditionals-in-tests
            assert tt not in anon_ds, (
                f"({tt[0]:04X},{tt[1]:04x}):{orig_ds[tt].value}->{anon_ds[tt].value}"
            )


changed_tags = (
    dicomfields_2023.U_TAGS
    + dicomfields_2023.D_TAGS
    + dicomfields_2023.Z_D_TAGS
    + dicomfields_2023.X_D_TAGS
    + dicomfields_2023.X_Z_D_TAGS
    + dicomfields_2023.X_Z_U_STAR_TAGS
)

empty_values = (0, "", "00010101", "000000.00", "ANONYMIZED")


def is_elem_replaced(orig, anon) -> bool:
    if orig.VR == "SQ":
        for x, y in zip(orig.value, anon.value):
            for tt in changed_tags:
                if tt in x and len(x[tt].value) > 0:
                    assert tt in y, f"({tt[0]:04X},{tt[1]:04x}):{x[tt].value}->missing!"
                    assert is_elem_replaced(x[tt], y[tt]), (
                        f"({tt[0]:04X},{tt[1]:04x}):{x[tt].value} not replaced"
                    )
        return True

    return orig.value != anon.value if orig.value not in empty_values else True


def test_changed_tags_are_replaced(orig_anon_dataset):
    orig_ds, anon_ds = orig_anon_dataset

    for tt in changed_tags:  # sourcery skip: no-loop-in-tests
        if tt in orig_ds:  # sourcery skip: no-conditionals-in-tests
            assert tt in anon_ds, (
                f"({tt[0]:04X},{tt[1]:04x}):{orig_ds[tt].value}->missing!"
            )
            assert is_elem_replaced(orig_ds[tt], anon_ds[tt]), (
                f"({tt[0]:04X},{tt[1]:04x}):{orig_ds[tt].value} not replaced"
            )


empty_tags = dicomfields_2023.Z_TAGS + dicomfields_2023.X_Z_TAGS


def is_elem_empty(elem) -> bool:
    if elem.VR == "SQ":
        for x in elem.value:
            for tt in empty_tags:
                if tt in x and len(x[tt].value) > 0:
                    assert is_elem_empty(x[tt]), (
                        f"({tt[0]:04X},{tt[1]:04x}):{x[tt].value} is not empty"
                    )
        return True

    return elem.value in empty_values


def test_empty_tags_are_emptied(orig_anon_dataset):
    orig_ds, anon_ds = orig_anon_dataset

    for tt in empty_tags:  # sourcery skip: no-loop-in-tests
        if (
            tt in orig_ds and len(orig_ds[tt].value) > 0
        ):  # sourcery skip: no-conditionals-in-tests
            assert is_elem_empty(anon_ds[tt]), (
                f"({tt[0]:04X},{tt[1]:04x}):{anon_ds[tt].value} is not empty"
            )


def test_private_tags_are_removed(dataset_with_private_fields):
    anonymize_dataset(dataset_with_private_fields)

    assert (0x2001, 0x0010) not in dataset_with_private_fields
    assert (0x2001, 0x1001) not in dataset_with_private_fields


def test_private_tags_can_be_kept(dataset_with_private_fields):
    anonymize_dataset(
        dataset_with_private_fields,
        extra_anonymization_rules={(0x2001, 0x0010): keep, (0x2001, 0x1001): keep},
    )

    assert (0x2001, 0x0010) in dataset_with_private_fields
    assert (0x2001, 0x1001) in dataset_with_private_fields
    assert (0x2001, 0x0011) not in dataset_with_private_fields


def test_private_tag_with_same_value_as_creator_can_be_kept():
    dataset = pydicom.Dataset()
    dataset.add_new((0x2001, 0x0010), "LO", "Tag creator")
    dataset.add_new((0x2001, 0x1001), "LO", "Tag creator")

    anonymize_dataset(dataset, extra_anonymization_rules={(0x2001, 0x1001): keep})

    assert dataset[0x2001, 0x0010].value == "Tag creator"
    assert dataset[0x2001, 0x1001].value == "Tag creator"


def test_private_tag_without_creator():
    dataset = pydicom.Dataset()
    dataset.PatientName = "Test"
    dataset.add_new((0x2001, 0x1001), "LO", "value")
    rules = {(0x2001, 0x1001): keep}

    anonymize_dataset(
        dataset, extra_anonymization_rules=rules, delete_private_tags=False
    )
    assert dataset[0x2001, 0x1001].value == "value"

    anonymize_dataset(dataset, extra_anonymization_rules=rules)
    assert (0x2001, 0x1001) not in dataset
    assert dataset.PatientName == ""


def test_private_tags_can_be_kept_with_range(dataset_with_private_fields):
    anonymize_dataset(
        dataset_with_private_fields,
        extra_anonymization_rules={
            (0x2001, 0x1001, 0xFFFF, 0xFF00): keep,
        },
    )

    assert (0x2001, 0x1001) in dataset_with_private_fields
