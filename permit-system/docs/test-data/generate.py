"""Generate the positive / negative test documents for the permit system from the mock originals in ../.

    pip install pymupdf pillow
    python generate.py

Everything produced is specimen data: mock identifiers, "SPECIMEN" / "SAMPLE" marked, no real person.
The deed variants are edits of ../mock_deed.pdf; survey plans, identity cards and supporting documents
are drawn from scratch so that a consistent, matching set exists (the original ../survey_plan.jpg is an
unrelated historical specimen and is copied into negative/ as a mismatch case). Re-running overwrites
the output folders.
"""
from __future__ import annotations

import io
import json
import random
import shutil
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).parent
SRC = HERE.parent
POS, NEG = HERE / "positive", HERE / "negative"

# The consistent "good" application every positive document agrees with.
APPLICANT = {"full_name": "KASUN FERNANDO", "nic": "199012300002", "address": "No. 18, Anderson Road, Kalubowila, Dehiwala"}
PARCEL = {"deed_no": "1842", "survey_plan_no": "4821", "lot_no": "07", "extent_perches": 6.25,
          "site_address": "No. 42/7, Station Road, Dehiwala", "surveyor": "D. Wijesinghe", "survey_date": "2021-01-20",
          "gn_division": "Dehiwala East"}
BUILDING = {"floors": 1, "floor_area_sqm": 100, "height_m": 6, "plot_coverage_pct": 40,
            "setbacks_m": {"front": 4, "rear": 3, "left": 1.5, "right": 1.5}}


# ---------------------------------------------------------------- fonts / drawing helpers
def font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.ImageFont:
    names = (["timesbd.ttf", "arialbd.ttf"] if bold else ["times.ttf", "arial.ttf"]) if serif else (
        ["arialbd.ttf"] if bold else ["arial.ttf"])
    for n in names + ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]:
        for base in ("C:/Windows/Fonts/", "/usr/share/fonts/truetype/dejavu/", ""):
            try:
                return ImageFont.truetype(base + n, size)
            except OSError:
                continue
    return ImageFont.load_default()


def watermark(im: Image.Image, text: str = "SPECIMEN") -> Image.Image:
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(im.width // 7, bold=True)
    w = d.textlength(text, font=f)
    d.text(((im.width - w) / 2, im.height * 0.42), text, font=f, fill=(210, 30, 30, 70))
    return Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")


def degrade(im: Image.Image, blur: float, scale: float, noise: int, seed: int = 7) -> Image.Image:
    """Simulate a poor phone photo / photocopy: downscale, blur, speckle."""
    small = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))))
    out = small.resize(im.size).filter(ImageFilter.GaussianBlur(blur)).convert("RGB")
    rnd, px = random.Random(seed), out.load()
    for _ in range(noise):
        x, y = rnd.randrange(out.width), rnd.randrange(out.height)
        v = rnd.randrange(60, 200)
        px[x, y] = (v, v, v)
    return out


# ---------------------------------------------------------------- deed variants (edits of the mock deed)
def _font_at(page: pymupdf.Page, rect: pymupdf.Rect) -> tuple[str, float]:
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                if pymupdf.Rect(s["bbox"]).intersects(rect):
                    name = s["font"]
                    code = "tibi" if "BoldItalic" in name else "tibo" if "Bold" in name else "tiit" if "Italic" in name else "tiro"
                    return code, s["size"]
    return "tiro", 11.5


def replace_text(doc: pymupdf.Document, old: str, new: str) -> int:
    """Replace every occurrence of ``old`` (on one line) with ``new``, keeping the surrounding font."""
    hits = 0
    for page in doc:
        # search_for ignores case and splits a phrase that wraps over two lines: keep exact, single-line hits only
        found = [r for r in page.search_for(old) if old in page.get_textbox(r + (-2, 1, 2, -1))]
        plan = [(r, *_font_at(page, r)) for r in found]
        for r, _, _ in plan:
            page.add_redact_annot(r, fill=(1, 1, 1))
        if plan:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        for r, code, size in plan:
            page.insert_text((r.x0, r.y1 - size * 0.27), new, fontname=code, fontsize=size)
            hits += 1
    return hits


