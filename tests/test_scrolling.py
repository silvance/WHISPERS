"""A page moves with the mouse wheel wherever the pointer is on it.

Builds a real page, so it needs a display; skipped without one.
"""

import os
import time

import pytest

tk = pytest.importorskip("tkinter")

pytestmark = pytest.mark.skipif(
    os.name != "nt" and not os.environ.get("DISPLAY"),
    reason="needs a display",
)


@pytest.fixture
def page():
    """A page taller than its window: labels, a list to choose from, and two
    text boxes, one with nothing more to show and one with a great deal."""
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText

    from whispers.gui.theme import init_theme
    from whispers.gui.widgets import bind_wheel, scrollable_body

    root = tk.Tk()
    root.geometry("600x400+0+0")
    init_theme(root)
    try:
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)
        canvas, inner = scrollable_body(frame)
        label = ttk.Label(inner, text="At the top")
        label.pack(anchor="w")
        choice = ttk.Combobox(inner, values=["one", "two", "three"], state="readonly")
        choice.current(1)
        choice.pack(anchor="w")
        # As the pages have them: a text box in a frame with its own bar.
        short = ScrolledText(inner, height=5)
        short.insert("end", "two lines\nand no more")
        short.pack(fill="x")
        long = ScrolledText(inner, height=5)
        long.insert("end", "\n".join(f"line {n}" for n in range(200)))
        long.pack(fill="x")
        for n in range(60):
            ttk.Label(inner, text=f"Further down {n}").pack(anchor="w")
        bind_wheel(canvas, inner)
        _settle(root)
        yield root, canvas, label, choice, short, long
    finally:
        root.destroy()


def _settle(root, seconds=0.4):
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        time.sleep(0.02)


def _top(canvas):
    return round(canvas.canvasy(0))


def test_a_notch_of_the_wheel_moves_the_page_the_same_distance_each_time(page):
    root, canvas, label, *_ = page
    assert _top(canvas) == 0
    label.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 100
    label.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 200
    label.event_generate("<MouseWheel>", delta=120)
    assert _top(canvas) == 100
    # Where the wheel comes as two buttons, one press is one notch.
    label.event_generate("<Button-5>")
    assert _top(canvas) == 200
    label.event_generate("<Button-4>")
    label.event_generate("<Button-4>")
    assert _top(canvas) == 0
    # And at the top it stays at the top.
    label.event_generate("<MouseWheel>", delta=120)
    assert _top(canvas) == 0


def test_a_trackpad_moves_the_page_as_far_as_it_reports(page):
    root, canvas, label, *_ = page
    # Thirty small movements that come to one notch, not thirty notches.
    for _ in range(30):
        label.event_generate("<MouseWheel>", delta=-4)
    assert _top(canvas) == 100
    # Movements too small to move a pixel on their own still add up.
    for _ in range(120):
        label.event_generate("<MouseWheel>", delta=-1)
    assert _top(canvas) == 200
    # Turning back does not first pay off what was left over going down.
    label.event_generate("<MouseWheel>", delta=-1)
    label.event_generate("<MouseWheel>", delta=6)
    assert _top(canvas) == 195


def test_a_text_box_with_no_more_to_show_lets_the_page_move(page):
    root, canvas, _, _, short, long = page
    short.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 100
    short.event_generate("<MouseWheel>", delta=120)
    assert _top(canvas) == 0
    # One with more to show moves itself first, and the page stays.
    assert long.yview()[0] == 0.0
    long.event_generate("<MouseWheel>", delta=-120)
    _settle(root, 0.1)
    assert _top(canvas) == 0 and long.yview()[0] > 0.0
    # At its end it hands the wheel on.
    long.yview_moveto(1.0)
    _settle(root, 0.1)
    long.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 100
    # And at its start, going up.
    long.yview_moveto(0.0)
    _settle(root, 0.1)
    long.event_generate("<MouseWheel>", delta=120)
    assert _top(canvas) == 0


def test_the_wheel_over_a_list_to_choose_from_moves_the_page_and_not_the_choice(page):
    root, canvas, _, choice, *_ = page
    assert choice.get() == "two"
    for _ in range(3):
        choice.event_generate("<MouseWheel>", delta=-120)
    _settle(root, 0.1)
    assert choice.get() == "two"
    assert _top(canvas) == 300


def test_what_is_added_to_a_page_later_scrolls_it_too(page):
    from tkinter import ttk

    root, canvas, label, *_ = page
    late = ttk.Label(label.master, text="Added afterwards")
    late.pack(anchor="w")
    _settle(root, 0.5)
    late.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 100
    # Bound once: a second look at the page does not make the wheel faster.
    _settle(root, 0.5)
    late.event_generate("<MouseWheel>", delta=-120)
    assert _top(canvas) == 200
