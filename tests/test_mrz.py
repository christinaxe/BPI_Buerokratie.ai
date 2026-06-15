"""Tests for the TD3 passport MRZ parser, using the ICAO 9303 specimen."""
import datetime as dt

import pytest

from buerokratie.extract.mrz import (
    MRZError,
    check_digit,
    find_td3_lines,
    parse_mrz,
    parse_td3,
)

# Canonical ICAO Doc 9303 specimen
L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"

TODAY = dt.date(2026, 6, 7)


def test_check_digit_known_values():
    # from the ICAO specimen: passport number L898902C3 -> 6
    assert check_digit("L898902C3") == 6
    assert check_digit("740812") == 2      # DOB
    assert check_digit("120415") == 9      # expiry


def test_parse_specimen_core_fields():
    r = parse_td3(L1, L2, today=TODAY)
    assert r.document_type == "P"
    assert r.issuing_country == "UTO"
    assert r.nationality == "UTO"
    assert r.surname == "ERIKSSON"
    assert r.given_names == "ANNA MARIA"
    assert r.document_number == "L898902C3"
    assert r.sex == "F"
    assert r.date_of_birth == "1974-08-12"
    assert r.expiry_date == "2012-04-15"


def test_specimen_check_digits_all_pass():
    r = parse_td3(L1, L2, today=TODAY)
    assert r.checks["document_number"] is True
    assert r.checks["date_of_birth"] is True
    assert r.checks["expiry_date"] is True
    assert r.all_checks_pass is True


def test_age_on_reference_date():
    r = parse_td3(L1, L2, today=TODAY)
    # born 1974-08-12; on 2026-06-07 has not yet had the 2026 birthday
    assert r.age_on(dt.date(2026, 6, 7)) == 51
    assert r.age_on(dt.date(2026, 9, 1)) == 52


def test_century_pivot_for_2000s_birth():
    # DOB 050812 -> 2005 (<= pivot 26), expiry 300101 -> 2030
    l2 = "L898902C36UTO0508122F3001011ZE184226B<<<<<10"
    r = parse_td3(L1, l2, today=TODAY)
    assert r.date_of_birth == "2005-08-12"


def test_parse_mrz_from_noisy_ocr_text():
    ocr = f"""GIVEN NAME ANNA MARIA
    nationality UTOPIAN
    some header junk
    {L1}
    {L2}
    """
    r = parse_mrz(ocr, today=TODAY)
    assert r.nationality == "UTO"
    assert r.date_of_birth == "1974-08-12"


def test_find_lines_returns_none_without_mrz():
    assert find_td3_lines("just a normal paragraph\nwith no machine zone") is None


def test_parse_mrz_raises_without_mrz():
    with pytest.raises(MRZError):
        parse_mrz("no mrz here at all")


def test_corrupted_check_digit_is_flagged_not_crashed():
    bad = "L898902C30UTO7408122F1204159ZE184226B<<<<<10"  # doc-no CD 6 -> 0
    r = parse_td3(L1, bad, today=TODAY)
    assert r.checks["document_number"] is False
    assert r.all_checks_pass is False
    # data still extracted despite the bad check digit
    assert r.nationality == "UTO"
