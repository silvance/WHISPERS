"""Offline OCR for images and PDFs, feeding the translation workflow.

This lets an operator drop a photo of a document or a scanned PDF into the
Translate tab and get the foreign text out (which can then be reviewed and
translated to English). It mirrors the rest of the package: the heavy
dependencies (``pytesseract``/Tesseract, ``pypdfium2``, ``Pillow``) are imported
lazily so importing this module never requires them, and long jobs are
cancellable and report progress.

Text extraction has two layers:

* **Images** (`.png`, `.jpg`, ...) are read with Pillow and OCR'd with Tesseract.
* **PDFs** are opened with pypdfium2; each page's embedded text is used directly
  when present (digital PDFs), and pages with little/no text (scans) are
  rendered to an image and OCR'd. So both digital and scanned PDFs work.

Tesseract is used because of its strong coverage of the team's priority
languages, including right-to-left scripts (Arabic, Farsi, Hebrew) and
CJK/Cyrillic/Korean. The language data files (``tessdata``) and the Tesseract
binary are bundled into the offline build (see ``whispers.resources``); from
source it uses a system Tesseract on PATH.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional, Set, Tuple, Union

from .documents import clean, join_wrapped
from .resources import bundled_tessdata_dir, find_tesseract
from .transcription import CancelCallback, CancelledError, ProgressCallback

PathLike = Union[str, Path]

# Image containers we offer for OCR (anything Pillow + Tesseract can read).
IMAGE_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".bmp",
    ".gif",
    ".webp",
)
PDF_EXTENSIONS = (".pdf",)
OCR_EXTENSIONS = IMAGE_EXTENSIONS + PDF_EXTENSIONS

# Argos / ISO 639-1 source codes -> Tesseract language codes (639-2/3). Covers the
# bundled intel-leaning set plus a few common extras; unknown codes pass through
# (so a raw Tesseract code like "chi_tra" also works if given directly).
_TESSERACT_LANG = {
    "ar": "ara",
    "ru": "rus",
    "zh": "chi_sim",
    "zt": "chi_tra",
    "fa": "fas",
    "uk": "ukr",
    "he": "heb",
    "ko": "kor",
    "en": "eng",
    "es": "spa",
    "fr": "fra",
    "de": "deu",
    "it": "ita",
    "pt": "por",
    "nl": "nld",
    "pl": "pol",
    "tr": "tur",
    "ja": "jpn",
    "hi": "hin",
    "ur": "urd",
    "ps": "pus",
}

# Tesseract's script detection (OSD) names -> the language data that reads
# that script. It names one script for a page, and is wrong too often on a
# page that mixes two to be relied on (see _reading_lang): it is asked only
# about a page English finds no words on.
_OSD_SCRIPTS = {
    "Han": "chi_sim",
    "HanS": "chi_sim",
    "HanT": "chi_tra",
    "Japanese": "jpn",
    "Katakana": "jpn",
    "Hiragana": "jpn",
    "Hangul": "kor",
    "Korean": "kor",
    "Arabic": "ara",
    "Hebrew": "heb",
    "Cyrillic": "rus",
    "Devanagari": "hin",
    "Greek": "ell",
    "Latin": "eng",
}
# Other language data that reads the same script, tried in turn when the
# usual one is not in this copy.
#
# Chinese left to be detected is read with Simplified data, also when it is
# printed in Traditional characters: each of the two reads the other's print
# and writes it in its own characters (on a test page, Simplified data got
# about 5 characters in 80 of Traditional print wrong), and nothing measured
# here tells the two kinds of print apart reliably. For Traditional print,
# choosing Chinese (traditional) reads it with its own data.
_SAME_SCRIPT = {
    "ara": ("fas", "urd", "pus"),
    "rus": ("ukr",),
    "chi_sim": ("chi_tra",),
}

# Rendering DPI for scanned PDF pages handed to Tesseract. 300 is the usual sweet
# spot for OCR accuracy without ballooning memory.
_PDF_RENDER_DPI = 300

# A page yielding fewer than this many characters of embedded text is treated as a
# scan and rendered + OCR'd instead.
_MIN_EMBEDDED_CHARS = 16


def tesseract_lang(code: str) -> str:
    """Map an ISO 639-1 / Argos code to a Tesseract language code."""
    return _TESSERACT_LANG.get(code, code)


def is_image(path: PathLike) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def is_pdf(path: PathLike) -> bool:
    return Path(path).suffix.lower() in PDF_EXTENSIONS


def is_ocr_file(path: PathLike) -> bool:
    """True if ``path`` is an image or PDF we can extract text from."""
    return Path(path).suffix.lower() in OCR_EXTENSIONS


def ocr_available() -> bool:
    """True if OCR can run: a Tesseract binary plus the Python deps are present.

    Lets the GUI hide/disable OCR controls (and a lean build present cleanly) when
    the engine isn't bundled, without importing the heavy libraries just to check.
    """
    if find_tesseract() is None:
        return False
    try:
        import importlib.util

        return (
            importlib.util.find_spec("pytesseract") is not None
            and importlib.util.find_spec("PIL") is not None
        )
    except ModuleNotFoundError:
        return False


def _configure_pytesseract():
    """Return the pytesseract module wired up to the bundled/Tesseract binary."""
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError(
            "pytesseract is not installed. Install the OCR extra with:  "
            "pip install 'whispers[ocr]'"
        ) from exc
    binary = find_tesseract()
    if binary is None:
        raise RuntimeError(
            "Tesseract OCR was not found (neither bundled in whispers_assets nor on "
            "PATH). Use a build that bundles it, or install Tesseract."
        )
    pytesseract.pytesseract.tesseract_cmd = str(binary)
    return pytesseract


def _ensure_tessdata_prefix() -> None:
    """Point Tesseract at the bundled tessdata via ``TESSDATA_PREFIX``.

    Passing ``--tessdata-dir`` through pytesseract's ``config`` string is
    unreliable: the value is not shell-parsed, so quotes/spaces end up embedded in
    the path (Tesseract then fails with ``Error opening data file "...tessdata"/
    eng.traineddata``). The env var is the robust mechanism and is exactly what
    Tesseract 4/5 expect - set to the ``tessdata`` directory itself.
    """
    data = bundled_tessdata_dir()
    if data is not None:
        os.environ["TESSDATA_PREFIX"] = str(data)


_installed_tessdata: Optional[Set[str]] = None


def installed_ocr_languages() -> Set[str]:
    """The Tesseract language data this copy has (cached; empty if unknown)."""
    global _installed_tessdata
    if _installed_tessdata is None:
        found: Set[str] = set()
        data = bundled_tessdata_dir()
        if data is not None:
            found = {p.stem for p in Path(data).glob("*.traineddata")}
        else:
            try:
                found = set(_configure_pytesseract().get_languages(config=""))
            except Exception:  # noqa: BLE001 - unknown: let Tesseract decide
                found = set()
        _installed_tessdata = found
    return _installed_tessdata


def _with_english(lang: str) -> str:
    """``lang`` plus English, for pages that mix the two (and many do)."""
    installed = installed_ocr_languages()
    if "eng" in lang.split("+") or (installed and "eng" not in installed):
        return lang
    return f"{lang}+eng"


def _detected_lang(image) -> str:
    """The language data for the script Tesseract sees on ``image``.

    English when the script cannot be told (too little text) or this copy has
    nothing that reads it.
    """
    pytesseract = _configure_pytesseract()
    _ensure_tessdata_prefix()
    try:
        osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT)
    except Exception:  # noqa: BLE001 - too little text to judge, or no osd data
        return "eng"
    wanted = _OSD_SCRIPTS.get(str(osd.get("script", "")), "eng")
    installed = installed_ocr_languages()
    for lang in (wanted, *_SAME_SCRIPT.get(wanted, ())):
        if not installed or lang in installed:
            return lang
    return "eng"


# A line Tesseract read with less average confidence than this (0-100) was
# probably in a script the language data in use cannot read: English OCR
# turns two lines of Chinese into "SWEET PRS LFARER SUES" at about 14.
_UNREAD_CONFIDENCE = 50
# Another language's data has to read those lines at least this well to be
# taken for their language.
_READ_CONFIDENCE = 60
# How many of the unread lines are put to the other languages (the ones read
# worst, which are the likeliest to be in another script), and how many of
# them a language has to read well: one line read well can be an accident.
_UNREAD_SAMPLE = 8
_READ_LINES = 2
# A box smaller than this (pixels) is a speck or a rule, not a line of text.
_MIN_LINE = (40, 12)


def _lines(data: dict) -> List[Tuple[float, Tuple[int, int, int, int]]]:
    """Each line Tesseract found: its mean word confidence and its box."""
    lines: dict = {}
    for i, word in enumerate(data["text"]):
        if not str(word).strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        box = (
            data["left"][i],
            data["top"][i],
            data["left"][i] + data["width"][i],
            data["top"][i] + data["height"][i],
        )
        lines.setdefault(key, []).append((float(data["conf"][i]), box))
    out = []
    for words in lines.values():
        confidence = sum(c for c, _ in words) / len(words)
        boxes = [b for _, b in words]
        out.append(
            (
                confidence,
                (
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ),
            )
        )
    return out


# Language data for scripts other than Latin: the only ones worth trying on
# lines English could not read (a poor scan of English is not read better
# as French).
_OTHER_SCRIPTS = (set(_OSD_SCRIPTS.values()) - {"eng"}) | {
    lang for langs in _SAME_SCRIPT.values() for lang in langs
}


def _stacked(image, boxes: List[Tuple[int, int, int, int]]):
    """The lines at ``boxes`` cut out of ``image`` and set one under another.

    The lines a page's language could not read are scattered among the ones
    it could. Cut out and stacked, they can be put to another language on
    their own: read together with what lies between them, a few lines of
    Chinese among poorly scanned English come out as a low average, and the
    Chinese is not found. Anything that is not a Pillow image is cut once,
    around all of them.
    """
    margin, gap = 12, 30
    try:
        from PIL import Image
    except ImportError:
        Image = None  # type: ignore[assignment]
    if Image is None or not isinstance(image, Image.Image):
        return image.crop(
            (
                max(0, min(b[0] for b in boxes) - margin),
                max(0, min(b[1] for b in boxes) - margin),
                max(b[2] for b in boxes) + margin,
                max(b[3] for b in boxes) + margin,
            )
        )
    cuts = [
        image.crop(
            (
                max(0, left - margin),
                max(0, top - margin),
                min(image.width, right + margin),
                min(image.height, bottom + margin),
            )
        )
        for left, top, right, bottom in boxes
    ]
    white = 255 if image.mode in ("L", "P") else "white"
    strip = Image.new(
        image.mode,
        (
            max(cut.width for cut in cuts) + 2 * gap,
            sum(cut.height for cut in cuts) + gap * (len(cuts) + 1),
        ),
        white,
    )
    top = gap
    for cut in cuts:
        strip.paste(cut, (gap, top))
        top += cut.height + gap
    return strip


def _second_script(
    pytesseract, image, lang: str, data: dict, found: List[str]
) -> Optional[str]:
    """The language of the lines ``lang`` could not read on a page.

    ``data`` is the page as ``lang`` read it. The lines it read with low
    confidence are the ones likely to be in another script: the worst of
    them are cut out (see :func:`_stacked`) and put to this copy's other
    non-Latin languages, the ones in ``found`` (earlier pages of the
    document) first. A language is taken when it reads enough of those lines
    well, and where several do, the one that reads most of them.
    """
    using = set(lang.split("+"))
    candidates = sorted((installed_ocr_languages() & _OTHER_SCRIPTS) - using)
    # One language for each script: Farsi data reads the lines Arabic data
    # reads, and no better, so the first of them this copy has stands for
    # the script, and none is tried where one is already in use.
    for first, others in _SAME_SCRIPT.items():
        group = [name for name in (first, *others) if name in candidates]
        keep = [] if using & {first, *others} else group[:1]
        candidates = [name for name in candidates if name not in group or name in keep]
    if not candidates:
        return None
    unread = sorted(
        (
            (confidence, box)
            for confidence, box in _lines(data)
            if confidence < _UNREAD_CONFIDENCE
            and box[2] - box[0] >= _MIN_LINE[0]
            and box[3] - box[1] >= _MIN_LINE[1]
        ),
        key=lambda line: line[0],
    )[:_UNREAD_SAMPLE]
    if not unread:
        return None
    strip = _stacked(image, [box for _, box in unread])
    need = min(_READ_LINES, len(unread))

    def read(candidate: str) -> Tuple[int, float]:
        """How many of the lines ``candidate`` reads well, and how well."""
        seen = pytesseract.image_to_data(
            strip, lang=candidate, output_type=pytesseract.Output.DICT
        )
        well = [c for c, _ in _lines(seen) if c > _READ_CONFIDENCE]
        return len(well), sum(well)

    for candidate in found:
        if candidate in candidates and read(candidate)[0] >= need:
            return candidate
    best, best_score = None, (need - 1, 0.0)
    for candidate in candidates:
        if candidate in found:
            continue
        score = read(candidate)
        if score[0] >= need and score > best_score:
            best, best_score = candidate, score
    if best is not None:
        found.append(best)
    return best


def _reading_lang(
    pytesseract, image, lang: Optional[str], found: List[str]
) -> Tuple[str, Optional[dict]]:
    """The Tesseract language string to read ``image`` with.

    ``lang`` None means the language was not chosen. The page is read in
    English first, which every export and report has some of, and the lines
    English could not read are put to the other scripts (see
    :func:`_second_script`, which keeps what it finds in ``found`` for the
    next page). Tesseract's own script detection is not used for this: it
    names one script for a page, and took made-up chat pages in Chinese and
    English for Cyrillic, Fraktur and Japanese. It is asked only about a
    page English finds no words on at all.

    Also returns the page as already read with that string, where reading
    it was part of finding out, so that it is not read a second time.
    """
    if lang is not None:
        return _with_english(lang), None
    installed = installed_ocr_languages()
    first = "eng" if not installed or "eng" in installed else _detected_lang(image)
    data = pytesseract.image_to_data(
        image, lang=first, output_type=pytesseract.Output.DICT
    )
    if first == "eng" and not _lines(data):
        first = _with_english(_detected_lang(image))
        if first == "eng":
            return first, data
        return first, None
    other = _second_script(pytesseract, image, first, data, found)
    if other is None:
        return first, data
    return f"{other}+{first}", None


# The ground under the print is worked out on a copy of the page this many
# times smaller, where it takes a fraction of a second.
_GROUND_REDUCE = 4
# On that copy: print narrower than this many pixels is taken out to leave
# the ground, and the ground at a point is the commonest grey in a window
# this wide.
_GROUND_PRINT = 11
_GROUND_WINDOW = 9
# A ground at least this light (0-255) is lifted to white. A darker one is
# left as it is: white print on a blue bubble is read as it stands, and
# lifting its ground would wipe it out.
_LIGHT_GROUND = 160


def _on_white(grey):
    """``grey`` (a Pillow image in greys) with its light grounds made white.

    Tesseract divides a page into print and paper at one level of grey. On
    a white page with pale green chat bubbles and not much print, that level
    falls between the white and the green: each bubble goes solid black and
    its text with it. On made-up WeChat pages that lost every message in a
    green bubble, which is the phone owner's side of the conversation.

    Each point is divided by the ground under it (the page with its print
    taken out), so a bubble at three-quarters white becomes white and print
    on it keeps its darkness in proportion. White paper is divided by white
    and does not change.
    """
    try:
        import numpy as np
        from PIL import Image, ImageFilter
    except ImportError:
        return grey
    width, height = grey.size
    if min(width, height) < _GROUND_REDUCE * _GROUND_PRINT:
        return grey
    small = grey.resize(
        (width // _GROUND_REDUCE, height // _GROUND_REDUCE), Image.Resampling.BOX
    )
    without_print = small.filter(ImageFilter.MaxFilter(_GROUND_PRINT)).filter(
        ImageFilter.MinFilter(_GROUND_PRINT)
    )
    ground = np.asarray(small.filter(ImageFilter.MedianFilter(_GROUND_WINDOW)))
    paper = np.where(
        ground >= _LIGHT_GROUND,
        np.maximum(np.asarray(without_print), _LIGHT_GROUND),
        255,
    ).astype(np.uint8)
    if int(paper.min()) == 255:
        return grey
    full = Image.fromarray(paper).resize((width, height), Image.Resampling.BILINEAR)
    lifted = (
        np.asarray(grey, dtype=np.uint16) * 255 // np.asarray(full, dtype=np.uint16)
    )
    return Image.fromarray(np.minimum(lifted, 255).astype(np.uint8))


def _for_reading(image):
    """``image`` in greys, its light grounds white and its contrast stretched.

    This is what is given to Tesseract. Given the colours, it loses text on
    a coloured ground: of a chat screenshot it read the white bubbles and
    none of the green ones. Greys alone are not enough where the page is
    mostly white (see :func:`_on_white`). The stretch is the plain one,
    darkest to black and lightest to white: clipping the ends of the range
    (a cutoff) takes the print itself for an outlier on a clean page, and
    nothing is read. Anything that is not a Pillow image is read as it is.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return image
    if not isinstance(image, Image.Image):
        return image
    return ImageOps.autocontrast(_on_white(ImageOps.grayscale(image)))


