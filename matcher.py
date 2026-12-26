"""Usage: python matcher.py cv.pdf job.txt   (each file can be .pdf or plain text)"""
import sys
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from llm import ask_json, run_cli


class Requirement(BaseModel):
    skill: str
    importance: Literal["must", "nice"]


class Requirements(BaseModel):
    items: list[Requirement]


class Evidence(BaseModel):
    skill: str
    quote: str  # exact words from the CV, or empty


class EvidenceList(BaseModel):
    items: list[Evidence]


# CVs often have curly quotes and long dashes, while models usually type the plain ones
PLAIN = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u00ad": None})


def normal(text: str) -> str:
    # NFKC turns the joined letters that PDFs use, such as one character for "fi", into separate ones
    return " ".join(unicodedata.normalize("NFKC", text).translate(PLAIN).lower().split())


def unique(needs: list[Requirement]) -> list[Requirement]:
    """A skill that the advert names twice must not count twice. If either is a must, it is a must."""
    found: dict[str, Requirement] = {}
    for need in needs:
        key = normal(need.skill)
        if key and (key not in found or need.importance == "must"):
            found[key] = need
    return list(found.values())


def match(cv: str, job: str) -> dict:
    needs = ask_json("List the skills and experience this job asks for. Mark each as must or nice.",
                     job, Requirements).items
    needs = unique(needs)
    if not needs:
        raise ValueError("No requirements were found in that job advert.")
    wanted = "\n".join(n.skill for n in needs)
    found = ask_json(
        "For each skill, copy the exact words from the CV that prove it. Use an empty quote if there is no proof.",
        f"Skills:\n{wanted}\n\nCV:\n{cv}", EvidenceList).items
    # A quote counts only if it really is in the CV, so the model cannot invent experience.
    proof = {normal(e.skill): e.quote.strip() for e in found if e.quote.strip() and normal(e.quote) in normal(cv)}

    weight = {"must": 2, "nice": 1}
    rows = [{"skill": n.skill, "importance": n.importance, "proof": proof.get(normal(n.skill))} for n in needs]
    total = sum(weight[r["importance"]] for r in rows)
    return {"score": round(100 * sum(weight[r["importance"]] for r in rows if r["proof"]) / total), "rows": rows}


def report(result: dict) -> str:
    lines = [f"Match: {result['score']}%"]
    for title, wanted in (("Proven in your CV", True), ("Missing, or not clear enough", False)):
        lines.append(f"\n{title}")
        for r in result["rows"]:
            if bool(r["proof"]) == wanted:
                lines.append(f"- {r['skill']} ({r['importance']})" + (f': "{r["proof"]}"' if wanted else ""))
    return "\n".join(lines)


def read_text(path: Path) -> str:
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8")
    try:
        text = "\n".join(page.extract_text() for page in PdfReader(path).pages)
    except PyPdfError as e:
        raise ValueError(f"{path.name} could not be read. It may be damaged or locked with a password. ({e})")
    if not text.strip():
        raise ValueError(f"{path.name} has no text in it. It is probably a scan, which this tool cannot read.")
    return text


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cv, job = (read_text(Path(p)) for p in sys.argv[1:])
    print(report(match(cv, job)))


if __name__ == "__main__":
    run_cli(main)
