import importlib.util
import os

import pytest

from whispers import ocr
from whispers.ocr import (
    extract_text,
    is_image,
    is_ocr_file,
    is_pdf,
    ocr_available,
    tesseract_lang,
)


@pytest.mark.parametrize(
    "code,expected",
    [
        ("ar", "ara"),
        ("fa", "fas"),
        ("he", "heb"),
        ("zh", "chi_sim"),
        ("ko", "kor"),
        ("en", "eng"),
        ("chi_tra", "chi_tra"),  # already a Tesseract code -> passthrough
        ("xx", "xx"),  # unknown -> passthrough
    ],
)
def test_tesseract_lang_mapping(code, expected):
    assert tesseract_lang(code) == expected


@pytest.mark.parametrize(
    "name,image,pdf,ocrable",
    [
        ("scan.png", True, False, True),
        ("photo.JPG", True, False, True),
        ("doc.pdf", False, True, True),
        ("notes.txt", False, False, False),
        ("clip.mp3", False, False, False),
    ],
)
def test_file_type_predicates(name, image, pdf, ocrable):
    assert is_image(name) is image
    assert is_pdf(name) is pdf
    assert is_ocr_file(name) is ocrable


def test_ocr_available_false_without_binary(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    assert ocr_available() is False


def test_ensure_tessdata_prefix_sets_unquoted_path(tmp_path, monkeypatch):
    # Regression: the tessdata dir must reach Tesseract via TESSDATA_PREFIX with no
    # surrounding quotes (the old --tessdata-dir config string embedded quotes in
    # the path, so Tesseract failed to open "<dir>"/eng.traineddata).
    tessdata = tmp_path / "tesseract" / "tessdata"
    tessdata.mkdir(parents=True)
    monkeypatch.setattr(ocr, "bundled_tessdata_dir", lambda: tessdata)
    # Set first, so that what the call under test sets is undone afterwards
    # and does not point later tests' Tesseract at this empty folder.
    monkeypatch.setenv("TESSDATA_PREFIX", "set by the test")
    monkeypatch.delenv("TESSDATA_PREFIX")
    ocr._ensure_tessdata_prefix()
    assert os.environ["TESSDATA_PREFIX"] == str(tessdata)
    assert '"' not in os.environ["TESSDATA_PREFIX"]


def test_extract_text_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_text(tmp_path / "missing.png", lang="eng")


def test_extract_text_rejects_non_ocr_file(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="image or PDF"):
        extract_text(notes, lang="eng")


def test_extract_image_requires_pillow(tmp_path):
    if importlib.util.find_spec("PIL") is not None:
        pytest.skip("Pillow is installed; missing-dependency path not exercised")
    image = tmp_path / "scan.png"
    image.write_bytes(b"\x00")
    with pytest.raises(RuntimeError, match="Pillow is not installed"):
        extract_text(image, lang="eng")


def test_extract_pdf_requires_pypdfium2(tmp_path):
    if importlib.util.find_spec("pypdfium2") is not None:
        pytest.skip("pypdfium2 is installed; missing-dependency path not exercised")
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(RuntimeError, match="pypdfium2 is not installed"):
        extract_text(pdf, lang="eng")


# -- Reading scans when the language is left to be detected ------------------


class _Image:
    def __init__(self, name="page"):
        self.name = name

    def crop(self, box):
        return _Image(f"{self.name}-crop")


def _data(lines):
    """image_to_data output for lines of (confidence, words)."""
    out = {k: [] for k in ("text", "conf", "block_num", "par_num", "line_num")}
    out.update(left=[], top=[], width=[], height=[])
    for number, (confidence, words) in enumerate(lines):
        for i, word in enumerate(words.split()):
            out["text"].append(word)
            out["conf"].append(confidence)
            out["block_num"].append(1)
            out["par_num"].append(1)
            out["line_num"].append(number)
            out["left"].append(10 + 50 * i)
            out["top"].append(20 * number)
            out["width"].append(40)
            out["height"].append(15)
    return out


class _Tesseract:
    """Stands in for pytesseract: English reads the page, except two lines of
    Chinese, which only chi_sim reads well."""

    class Output:
        DICT = "dict"

    def __init__(self, script="Latin", chinese=True):
        self.script = script
        self.chinese = chinese
        self.calls = []

    def image_to_osd(self, image, output_type=None):
        return {"script": self.script}

    def image_to_data(self, image, lang, output_type=None):
        self.calls.append(("data", image.name, lang))
        if image.name.endswith("crop"):
            return _data([(92.0 if lang == "chi_sim" else 30.0, "会议 定于")])
        lines = [(95.0, "Meeting notes, part one.")]
        if self.chinese:
            lines.append((14.0, "SWEET PRS LFARER"))
        return _data(lines)

    def image_to_string(self, image, lang):
        self.calls.append(("string", image.name, lang))
        return f" text read with {lang} "


@pytest.fixture
def tesseract(monkeypatch):
    def use(fake, installed=("eng", "ara", "chi_sim", "fra", "osd")):
        monkeypatch.setattr(ocr, "_configure_pytesseract", lambda: fake)
        monkeypatch.setattr(ocr, "_ensure_tessdata_prefix", lambda: None)
        monkeypatch.setattr(ocr, "_installed_tessdata", set(installed))
        return fake

    return use


def test_a_chosen_language_is_read_alongside_english(tesseract):
    fake = tesseract(_Tesseract())
    assert ocr._ocr_image(_Image(), "chi_sim") == "text read with chi_sim+eng"
    assert fake.calls == [("string", "page", "chi_sim+eng")]


def test_lines_english_could_not_read_are_read_in_their_own_script(tesseract):
    fake = tesseract(_Tesseract())
    found = []
    assert ocr._ocr_image(_Image(), None, found) == "text read with chi_sim+eng"
    # Only the non-Latin languages are tried, on the unread lines alone.
    tried = [lang for kind, name, lang in fake.calls if name == "page-crop"]
    assert tried == ["ara", "chi_sim"]
    assert found == ["chi_sim"]

    # The next page tries what the last one found first, and stops there.
    fake.calls = []
    ocr._ocr_image(_Image(), None, found)
    assert [lang for _, name, lang in fake.calls if name == "page-crop"] == ["chi_sim"]


def test_a_page_english_reads_well_is_read_once_in_english(tesseract):
    fake = tesseract(_Tesseract(chinese=False))
    assert ocr._ocr_image(_Image(), None) == "text read with eng"
    assert [kind for kind, _, _ in fake.calls] == ["data", "string"]


def test_script_detection_is_not_asked_about_a_page_english_finds_words_on(tesseract):
    """It names one script for a page, and took made-up chat pages in Chinese
    and English for Cyrillic, Fraktur and Japanese."""

    class NoOsd(_Tesseract):
        def image_to_osd(self, image, output_type=None):
            raise AssertionError("script detection was asked")

    tesseract(NoOsd(script="Cyrillic"))
    assert ocr._ocr_image(_Image(), None) == "text read with chi_sim+eng"


def test_a_page_english_finds_no_words_on_is_read_in_the_script_detected(tesseract):
    class Wordless(_Tesseract):
        def image_to_data(self, image, lang, output_type=None):
            self.calls.append(("data", image.name, lang))
            return _data([])

    fake = tesseract(Wordless(script="Arabic"))
    assert ocr._ocr_image(_Image(), None) == "text read with ara+eng"
    assert fake.calls[-1] == ("string", "page", "ara+eng")


def test_one_line_read_well_among_several_is_not_taken_for_a_language(tesseract):
    """A logo or a smudge can be read "well" in some script by accident."""

    class Page(_Tesseract):
        well = 1

        def image_to_data(self, image, lang, output_type=None):
            self.calls.append(("data", image.name, lang))
            if image.name.endswith("crop"):
                good = 92.0 if lang == "chi_sim" else 30.0
                return _data([(good, "会议 定于")] * self.well + [(20.0, "x y")] * 2)
            return _data([(95.0, "Meeting notes.")] + [(14.0, "SWEET PRS")] * 3)

    tesseract(Page())
    assert ocr._ocr_image(_Image(), None) == "text read with eng"
    Page.well = 2
    assert ocr._ocr_image(_Image(), None) == "text read with chi_sim+eng"


def test_a_page_with_no_second_script_is_not_read_twice(tesseract):
    fake = tesseract(_Tesseract(chinese=False))
    used, paragraphs = ocr.ocr_paragraphs(_Image(), None)
    assert used == "eng" and [text for text, _ in paragraphs] == [
        "Meeting notes, part one."
    ]
    assert fake.calls == [("data", "page", "eng")]


def test_unread_lines_are_cut_out_and_stacked_for_another_language():
    """Read together with the English between them, a few lines of Chinese
    come out as a low average and are not found."""
    pytest.importorskip("PIL")
    from PIL import Image

    page = Image.new("L", (400, 300), 255)
    page.paste(0, (50, 40, 250, 60))  # a line
    page.paste(0, (50, 200, 350, 220))  # another, further down
    strip = ocr._stacked(page, [(50, 40, 250, 60), (50, 200, 350, 220)])
    # Both lines with their margins, one under the other, and white between.
    assert strip.size == (300 + 2 * 12 + 2 * 30, 2 * (20 + 2 * 12) + 3 * 30)
    assert strip.getpixel((30 + 12 + 5, 30 + 12 + 5)) == 0
    assert strip.getpixel((30 + 12 + 5, 30 + 44 + 30 + 12 + 5)) == 0
    assert strip.getpixel((30 + 12 + 5, 30 + 44 + 15)) == 255


# -- Simplified or Traditional Chinese -----------------------------------------


def test_traditional_chinese_has_its_own_language_data():
    assert tesseract_lang("zt") == "chi_tra"


BOTH = ("eng", "chi_sim", "chi_tra", "osd")


def test_chinese_left_to_be_detected_is_read_with_simplified_data(tesseract):
    """Each kind of Chinese data reads the other's print; nothing measured
    tells the two apart reliably, so detection never picks Traditional."""
    fake = tesseract(_Tesseract(), installed=BOTH)
    assert ocr._ocr_image(_Image(), None) == "text read with chi_sim+eng"
    assert not any("chi_tra" in lang for _, _, lang in fake.calls)
    # Chosen under From, Traditional print is read with its own data.
    assert ocr._ocr_image(_Image(), "chi_tra") == "text read with chi_tra+eng"


def test_unread_lines_are_tried_in_one_language_for_each_script(tesseract):
    fake = tesseract(
        _Tesseract(), installed=("eng", "ara", "fas", "chi_sim", "chi_tra", "osd")
    )
    ocr._ocr_image(_Image(), None)
    tried = [lang for _, name, lang in fake.calls if name == "page-crop"]
    assert tried == ["ara", "chi_sim"]


def test_lines_are_not_tried_in_another_language_of_the_same_script(tesseract):
    """Arabic data read the page; Farsi data would read the same lines no better."""
    fake = tesseract(_Tesseract(), installed=("eng", "ara", "fas", "chi_sim", "osd"))
    page = fake.image_to_data(_Image(), "ara+eng")
    fake.calls = []
    assert ocr._second_script(fake, _Image(), "ara+eng", page, []) == "chi_sim"
    assert [lang for _, _, lang in fake.calls] == ["chi_sim"]


@pytest.mark.skipif(not ocr_available(), reason="Tesseract not installed")
def test_a_clean_page_is_still_read_after_it_is_made_grey():
    """Print is a sliver of a clean page's pixels: stretching the contrast
    with the ends clipped took it for an outlier, and nothing was read."""
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new("RGB", (2400, 1600), "white")
    font = ImageFont.load_default(size=48)
    ImageDraw.Draw(page).text(
        (200, 200), "Meeting notes for the section", "black", font
    )
    assert "Meeting notes" in ocr._ocr_image(page, "eng")
    grey = ocr._for_reading(page)
    assert grey.mode == "L" and grey.getextrema() == (0, 255)


def test_a_light_coloured_ground_is_made_white_and_a_dark_one_left_alone():
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from PIL import Image

    page = Image.new("L", (800, 600), 255)
    page.paste(195, (100, 100, 700, 220))  # a pale green bubble, in greys
    page.paste(0, (150, 150, 600, 158))  # print on it
    page.paste(110, (100, 350, 700, 470))  # a blue bubble
    page.paste(255, (150, 400, 600, 408))  # white print on it
    out = ocr._on_white(page)
    assert out.getpixel((400, 120)) == 255  # the pale ground is white now
    assert out.getpixel((400, 154)) == 0  # and its print as dark as it was
    assert out.getpixel((400, 370)) == 110  # the dark ground is as it was
    assert out.getpixel((400, 404)) == 255
    # A page that is white already comes back untouched.
    white = Image.new("L", (800, 600), 255)
    white.paste(0, (150, 150, 600, 158))
    assert ocr._on_white(white) is white


@pytest.mark.skipif(not ocr_available(), reason="Tesseract not installed")
def test_print_on_a_pale_green_bubble_is_read():
    """Tesseract splits a page into print and paper at one grey: on a mostly
    white page that fell between the white and the green, and every message
    in a green bubble was lost."""
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new("RGB", (2400, 1600), "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=48)
    draw.text((200, 150), "Extraction report, chat one", "black", font)
    draw.rectangle((900, 400, 2200, 560), fill="#95EC69")
    draw.text((950, 450), "Meet at the usual place at nine", "black", font)
    draw.rectangle((200, 700, 1500, 860), fill="white", outline="grey")
    draw.text((250, 750), "Bring the documents with you", "black", font)
    text = ocr._ocr_image(page, "eng")
    for line in ("Extraction report", "usual place at nine", "Bring the documents"):
        assert line in text, line


def test_paragraphs_read_with_little_confidence_can_be_left_out(tesseract):
    class Photo(_Tesseract):
        def image_to_data(self, image, lang, output_type=None):
            good = _data([(92.0, "会议 定于")])
            junk = _data([(20.0, "ae SS")])
            for key in good:
                good[key] += junk[key]
            good["par_num"][-2:] = [2, 2]
            return good

    tesseract(Photo(script="Han", chinese=False))
    _, everything = ocr.ocr_paragraphs(_Image(), "chi_sim")
    _, confident = ocr.ocr_paragraphs(_Image(), "chi_sim", min_confidence=45.0)
    assert [text for text, _ in everything] == ["会议定于", "ae SS"]
    assert [text for text, _ in confident] == ["会议定于"]


def test_print_of_either_kind_is_made_black_on_white():
    pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")

    screen = Image.new("L", (800, 600), 255)
    screen.paste(40, (100, 60, 500, 66))  # black print
    screen.paste(190, (100, 120, 500, 126))  # pale grey print beside it
    screen.paste(126, (60, 250, 740, 350))  # a green button, in greys
    screen.paste(255, (300, 296, 500, 302))  # white print on it
    screen.paste(30, (0, 450, 800, 600))  # a dark band
    screen.paste(230, (100, 520, 500, 526))  # light print on it
    out = ocr._print_on_white(screen)
    assert out.size == (800, 600) and out.mode == "L"
    # Every kind of print is black, the pale as black as the dark.
    for across, down in ((300, 63), (300, 123), (400, 299), (300, 523)):
        assert out.getpixel((across, down)) < 40, (across, down)
    # Every ground is white: the paper, the button and the dark band.
    for across, down in ((650, 63), (650, 200), (200, 300), (650, 300), (650, 523)):
        assert out.getpixel((across, down)) > 235, (across, down)
    # The edge of the button is not drawn: a frame round its print would
    # have it taken for a picture.
    assert out.getpixel((400, 250)) > 235 and out.getpixel((60, 300)) > 235
    # Not for a photograph, which is larger than any screen, nor for
    # anything that is not a picture.
    assert ocr._print_on_white(Image.new("L", (3000, 2000), 255)) is None
    assert ocr._print_on_white(_Image()) is None


def test_two_readings_of_a_picture_are_made_one():
    title = ("Confirm this sign in", (60, 120, 400, 160))
    pale = ("Messages will be copied", (60, 220, 520, 250))
    button = ("Continue now", (270, 446, 480, 486))
    # The fuller reading stands, and what only the other found is added
    # where it is in the picture.
    assert ocr._both_readings([title, button], [title, pale]) == [title, pale, button]
    # Where both read the same place, it is not said twice.
    worse = ("Confrm ths sign", (62, 121, 398, 161))
    assert ocr._both_readings([title, pale], [worse]) == [title, pale]
    assert ocr._both_readings([worse], [title, pale]) == [title, pale]
    assert ocr._both_readings([], [button]) == [button]
    assert ocr._both_readings([], []) == []


def test_a_picture_that_cannot_be_prepared_twice_is_read_once(tesseract):
    fake = tesseract(_Tesseract(script="Han", chinese=False))
    used, paragraphs = ocr.ocr_paragraphs(_Image(), "chi_sim", thorough=True)
    assert used == "chi_sim+eng" and len(fake.calls) == 1
    assert paragraphs


@pytest.mark.skipif(not ocr_available(), reason="Tesseract not installed")
def test_pale_print_and_print_on_a_button_are_read_from_a_screen():
    """One level of grey divides a picture into print and paper: pale print
    beside black print fell on the paper's side of it and was not read."""
    pytest.importorskip("numpy")
    from PIL import Image, ImageDraw, ImageFont

    screen = Image.new("RGB", (750, 1000), "white")
    draw = ImageDraw.Draw(screen)
    large = ImageFont.load_default(size=36)
    draw.text((60, 120), "Confirm this sign in", (30, 30, 30), large)
    draw.text(
        (60, 220),
        "Messages will be copied to the computer",
        (190, 190, 190),
        ImageFont.load_default(size=26),
    )
    draw.rounded_rectangle((60, 420, 690, 514), radius=10, fill=(7, 193, 96))
    draw.text((270, 446), "Continue now", "white", large)
    used, paragraphs = ocr.ocr_paragraphs(
        screen, "eng", min_confidence=45.0, thorough=True
    )
    assert used == "eng"
    assert [text for text, _ in paragraphs] == [
        "Confirm this sign in",
        "Messages will be copied to the computer",
        "Continue now",
    ]
