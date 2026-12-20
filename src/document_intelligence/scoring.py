"""Score saved extractions against CUAD's answer key.

Run from the REPL after the pipeline has saved results:
    score_extractions("data/processed/extractions", "data/raw/cuad-labels/master_clauses.csv")
"""

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from document_intelligence.schemas import ContractExtraction

PERPETUAL = "perpetual"

# Our field name -> CUAD column holding the answer for it.
DATE_COLUMNS = {
    "effective_date": "Effective Date-Answer",
    "expiration": "Expiration Date-Answer",
}
PARTIES_COLUMN = "Parties-Answer"

# CUAD writes month/day/year, usually with a two-digit year, such as 7/7/99.
DATE_PATTERN = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})")


class UnscorableAnswer(ValueError):
    """A CUAD answer that cannot be compared, such as the partial date []/[]/2004."""


def parse_cuad_date(answer: str) -> date | str | None:
    """Convert one CUAD date answer to a date, PERPETUAL, or None when blank."""
    text = answer.strip()
    if not text:
        return None
    if text.lower() == PERPETUAL:
        return PERPETUAL

    match = DATE_PATTERN.fullmatch(text)
    if match is None:
        raise UnscorableAnswer(f"Not a complete CUAD date: {answer!r}")

    month, day, year = (int(part) for part in match.groups())
    if len(match.group(3)) == 2:
        # Observed two-digit years are 00-45 and 90-99; pivot between them.
        year += 2000 if year <= 50 else 1900
    try:
        return date(year, month, day)
    except ValueError as error:
        # The shape matched but the date does not exist, such as 31/01/2025
        # (written day-first in one CUAD row). Fix such rows with a correction.
        raise UnscorableAnswer(f"Impossible CUAD date: {answer!r}") from error


@dataclass
class CuadAnswers:
    """CUAD's answers for one contract, parsed for scoring."""

    effective_date: date | None
    expiration: date | str | None
    # Names as CUAD wrote them; cleaning happens when parties are compared.
    parties: list[str]
    # Field name -> why CUAD's answer cannot be scored. Such fields hold None.
    excluded: dict[str, str] = field(default_factory=dict)


def load_cuad_answers(
    csv_path: str | Path, corrections_path: str | Path | None = None
) -> dict[str, CuadAnswers]:
    """Read CUAD's answer key, keyed by contract file name without its extension.

    The pipeline names each result after its PDF the same way, so a result file
    and its CUAD row share a key. Corrections replace CUAD's raw answer text for
    a contract and column before the answers are read.
    """
    corrections = {}
    if corrections_path is not None:
        corrections = json.loads(Path(corrections_path).read_text(encoding="utf-8"))

    answers = {}
    with open(csv_path, encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            key = Path(row["Filename"]).stem
            for column, fix in corrections.get(key, {}).items():
                if column not in row:
                    raise ValueError(f"Correction for {key!r} names unknown column {column!r}")
                row[column] = fix["answer"]

            dates, excluded = {}, {}
            for name, column in DATE_COLUMNS.items():
                try:
                    dates[name] = parse_cuad_date(row[column])
                except UnscorableAnswer as error:
                    dates[name] = None
                    excluded[name] = str(error)

            # Split on ";" and drop empty items (some answers end with ";").
            parties = [name.strip() for name in row[PARTIES_COLUMN].split(";") if name.strip()]

            if key in answers:
                raise ValueError(f"Two CUAD rows share the contract name {key!r}")
            answers[key] = CuadAnswers(parties=parties, excluded=excluded, **dates)

    unknown = corrections.keys() - answers.keys()
    if unknown:
        raise ValueError(f"Corrections name contracts not in CUAD: {sorted(unknown)}")
    return answers


@dataclass
class Marks:
    """Tally of marks for one question. The spec's names are in brackets."""

    right: int = 0  # (TP) the model gave the human's answer
    wrong: int = 0  # (FP) the model gave an answer the human did not
    missed: int = 0  # (FN) the human had an answer the model did not give
    right_empty: int = 0  # (TN) neither had an answer

    def add(self, other: "Marks") -> None:
        """Add another tally into this one."""
        self.right += other.right
        self.wrong += other.wrong
        self.missed += other.missed
        self.right_empty += other.right_empty

    def precision(self) -> float | None:
        """Of the answers the model gave, the share that were right."""
        given = self.right + self.wrong
        return self.right / given if given else None

    def recall(self) -> float | None:
        """Of the human answers, the share the model found."""
        expected = self.right + self.missed
        return self.right / expected if expected else None


def compare_value(model_answer, human_answer) -> Marks:
    """Mark one saved model answer against one human answer.

    A different answer counts as both wrong and missed: the model said something
    untrue and also did not give the true answer.
    """
    if model_answer is None and human_answer is None:
        return Marks(right_empty=1)
    if model_answer == human_answer:
        return Marks(right=1)
    marks = Marks()
    if model_answer is not None:
        marks.wrong = 1
    if human_answer is not None:
        marks.missed = 1
    return marks


def model_expiration(expiration_date: date | None, expiration_perpetual: bool) -> date | str | None:
    """Combine the model's two expiration answers into CUAD's single answer."""
    if expiration_perpetual:
        return PERPETUAL
    return expiration_date


def date_answers(model: ContractExtraction, human: CuadAnswers) -> dict[str, tuple]:
    """The (model answer, human answer) pair for each date question, minus excluded ones."""
    pairs = {
        "effective_date": (model.effective_date, human.effective_date),
        "expiration": (
            model_expiration(model.expiration_date, model.expiration_perpetual),
            human.expiration,
        ),
    }
    return {name: pair for name, pair in pairs.items() if name not in human.excluded}


def compare_dates(model: ContractExtraction, human: CuadAnswers) -> dict[str, Marks]:
    """Mark the model's two date answers for one contract, skipping excluded ones."""
    return {
        name: compare_value(model_answer, human_answer)
        for name, (model_answer, human_answer) in date_answers(model, human).items()
    }


LEGAL_WORDS = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited",
    "llc", "lp", "llp", "plc", "na", "sa", "ag", "gmbh",
}


