"""Usage: python matcher.py cv.pdf job.txt [--save report.txt]   (each file can be .pdf, .docx, .odt or plain text)
       python matcher.py cv.pdf job.txt --missing                lists only what the CV does not show
       python matcher.py cv.pdf job.txt --json                   for other programs
       python matcher.py --rank job.txt cv1.pdf cv2.pdf ...      compares several CVs for one job
       python matcher.py --rank job.txt cv-folder                reads every CV in the folder: .pdf, .docx, .odt, .md and .txt"""
import html
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Literal

from defusedxml import ElementTree
from pydantic import BaseModel
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from llm import ask_json, run_cli

CV_TYPES = (".pdf", ".docx", ".odt", ".md", ".txt")
MAX_XML = 20_000_000  # stops a small file that unpacks into a huge one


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


def requirements(job: str) -> list[Requirement]:
    needs = unique(ask_json("List the skills and experience this job asks for. Mark each as must or nice.",
                            job, Requirements).items)
    if not needs:
        raise ValueError("No requirements were found in that job advert.")
    return needs


def match(cv: str, job: str) -> dict:
    return score(cv, requirements(job))


def without_contacts(cv: str) -> str:
    """Contact details say nothing about skills, so the model does not need to see them. Years such as 2019-2024 stay."""
    cv = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[email]", cv)
    cv = re.sub(r"(?i)\b(?:https?://|www\.|linkedin\.com/)\S+", "[link]", cv)
    cv = re.sub(r"(?<!\w)\+\d(?:[. ()-]*\d){9,14}(?!\w)", "[phone]", cv)  # only after a +, because dates have dots too
    return re.sub(r"(?<![\w])\+?\(?\d(?:[ ()-]*\d){9,14}(?!\w)", "[phone]", cv)


def quoted(quote: str, cv: str) -> bool:
    """Whole words only, so that "Java" is not proven by "JavaScript", or "C" by "C++"."""
    return re.search(rf"(?<!\w){re.escape(normal(quote))}(?!\w|\+\+|#)", normal(cv)) is not None


def score(cv: str, needs: list[Requirement]) -> dict:
    wanted = "\n".join(n.skill for n in needs)
    found = ask_json(
        "For each skill, copy the exact words from the CV that prove it. Use an empty quote if there is no proof.",
        f"Skills:\n{wanted}\n\nCV:\n{without_contacts(cv)}", EvidenceList).items
    # A quote counts only if it really is in the CV, so the model cannot invent experience.
    proof = {normal(e.skill): e.quote.strip() for e in found if e.quote.strip() and quoted(e.quote, cv)}

    weight = {"must": 2, "nice": 1}
    rows = [{"skill": n.skill, "importance": n.importance, "proof": proof.get(normal(n.skill))} for n in needs]
    total = sum(weight[r["importance"]] for r in rows)
    return {"score": round(100 * sum(weight[r["importance"]] for r in rows if r["proof"]) / total), "rows": rows}


def rank(cvs: dict[str, str], job: str) -> list[tuple[str, dict]]:
    """Judge every CV by the same list of requirements, best match first."""
    needs = requirements(job)
    return sorted(((name, score(cv, needs)) for name, cv in cvs.items()), key=lambda item: -item[1]["score"])


def report(result: dict) -> str:
    lines = [f"Match: {result['score']}%"]
    for importance, name in (("must", "must-haves"), ("nice", "nice-to-haves")):
        wanted = [r for r in result["rows"] if r["importance"] == importance]
        if wanted:
            lines.append(f"{sum(bool(r['proof']) for r in wanted)} of {len(wanted)} {name} proven")
    for title, wanted in (("Proven in your CV", True), ("Missing, or not clear enough", False)):
        lines.append(f"\n{title}")
        for r in result["rows"]:
            if bool(r["proof"]) == wanted:
                lines.append(f"- {r['skill']} ({r['importance']})" + (f': "{r["proof"]}"' if wanted else ""))
    return "\n".join(lines)


def inside_zip(path: Path, name: str, kind: str):
    """Both .docx and .odt files are zip files with one XML file that holds the text."""
    try:
        with zipfile.ZipFile(path) as file:
            if file.getinfo(name).file_size > MAX_XML:
                raise ValueError(f"{path.name} is too large.")
            return ElementTree.fromstring(file.read(name))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        raise ValueError(f"{path.name} is not {kind} file that can be read.") from None


