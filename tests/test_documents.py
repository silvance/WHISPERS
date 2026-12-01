"""Documents: cleaning extracted text, page furniture, emails, paragraphs, routing."""

from whispers.documents import (
    char_script,
    choose_language,
    clean,
    dominant_script,
    field_label,
    names_who,
    parse,
    remove_page_furniture,
)

INSTALLED = {"zh", "ar", "fa", "ru"}


def _never(text):
    raise AssertionError(f"detector consulted for {text!r}")


# -- clean ---------------------------------------------------------------------


def test_clean_takes_out_what_word_cannot_save():
    text = "a\r\nb\rc\x0cd\x0be\x00f\x07g￾h"
    assert clean(text) == "a\nb\nc\n\nd\nef" + "gh"


def test_clean_mends_a_lone_surrogate_and_a_word_broken_at_a_line_end():
    assert clean("bro­\nken \ud800x") == "broken �x"
    assert clean("con\x02 \ntinued") == "continued"


# -- page furniture ------------------------------------------------------------


BANNER = "CUI // Exported from A365 eDiscovery - Case 2025-0117"
BODIES = [
    "The convoy left at dawn.\nIt reached the river by noon.",
    "Radio traffic was light.\nTwo calls were logged.",
    "The meeting was moved.\nNo reason was given.",
    "Supplies arrived late.\nThe count was short by two crates.",
]


def test_running_headers_and_page_numbers_are_taken_out_and_reported():
    pages = [f"{BANNER}\n{body}\nPage {n} of 4" for n, body in enumerate(BODIES, 1)]
    out, removed = remove_page_furniture(pages)
    assert out == BODIES
    assert len(removed) == 8
    assert "Page 3 of 4" in removed


def test_text_repeated_only_inside_pages_is_kept():
    pages = [
        f"Top {n}\nTop line two\nThe same sentence.\nBottom one\nBottom {n}"
        for n in range(4)
    ]
    out, removed = remove_page_furniture(pages)
    assert out[0] == "The same sentence."
    assert len(removed) == 16


def test_a_long_line_that_differs_only_in_a_number_is_not_a_footer():
    line = "The convoy left the base at {} hours and arrived at the checkpoint on time today"
    pages = [f"Intro {n}.\n{line.format(n)}\nEnd." for n in range(1, 5)]
    out, removed = remove_page_furniture(pages)
    assert removed == ["Intro 1.", "End.", "Intro 2.", "End.", "Intro 3.", "End."] + [
        "Intro 4.",
        "End.",
    ]
    assert out[3] == line.format(4)


def test_email_header_lines_are_never_furniture():
    # A thread from one sender repeats the same From line at the top of
    # every page.
    pages = [
        f"From: Ali <a@example.com>\nSubject: Plan\nNote {n}, which says more than a footer would."
        for n in range(4)
    ]
    out, removed = remove_page_furniture(pages)
    assert removed == []
    assert out == pages


def test_too_few_pages_have_nothing_but_page_numbers_taken_out():
    out, removed = remove_page_furniture(["Banner\ntext 1\n1", "Banner\ntext 2\n2"])
    assert removed == ["1", "2"]
    assert out[0] == "Banner\ntext 1"


# -- header fields ---------------------------------------------------------------


def test_header_fields_in_english_and_arabic():
    assert field_label("Subject: Meeting") == "Subject"
    assert field_label("  sent: Tuesday") == "Sent"
    assert field_label("الموضوع: الاجتماع") == "Subject"
    assert field_label("إلى: علي") == "To"
    assert field_label("Subjects to discuss") is None


def test_an_arabic_subject_extracted_with_its_label_at_the_end():
    # A mostly right-to-left line comes out of the PDF reversed.
    assert field_label("جدول الاجتماع :Subject") == "Subject"
    # English text that happens to end in a label word is not a field.
    assert field_label("Please see the note :subject") is None


# -- scripts ---------------------------------------------------------------------


def test_scripts():
    assert char_script("中") == "han"
    assert char_script("ع") == "arabic"
    assert char_script("é") == "latin"
    assert char_script("5") is None
    # Six Chinese characters outweigh a dozen English letters.
    assert dominant_script("Report 会议定于下周三 attached") == "han"
    assert dominant_script("こんにちは世界") == "kana"
    assert dominant_script("123 !!") is None


# -- parse -----------------------------------------------------------------------

_WIDE = "x" * 60