def replace_paragraph(doc: pymupdf.Document, pno: int, first_line: str, last_line: str, new: str) -> None:
    """Replace the block of justified lines from ``first_line`` to ``last_line`` with ``new``."""
    page = doc[pno]
    a, b = page.search_for(first_line), page.search_for(last_line)
    assert a and b, (first_line, last_line)
    box = pymupdf.Rect(80, a[0].y0 - 1, 521, b[0].y1 + 1)
    page.add_redact_annot(box, fill=(1, 1, 1))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
    left = page.insert_textbox(box, new, fontname="tiro", fontsize=11.5, lineheight=1.62, align=pymupdf.TEXT_ALIGN_JUSTIFY)
    assert left >= 0, "replacement paragraph does not fit"


def deed(out: Path, *, swaps: dict[str, str] | None = None, mortgage: bool = False) -> None:
    doc = pymupdf.open(SRC / "mock_deed.pdf")
    for old, new in (swaps or {}).items():
        assert replace_text(doc, old, new), f"{old!r} not found in the deed"
    if mortgage:
        replace_paragraph(
            doc, 1, "morefully described in the aforesaid manner", "are free from all encumbrances claims",
            "morefully described in the aforesaid manner SUBJECT HOWEVER to Mortgage Bond No. 5521 dated 02.02.2024 "
            "attested by Mrs. S. Jayawardena Notary Public, in favour of Mock Commercial Bank PLC, which mortgage "
            "remains registered against the said land and premises and is undischarged at the date hereof, and that "
            "save as aforesaid the said land and premises are free from other encumbrances and that the said Vendor")
    doc.save(out, garbage=3, deflate=True)


def rasterise(pdf: Path, out: Path, dpi: int, *, blur: float = 0, scale: float = 1, noise: int = 0, tilt: float = 0) -> None:
    """Image-only PDF, as a scanner would produce (no text layer)."""
    pages = []
    for i, page in enumerate(pymupdf.open(pdf)):
        pix = page.get_pixmap(dpi=dpi)
        im = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        if tilt:
            im = im.rotate(tilt if i % 2 == 0 else -tilt, fillcolor="white", resample=Image.BICUBIC)
        if blur or noise or scale != 1:
            im = degrade(im, blur, scale, noise, seed=i)
        pages.append(im)
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=dpi)