# Print is told from its ground within a square this many pixels wide: wider
# than a stroke of the print on a screen, so a stroke never fills it.
_PRINT_WINDOW = 15
# A picture a telephone takes of its own screen is no larger than this many
# pixels in all. A larger one is a photograph, and is read the one way.
_SCREEN_PIXELS = 4_500_000
# Print that differs from its ground by less than this (0-255) is not made
# any darker than it is: below it lies the grain of a picture.
_FAINTEST_PRINT = 40


def _print_on_white(image):
    """``image`` with its print black on white, whatever it is printed on.

    A picture of a screen has print that the usual preparation loses: pale
    grey print on white beside black print, and white print on a coloured
    button. Tesseract divides the picture into print and paper at one level
    of grey, the pale print falls on the paper's side of it, and the button
    goes solid with its print inside.

    Here each point is compared with its own surroundings instead. The
    ground at a point is what is left when everything narrower than
    ``_PRINT_WINDOW`` is taken out: once with the dark taken out (print on a
    light ground) and once with the light taken out (print on a dark one).
    Whichever of the two the surroundings are nearer to is the ground there,
    and how far the point is from it is how much it is print. That is then
    scaled by the strongest print nearby, so pale print comes out as black
    as any.

    Returns None where it cannot be done: no numpy, not a Pillow image, or a
    picture too large to be of a screen.
    """
    try:
        import numpy as np
        from numpy.lib.stride_tricks import sliding_window_view
        from PIL import Image, ImageFilter, ImageOps
    except ImportError:
        return None
    if not isinstance(image, Image.Image):
        return None
    width, height = image.size
    reduce = _GROUND_REDUCE
    wide, high = width // reduce * reduce, height // reduce * reduce
    if min(wide, high) < reduce * _GROUND_PRINT or width * height > _SCREEN_PIXELS:
        return None
    grey = ImageOps.grayscale(image).crop((0, 0, wide, high))

    def spread(values, pick):
        """The lightest (or darkest) value within the window of each point."""
        margin = _PRINT_WINDOW // 2
        for axis in (0, 1):
            edges = [(margin, margin) if at == axis else (0, 0) for at in (0, 1)]
            windows = sliding_window_view(
                np.pad(values, edges, mode="edge"), _PRINT_WINDOW, axis=axis
            )
            values = pick(windows, axis=-1)
        return values

    points = np.asarray(grey)
    light_ground = spread(spread(points, np.max), np.min).astype(np.int16)
    dark_ground = spread(spread(points, np.min), np.max).astype(np.int16)
    small = grey.resize((wide // reduce, high // reduce), Image.Resampling.BOX)
    around = np.asarray(
        small.filter(ImageFilter.MedianFilter(_GROUND_WINDOW)).resize(
            (wide, high), Image.Resampling.BILINEAR
        ),
        dtype=np.int16,
    )
    level = points.astype(np.int16)
    on_dark = (light_ground - around) > (around - dark_ground)
    mark = np.where(on_dark, level - dark_ground, light_ground - level)
    mark = mark.clip(0, 255).astype(np.uint8)
    strongest = mark.reshape(high // reduce, reduce, wide // reduce, reduce).max(
        axis=(1, 3)
    )
    nearby = (
        Image.fromarray(strongest)
        .filter(ImageFilter.MaxFilter(_PRINT_WINDOW))
        .filter(ImageFilter.BoxBlur(reduce))
        .resize((wide, high), Image.Resampling.BILINEAR)
    )
    scale = np.maximum(np.asarray(nearby, dtype=np.float32), _FAINTEST_PRINT)
    black = np.clip(mark.astype(np.float32) * 255.0 / scale, 0, 255)
    return Image.fromarray(255 - black.astype(np.uint8))


def _ocr_image(image, lang: Optional[str], found: Optional[List[str]] = None) -> str:
    """OCR a Pillow image with Tesseract and return stripped text."""
    pytesseract = _configure_pytesseract()
    _ensure_tessdata_prefix()
    image = _for_reading(image)
    chosen, _ = _reading_lang(pytesseract, image, lang, [] if found is None else found)
    return pytesseract.image_to_string(image, lang=chosen).strip()


# A paragraph Tesseract found: its text, and its box in pixels (left, top,
# right, bottom).
OcrParagraph = Tuple[str, Tuple[int, int, int, int]]


def _overlap(one: Tuple[int, int, int, int], other: Tuple[int, int, int, int]) -> float:
    """How much of the smaller of two boxes lies inside the other, 0 to 1."""
    across = min(one[2], other[2]) - max(one[0], other[0])
    down = min(one[3], other[3]) - max(one[1], other[1])
    if across <= 0 or down <= 0:
        return 0.0
    smaller = min(
        (one[2] - one[0]) * (one[3] - one[1]),
        (other[2] - other[0]) * (other[3] - other[1]),
    )
    return across * down / smaller if smaller > 0 else 0.0


def _both_readings(
    one: List[OcrParagraph], other: List[OcrParagraph]
) -> List[OcrParagraph]:
    """Two readings of one picture as one: the fuller, and what only the
    other found.

    A paragraph of the lesser reading is added where it lies apart from
    every paragraph of the fuller. Where the two read the same place, the
    fuller reading's words stand.
    """

    def size(reading: List[OcrParagraph]) -> int:
        return sum(len(text) for text, _ in reading)

    main, rest = (one, other) if size(one) >= size(other) else (other, one)
    added = [
        paragraph
        for paragraph in rest
        if all(_overlap(paragraph[1], box) < 0.2 for _, box in main)
    ]
    if not added:
        return main
    return sorted(
        main + added, key=lambda paragraph: (paragraph[1][1], paragraph[1][0])
    )


def ocr_paragraphs(
    image,
    lang: Optional[str],
    found: Optional[List[str]] = None,
    *,
    min_confidence: float = 0.0,
    thorough: bool = False,
) -> Tuple[str, List[OcrParagraph]]:
    """The paragraphs on a scanned page and where they are, for marking them.

    Returns the Tesseract language string used and the paragraphs in the
    order Tesseract read them. Words of Chinese and Japanese are joined
    without spaces. A paragraph read with less average confidence than
    ``min_confidence`` (0-100) is left out: what OCR makes of a photograph of
    something other than text.

    With ``thorough`` the picture is read twice, prepared in two ways, and
    the two readings are made one (see :func:`_print_on_white` and
    :func:`_both_readings`). It is for a picture of a screen, and takes
    about twice as long.
    """

    pytesseract = _configure_pytesseract()
    _ensure_tessdata_prefix()
    scripts = [] if found is None else found
    chosen, paragraphs = _read_paragraphs(
        pytesseract, _for_reading(image), lang, scripts, min_confidence
    )
    again = _print_on_white(image) if thorough else None
    if again is None:
        return chosen, paragraphs
    also, more = _read_paragraphs(pytesseract, again, lang, scripts, min_confidence)
    used = chosen.split("+")
    used += [code for code in also.split("+") if code not in used]
    return "+".join(used), _both_readings(paragraphs, more)


def _read_paragraphs(
    pytesseract, image, lang: Optional[str], found: List[str], min_confidence: float
) -> Tuple[str, List[OcrParagraph]]:
    """One reading of ``image`` as it is: the language string, the paragraphs."""
    chosen, data = _reading_lang(pytesseract, image, lang, found)
    if data is None:
        data = pytesseract.image_to_data(
            image, lang=chosen, output_type=pytesseract.Output.DICT
        )
    paragraphs: dict = {}
    for i, word in enumerate(data["text"]):
        word = clean(str(word)).strip()
        if not word:
            continue
        key = (data["block_num"][i], data["par_num"][i])
        box = (
            data["left"][i],
            data["top"][i],
            data["left"][i] + data["width"][i],
            data["top"][i] + data["height"][i],
        )
        paragraphs.setdefault(key, []).append((float(data["conf"][i]), word, box))
    out: List[OcrParagraph] = []
    for words in paragraphs.values():
        if sum(c for c, _, _ in words) / len(words) < min_confidence:
            continue
        text = ""
        for _, word, _ in words:
            text = join_wrapped(text, word) if text else word
        boxes = [box for _, _, box in words]
        out.append(
            (
                text,
                (
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ),
            )
        )
    return chosen, out


def _extract_image_file(path: Path, lang: Optional[str]) -> str:
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is not installed. Install the OCR extra with:  "
            "pip install 'whispers[ocr]'"
        ) from exc
    with Image.open(path) as image:
        return _ocr_image(image, lang)


def _extract_pdf_pages(
    path: Path,
    lang: Optional[str],
    progress: Optional[ProgressCallback],
    cancelled: Optional[CancelCallback],
) -> List[str]:
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise RuntimeError(
            "pypdfium2 is not installed. Install the OCR extra with:  "
            "pip install 'whispers[ocr]'"
        ) from exc

    pdf = pdfium.PdfDocument(str(path))
    found: List[str] = []
    try:
        pages: list[str] = []
        total = len(pdf)
        for index in range(total):
            if cancelled is not None and cancelled():
                raise CancelledError("OCR cancelled.")
            page = pdf[index]
            # Use embedded text when the page has it (digital PDF); otherwise the
            # page is a scan, so render it and OCR the image.
            textpage = page.get_textpage()
            text = textpage.get_text_range().strip()
            if len(text) < _MIN_EMBEDDED_CHARS:
                if progress is not None:
                    progress(f"OCR page {index + 1}/{total} (scanned)…")
                bitmap = page.render(scale=_PDF_RENDER_DPI / 72)
                image = bitmap.to_pil()
                try:
                    text = _ocr_image(image, lang, found)
                finally:
                    image.close()
            elif progress is not None:
                progress(f"Read page {index + 1}/{total} (text)…")
            pages.append(text)
        return pages
    finally:
        pdf.close()


def extract_pages(
    path: PathLike,
    *,
    lang: Optional[str] = "eng",
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> List[str]:
    """Extract the text of each page of a PDF (an image is one page).

    Parameters
    ----------
    path
        An image or PDF file (see ``OCR_EXTENSIONS``).
    lang
        A Tesseract language code (e.g. ``"ara"``) for pages that have to be
        read as images; English is read alongside it. None detects the script
        of each scanned page first. Use :func:`tesseract_lang` to map an ISO
        639-1 / Argos code (``"ar"``) to a Tesseract one.
    progress, cancelled
        Optional status callback and cooperative-cancel predicate.

    Characters that could not be saved in a Word document are taken out.
    """
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"Input file does not exist: {src}")
    if is_pdf(src):
        pages = _extract_pdf_pages(src, lang, progress, cancelled)
    elif is_image(src):
        if progress is not None:
            progress(f"OCR {src.name}…")
        pages = [_extract_image_file(src, lang)]
    else:
        raise ValueError(f"Not an OCR-able image or PDF: {src.name}")
    return [clean(page).strip() for page in pages]


def extract_text(
    path: PathLike,
    *,
    lang: Optional[str] = "eng",
    progress: Optional[ProgressCallback] = None,
    cancelled: Optional[CancelCallback] = None,
) -> str:
    """Extract text from an image or PDF, pages separated by a blank line.

    See :func:`extract_pages`.
    """
    pages = extract_pages(path, lang=lang, progress=progress, cancelled=cancelled)
    return "\n\n".join(pages).strip()