def test_wrapped_lines_are_joined_into_paragraphs():
    text = (
        "The liaison officer prepared these notes after the meeting and they\n"
        "were reviewed the same day by the section.\n"
        "Short line.\n"
        "\n"
        "会议定于下周三上午九点在第二会议室举行请各部门负责人准时出席如有\n"
        "变动将另行通知。\n"
        "End of excerpt; English commentary continues here."
    )
    (section,) = parse(text)
    assert section.paragraphs == [
        "The liaison officer prepared these notes after the meeting and they "
        "were reviewed the same day by the section.",
        "Short line.",
        "会议定于下周三上午九点在第二会议室举行请各部门负责人准时出席如有变动将另行通知。",
        "End of excerpt; English commentary continues here.",
    ]


def test_a_change_of_script_or_a_bullet_starts_a_new_paragraph():
    text = (
        "English commentary that runs nearly the whole width of the page here\n"
        "会议定于下周三上午九点在第二会议室举行请各部门负责人准时出席\n"
        "- a bullet that follows it and is not part of the paragraph above it\n"
        "- another bullet"
    )
    (section,) = parse(text)
    assert len(section.paragraphs) == 4


def test_emails_are_split_on_their_header_blocks():
    text = (
        "Mailbox export\n"
        "From: Ali <a@example.com>\n"
        "Sent: Tuesday, March 4, 2025 9:12 AM\n"
        "To: Smith, John <john.smith@example.com>;\n"
        "   Ops <ops@example.com>\n"
        "Subject: جدول الاجتماع\n"
        "\n"
        "مرحبا\n"
        "\n"
        "جدول الاجتماع :Subject\n"
        "From: Sara <s@example.com>\n"
        "Date: 5 March 2025\n"
        "\n"
        "Please confirm receipt."
    )
    cover, first, second = parse(text)
    assert not cover.is_email and cover.paragraphs == ["Mailbox export"]
    assert first.is_email
    assert first.value("To") == (
        "Smith, John <john.smith@example.com>; Ops <ops@example.com>"
    )
    assert first.value("Subject") == "جدول الاجتماع"
    assert first.paragraphs == ["مرحبا"]
    assert second.value("Subject") == "جدول الاجتماع"
    assert second.value("From") == "Sara <s@example.com>"
    assert second.paragraphs == ["Please confirm receipt."]


def test_one_field_line_in_running_text_is_not_an_email():
    (section,) = parse("Notes\nSubject: the budget\nMore notes")
    assert not section.is_email
    assert section.paragraphs[1] == "Subject: the budget"


# -- emails with their transport headers ----------------------------------------

# Two emails as a forensic report prints them, made up: the report's own
# fields, the message's transport headers under "Headers:", what it says
# under "Body:", then the report's fields about the file.
_REPORT_EMAILS = """Emails (2)
#: 1
From: 王伟 <wangwei88@163.com>
To: John Smith <jsmith@example.com>
Subject: 关于下周的会议安排
Timestamp: 3/12/2023 10:15:22 AM(UTC+8)
Folder: Inbox
Status: Read
Headers:
Delivered-To: jsmith@example.com
Received: by 2002:a05:6a10:2b9d with SMTP id k29csp771201pxb; Sun, 12 Mar 2023 02:15:25 -0800
(PST)
X-Received: by 2002:a17:902:e5c1 with SMTP id
u1-20020a170902e5c100b0019e7a2f53d4mr17435plf.31.1678616125103;
Received-SPF: pass (google.com: domain of wangwei88@163.com designates 220.181.12.11 as
permitted sender) client-ip=220.181.12.11;
DKIM-Signature: v=1; a=rsa-sha256; c=relaxed/relaxed; d=163.com; s=s110527;
h=Date:From:Subject; bh=dGVzdGJvZHloYXNo; b=aB3xK9pQ7mZ2vT5rY8uW
Date: Sun, 12 Mar 2023 18:15:22 +0800 (CST)
From: =?UTF-8?B?546L5Lyf?= <wangwei88@163.com>
To: John Smith <jsmith@example.com>
Subject: =?UTF-8?B?5YWz5LqO5LiL5ZGo55qE5Lya6K6u5a6J5o6S?=
X-Mailer: Coremail Webmail Server Version XT5.0.14 build 20230109(dcb5de15) Copyright
163com
Message-ID: <4f2c1a.9d31.186d5e0a98c.Coremail.wangwei88@163.com>
Body:
史密斯先生，您好：
下周三上午九点在上海办公室开会。
Status: 合同已经准备好了
Attachments: 会议议程.pdf
Source file: jsmith/Library/Mail/INBOX.mbox/Messages/48211.emlx : 0x0 (Size: 20992
bytes)
MD5: 9e107d9d372bb6826bd81d3542a419d1
#: 2
From: John Smith <jsmith@example.com>
To: 王伟 <wangwei88@163.com>
Subject: Re: 关于下周的会议安排
Timestamp: 3/12/2023 11:02:44 AM(UTC+8)
Folder: Sent
Body:
Confirmed. I will bring the contract.
Source file: jsmith/Library/Mail/Sent.mbox/Messages/48212.emlx : 0x0 (Size: 1024 bytes)"""