# ---------------------------------------------------------------- survey plan (drawn)
def survey_plan(out: Path, *, plan_no: str = "4821", lot: str = "07", extent: str = "A0 - R0 - P6.25",
                extent_words: str = "Six Decimal Two Five Perches", surveyor: str | None = "D. Wijesinghe",
                date: str = "20th January 2021", access: bool = True, signed: bool = True,
                degrade_args: tuple[float, float, int] | None = None) -> None:
    W, H = 1240, 1754
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((40, 40, W - 40, H - 40), outline="black", width=3)
    d.text((W - 380, 70), f"Plan No. {plan_no}", font=font(40, True, True), fill=(170, 20, 20))
    d.text((80, 80), "Sheet 1 of 1", font=font(24, serif=True), fill="black")
    # north arrow
    d.line((180, 330, 180, 170), fill="black", width=4)
    d.polygon([(180, 150), (166, 190), (194, 190)], fill="black")
    d.text((170, 110), "N", font=font(32, True, True), fill="black")
    # the lot
    poly = [(430, 330), (800, 300), (840, 720), (400, 740)]
    d.polygon(poly, outline="black", width=4)
    d.text((540, 480), f"Lot {lot}", font=font(52, True, True), fill="black")
    d.text((545, 550), extent.replace(" ", ""), font=font(28, serif=True), fill="black")
    d.text((470, 250), "Land of R. Silva", font=font(24, serif=True), fill="black")
    d.text((470, 760), "Land of M. Perera", font=font(24, serif=True), fill="black")
    d.text((200, 500), "Land of\nA. Fernando", font=font(24, serif=True), fill="black")
    if access:
        d.rectangle((860, 290, 960, 740), outline="black", width=3)
        for y in range(300, 740, 24):
            d.line((865, y, 955, y + 18), fill=(150, 150, 150), width=1)
        d.text((975, 430), "20 ft wide\naccess road\n(reservation\nfor road)", font=font(24, serif=True), fill="black")
    else:
        d.text((870, 500), "Land of\nK. Jayasuriya", font=font(24, serif=True), fill="black")
    # scale bar
    d.line((300, 860, 900, 860), fill="black", width=3)
    for x in range(300, 901, 100):
        d.line((x, 850, x, 870), fill="black", width=3)
    d.text((470, 880), "Scale 1 : 500 (metres)", font=font(24, serif=True), fill="black")

    y = 925
    for text, f in (("SURVEY PLAN", font(54, True, True)), ("of an allotment of land called", font(28, serif=True)),
                    ("\"STATION GARDENS\"", font(34, True, True)),
                    ("situated at Dehiwala within the Dehiwala East G.N. Division,", font(26, serif=True)),
                    ("Dehiwala Divisional Secretariat Division, Dehiwala-Mount Lavinia Municipal Council,", font(26, serif=True)),
                    ("District of Colombo, WESTERN PROVINCE", font(26, serif=True))):
        d.text(((W - d.textlength(text, font=f)) / 2, y), text, font=f, fill="black")
        y += f.size + 9
    y += 14
    bounds = ["Bounded on the NORTH by land belonging to R. Silva",
              "EAST by 20 feet wide access road (reservation for road)" if access else "EAST by land belonging to K. Jayasuriya (no road frontage)",
              "SOUTH by land belonging to M. Perera", "WEST by land belonging to A. Fernando"]
    for b in bounds:
        d.text((150, y), b, font=font(27, serif=True), fill="black")
        y += 38
    y += 12
    d.text((150, y), f"Lot {lot}  CONTAINING IN EXTENT   {extent}", font=font(32, True, True), fill="black")
    d.text((150, y + 48), f"({extent_words})", font=font(27, serif=True), fill="black")
    y += 100
    d.text((150, y), f"Date of survey: {date}", font=font(27, serif=True), fill="black")
    if surveyor:
        d.text((150, y + 46), f"Surveyed and plan prepared by: {surveyor}, Licensed Surveyor", font=font(27, serif=True), fill="black")
        if signed:
            sx, sy = 700, y + 115
            d.line([(sx, sy + 30), (sx + 40, sy), (sx + 70, sy + 40), (sx + 110, sy + 5), (sx + 150, sy + 35), (sx + 230, sy + 15)], fill=(20, 20, 120), width=4)
            d.ellipse((sx + 260, sy - 40, sx + 380, sy + 80), outline=(20, 20, 120), width=4)
            d.text((sx + 276, sy + 2), "L.S.\nSEAL", font=font(22, True), fill=(20, 20, 120))
            d.text((sx - 20, sy + 70), f"Sgd. {surveyor}\nLicensed Surveyor", font=font(24, serif=True), fill="black")
        else:
            d.text((700, y + 110), "Licensed Surveyor: ______________________\n(not signed - no seal)", font=font(24, serif=True), fill="black")
    else:
        d.text((150, y + 46), "Prepared by: ______________________", font=font(27, serif=True), fill="black")
    d.text((80, H - 90), "Specimen document with mock identifiers, for illustration only.", font=font(20, serif=True), fill=(90, 90, 90))
    im = watermark(im)
    if degrade_args:
        im = degrade(im, *degrade_args)
    im.save(out, quality=88)


# ---------------------------------------------------------------- sample identity card (drawn, deliberately not a replica)
def id_card(out: Path, *, name: str = APPLICANT["full_name"], number: str = APPLICANT["nic"],
            address: str = APPLICANT["address"], degrade_args: tuple[float, float, int] | None = None) -> None:
    W, H = 1100, 700
    im = Image.new("RGB", (W, H), (235, 243, 238))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((20, 20, W - 20, H - 20), radius=30, outline=(60, 90, 70), width=4)
    d.rectangle((20, 20, W - 20, 110), fill=(60, 90, 70))
    d.text((50, 38), "SAMPLE IDENTITY CARD - TEST DATA ONLY", font=font(38, True), fill="white")
    d.rectangle((60, 170, 300, 470), outline=(120, 120, 120), width=3, fill=(215, 215, 215))
    d.ellipse((130, 210, 230, 310), fill=(170, 170, 170))
    d.pieslice((95, 320, 265, 560), 180, 360, fill=(170, 170, 170))
    d.text((92, 480), "no photograph", font=font(22), fill=(110, 110, 110))
    x = 350
    d.text((x, 160), "No.:", font=font(30), fill=(70, 70, 70))
    d.text((x + 130, 150), number, font=font(46, True), fill="black")
    d.text((x, 250), "Name:", font=font(30), fill=(70, 70, 70))
    d.text((x + 130, 244), name, font=font(38, True), fill="black")
    d.text((x, 340), "Address:", font=font(30), fill=(70, 70, 70))
    d.text((x + 130, 343), address, font=font(25), fill="black")
    d.text((x, 420), "Date of birth:  1990-05-05        Sex:  Male", font=font(28), fill="black")
    d.text((60, 590), "Not a government document. Mock identifiers for software testing; no real person.", font=font(24), fill=(150, 30, 30))
    im = watermark(im, "SAMPLE")
    if degrade_args:
        im = degrade(im, *degrade_args)
    im.save(out)


