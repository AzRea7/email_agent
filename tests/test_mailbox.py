import base64

from agent.mailbox import _extract_body, _label_query, _reply_subject


def b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode()


def test_label_query():
    assert _label_query("Agent/Processed") == "agent-processed"


def test_prefers_plain_text():
    payload = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": b64("plain body")}},
        {"mimeType": "text/html", "body": {"data": b64("<p>html body</p>")}},
    ]}
    assert _extract_body(payload) == "plain body"


def test_html_fallback_strips_tags():
    payload = {"mimeType": "text/html", "body": {"data": b64("<p>Hello&nbsp;there</p><script>x()</script>")}}
    assert "Hello" in _extract_body(payload) and "<" not in _extract_body(payload)


def test_reply_subject():
    assert _reply_subject("Question") == "Re: Question"
    assert _reply_subject("RE: Question") == "RE: Question"