def test_an_email_is_shown_without_its_transport_headers_and_report_fields():
    cover, first, second = parse(_REPORT_EMAILS)
    assert cover.paragraphs == ["Emails (2)"]
    # When, from whom, to whom, about what, in that order whatever was printed.
    assert first.fields == [
        ("Date", "3/12/2023 10:15:22 AM(UTC+8)"),
        ("From", "王伟 <wangwei88@163.com>"),
        ("To", "John Smith <jsmith@example.com>"),
        ("Subject", "关于下周的会议安排"),
        ("Attachments", "会议议程.pdf"),
    ]
    # What it says, and nothing of the headers, however they wrapped. A line
    # of it that starts like one of the report's fields is still a line of it.
    assert first.paragraphs == [
        "史密斯先生，您好：",
        "下周三上午九点在上海办公室开会。",
        "Status: 合同已经准备好了",
    ]
    assert first.left_out["Received"] == 1 and first.left_out["X-…"] == 2
    # The message's own copy of From, To, Subject and Date is not a second email.
    assert first.left_out["From"] == 1 and first.left_out["Subject"] == 1
    assert first.left_out["Source file"] == 1 and first.left_out["MD5"] == 1
    assert second.value("From") == "John Smith <jsmith@example.com>"
    assert second.value("Attachments") == ""
    assert second.paragraphs == ["Confirmed. I will bring the contract."]


def test_a_subject_a_mail_server_encoded_is_put_back_as_text():
    text = (
        "Delivered-To: jsmith@example.com\n"
        "Received: by 2002:a05:6a10:2b9d with SMTP id k29csp771201pxb;\n"
        "From: =?UTF-8?B?546L5Lyf?= <wangwei88@163.com>\n"
        "To: John Smith <jsmith@example.com>\n"
        "Subject: =?UTF-8?B?5YWz5LqO5LiL5ZGo55qE5Lya6K6u5a6J5o6S?=\n"
        "Message-ID: <4f2c1a@163.com>\n"
        "\n"
        "下周三上午九点开会。"
    )
    (email,) = parse(text)
    assert email.value("From") == "王伟 <wangwei88@163.com>"
    assert email.value("Subject") == "关于下周的会议安排"
    assert email.paragraphs == ["下周三上午九点开会。"]


def test_what_an_email_says_is_never_taken_for_a_header():
    from whispers.documents import _technical

    for line in (
        "client-ip=220.181.12.11;",
        "(PST)",
        "u1-20020a170902e5c100b0019e7a2f53d4mr17435plf.31.1678616125103;",
        "dmarc=pass (p=NONE sp=NONE dis=NONE) header.from=163.com",
        "Sun, 12 Mar 2023 02:15:25 -0800 (PST)",
        "by mx.google.com with ESMTPS id d1si4411021plr",
    ):
        assert _technical(line), line
    for line in (
        "Confirmed. I will bring the contract.",
        "Thanks",
        "OK",
        "https://fastfreight.example/track/FF-20931",
        "下周三上午九点开会。",
        "See you at 10:30 on Tuesday then",
    ):
        assert not _technical(line), line
    # A greeting with a colon straight after the headers is where the email
    # starts, not one more header.
    text = (
        "Received: by 2002:a05 with SMTP id k29;\n"
        "From: Ali <a@example.com>\n"
        "To: John <j@example.com>\n"
        "John:\n"
        "Received: the package, thank you.\n"
        "Location: warehouse 4"
    )
    (email,) = parse(text)
    assert email.paragraphs == [
        "John:",
        "Received: the package, thank you.",
        "Location: warehouse 4",
    ]