# ---------------------------------------------------------------- supporting documents
def text_page(out: Path, lines: list[str], pdf: bool = False) -> None:
    im = Image.new("RGB", (1240, 900 if len(lines) < 9 else 1300), "white")
    d = ImageDraw.Draw(im)
    y = 60
    for i, t in enumerate(lines):
        f = font(40, True) if i == 0 else font(28)
        d.text((70, y), t, font=f, fill="black")
        y += f.size + 26
    d.text((70, im.height - 60), "Specimen document with mock identifiers, for illustration only.", font=font(20), fill=(90, 90, 90))
    im = watermark(im)
    if pdf:
        im.save(out, resolution=150)
    else:
        im.save(out)


def drawing(out: Path, *, floors: int = 1, area: int = 100, height: float = 6, coverage: int = 40,
            front: float = 4, rear: float = 3, left: float = 1.5, right: float = 1.5, scale_bar: bool = True) -> None:
    text_page(out, [
        "ARCHITECTURAL DRAWING - PROPOSED RESIDENCE",
        "Lot 07, Plan No. 4821, Station Road, Dehiwala      Owner: KASUN FERNANDO",
        "Scale 1:100   [scale bar shown: 0 - 1 - 2 - 5 m]" if scale_bar else "Not to scale (no scale bar)",
        f"Number of floors (storeys): {floors}",
        f"Total floor area: {area} sq.m",
        f"Building height: {height} m",
        f"Plot coverage: {coverage} %",
        f"Setbacks - front {front} m, rear {rear} m, left {left} m, right {right} m",
        "Use: residential (single dwelling unit)",
        "Prepared by: E2E Architect, Chartered Architect, Reg. No. ARCH-1 (signed)",
    ], pdf=True)