def clean_name(name: str) -> str:
    """Reduce a party name to a plain form, so different spellings can match.

    'Cardax, Inc. ("CARDAX")' and 'Cardax, Inc.' both become 'cardax'.
    """
    name = re.sub(r'\(.*?\)|".*?"|“.*?”', " ", name)  # drop aliases like ("Company")
    name = name.lower().replace("&", " and ")
    name = re.sub(r"[^\w\s]", "", name)  # drop punctuation
    # Keep only the part before "dba ..." or "and all of its subsidiaries ...".
    name = re.split(r"\b(?:dba|and all of its)\b", name)[0]
    words = name.split()
    while len(words) > 1 and words[-1] in LEGAL_WORDS:  # drop trailing Inc, LLC, ...
        words.pop()
    return " ".join(words)


def clean_names(parties: list[str]) -> set[str]:
    """Clean every party name, dropping repeats and empty results."""
    return {clean_name(name) for name in parties} - {""}


def compare_parties(model_parties: list[str], human_parties: list[str]) -> Marks:
    """Mark party names: each cleaned name found in both lists is right."""
    model_names = clean_names(model_parties)
    human_names = clean_names(human_parties)
    if not model_names and not human_names:
        return Marks(right_empty=1)
    return Marks(
        right=len(model_names & human_names),
        wrong=len(model_names - human_names),
        missed=len(human_names - model_names),
    )


def mark_label(marks: Marks) -> str:
    """Describe a single date mark in words, for the comparison CSV."""
    if marks.right:
        return "right"
    if marks.right_empty:
        return "right_empty"
    if marks.wrong and marks.missed:
        return "wrong and missed"
    return "wrong" if marks.wrong else "missed"


def score_extractions(
    extractions_dir: str | Path,
    cuad_csv: str | Path,
    output_csv: str | Path = "data/processed/scores.csv",
    corrections_path: str | Path | None = "data/annotations/cuad-corrections.json",
) -> None:
    """Compare each saved model answer with CUAD's answer.

    Every comparison is saved as one row of output_csv; totals are printed.
    Pass corrections_path=None to score against CUAD exactly as published.
    """
    human_answers = load_cuad_answers(cuad_csv, corrections_path)
    if corrections_path is not None:
        print(f"Using CUAD corrections from {corrections_path}")
    totals = {"effective_date": Marks(), "expiration": Marks(), "parties": Marks()}
    rows = []

    for path in sorted(Path(extractions_dir).glob("*.json")):
        human = human_answers.get(path.stem)
        if human is None:
            print(f"Skipped {path.name}: no CUAD answer for this name")
            continue

        try:
            model = ContractExtraction.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as error:
            problems = ", ".join(f"{e['loc'][0]} {e['msg'].lower()}" for e in error.errors())
            print(f"Could not read {path.name}: {problems}")
            continue

        contract = path.stem
        for question, (model_answer, human_answer) in date_answers(model, human).items():
            marks = compare_value(model_answer, human_answer)
            totals[question].add(marks)
            rows.append([contract, question, model_answer, human_answer, mark_label(marks)])
        for question, reason in human.excluded.items():
            rows.append([contract, question, "", reason, "excluded"])

        totals["parties"].add(compare_parties(model.parties, human.parties))
        model_names, human_names = clean_names(model.parties), clean_names(human.parties)
        for name in sorted(model_names & human_names):
            rows.append([contract, "parties", name, name, "right"])
        for name in sorted(model_names - human_names):
            rows.append([contract, "parties", name, "", "wrong"])
        for name in sorted(human_names - model_names):
            rows.append([contract, "parties", "", name, "missed"])

    output_path = Path(output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["contract", "question", "model_answer", "human_answer", "mark"])
        writer.writerows(rows)
    print(f"Saved {len(rows)} comparisons to {output_path}")

    def share(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.2f}"

    print("\nquestion        right  wrong  missed  empty  precision  recall")
    for name, marks in totals.items():
        print(
            f"{name:<15} {marks.right:>5}  {marks.wrong:>5}  {marks.missed:>6}"
            f"  {marks.right_empty:>5}  {share(marks.precision()):>9}  {share(marks.recall()):>6}"
        )