def test_a_forwarded_header_stays_inside_the_email_that_forwards_it():
    text = (
        "From: Ali <a@example.com>\n"
        "To: John <j@example.com>\n"
        "Subject: Fwd: visa papers\n"
        "\n"
        "See below.\n"
        "---------- Forwarded message ----------\n"
        "From: Chen Jing <c@example.com>\n"
        "To: Ali <a@example.com>\n"
        "Subject: visa papers\n"
        "Send me the passport photo by Friday."
    )
    (email,) = parse(text)
    assert email.value("From") == "Ali <a@example.com>"
    assert "From: Chen Jing <c@example.com>" in email.paragraphs
    assert email.paragraphs[-1] == "Send me the passport photo by Friday."


def test_an_email_with_nothing_in_it_does_not_swallow_the_next():
    text = (
        "From: Ali <a@example.com>\n"
        "Sent: Tuesday\n"
        "Subject: (no text)\n"
        "From: Sara <s@example.com>\n"
        "Sent: Wednesday\n"
        "Subject: Re: (no text)\n"
        "\n"
        "Did you mean to send something?"
    )
    first, second = parse(text)
    assert first.value("From") == "Ali <a@example.com>" and not first.paragraphs
    assert second.value("Sent") == "Wednesday"
    assert second.paragraphs == ["Did you mean to send something?"]


def test_each_email_knows_its_page_and_headers_run_across_a_page_break():
    from whispers.documents import parse_pages

    pages = [
        "Emails (2)\n#: 1\nFrom: Ali <a@example.com>\nTo: John <j@example.com>\n"
        "Body:\nFirst.",
        "#: 2\nFrom: Sara <s@example.com>\nTo: John <j@example.com>\nHeaders:\n"
        "Received: by 2002:a05 with SMTP id k29csp771201pxb; Sun, 12 Mar 2023",
        "02:15:25 -0800 (PST)\nX-Mailer: Coremail\nBody:\nSecond.",
    ]
    _, first, second = parse_pages(pages)
    assert (first.page, second.page) == (1, 2)
    assert second.paragraphs == ["Second."]


def test_report_fields_printed_above_from_head_the_next_email():
    text = (
        "Folder: Inbox\nStatus: Read\nFrom: Ali <a@example.com>\n"
        "To: John <j@example.com>\nBody:\nThe shipment left on Monday.\n"
        "Status: delayed at the port\n"
        "Folder: Sent\nStatus: Read\nFrom: John <j@example.com>\n"
        "To: Ali <a@example.com>\nBody:\nUnderstood."
    )
    first, second = parse(text)
    # The report's "Status:" heads the second email; the one before it is a
    # line of what the first email says.
    assert first.paragraphs == [
        "The shipment left on Monday.",
        "Status: delayed at the port",
    ]
    assert second.left_out == {"Folder": 1, "Status": 1}
    assert second.paragraphs == ["Understood."]


def test_labels_in_chinese_and_russian_and_a_notice_that_is_not_an_email():
    assert field_label("发件人：王伟 <w@163.com>") == "From"
    assert field_label("主题：会议") == "Subject"
    assert field_label("Кому: Иван") == "To"
    (email,) = parse("发件人：王伟\n收件人：李娜\n主题：会议\n\n明天见。")
    assert email.value("To") == "李娜" and email.paragraphs == ["明天见。"]
    # A subject and a time with nobody named is a notice inside a message.
    (notice,) = parse("通知\n主题：季度会议\n时间：周三九点\n请准时出席。")
    assert not notice.is_email and len(notice.paragraphs) == 4


# -- a report that sets each record out as a table ------------------------------

