"""The text files of a folder of chats, put together as one web page."""

import datetime
import hashlib

import pytest

from whispers import chatfiles, webreport

CHINESE = "明天早上九点在车站见面，不要迟到。"
GERMAN = "Das Wetter soll am Samstag gut werden, wir treffen uns um acht."
# A made-up conversation as a text file, with what it says of itself first.
FIRST = (
    "Start Time: 3/4/2021 9:15:07 AM(UTC+0)\n"
    "Last Activity: 3/4/2021 9:18:40 AM(UTC+0)\n"
    "Participants: 20481375 山间明月清风, owner_01 Alex Morgan (owner)\n"
    "\n"
    "From: 20481375 山间明月清风\n"
    "Timestamp: 3/4/2021 9:15:07 AM(UTC+0)\n"
    "Body:\n"
    f"{CHINESE}\n"
    "\n"
    "-----------------------------\n"
    "From: owner_01 Alex Morgan\n"
    "Body:\n"
    "OK, see you there. <b>not markup</b> & more\n"
)
# One that starts with a message and says nothing of itself.
SECOND = f"From: hans_b Hans Brandt\n{GERMAN}\n\nFrom: karim.h Karim Haddad\nFine.\n"
WHEN = datetime.datetime(2021, 3, 5, 10, 30, tzinfo=datetime.timezone.utc)


def folder_of_chats(folder):
    folder.mkdir(parents=True)
    (folder / "chat-1.txt").write_text(FIRST, encoding="utf-8")
    (folder / "chat-2.txt").write_text(SECOND, encoding="utf-8")
    (folder / "chat-10.txt").write_text(
        "Participants: lena.f Lena Fischer\n\nBis morgen am Bahnhof.\n",
        encoding="utf-16",
    )
    # Not text files, and one whose characters cannot be known.
    (folder / "report.pdf").write_bytes(b"%PDF-1.4")
    (folder / "inside").mkdir()
    (folder / "inside" / "chat-99.txt").write_text("deeper", encoding="utf-8")
    (folder / "chat-3.txt").write_bytes("старая кодировка".encode("cp1251"))
    return folder


def test_the_text_files_of_a_folder_come_in_the_order_they_are_numbered(tmp_path):
    folder = folder_of_chats(tmp_path / "chats")
    # By number, not by letter: 2 before 10. Only text files, only this folder.
    assert [p.name for p in chatfiles.text_files(folder)] == [
        "chat-1.txt",
        "chat-2.txt",
        "chat-3.txt",
        "chat-10.txt",
    ]


def test_a_folder_of_chats_is_put_together_as_one_page(tmp_path):
    folder = folder_of_chats(tmp_path / "chats")
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    out = tmp_path / "chats translation" / "chats.html"
    together = chatfiles.combine(folder, out, produced=WHEN)
    assert together.page == out
    assert [p.name for p in together.files] == [
        "chat-1.txt",
        "chat-2.txt",
        "chat-10.txt",
    ]
    assert [name for name, _ in together.unread] == ["chat-3.txt"]
    assert "not saved as UTF-8" in together.unread[0][1]
    # The files themselves are as they were.
    assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == before
    text = out.read_text(encoding="utf-8-sig")
    assert "<h1>Chat text files: chats</h1>" in text
    assert '3 text file(s) of the folder "chats", put together' in text
    assert "on 2021-03-05 10:30 UTC" in text
    # Each file under a box that names it and gives what it hashes to.
    digest = hashlib.sha256(FIRST.encode("utf-8")).hexdigest()
    assert (
        f"<div><b>File:</b> chat-1.txt</div>\n"
        f"<div><b>File hash:</b> {digest} (SHA-256)</div>\n"
        "<div><b>Start Time:</b> 3/4/2021 9:15:07 AM(UTC+0)</div>"
    ) in text
    # What a file holds is text, whatever it looks like.
    assert "OK, see you there. &lt;b&gt;not markup&lt;/b&gt; &amp; more" in text
    assert '<div class="who">From: hans_b Hans Brandt</div>' in text
    assert text.count("<hr>") == 1
    # The one that could not be read is named where it would have been.
    assert text.index("chat-2.txt") < text.index("chat-3.txt is not in this page")
    assert text.index("chat-3.txt is not in this page") < text.index("chat-10.txt")


def test_the_page_reads_as_a_conversation_for_each_file(tmp_path):
    folder = folder_of_chats(tmp_path / "chats")
    out = tmp_path / "chats translation" / "chats.html"
    chatfiles.combine(folder, out)
    page = webreport.read(out)
    first, second, third = page.conversations
    assert first.value("File") == "chat-1.txt"
    assert first.value("Start Time") == "3/4/2021 9:15:07 AM(UTC+0)"
    assert first.members == ["20481375 山间明月清风, owner_01 Alex Morgan (owner)"]
    # A file that names nobody is a conversation all the same.
    assert second.value("File") == "chat-2.txt"
    assert second.members == ["not named in the file"]
    assert third.value("File") == "chat-10.txt"
    assert third.members == ["lena.f Lena Fischer"]
    # Every line of a file is a passage of the page, in the file's order.
    said = [line.text for line in page.lines]
    start = said.index("From: 20481375 山间明月清风")
    assert said[start : start + 7] == [
        "From: 20481375 山间明月清风",
        "Timestamp: 3/4/2021 9:15:07 AM(UTC+0)",
        "Body:",
        CHINESE,
        "From: owner_01 Alex Morgan",
        "Body:",
        "OK, see you there. <b>not markup</b> & more",
    ]
    # A line that says who is known for one, and is not translated.
    assert [line.text for line in page.lines if line.who] == [
        "From: 20481375 山间明月清风",
        "From: owner_01 Alex Morgan",
        "From: hans_b Hans Brandt",
        "From: karim.h Karim Haddad",
    ]


def test_the_translated_copy_lists_the_files_and_leads_to_each(tmp_path):
    from conftest import detect_test_languages

    class Fake:
        def __init__(self, code):
            self.code = code

        def translate(self, text):
            return f"<{self.code}: {text}>"

    folder = folder_of_chats(tmp_path / "chats")
    out = tmp_path / "chats translation" / "chats.html"
    chatfiles.combine(folder, out)
    page = webreport.read(out)
    done = webreport.translate(
        page,
        forced=None,
        installed={"zh", "de"},
        detect=detect_test_languages,
        translator_for=Fake,
    )
    assert CHINESE in [m.piece.original for m in done.marked]
    copy = out.with_name("chats.en.html")
    webreport.write(done, copy)
    text = copy.read_text(encoding="utf-8-sig")
    assert "<summary>Conversations (3)</summary>" in text
    # The list names the file each conversation is.
    assert "<th>File</th><th>Start Time</th>" in text
    assert "<td>chat-10.txt</td>" in text
    assert f"&lt;zh: {CHINESE}&gt;" in text
    assert 'id="whispers-c3"' in text


def test_a_folder_with_nothing_to_read_is_said_to_have_nothing(tmp_path):
    folder = tmp_path / "empty"
    folder.mkdir()
    (folder / "notes.pdf").write_bytes(b"%PDF-1.4")
    out = tmp_path / "empty translation" / "empty.html"
    with pytest.raises(ValueError, match='The folder "empty" has no text file'):
        chatfiles.combine(folder, out)
    assert not out.exists()
    # Nor one whose only text file cannot be read.
    (folder / "old.txt").write_bytes("старая".encode("cp1251"))
    with pytest.raises(ValueError, match="no text file"):
        chatfiles.combine(folder, out)
