"""Check how CUAD answers are read, with expected values worked out by hand."""

import csv
from datetime import date

import pytest

from document_intelligence.scoring import (
    PERPETUAL,
    CuadAnswers,
    UnscorableAnswer,
    load_cuad_answers,
    parse_cuad_date,
)

CSV_COLUMNS = ["Filename", "Parties-Answer", "Effective Date-Answer", "Expiration Date-Answer"]


def write_cuad_csv(path, rows):
    """Write a small CUAD-style CSV with only the columns the loader reads."""
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)
    return path


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("11/5/99", date(1999, 11, 5)),
        ("09/05/2019", date(2019, 9, 5)),
        (" 3/5/98 ", date(1998, 3, 5)),
        # The two-digit year rule switches between 50 and 51.
        ("1/1/50", date(2050, 1, 1)),
        ("1/1/51", date(1951, 1, 1)),
    ],
)
def test_complete_dates(answer, expected):
    assert parse_cuad_date(answer) == expected


@pytest.mark.parametrize("answer", ["", "   "])
def test_blank_answer_means_no_value(answer):
    assert parse_cuad_date(answer) is None


@pytest.mark.parametrize("answer", ["perpetual", "Perpetual", "PERPETUAL"])
def test_perpetual_in_any_letter_case(answer):
    assert parse_cuad_date(answer) == PERPETUAL


@pytest.mark.parametrize(
    "answer",
    [
        "[]/[]/2004",
        "09/05/2019; perpetual",
        "31/01/2025",
        "2/30/20",
        "January 5, 2020",
    ],
)
def test_unscorable_answers_raise(answer):
    with pytest.raises(UnscorableAnswer):
        parse_cuad_date(answer)


def test_loads_answers_keyed_by_name_without_extension(tmp_path):
    path = write_cuad_csv(
        tmp_path / "cuad.csv",
        [["Alpha Agreement.PDF", 'Alpha Inc. ("A"); Beta LLC;', "3/1/20", "PERPETUAL"]],
    )

    assert load_cuad_answers(path) == {
        "Alpha Agreement": CuadAnswers(
            effective_date=date(2020, 3, 1),
            expiration=PERPETUAL,
            parties=['Alpha Inc. ("A")', "Beta LLC"],
            excluded={},
        )
    }


def test_blank_answer_is_scored_but_unusable_answer_is_excluded(tmp_path):
    path = write_cuad_csv(tmp_path / "cuad.csv", [["beta.pdf", "Beta LLC", "", "[]/[]/2004"]])

    answers = load_cuad_answers(path)["beta"]

    assert answers.effective_date is None
    assert answers.expiration is None
    assert list(answers.excluded) == ["expiration"]
    assert "[]/[]/2004" in answers.excluded["expiration"]


def test_duplicate_contract_names_are_rejected(tmp_path):
    path = write_cuad_csv(
        tmp_path / "cuad.csv",
        [["same.pdf", "A", "", ""], ["same.PDF", "B", "", ""]],
    )

    with pytest.raises(ValueError, match="share the contract name"):
        load_cuad_answers(path)