# One email as AXIOM sets it out, made up, after its two columns have been
# put together as "Name: value" lines: what it says comes before its own
# headers, and the report's last fields follow them.
_TABLE_EMAILS = """Outlook Emails
#: 1
Tags: Of interest
Sender Name: Karim Haddad <k.haddad@example.net>
Recipients: Jordan Miller <jordan.miller@example.org>
Subject: موعد الاجتماع
Created Date/Time: 3/9/2026 8:40:02.000 AM, UTC+00:00 (M/d/yyyy)
Submitted Date/Time: 3/2/2026 9:15:11.000 AM, UTC+00:00 (M/d/yyyy)
Delivered Date/Time: 3/2/2026 9:15:40.000 AM, UTC+00:00 (M/d/yyyy)
Last Modified Date/Time: 3/9/2026 8:40:02.000 AM, UTC+00:00 (M/d/yyyy)
Body: سنلتقي يوم الخميس القادم في المكتب.
يرجى إحضار جميع الوثائق المطلوبة.
Folder Name: Mailbox.pst -> Items
Headers: Received: from MBX1481.PROD.EXAMPLE.COM (2001:db8:200:5ad::20)
by MBX3188.PROD.EXAMPLE.COM with HTTPS; Mon, 2 Mar 2026
09:15:34 +0000
Received-SPF: SoftFail (gateway1.example.mil: domain of
k.haddad@example.net is inclined to not designate 198.51.100.227
as permitted sender) identity=mailfrom;
Received-SPF: None (gateway1.example.mil: no sender
authenticity information available from domain of
postmaster@GW55.example.mil) identity=helo;
X-IPAS-Result: =?us-ascii?q?RXhhbXBsZSBvbmx5LCBub3QgYSByZWFsIHJlc3VsdCB0b2tlbg?=
=?us-ascii?q?RmlsbGVyIGZvciBhIHdyYXBwZWQgaGVhZGVyIHZhbHVlLCBtYWRlIHVwIGhlcmU?=
X-Microsoft-Antispam-Mailbox-Delivery:
ucf:0;jmr:0;auth:0;dest:I;ENG:(100001)(200002)(300003)(400004)(500005)
From: Karim Haddad <k.haddad@example.net>
Date: Mon, 2 Mar 2026 04:15:11 -0500
Subject: =?UTF-8?B?2YXZiNi52K8g2KfZhNin2KzYqtmF2KfYuQ==?=
To: jordan.miller@example.org
Cc: Sam Reyes <s.reyes@example.org>
Priority: Normal
Importance: Normal
Sensitivity: Normal
Read: Yes
Thread ID: 00000000-1111-2222-3333-444444444444
Message ID: <CAO1example@mail.example.net>
Source: Mailbox.pst
Evidence number: \\\\EVIDENCE\\
Recovery method: Parsing
Item ID: 1001
#: 2
Tags: Of interest
Sender Name: Jordan Miller <jordan.miller@example.org>
Recipients: Karim Haddad <k.haddad@example.net>
Subject: Re: meeting
Submitted Date/Time: 3/2/2026 9:50:10.000 AM, UTC+00:00 (M/d/yyyy)
Body: Confirmed, see you Thursday.
Folder Name: Mailbox.pst -> Items
Headers: Received: from mail.example.org (203.0.113.9) by mx.example.net;
From: Jordan Miller <jordan.miller@example.org>
To: k.haddad@example.net
Priority: Normal
Item ID: 1002"""


def test_an_email_set_out_as_a_table_with_its_headers_after_its_body():
    cover, first, second = parse(_TABLE_EMAILS)
    assert cover.paragraphs == ["Outlook Emails"]
    # When it was sent and delivered, by whom, to whom, about what. The
    # message's own headers give the one thing the report left out (Cc), and
    # are otherwise not shown, whatever fields of the email they repeat.
    assert first.fields == [
        ("Sent", "3/2/2026 9:15:11.000 AM, UTC+00:00 (M/d/yyyy)"),
        ("Delivered", "3/2/2026 9:15:40.000 AM, UTC+00:00 (M/d/yyyy)"),
        ("From", "Karim Haddad <k.haddad@example.net>"),
        ("To", "Jordan Miller <jordan.miller@example.org>"),
        ("Cc", "Sam Reyes <s.reyes@example.org>"),
        ("Subject", "موعد الاجتماع"),
    ]
    # Nothing of the headers is taken for what the email says, not even the
    # halves of wrapped ones that read like words.
    assert first.paragraphs == [
        "سنلتقي يوم الخميس القادم في المكتب.",
        "يرجى إحضار جميع الوثائق المطلوبة.",
    ]
    assert first.left_out["Received-SPF"] == 2 and first.left_out["Item ID"] == 1
    assert first.left_out["Created Date/Time"] == 1
    # The second record is an email of its own, not a copy of the first's fields.
    assert second.value("From") == "Jordan Miller <jordan.miller@example.org>"
    assert second.value("Subject") == "Re: meeting"
    assert second.paragraphs == ["Confirmed, see you Thursday."]