def read_odt(path: Path) -> str:
    root = inside_zip(path, "content.xml", "an OpenDocument")
    text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"

    def words(node) -> str:
        """LibreOffice writes extra spaces, tabs and line breaks as tags."""
        gap = {text + "s": " ", text + "tab": " ", text + "line-break": "\n"}.get(node.tag, "")
        return gap + (node.text or "") + "".join(words(child) + (child.tail or "") for child in node)
    return "\n".join(words(node) for node in root.iter() if node.tag in (text + "p", text + "h"))


def read_docx(path: Path) -> str:
    root = inside_zip(path, "word/document.xml", "a Word")
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts = {word + "tab": " ", word + "br": "\n"}
    return "\n".join("".join(node.text or "" if node.tag == word + "t" else parts.get(node.tag, "") for node in paragraph.iter())
                     for paragraph in root.iter(word + "p"))


def read_html(page: str) -> str:
    """The words of a saved web page, one line for each paragraph or list item."""
    page = re.sub(r"(?is)<(script|style|head|nav|footer)\b.*?</\1\s*>|<!--.*?-->", " ", page)
    page = re.sub(r"(?i)<(?:br|/p|/li|/h\d|/div|/tr)\b[^>]*>", "\n", page)
    lines = html.unescape(re.sub(r"<[^>]+>", " ", page)).splitlines()
    return "\n".join(" ".join(line.split()) for line in lines if line.strip())


def read_text(path: Path) -> str:
    if path.suffix.lower() in (".docx", ".odt"):
        text = read_docx(path) if path.suffix.lower() == ".docx" else read_odt(path)
        if not text.strip():
            raise ValueError(f"{path.name} has no text in it.")
        return text
    if path.suffix.lower() in (".html", ".htm"):
        return read_html(path.read_text(encoding="utf-8", errors="replace"))
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8")
    try:
        text = "\n".join(page.extract_text() for page in PdfReader(path).pages)
    except PyPdfError as e:
        raise ValueError(f"{path.name} could not be read. It may be damaged or locked with a password. ({e})")
    if not text.strip():
        raise ValueError(f"{path.name} has no text in it. It is probably a scan, which this tool cannot read.")
    return text


def cv_files(names: list[str]) -> list[Path]:
    """Files as they are, and folders as the CVs inside them."""
    files = []
    for path in map(Path, names):
        inside = sorted(p for p in path.iterdir() if p.suffix.lower() in CV_TYPES and not p.name.startswith(("~", "."))) if path.is_dir() else [path]
        if not inside:
            raise ValueError(f"There are no CVs in {path}. Their names must end in {', '.join(CV_TYPES)}.")
        files += inside
    return files


def main():
    args = sys.argv[1:]
    if args[:1] == ["--rank"] and len(args) >= 3:
        job, cvs = read_text(Path(args[1])), {}
        for path in cv_files(args[2:]):
            try:
                cvs[str(path)] = read_text(path)
            except (ValueError, OSError) as e:  # one bad file must not stop the others
                print(f"Skipped {path}: {e}", file=sys.stderr)
        if not cvs:
            raise ValueError("None of the CVs could be read.")
        for name, result in rank(cvs, job):
            missing = [r["skill"] for r in result["rows"] if r["importance"] == "must" and not r["proof"]]
            print(f"{result['score']:3}%  {name}" + (f"  (missing: {', '.join(missing)})" if missing else ""))
        return
    if len(args) == 3 and args[2] == "--json":
        print(json.dumps(match(*(read_text(Path(p)) for p in args[:2])), indent=2, ensure_ascii=False))
        return
    if len(args) == 3 and args[2] == "--missing":
        rows = [r for r in match(*(read_text(Path(p)) for p in args[:2]))["rows"] if not r["proof"]]
        for row in sorted(rows, key=lambda r: r["importance"] != "must"):
            print(f"{row['importance']:4}  {row['skill']}")
        if not rows:
            print("Nothing is missing.")
        return
    if len(args) not in (2, 4) or (len(args) == 4 and args[2] != "--save"):
        sys.exit(__doc__)
    output = Path(args[3]) if len(args) == 4 else None
    if output and output.exists():
        raise ValueError(f"{output} already exists. Choose another name.")
    cv, job = (read_text(Path(p)) for p in args[:2])
    text = report(match(cv, job))
    print(text)
    if output:
        output.write_text(text + "\n", encoding="utf-8")
        print(f"\nSaved to {output}")


if __name__ == "__main__":
    run_cli(main)
