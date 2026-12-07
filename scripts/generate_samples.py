"""Generate the synthetic documents in data/samples.

    uv run python scripts/generate_samples.py

All companies, people's roles and numbers are invented. The set is meant to
exercise every ingestion path: tables, headings, page headers, scans.
"""

import io
import random
from datetime import date, timedelta
from pathlib import Path

import docx
import pdfplumber
from fpdf import FPDF
from PIL import Image, ImageFilter

SAMPLES = Path(__file__).parents[1] / "data" / "samples"
NOTICE = "Synthetic sample document. All names and figures are invented."
SELLER = "Lumora Systems GmbH"

Section = tuple[str, list[str]]


class Pdf(FPDF):
    """A4 page with an optional running header and a page number."""

    def __init__(self, title: str, running_header: str = "") -> None:
        super().__init__()
        self.running_header = running_header
        self.set_title(title)
        self.set_font("Helvetica", size=11)
        self.add_page()

    def header(self) -> None:
        if self.running_header:
            self.set_font("Helvetica", size=8)
            self.cell(text=self.running_header, new_x="LMARGIN", new_y="NEXT")
            self.ln(4)
            self.set_font("Helvetica", size=11)

    def footer(self) -> None:
        if self.running_header:
            self.set_y(-15)
            self.set_font("Helvetica", size=8)
            self.cell(text=f"Page {self.page_no()}")

    def heading(self, text: str) -> None:
        self.ln(3)
        self.set_font("Helvetica", style="B", size=14)
        self.multi_cell(w=0, text=text, new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", size=11)

    def paragraph(self, text: str) -> None:
        self.multi_cell(w=0, text=text, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def grid(self, rows: list[list[str]]) -> None:
        with self.table(first_row_as_headings=False) as table:
            for cells in rows:
                row = table.row()
                for cell in cells:
                    row.cell(cell)
        self.ln(4)

    def save(self, name: str) -> None:
        self.output(str(SAMPLES / name))


def scan_pages(pdf: FPDF, seed: int) -> list[Image.Image]:
    """Render a PDF to slightly tilted, blurred and noisy grayscale pictures."""
    rng = random.Random(seed)
    images = []
    with pdfplumber.open(io.BytesIO(bytes(pdf.output()))) as source:
        for page in source.pages:
            image = page.to_image(resolution=150).original.convert("L")
            image = image.rotate(rng.uniform(-1, 1), fillcolor=255)
            image = image.filter(ImageFilter.GaussianBlur(0.5))
            noise = Image.frombytes(
                "L", image.size, rng.randbytes(image.width * image.height)
            )
            images.append(Image.blend(image, noise, 0.08))
    return images


def save_scan(pdf: FPDF, name: str, seed: int) -> None:
    scan = FPDF()
    for image in scan_pages(pdf, seed):
        scan.add_page()
        scan.image(_jpeg(image), x=0, y=0, w=scan.w)
    scan.output(str(SAMPLES / name))


def _jpeg(image: Image.Image) -> io.BytesIO:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=60)
    buffer.seek(0)
    return buffer


def invoice(
    number: str, customer: str, issued: date, items: list[tuple[str, int, int]]
) -> Pdf:
    """Items are (description, quantity, unit price in EUR)."""
    net = sum(quantity * price for _, quantity, price in items)
    vat = net * 19 / 100
    pdf = Pdf(f"Invoice {number}")
    pdf.heading(f"Invoice {number}")
    pdf.paragraph(NOTICE)
    pdf.paragraph(
        f"Seller: {SELLER}, Berlin\nCustomer: {customer}\n"
        f"Invoice date: {issued:%d %B %Y}\n"
        f"Payment due: {issued + timedelta(days=30):%d %B %Y}"
    )
    rows = [["Description", "Quantity", "Unit price (EUR)", "Amount (EUR)"]]
    rows += [[d, str(q), f"{p:,.2f}", f"{q * p:,.2f}"] for d, q, p in items]
    pdf.grid(rows)
    pdf.paragraph(
        f"Net amount: EUR {net:,.2f}\nVAT 19%: EUR {vat:,.2f}\n"
        f"Total due for invoice {number}: EUR {net + vat:,.2f}"
    )
    return pdf


def word(
    name: str,
    title: str,
    sections: list[Section],
    table: tuple[str, list[list[str]]] | None = None,
) -> None:
    """A Word file; `table` is (heading, rows) appended as the last section."""
    document = docx.Document()
    document.core_properties.title = title
    document.core_properties.author = "DocIntel sample generator"
    document.add_heading(title, level=0)
    document.add_paragraph(NOTICE)
    for heading, paragraphs in sections:
        document.add_heading(heading, level=1)
        for text in paragraphs:
            document.add_paragraph(text)
    if table:
        heading, rows = table
        document.add_heading(heading, level=1)
        grid = document.add_table(rows=len(rows), cols=len(rows[0]))
        grid.style = "Table Grid"
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                grid.cell(r, c).text = text
    document.save(str(SAMPLES / name))


def annual_report(
    year: int, figures: dict[str, tuple[str, str]], text: list[Section]
) -> None:
    """Figures are in EUR million: previous year, this year."""
    title = f"Lumora Systems Annual Report {year}"
    pdf = Pdf(title, running_header=title)
    pdf.heading(title)
    pdf.paragraph(NOTICE)
    for heading, paragraphs in text:
        pdf.add_page()
        pdf.heading(heading)
        for paragraph in paragraphs:
            pdf.paragraph(paragraph)
    pdf.add_page()
    pdf.heading("Key figures (EUR million)")
    rows = [["", str(year - 1), str(year)]]
    rows += [[label, *values] for label, values in figures.items()]
    pdf.grid(rows)
    pdf.save(f"lumora-annual-report-{year}.pdf")


def make_invoices() -> None:
    invoice(
        "LS-2026-001",
        "Harbor Foods AG",
        date(2026, 1, 12),
        [("Analytics platform licence", 10, 120), ("Onboarding workshop", 2, 900)],
    ).save("invoice-ls-2026-001.pdf")
    invoice(
        "LS-2026-002",
        "Nordwind Logistics SE",
        date(2026, 2, 3),
        [("Route optimisation module", 1, 4800), ("Support hours", 16, 95)],
    ).save("invoice-ls-2026-002.pdf")
    invoice(
        "LS-2026-003",
        "Clinica Verde SL",
        date(2026, 3, 18),
        [("Document archive, 1 TB", 3, 260), ("Data migration", 1, 2200)],
    ).save("invoice-ls-2026-003.pdf")
    # Long enough for the item table to continue on a second page.
    invoice(
        "LS-2026-004",
        "Atelier Brume SARL",
        date(2026, 4, 7),
        [(f"Sensor kit type {n:02d}", n % 4 + 1, 40 + 5 * n) for n in range(1, 41)],
    ).save("invoice-ls-2026-004.pdf")
    save_scan(
        invoice(
            "LS-2025-117",
            "Baltic Print OU",
            date(2025, 11, 4),
            [("Printer monitoring licence", 25, 14), ("On-site setup", 1, 650)],
        ),
        "invoice-ls-2025-117-scan.pdf",
        seed=1,
    )
    save_scan(
        invoice(
            "LS-2025-118",
            "Granite Peak Tours Ltd",
            date(2025, 11, 20),
            [("Booking assistant, yearly", 1, 3600), ("Staff training day", 3, 700)],
        ),
        "invoice-ls-2025-118-scan.pdf",
        seed=2,
    )


def make_contracts() -> None:
    word(
        "contract-harbor-foods.docx",
        "Service Agreement: Lumora Systems and Harbor Foods",
        [
            (
                "Term and termination",
                [
                    "This agreement starts on 1 January 2026 and runs for 24 months.",
                    "Either party may terminate the Harbor Foods agreement with "
                    "90 days' written notice.",
                ],
            ),
            (
                "Payment",
                [
                    "Invoices are payable within 30 days of the invoice date.",
                    "Late payments bear interest of 8 percent per year.",
                ],
            ),
            (
                "Liability",
                ["Lumora's total liability is limited to EUR 250,000 per year."],
            ),
        ],
        (
            "Service levels",
            [
                ["Priority", "Response time", "Resolution time"],
                ["Critical", "1 hour", "8 hours"],
                ["High", "4 hours", "2 working days"],
                ["Normal", "1 working day", "10 working days"],
            ],
        ),
    )
    word(
        "contract-nordwind-nda.docx",
        "Non-Disclosure Agreement: Lumora Systems and Nordwind Logistics",
        [
            (
                "Confidential information",
                [
                    "Confidential information includes route data, customer lists, "
                    "prices and source code, in any form."
                ],
            ),
            (
                "Duration",
                [
                    "The confidentiality obligations last five years after the "
                    "agreement ends."
                ],
            ),
            (
                "Penalty",
                ["Each breach of confidentiality costs a penalty of EUR 50,000."],
            ),
        ],
    )
    word(
        "contract-office-lease.docx",
        "Office Lease: Lumora Systems, Berlin",
        [
            (
                "Premises",
                ["The landlord, Spreeblick Immobilien KG, lets 640 square metres."],
            ),
            (
                "Rent",
                [
                    "The monthly rent of the Berlin office is EUR 14,080 plus "
                    "service charges.",
                    "The deposit equals three monthly rents.",
                ],
            ),
        ],
        (
            "Service charges",
            [
                ["Item", "Monthly cost (EUR)", "Paid by"],
                ["Heating", "1,150", "Tenant"],
                ["Cleaning", "780", "Tenant"],
                ["Lift maintenance", "310", "Landlord"],
            ],
        ),
    )


def make_policies() -> None:
    word(
        "policy-leave.docx",
        "Lumora Leave Policy",
        [
            (
                "Annual leave",
                [
                    "Full-time employees receive 28 days of paid annual leave.",
                    "Up to five unused days may be carried over until 31 March.",
                ],
            ),
            (
                "Sick leave",
                ["A medical certificate is required from the third day of illness."],
            ),
            ("Parental leave", ["Lumora tops up parental pay for twelve weeks."]),
        ],
    )
    word(
        "policy-information-security.docx",
        "Lumora Information Security Policy",
        [
            (
                "Passwords",
                [
                    "Passwords have at least 14 characters and are stored in the "
                    "company password manager.",
                    "Multi-factor authentication is mandatory for remote access.",
                ],
            ),
            (
                "Incident reporting",
                ["Security incidents must be reported within two hours."],
            ),
        ],
        (
            "Data classification",
            [
                ["Class", "Example", "Storage"],
                ["Public", "Press releases", "Anywhere"],
                ["Internal", "Meeting notes", "Company cloud"],
                ["Restricted", "Payroll", "Encrypted vault"],
            ],
        ),
    )
    (SAMPLES / "faq-support.md").write_text(
        f"# Lumora Support FAQ\n\n{NOTICE}\n\n"
        "## Opening hours\n\nThe support desk is open from 08:00 to 18:00 CET, "
        "Monday to Friday.\n\n"
        "## Refunds\n\nCustomers can request a refund within 14 days of purchase.\n",
        encoding="utf-8",
    )
    (SAMPLES / "meeting-notes.txt").write_text(
        f"{NOTICE}\nLumora product meeting, 9 March 2026\n"
        "Decision: the mobile app launch moves from May to September 2026.\n"
        "Reason: the offline mode failed acceptance tests.\n",
        encoding="utf-8",
    )


def make_reports() -> None:
    annual_report(
        2024,
        {
            "Revenue": ("41.2", "48.6"),
            "Operating profit": ("5.1", "6.3"),
            "Research and development": ("7.4", "8.8"),
            "Employees (headcount)": ("312", "347"),
        },
        [
            (
                "Business review",
                [
                    "In 2024 Lumora opened an office in Lisbon and launched its "
                    "document archive product."
                ],
            ),
            (
                "Risks",
                [
                    "In 2024 the largest customer accounted for 18 percent of "
                    "Lumora's revenue."
                ],
            ),
        ],
    )
    annual_report(
        2025,
        {
            "Revenue": ("48.6", "55.9"),
            "Operating profit": ("6.3", "5.8"),
            "Research and development": ("8.8", "11.7"),
            "Employees (headcount)": ("347", "401"),
        },
        [
            (
                "Business review",
                [
                    "In 2025 operating profit fell because Lumora invested more "
                    "in research and development."
                ],
            ),
            (
                "Risks",
                [
                    "In 2025 the largest customer accounted for 13 percent of "
                    "Lumora's revenue."
                ],
            ),
        ],
    )


def make_scans() -> None:
    letter = Pdf("Letter")
    letter.heading("Notice of termination")
    letter.paragraph(NOTICE)
    letter.paragraph(
        "Granite Peak Tours Ltd hereby terminates the booking assistant "
        "subscription with Lumora Systems, effective 30 June 2026."
    )
    letter.paragraph("The reason is the closure of our Edinburgh branch.")
    save_scan(letter, "letter-termination-scan.pdf", seed=3)

    # An ordinary first page, then a scanned page with signatures.
    signature = Pdf("Signatures")
    signature.heading("Acceptance")
    signature.paragraph(
        "The acceptance test was passed on 22 May 2026 with two minor defects."
    )
    signature.paragraph("Signed for Clinica Verde SL: Head of Operations")
    mixed = Pdf("Acceptance Protocol: Clinica Verde")
    mixed.heading("Acceptance Protocol: Clinica Verde")
    mixed.paragraph(NOTICE)
    mixed.paragraph("Lumora migrated 1.8 million documents into the new archive.")
    for image in scan_pages(signature, seed=4):
        mixed.add_page()
        mixed.image(_jpeg(image), x=0, y=0, w=mixed.w)
    mixed.save("acceptance-protocol-mixed.pdf")


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    make_invoices()
    make_contracts()
    make_policies()
    make_reports()
    make_scans()


if __name__ == "__main__":
    main()