def test_the_name_of_a_field_is_known_without_a_colon():
    from whispers.documents import is_field_name

    for text in (
        "Subject",
        "Sender Name",
        "Recipients",
        "Body",
        "Headers",
        "Item ID",
        "Created Date/Time - UTC+00:00 (M/d/yyyy)",
        "Created Date/Time -",
    ):
        assert is_field_name(text), text
    for text in ("Outlook Emails", "Record 1", "Of interest", "UTC+00:00 (M/d/yyyy)"):
        assert not is_field_name(text), text


def test_headers_and_lists_of_names_are_not_taken_for_a_language():
    """A detector names a language for anything in Latin letters."""
    from whispers.documents import _reads_as_language

    def always_german(text, among=None):
        return [("de", 0.99)]

    noise = (
        "ucf:0;jmr:0;auth:0;dest:I;ENG:(100001)(200002)(300003)(400004)",
        "RXhhbXBsZURhdGFPbmx5Tm90UmVhbA== bm90IGEgcmVhbCB0b2tlbiBqdXN0IGZpbGxlcg",
        "Of interest Karim Haddad <k.haddad@example.net> Jordan Miller "
        "<jordan.miller@example.org>; Sam Reyes",
        "X-MS-Exchange-Organization-AuthSource: EXCH03.example.mil "
        "X-MS-Exchange-Organization-AuthAs: Anonymous",
        "h=to:subject:message-id:date:from:mime-version:from:to:cc:subject",
    )
    for text in noise:
        assert not _reads_as_language(text), text
        assert choose_language(
            text, forced=None, installed=INSTALLED, detect=always_german
        ) == (None, ""), text
    sentence = "Wir treffen uns morgen um neun Uhr am Bahnhof, bring bitte alles mit."
    assert _reads_as_language(sentence)
    assert choose_language(
        sentence, forced=None, installed=INSTALLED, detect=always_german
    ) == (None, "de")


def test_a_name_is_not_taken_for_the_language_it_sounds_like():
    """A report's sender with a German surname was marked as German text."""

    def by_its_names(text, among=None):
        # As a detector does: German for anything with a German name in it,
        # as well as for German words.
        named = any(name in text for name in ("Brandt", "Schneider"))
        worded = any(word in text.split() for word in ("um", "am", "mit"))
        return [("de", 0.99)] if named or worded else [("en", 0.99)]

    def choose(text, present):
        return choose_language(
            text, forced=None, installed=INSTALLED, detect=by_its_names, present=present
        )

    for present in (set(), {"de"}):
        for text in (
            "Hans Brandt",
            "Brandt, Hans",
            "Hans Brandt <hbrandt@example.net>",
            "Hans Brandt <hbrandt@example.net>; Jurgen Schneider <js@example.org>",
            # A few English words beside the name, with German found elsewhere.
            "Seen by Jurgen Schneider",
            "Of interest Hans Brandt",
        ):
            assert choose(text, present) == (None, ""), (text, present)
    # Words in German are still German, whatever names stand among them.
    assert choose("Morgen um neun am Bahnhof mit Hans Brandt", {"de"}) == (None, "de")


# -- choose_language ---------------------------------------------------------------


def test_the_script_decides_without_the_detector():
    assert choose_language(
        "会议定于下周三", forced=None, installed=INSTALLED, detect=_never
    ) == ("zh", "")
    assert choose_language(
        "Привет, мир", forced=None, installed=INSTALLED, detect=_never
    ) == ("ru", "")


def test_english_names_and_numbers_are_left_alone():
    for text in ("Smith, John", "2025-0117", "OK", ""):
        assert choose_language(
            text, forced="zh", installed=INSTALLED, detect=_never
        ) == (None, "")


def test_long_english_is_left_alone_even_when_a_language_is_chosen():
    text = "End of excerpt one; English commentary continues on the next page."
    detect = lambda _: [("en", 0.99)]  # noqa: E731
    assert choose_language(text, forced="zh", installed=INSTALLED, detect=detect) == (
        None,
        "",
    )


def test_long_text_in_another_latin_language_is_translated_or_named():
    text = "Le convoi a quitté la base à six heures et il est arrivé à l'heure."
    detect = lambda _: [("fr", 0.99)]  # noqa: E731
    assert choose_language(
        text, forced=None, installed=INSTALLED | {"fr"}, detect=detect
    ) == ("fr", "")
    assert choose_language(text, forced=None, installed=INSTALLED, detect=detect) == (
        None,
        "fr",
    )
    unsure = lambda _: [("fr", 0.6)]  # noqa: E731
    assert choose_language(
        text, forced=None, installed=INSTALLED | {"fr"}, detect=unsure
    ) == (None, "")