# ---------------------------------------------------------------- build
def build() -> None:
    for folder in (POS, NEG):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)

    # ---- positive: one consistent application, plus harder-but-still-valid forms of the same documents
    # The mock deed names the buyer with a placeholder NIC; the positive deed must carry the applicant's number,
    # otherwise the intake identity check (correctly) reports a mismatch.
    deed(POS / "deed_1842_clean.pdf", swaps={"MOCK-NIC-002": APPLICANT["nic"]})
    rasterise(POS / "deed_1842_clean.pdf", POS / "deed_1842_scanned.pdf", dpi=130, tilt=0.6)
    survey_plan(POS / "survey_plan_4821_lot07.jpg")
    survey_plan(POS / "survey_plan_4821_lot07_extent_in_sqm.jpg", extent="158.1 square metres (0.0158 Ha)",
                extent_words="equivalent to A0 - R0 - P6.25")
    survey_plan(POS / "survey_plan_4821_lot07_photo.jpg", degrade_args=(0.8, 0.75, 1500))
    id_card(POS / "nic_kasun_fernando.png")
    id_card(POS / "nic_kasun_fernando_old_format.png", number="900000002V")
    text_page(POS / "rates_receipt.png", ["RATES CLEARANCE RECEIPT", "Dehiwala-Mount Lavinia Municipal Council", "Receipt No: RC-2026-00417     Date paid: 2026-11-28",
                                           "Assessment No. 42/7, Station Road, Dehiwala", "Paid by: KASUN FERNANDO", "Rates paid in full up to 31.12.2026. Arrears: NIL"])
    text_page(POS / "location_sketch.png", ["LOCATION SKETCH", "Site: Lot 07, Plan No. 4821, No. 42/7 Station Road, Dehiwala", "Main town: Dehiwala     Junction: Dehiwala junction (Galle Road)",
                                            "Access: Station Road, then 20 ft wide access road (east boundary)", "Landmarks: Dehiwala railway station 300 m; Zoological Gardens 1.2 km"])
    text_page(POS / "applicant_declaration.png", ["APPLICANT'S DECLARATION", "I, KASUN FERNANDO (NIC 199012300002), owner of Lot 07 in Plan No. 4821,", "declare that the particulars in this application are true and correct.",
                                                  "Signed: K. Fernando        Date: 2026-12-10"])
    drawing(POS / "architectural_drawing_single_storey.pdf")

    # ---- negative: each file breaks exactly one thing against the good application
    shutil.copyfile(SRC / "mock_deed.pdf", NEG / "deed_1842_nic_differs_from_applicant.pdf")
    deed(NEG / "deed_1842_mortgaged.pdf", swaps={"MOCK-NIC-002": APPLICANT["nic"]}, mortgage=True)
    deed(NEG / "deed_1843_wrong_deed_number.pdf", swaps={"No. 1842": "No. 1843", "MOCK-NIC-002": APPLICANT["nic"]})
    deed(NEG / "deed_1842_different_owner.pdf", swaps={"KASUN": "RUWAN", "FERNANDO": "DE SILVA", "MOCK-NIC-002": "MOCK-NIC-009"})
    deed(NEG / "deed_1842_different_lot_and_plan.pdf", swaps={"Lot 07": "Lot 12", "4821": "5310", "MOCK-NIC-002": APPLICANT["nic"]})
    deed(NEG / "deed_1842_different_extent.pdf", swaps={"Six Decimal Two Five": "Nine Decimal Five Zero", "(A0-R0-P6.25)": "(A0-R0-P9.50)", "MOCK-NIC-002": APPLICANT["nic"]})
    rasterise(POS / "deed_1842_clean.pdf", NEG / "deed_1842_unreadable_scan.pdf", dpi=60, blur=3.2, scale=0.35, noise=9000, tilt=2.5)

    survey_plan(NEG / "survey_plan_4821_wrong_lot.jpg", lot="08")
    survey_plan(NEG / "survey_plan_4999_wrong_plan_number.jpg", plan_no="4999")
    survey_plan(NEG / "survey_plan_4821_extent_mismatch.jpg", extent="A0 - R0 - P8.50", extent_words="Eight Decimal Five Zero Perches")
    survey_plan(NEG / "survey_plan_4821_unsigned.jpg", signed=False)
    survey_plan(NEG / "survey_plan_4821_no_surveyor.jpg", surveyor=None)
    survey_plan(NEG / "survey_plan_4821_no_road_access.jpg", access=False)
    survey_plan(NEG / "survey_plan_4821_unreadable.jpg", degrade_args=(7.0, 0.12, 30000))
    shutil.copyfile(SRC / "survey_plan.jpg", NEG / "survey_plan_unrelated_specimen_177350.jpg")

    id_card(NEG / "nic_different_person.png", name="RUWAN DE SILVA", number="198500000009", address="No. 7, Lake Road, Maharagama")
    id_card(NEG / "nic_number_differs_from_form.png", number="199012300003")
    id_card(NEG / "nic_invalid_number_format.png", number="19901230")
    id_card(NEG / "nic_unreadable.png", degrade_args=(9.0, 0.1, 20000))

    drawing(NEG / "architectural_drawing_setback_violation.pdf", front=1.0, rear=0.5)
    drawing(NEG / "architectural_drawing_two_storey_needs_engineer.pdf", floors=2, area=180, height=9)
    drawing(NEG / "architectural_drawing_too_tall_and_dense.pdf", height=14, coverage=85)
    drawing(NEG / "architectural_drawing_no_scale_bar.pdf", scale_bar=False)
    text_page(NEG / "rates_receipt_with_arrears.png", ["RATES STATEMENT", "Dehiwala-Mount Lavinia Municipal Council", "Assessment No. 42/7, Station Road, Dehiwala",
                                                       "Owner: KASUN FERNANDO", "ARREARS OUTSTANDING: Rs. 48,750.00 (2024 Q3 - 2026 Q4)", "No clearance issued."])

    Image.new("RGB", (1240, 1754), "white").save(NEG / "blank_page.png")
    (NEG / "corrupted_file.pdf").write_bytes(b"%PDF-1.4\n%this is not a valid pdf body\n" + bytes(range(256)) * 8)
    (NEG / "unsupported_type.dwg").write_bytes(b"AC1032 mock drawing placeholder - not a readable document\n" * 20)
    (NEG / "empty_file.pdf").write_bytes(b"")

    (HERE / "expected_application.json").write_text(json.dumps(
        {"note": "Values to type into the application form for the positive set.", "applicant": APPLICANT, "parcel": PARCEL,
         "building": BUILDING, "authority": "Pilot Municipal Council", "zone": "RES-1", "land_type": "private"}, indent=2), encoding="utf-8")
    for folder in (POS, NEG):
        print(folder.name, len(list(folder.iterdir())), "files")


if __name__ == "__main__":
    build()
