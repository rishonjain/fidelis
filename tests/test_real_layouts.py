"""Layouts that differ from our own generator: other banks' header words, scans, unreadable rows, locked files."""
import fitz

from evals.real import diagnose
from parsers.pdf import open_pdf
from parsers.statement import parse_statement

HDFC = ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]
XS = [40, 100, 280, 340, 400, 470, 530]


def _pdf(path, header, rows, password=None):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((40, 60), "HDFC BANK  Statement of account", fontsize=10)
    page.insert_text((40, 75), "Account Holder: Test Person", fontsize=10)
    for x, h in zip(XS, header):
        page.insert_text((x, 100), h, fontsize=8)
    for i, cells in enumerate(rows):
        for x, c in zip(XS, cells):
            if c:
                page.insert_text((x, 120 + 14 * i), c, fontsize=8)
    if password:
        doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    else:
        doc.save(path)
    return path


GOOD = [["01/04/26", "UPI-SWIGGY", "123", "01/04/26", "250.00", "", "9,750.00"],
        ["02/04/26", "NEFT-SALARY-ACME", "124", "02/04/26", "", "50,000.00", "59,750.00"]]


def test_hdfc_style_headers_are_recognised(tmp_path):
    s = parse_statement(open_pdf(_pdf(tmp_path / "a.pdf", HDFC, GOOD)))
    assert len(s["rows"]) == 2 and s["balance_errors"] == [] and s["skipped"] == []
    assert s["rows"][1]["credit"] == 50000.0


def test_unreadable_row_is_reported_not_dropped(tmp_path):
    bad = GOOD + [["03/04/26", "ATM WDL", "125", "03/04/26", "", "", ""]]  # no balance: cannot be read
    r = diagnose(_pdf(tmp_path / "b.pdf", HDFC, bad))
    assert r["verdict"] == "CHECK" and r["skipped"] == 1


def test_scan_is_called_a_scan(tmp_path):
    doc = fitz.open()
    doc.new_page().draw_rect(fitz.Rect(50, 50, 300, 300), fill=(0.8, 0.8, 0.8))
    doc.save(tmp_path / "c.pdf")
    assert diagnose(tmp_path / "c.pdf")["verdict"] == "SCANNED"


def test_locked_file_is_called_locked_until_password_given(tmp_path):
    p = _pdf(tmp_path / "d.pdf", HDFC, GOOD, password="secret1")
    assert diagnose(p)["verdict"] == "LOCKED"
    assert diagnose(p, "secret1")["verdict"] == "OK"


def _as_scan(src, dst, dpi=200):
    """Image-only copy of a PDF: what a scanner or phone camera produces."""
    scan = fitz.open()
    for p in fitz.open(src):
        page = scan.new_page(width=p.rect.width, height=p.rect.height)
        page.insert_image(page.rect, pixmap=p.get_pixmap(dpi=dpi))
    scan.save(dst)
    return dst


def test_scanned_statement_is_read_by_ocr(tmp_path):
    src = _pdf(tmp_path / "e.pdf", HDFC, GOOD)
    doc = open_pdf(_as_scan(src, tmp_path / "e_scan.pdf"))
    s = parse_statement(doc)
    assert [r["balance"] for r in s["rows"]] == [9750.0, 59750.0], s["rows"]
    assert s["balance_errors"] == []
    from parsers.pdf import was_ocr
    assert was_ocr(doc)


def test_ocr_text_survives_save_unlocked(tmp_path):
    from parsers.pdf import save_unlocked, was_ocr
    scan = _as_scan(_pdf(tmp_path / "f.pdf", HDFC, GOOD), tmp_path / "f_scan.pdf")
    save_unlocked(str(scan), str(tmp_path / "stored.pdf"))
    stored = fitz.open(tmp_path / "stored.pdf")
    assert was_ocr(stored) and "SALARY" in stored[0].get_text().upper()


THREE = [["01/04/26", "UPI-SWIGGY", "1", "01/04/26", "250.00", "", "9,750.00"],
         ["02/04/26", "NEFT CR-ACME-INVOICE", "2", "02/04/26", "", "50,000.00", "59,750.00"],
         ["03/04/26", "UPI-DMART", "3", "03/04/26", "750.00", "", "59,000.00"]]


def test_text_pdf_with_one_wrong_balance_is_an_error_never_repaired(tmp_path):
    """The repair is for OCR slips only. On a text PDF the same mismatch could be a real edit."""
    bad = [THREE[0], THREE[1][:6] + ["5,750.00"], THREE[2]]  # middle printed balance wrong; the next row still follows
    s = parse_statement(open_pdf(_pdf(tmp_path / "g.pdf", HDFC, bad)))
    assert s["balance_repaired"] == [] and [e["idx"] for e in s["balance_errors"]] == [1, 2]


def test_one_balance_misread_by_ocr_is_repaired_and_reported(tmp_path):
    from parsers.pdf import was_ocr
    bad = [THREE[0], THREE[1][:6] + ["5,750.00"], THREE[2]]
    doc = open_pdf(_as_scan(_pdf(tmp_path / "h.pdf", HDFC, THREE), tmp_path / "h_scan.pdf"))
    assert was_ocr(doc) and parse_statement(doc)["balance_repaired"] == []  # a clean scan needs no repair
    # same slip as above, but the page is a scan: the one wrong cell is corrected from the running balance and reported
    doc2 = open_pdf(_as_scan(_pdf(tmp_path / "i.pdf", HDFC, bad), tmp_path / "i_scan.pdf"))
    s = parse_statement(doc2)
    assert [r["used"] for r in s["balance_repaired"]] == [59750.0] and s["balance_errors"] == []