def test_the_language_chosen_under_from_wins_within_its_script():
    persian = "این یک متن آزمایشی است"
    detect = lambda _text, _among=None: [("ar", 0.8), ("fa", 0.2)]  # noqa: E731
    assert choose_language(
        persian, forced="fa", installed=INSTALLED, detect=detect
    ) == ("fa", "")
    assert choose_language(
        persian, forced=None, installed=INSTALLED, detect=detect
    ) == ("ar", "")
    # A choice in another script does not apply to this paragraph.
    assert choose_language(
        persian, forced="zh", installed=INSTALLED, detect=detect
    ) == ("ar", "")


def test_a_script_with_no_pack_installed_is_named():
    assert choose_language(
        "안녕하세요 세계", forced=None, installed=INSTALLED, detect=_never
    ) == (None, "ko")


# -- Text that used to be passed over ------------------------------------------


def test_text_in_a_script_with_no_language_here_is_named_by_its_script():
    from whispers.documents import LANGUAGE_NAMES

    for text, script in (("ሰላም ለዓለም", "ethiopic"), ("სალამი მსოფლიო", "georgian")):
        assert choose_language(
            text, forced=None, installed=INSTALLED, detect=_never
        ) == (None, script)
        assert LANGUAGE_NAMES[script].endswith(("script", ")"))
    # Letters of no script known here are still not passed over as nothing.
    assert choose_language(
        "ᚠᚢᚦᚨᚱᚲ ᚷᚹᚺᚾ", forced=None, installed=INSTALLED, detect=_never
    ) == (None, "other")


def test_full_width_latin_letters_are_latin():
    assert char_script("Ａ") == "latin"
    assert dominant_script("ＡＢＣ　ｏｆｆｉｃｅ") == "latin"


def test_a_name_in_another_script_inside_english_is_found():
    from whispers.documents import foreign_runs

    text = "Transfer the money to 王建国 tomorrow please"
    ((start, end, script),) = foreign_runs(text)
    assert (text[start:end], script) == ("王建国", "han")
    # A run carries on over spaces and punctuation, and stops at a Latin letter.
    text = "see 王建国、李娜 (上海) and Ахмед Иванов"
    assert [(text[s:e], script) for s, e, script in foreign_runs(text)] == [
        ("王建国、李娜 (上海", "han"),
        ("Ахмед Иванов", "cyrillic"),
    ]
    # Kana marks a run as Japanese; one Greek letter is a symbol, not a run.
    assert [script for _, _, script in foreign_runs("at 東京タワー now")] == ["kana"]
    assert foreign_runs("the angle θ and Δt are small") == []
    assert foreign_runs("plain English, 123") == []


def _spanish_or_english(text, among=None):
    """A stand-in detector: lines with a Spanish word in them are Spanish."""
    words = {"nos", "vemos", "mañana", "dónde", "estás", "trae", "dinero", "el"}
    spanish = sum(w.strip(".,¿?") in words for w in text.lower().split())
    if spanish:
        return [("es", 0.99)]
    # Asked an open question about a few words, a detector guesses.
    return [("en", 0.99)] if among or len(text) > 40 else [("af", 0.99)]


def test_a_documents_latin_languages_are_found_from_its_long_passages():
    from whispers.documents import latin_languages

    long_spanish = (
        "Nos vemos mañana a las nueve en el lugar de siempre, trae el dinero."
    )
    assert latin_languages(
        ["OK, see you there.", long_spanish], detect=_spanish_or_english
    ) == {"es"}
    assert latin_languages(["OK, see you there."], detect=_spanish_or_english) == set()
    # The language chosen under From counts as being there; Chinese is not
    # a Latin-script language, so choosing it adds nothing here.
    assert latin_languages([], forced="es") == {"es"}
    assert latin_languages([], forced="zh") == set()


def test_a_few_accented_lines_in_a_long_english_chat_are_enough():
    from whispers.documents import latin_languages

    chat = ["see you at nine", "bring the documents"] * 20
    chat += ["dónde estás", "nos vemos mañana", "mañana trae el dinero"]
    assert latin_languages(chat, detect=_spanish_or_english) == {"es"}


