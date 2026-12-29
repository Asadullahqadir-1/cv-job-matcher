import zipfile

import pytest
from pypdf import PdfWriter

import matcher
from matcher import Evidence, EvidenceList, Requirement, Requirements, match, read_text, report


def test_score_ignores_invented_evidence(monkeypatch):
    replies = iter([
        Requirements(items=[Requirement(skill="Python", importance="must"),
                            Requirement(skill="Docker", importance="must"),
                            Requirement(skill="Urdu", importance="nice")]),
        EvidenceList(items=[Evidence(skill="python", quote="Built  APIs in Python"),
                            Evidence(skill="Docker", quote="Ran Docker for five years"),
                            Evidence(skill="Urdu", quote="")]),
    ])
    monkeypatch.setattr(matcher, "ask_json", lambda *a: next(replies))
    result = match("I built APIs\nin Python.", "job")
    assert result["score"] == 40  # 2 points out of 5: the Docker quote is not in the CV
    text = report(result)
    assert text.index("Python") < text.index("Missing") < text.index("Docker")


def tiny_pdf(text: str) -> bytes:
    """The smallest useful PDF: one page with one line of text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return (pdf + b"xref\n0 5\n0000000000 65535 f \n" + table
            + b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(pdf))


def test_reads_pdf_and_text_files(tmp_path):
    (tmp_path / "cv.PDF").write_bytes(tiny_pdf("Built REST APIs in Python"))
    (tmp_path / "job.txt").write_text("Python developer", encoding="utf-8")
    assert "Built REST APIs in Python" in read_text(tmp_path / "cv.PDF")
    assert read_text(tmp_path / "job.txt") == "Python developer"


def test_unreadable_pdfs_give_a_clear_message(tmp_path):
    scan, locked, damaged = (tmp_path / name for name in ("scan.pdf", "locked.pdf", "damaged.pdf"))
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(scan)
    writer.encrypt("secret", algorithm="RC4-128")
    writer.write(locked)
    damaged.write_bytes(b"not a pdf")
    with pytest.raises(ValueError, match="no text"):
        read_text(scan)
    for path in (locked, damaged):
        with pytest.raises(ValueError, match="could not be read"):
            read_text(path)


def test_pdf_letters_and_curly_quotes_do_not_hide_proof():
    assert matcher.normal("Of\ufb01ce  manager \u2013 Asad\u2019s team") == "office manager - asad's team"


def test_a_repeated_skill_counts_once(monkeypatch):
    replies = iter([
        Requirements(items=[Requirement(skill="Python", importance="nice"), Requirement(skill="SQL", importance="must"),
                            Requirement(skill=" python ", importance="must"), Requirement(skill="", importance="must")]),
        EvidenceList(items=[Evidence(skill="Python", quote="Python")])])
    monkeypatch.setattr(matcher, "ask_json", lambda *a: next(replies))
    result = match("Python", "job")
    assert [(r["skill"].strip(), r["importance"]) for r in result["rows"]] == [("python", "must"), ("SQL", "must")]
    assert result["score"] == 50


def test_reads_word_files(tmp_path):
    space = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    xml = (f"<w:document {space}><w:body><w:p><w:r><w:t>Asad </w:t></w:r><w:r><w:t>Khan</w:t></w:r></w:p>"
           "<w:p><w:r><w:t>Python</w:t><w:tab/><w:t>5 years</w:t></w:r></w:p></w:body></w:document>")
    with zipfile.ZipFile(tmp_path / "cv.docx", "w") as file:
        file.writestr("word/document.xml", xml)
    assert read_text(tmp_path / "cv.docx") == "Asad Khan\nPython 5 years"
    (tmp_path / "bad.docx").write_text("not a zip")
    with zipfile.ZipFile(tmp_path / "other.docx", "w") as file:
        file.writestr("notes.txt", "hello")
    for name in ("bad.docx", "other.docx"):
        with pytest.raises(ValueError, match="not a Word file"):
            read_text(tmp_path / name)


def test_the_report_is_saved_but_never_replaces_a_file(tmp_path, monkeypatch):
    (tmp_path / "cv.txt").write_text("Python", encoding="utf-8")
    monkeypatch.setattr(matcher, "match", lambda cv, job: {"score": 80, "rows": []})
    output = tmp_path / "report.txt"
    monkeypatch.setattr("sys.argv", ["matcher.py", str(tmp_path / "cv.txt"), str(tmp_path / "cv.txt"), "--save", str(output)])
    matcher.main()
    assert output.read_text(encoding="utf-8").startswith("Match: 80%")
    with pytest.raises(ValueError, match="already exists"):
        matcher.main()


def test_several_cvs_are_judged_by_the_same_list(tmp_path, monkeypatch, capsys):
    asked = []

    def fake(prompt, text, shape):
        asked.append(shape)
        if shape is Requirements:
            return Requirements(items=[Requirement(skill="Python", importance="must"), Requirement(skill="SQL", importance="nice")])
        return EvidenceList(items=[Evidence(skill="Python", quote="Python"), Evidence(skill="SQL", quote="SQL")])
    monkeypatch.setattr(matcher, "ask_json", fake)
    for name, text in (("job.txt", "job"), ("a.txt", "SQL only"), ("b.txt", "Python and SQL")):
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["matcher.py", "--rank", "job.txt", "a.txt", "b.txt"])
    matcher.main()
    assert capsys.readouterr().out.splitlines() == ["100%  b.txt", " 33%  a.txt  (missing: Python)"]
    assert asked.count(Requirements) == 1


def test_the_example_files_say_what_the_readme_promises():
    cv, job = (read_text(matcher.Path(matcher.__file__).with_name("example") / name) for name in ("cv.txt", "job.txt"))
    assert "Docker" in job and "Docker" not in cv and "FastAPI" in cv


def test_a_folder_of_cvs_and_one_that_cannot_be_read(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "cvs"
    folder.mkdir()
    for name in ("a.txt", "b.txt", "~$b.docx", "photo.jpg"):
        (folder / name).write_text("Python", encoding="utf-8")
    (folder / "broken.docx").write_text("not a zip", encoding="utf-8")
    (tmp_path / "job.txt").write_text("job", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(matcher, "rank", lambda cvs, job: seen.update(cvs) or [])
    monkeypatch.setattr("sys.argv", ["matcher.py", "--rank", str(tmp_path / "job.txt"), str(folder)])
    matcher.main()
    assert [matcher.Path(name).name for name in seen] == ["a.txt", "b.txt"]
    assert "broken.docx" in capsys.readouterr().err


def test_an_opendocument_file_is_read(tmp_path):
    xml = ('<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><text:h>Skills</text:h>'
           '<text:p>Python<text:tab/><text:span>and</text:span> SQL</text:p></office:document-content>')
    with zipfile.ZipFile(tmp_path / "cv.odt", "w") as file:
        file.writestr("content.xml", xml)
    assert read_text(tmp_path / "cv.odt") == "Skills\nPython and SQL"
    (tmp_path / "bad.odt").write_text("no")
    with pytest.raises(ValueError, match="not an OpenDocument file"):
        read_text(tmp_path / "bad.odt")


def test_every_kind_of_cv_in_a_folder_is_found(tmp_path):
    for name in ("a.odt", "b.md", "c.PDF", "photo.jpg", "~$d.docx"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in matcher.cv_files([str(tmp_path)])] == ["a.odt", "b.md", "c.PDF"]


def test_a_saved_web_page_is_read_as_text(tmp_path):
    (tmp_path / "job.html").write_text("<head><title>Jobs</title></head><script>var x = 1</script><nav>Menu</nav>"
                                       "<h1>Data&nbsp;analyst</h1><ul><li>Python &amp; <b>SQL</b></li><li>English</li></ul>", encoding="utf-8")
    assert read_text(tmp_path / "job.html") == "Data analyst\nPython & SQL\nEnglish"


def test_must_haves_are_counted_separately():
    rows = [{"skill": s, "importance": i, "proof": p} for s, i, p in (("Python", "must", "x"), ("Docker", "must", None), ("Urdu", "nice", "y"))]
    assert report({"score": 60, "rows": rows}).splitlines()[1:3] == ["1 of 2 must-haves proven", "1 of 1 nice-to-haves proven"]


def test_the_model_does_not_see_contact_details(monkeypatch):
    cv = "Hina, hina.k@mail.example.com, +92 (300) 123-4567, linkedin.com/in/hina\nTeacher 2019-2024, 12 years, 1,200 pupils"
    assert matcher.without_contacts(cv) == "Hina, [email], [phone], [link]\nTeacher 2019-2024, 12 years, 1,200 pupils"
    seen = []
    monkeypatch.setattr(matcher, "ask_json", lambda system, text, shape: seen.append(text) or EvidenceList(items=[]))
    matcher.score(cv, [Requirement(skill="Teaching", importance="must")])
    assert "mail.example" not in seen[0] and "Teacher" in seen[0]


def test_only_missing_skills_are_listed(tmp_path, monkeypatch, capsys):
    for name in ("cv.txt", "job.txt"):
        (tmp_path / name).write_text("text")
    rows = [{"skill": s, "importance": i, "proof": p} for s, i, p in (("Urdu", "nice", None), ("Python", "must", "x"), ("Docker", "must", None))]
    monkeypatch.setattr(matcher, "match", lambda cv, job: {"score": 40, "rows": rows})
    monkeypatch.setattr("sys.argv", ["matcher.py", str(tmp_path / "cv.txt"), str(tmp_path / "job.txt"), "--missing"])
    matcher.main()
    assert capsys.readouterr().out == "must  Docker\nnice  Urdu\n"


def test_part_of_a_word_is_not_proof():
    assert not matcher.quoted("Java", "Five years of JavaScript")
    assert not matcher.quoted("C", "I write C++ and C#")
    assert matcher.quoted("Java", "Java, Python") and matcher.quoted("C++", "I write C++.")


def test_phone_numbers_with_dots_are_hidden_but_dates_stay():
    assert matcher.without_contacts("Call +92.300.1234567 now") == "Call [phone] now"
    assert matcher.without_contacts("01.02.2019 - 03.04.2020") == "01.02.2019 - 03.04.2020"


def test_json(tmp_path, monkeypatch, capsys):
    import json
    for name in ("cv.txt", "job.txt"):
        (tmp_path / name).write_text("Python", encoding="utf-8")
    monkeypatch.setattr(matcher, "match", lambda cv, job: {"score": 100, "rows": [{"skill": "Python", "proof": cv}]})
    monkeypatch.setattr("sys.argv", ["matcher.py", str(tmp_path / "cv.txt"), str(tmp_path / "job.txt"), "--json"])
    matcher.main()
    assert json.loads(capsys.readouterr().out)["rows"][0]["proof"] == "Python"