def test_short_lines_are_judged_against_what_the_document_shows():
    def choose(text, present):
        return choose_language(
            text,
            forced=None,
            installed=INSTALLED,
            detect=_spanish_or_english,
            present=present,
        )

    # With nothing known about the document, a short line is left alone.
    assert choose("nos vemos mañana", None) == (None, "")
    # Known to hold Spanish: the line is Spanish (no pack here, so it is named).
    assert choose("nos vemos mañana", {"es"}) == (None, "es")
    assert choose_language(
        "nos vemos mañana",
        forced=None,
        installed=INSTALLED | {"es"},
        detect=_spanish_or_english,
        present={"es"},
    ) == ("es", "")
    # English lines in the same document stay English.
    assert choose("see you there", {"es"}) == (None, "")


def test_one_word_names_and_labels_are_not_put_to_the_detector():
    for text in ("ok", "Timestamp", "Maria Lopez", "Start Time", "10:15 AM"):
        assert choose_language(
            text, forced=None, installed=INSTALLED, detect=_never, present={"es"}
        ) == (None, "")


# -- Simplified or Traditional ---------------------------------------------------

SIMPLIFIED_CHAT = [
    "收到，我今晚把钱转给你，你查一下账户。",
    "货已经到了，一共三箱。",
    "不要用这个号码打电话，换一张新的卡。",
    "[图片]",
    "他说签证的事情已经办好了。",
]
NEUTRAL = "我在家，你呢？"


def test_the_characters_say_whether_chinese_is_simplified_or_traditional():
    from whispers.documents import han_variant

    assert han_variant("会议定于下周三举行，请各部门负责人准时出席。") == "zh"
    assert han_variant("會議定於下週三舉行，請各部門負責人準時出席。") == "zt"
    for line in SIMPLIFIED_CHAT:
        assert han_variant(line) == "zh", line
    # Characters the two kinds of print share say nothing.
    assert han_variant(NEUTRAL) is None
    # Nor does a Simplified form that is also an old character in its own
    # right: 后 is "after" in Simplified and "queen" in both.
    assert han_variant("皇后在里面") is None
    assert han_variant("OK, see you there.") is None


def test_chinese_is_routed_by_its_characters_and_the_detector_is_not_asked():
    both = {"zh", "zt"}

    def choose(text, installed=both, **kwargs):
        return choose_language(
            text, forced=None, installed=installed, detect=_never, **kwargs
        )

    for line in SIMPLIFIED_CHAT:
        assert choose(line) == ("zh", ""), line
    assert choose("會議定於下週三舉行") == ("zt", "")
    # A line that does not show its kind goes with the rest of the document,
    # and with Simplified when that is not known either.
    assert choose(NEUTRAL, chinese="zt") == ("zt", "")
    assert choose(NEUTRAL) == ("zh", "")
    # What a line shows itself outweighs the rest of the document.
    assert choose("货已经到了", chinese="zt") == ("zh", "")
    # Without the Traditional pack, all Chinese goes to the one there is.
    assert choose("會議定於下週三舉行", installed={"zh"}) == ("zh", "")
    # The language chosen under From still wins.
    assert choose_language(
        "會議定於下週三舉行", forced="zh", installed=both, detect=_never
    ) == ("zh", "")


# -- Lines that only say who ---------------------------------------------------


def test_a_line_that_only_says_who_a_message_is_from_or_to():
    assert names_who("From: 20481375 山间明月清风")
    assert names_who("From: wxid_a1b2c3d4 张伟")
    assert names_who("To: Karim Haddad <karim@example.net>, 李娜, Hans Brandt")
    assert names_who("Cc: كريم حداد")
    assert names_who("发件人：张伟")
    assert names_who("  Sender : +15550100 Hans Brandt")


def test_other_fields_and_things_people_write_are_not_such_a_line():
    # A field that says what, or when.
    assert not names_who("Subject: 明天的会议")
    assert not names_who("Date: 3/2/2023 10:15:22 AM")
    assert not names_who("Participants: 20481375 山间明月清风, owner_01 Alex Morgan")
    # Something written after the label: a sentence, or more than a name.
    assert not names_who("To: 你把地址发给我，我让司机过去接你。")
    assert not names_who(
        "From: 明天上午九点在老地方见面请把那份文件带上不要告诉任何人下周再联系"
    )
    assert not names_who("From: who is this?")
    # No label, or nothing after it.
    assert not names_who("山间明月清风")
    assert not names_who("From:")
    assert not names_who("From: 张伟\n你好")
