import json
import os
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from apps.creator_facebook import chatgpt_automator as fb_cgpt
from apps.creator_facebook.chatgpt_automator import (
    ASSISTANT_MESSAGE_SELECTORS as FB_ASSISTANT_SELECTORS,
    SEND_BUTTON_SELECTORS,
    click_send_button,
    extract_last_json_object as fb_extract_last_json_object,
    has_complete_json_object as fb_has_complete_json_object,
    replace_prompt_text,
)
from apps.creator_article import article_chatgpt_automator as art_cgpt
from apps.creator_article.article_chatgpt_automator import (
    _extract_last_json_object,
    _looks_like_generated_result,
    build_article_plugin_package,
    ensure_chat_mode_selected,
    ensure_work_mode_selected,
    has_complete_json_object as art_has_complete_json_object,
)


def test_prompt_schema_is_not_treated_as_generated_result():
    prompt = '''Hãy trả JSON:
    {"title_tiktok": "", "hook": "", "script_voice": "", "should_make_video": true}
    '''
    candidate = _extract_last_json_object(prompt)

    assert candidate
    assert not _looks_like_generated_result(candidate)


def test_generated_result_with_content_is_accepted():
    result = {
        "title_tiktok": "Cảnh báo trước khi làm đẹp",
        "hook": "Chi tiết này có thể thay đổi quyết định của bạn.",
        "script_voice": "Hãy kiểm tra thông tin trước khi quyết định.",
        "should_make_video": True,
    }

    assert _looks_like_generated_result(json.dumps(result, ensure_ascii=False))


class ChatGPTAutomatorPluginTests(unittest.TestCase):
    def test_prompt_schema_and_generated_result(self):
        test_prompt_schema_is_not_treated_as_generated_result()
        test_generated_result_with_content_is_accepted()

    def test_build_article_plugin_package_creates_expected_blocks(self):
        path, content = build_article_plugin_package(
            id_tiktok="Adsupnews",
            source_url="https://example.com/tin-tuc-1",
            source_title="Tiêu đề bài báo mẫu",
            source_content="Nội dung bài báo đã được làm sạch.",
            source_name="Báo Mẫu",
            published_at="2026-11-10",
            operator_instruction="Nhấn mạnh số liệu chính.",
        )
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.path.basename(path), "article_input.txt")
        self.assertIn("[HỒ SƠ KÊNH]", content)
        self.assertIn("[CHỈ ĐẠO BIÊN TẬP]", content)
        self.assertIn("[NGUỒN]", content)
        self.assertIn("[BÀI BÁO]", content)
        self.assertIn("https://example.com/tin-tuc-1", content)
        self.assertIn("Nội dung bài báo đã được làm sạch.", content)

    def test_ensure_work_mode_selected_clicks_when_not_pressed(self):
        clicked = []

        class FakeButton:
            def __init__(self, pressed: str):
                self._pressed = pressed

            def count(self):
                return 1

            @property
            def first(self):
                return self

            def is_visible(self, timeout=0):
                return True

            def get_attribute(self, name):
                if name == "aria-pressed":
                    return self._pressed
                return None

            def click(self, timeout=0, force=False):
                clicked.append(True)
                self._pressed = "true"

        class FakePage:
            def __init__(self, pressed: str):
                self.btn = FakeButton(pressed)

            def locator(self, selector: str):
                if "Công việc" in selector:
                    return self.btn
                return self.btn

        page = FakePage("false")
        self.assertTrue(ensure_chat_mode_selected(page, timeout_seconds=1.0))
        self.assertEqual(len(clicked), 1)

    def test_ensure_chat_mode_already_pressed_does_not_click(self):
        clicked = []

        class FakeButton:
            def count(self):
                return 1

            @property
            def first(self):
                return self

            def is_visible(self, timeout=0):
                return True

            def get_attribute(self, name):
                return "true"

            def click(self, timeout=0, force=False):
                clicked.append(True)

        class FakePage:
            def locator(self, selector: str):
                return FakeButton()

        page = FakePage()
        self.assertTrue(ensure_chat_mode_selected(page, timeout_seconds=1.0))
        self.assertEqual(len(clicked), 0)

    def test_click_send_button_matches_new_submit_aria_label_and_verifies_submit(self):
        events = []

        class FakeLocator:
            def __init__(self, *, visible=True, enabled=True, aria_disabled=None, on_click=None, text="", count=1):
                self._visible = visible
                self._enabled = enabled
                self._aria_disabled = aria_disabled
                self._on_click = on_click
                self._text = text
                self._count = count

            def count(self):
                return self._count

            @property
            def first(self):
                return self

            def nth(self, _idx):
                return self

            def is_visible(self, timeout=0):
                return self._visible

            def is_enabled(self, timeout=0):
                return self._enabled

            def get_attribute(self, name):
                if name == "aria-disabled":
                    return self._aria_disabled
                if name == "aria-label":
                    return "Send"
                return None

            def input_value(self, timeout=0):
                return self._text

            def inner_text(self, timeout=0):
                return self._text

            def click(self, timeout=0, force=False):
                events.append(("click", force))
                if self._on_click:
                    self._on_click()

            def bounding_box(self):
                return {"x": 100, "y": 200, "width": 32, "height": 32}

        class FakePage:
            def __init__(self):
                self.url = "https://chatgpt.com/"
                self.prompt_text = "Đây là một prompt rất dài để test gửi bài lên ChatGPT."
                self.user_msgs = 0

            def _submit(self):
                self.url = "https://chatgpt.com/c/abc-123"
                self.prompt_text = ""
                self.user_msgs = 1

            def locator(self, selector: str):
                if selector == 'button[type="submit"][aria-label="Send"]':
                    return FakeLocator(on_click=self._submit)
                if "#prompt-textarea" in selector:
                    return FakeLocator(text=self.prompt_text)
                if "author-role=\"user\"" in selector:
                    return FakeLocator(count=self.user_msgs)
                return FakeLocator(visible=False, count=0)

        self.assertEqual(SEND_BUTTON_SELECTORS[0], 'button[type="submit"][aria-label="Send"]')
        page = FakePage()
        click_send_button(page, timeout_seconds=10)
        self.assertEqual(events, [("click", False)])
        self.assertIn("/c/abc-123", page.url)

    def test_click_send_button_escalates_when_first_click_does_not_submit(self):
        events = []

        class FakeMouse:
            def __init__(self, page):
                self._page = page

            def click(self, x, y):
                events.append(("mouse", round(x), round(y)))
                self._page.prompt_text = ""
                self._page.user_msgs = 1

        class FakeLocator:
            def __init__(self, *, visible=True, enabled=True, text="", count=1, on_click=None):
                self._visible = visible
                self._enabled = enabled
                self._text = text
                self._count = count
                self._on_click = on_click

            def count(self):
                return self._count

            @property
            def first(self):
                return self

            def nth(self, _idx):
                return self

            def is_visible(self, timeout=0):
                return self._visible

            def is_enabled(self, timeout=0):
                return self._enabled

            def get_attribute(self, name):
                if name == "aria-label":
                    return "Send"
                return None

            def input_value(self, timeout=0):
                return self._text

            def inner_text(self, timeout=0):
                return self._text

            def click(self, timeout=0, force=False):
                events.append(("click", force))
                if self._on_click:
                    self._on_click()

            def bounding_box(self):
                return {"x": 100, "y": 200, "width": 32, "height": 32}

        class FakePage:
            def __init__(self):
                self.url = "https://chatgpt.com/"
                self.prompt_text = "Nội dung prompt dài trên hai mươi ký tự để test fallback."
                self.user_msgs = 0
                self.mouse = FakeMouse(self)

            def locator(self, selector: str):
                if selector == 'button[type="submit"][aria-label="Send"]':
                    return FakeLocator()  # First click does NOT submit
                if "#prompt-textarea" in selector:
                    return FakeLocator(text=self.prompt_text)
                if "author-role=\"user\"" in selector:
                    return FakeLocator(count=self.user_msgs)
                return FakeLocator(visible=False, count=0)

        page = FakePage()
        click_send_button(page, timeout_seconds=10)
        self.assertEqual(events[0], ("click", False))
        self.assertEqual(events[1], ("mouse", 116, 216))

    def test_replace_prompt_text_clears_stale_draft_and_uses_dom_fallback(self):
        class FakeKeyboard:
            def __init__(self, page):
                self._page = page

            def press(self, _key):
                pass  # Simulate Ctrl+A/Backspace failing to clear stale ProseMirror draft

            def insert_text(self, _text):
                pass  # Simulate dropped insert_text while stale draft remains

        class FakeBox:
            def __init__(self, page):
                self._page = page

            @property
            def first(self):
                return self

            def count(self):
                return 1

            def wait_for(self, state="visible", timeout=0):
                return None

            def click(self, timeout=0, force=False):
                return None

            def input_value(self, timeout=0):
                return self._page.box_text

        class FakePage:
            def __init__(self):
                self.box_text = "Caption/Tiêu đề gốc: Vụ trộm 30 chiếc iPhone 11 cũ bị kẹt draft"
                self.keyboard = FakeKeyboard(self)

            def locator(self, _selector):
                return FakeBox(self)

            def evaluate(self, script, arg=None):
                if "deleteContentBackward" in script and arg is None:
                    self.box_text = ""
                elif arg is not None:
                    self.box_text = str(arg)
                return None

        page = FakePage()
        new_prompt = "ĐẦU VÀO TÁC VỤ\nCaption/Tiêu đề gốc: Tin mới về kinh tế Việt Nam năm 2026"
        replace_prompt_text(page, new_prompt)
        self.assertIn("Tin mới về kinh tế Việt Nam năm 2026", page.box_text)
        self.assertNotIn("iPhone 11", page.box_text)

    def test_assistant_selectors_exclude_generic_markdown_root(self):
        self.assertNotIn('[class*="MarkdownRoot"]', FB_ASSISTANT_SELECTORS)

    def test_has_complete_json_object_rejects_trailing_unclosed_stream(self):
        streaming_with_prefix = (
            '{"step": "analyzed"}\n'
            '{"schema_version": 1, "hook": "Bản tin đang được ChatGPT sinh dở'
        )
        self.assertFalse(fb_has_complete_json_object(streaming_with_prefix))
        self.assertEqual(fb_extract_last_json_object(streaming_with_prefix), "")
        self.assertFalse(art_has_complete_json_object(streaming_with_prefix))
        self.assertEqual(_extract_last_json_object(streaming_with_prefix), "")

        complete_payload = json.dumps(
            {"schema_version": 1, "hook": "Câu mở đầu đầy đủ", "script_voice": "Nội dung đầy đủ."},
            ensure_ascii=False,
        )
        self.assertTrue(fb_has_complete_json_object(complete_payload))
        self.assertTrue(art_has_complete_json_object(complete_payload))

    def test_fb_wait_for_assistant_response_waits_for_stop_and_stability(self):
        schema_json = json.dumps(
            {"schema_version": 1, "title_tiktok": "", "hook": "", "script_voice": "", "should_make_video": True},
            ensure_ascii=False,
        )
        partial_json = '{"schema_version": 1, "hook": "Đang stream'
        early_balanced = json.dumps(
            {"schema_version": 1, "hook": "Bản nháp ngắn", "script_voice": ""},
            ensure_ascii=False,
        )
        full_json = json.dumps(
            {
                "schema_version": 1,
                "hook": "Câu hook hoàn chỉnh sau khi stream xong",
                "script_voice": "Toàn bộ nội dung bản tin đã được ChatGPT trả về đầy đủ.",
                "beats": [{"beat_number": 1, "role": "hook"}],
            },
            ensure_ascii=False,
        )
        # Timeline: (stop_visible, assistant_text)
        timeline = [
            (True, schema_json),
            (True, partial_json),
            (True, early_balanced),  # Phải tiếp tục chờ vì nút Stop vẫn đang hiện
            (False, full_json),      # Đã tắt Stop → phải giữ thêm đến khi ổn định
            (False, full_json),
            (False, full_json),
            (False, full_json),
        ]
        state = {"idx": 0}

        def fake_is_generating(_page):
            return timeline[min(state["idx"], len(timeline) - 1)][0]

        def fake_read(_page, *_args, **_kwargs):
            val = timeline[min(state["idx"], len(timeline) - 1)][1]
            state["idx"] += 1
            return val

        with (
            patch.object(fb_cgpt, "dismiss_rate_limit_dialog", return_value=False),
            patch.object(fb_cgpt, "_is_assistant_generating", side_effect=fake_is_generating),
            patch.object(fb_cgpt, "read_latest_assistant_text", side_effect=fake_read),
            patch.object(fb_cgpt, "assistant_activity_count", return_value=0),
            patch.object(fb_cgpt, "RESPONSE_POLL_INTERVAL_SECONDS", 0.01),
            patch.object(fb_cgpt, "COMPLETE_RESPONSE_STABLE_SECONDS", 0.02),
        ):
            raw_text, rate_limited = fb_cgpt.wait_for_assistant_response(
                object(),
                timeout_seconds=5,
                previous_assistant_count=0,
                previous_json_text=schema_json,
            )

        self.assertFalse(rate_limited)
        self.assertEqual(raw_text, full_json)

    def test_article_wait_for_assistant_response_waits_for_stop_and_extends_active_stream(self):
        partial_1 = '{"schema_version": 1, "title_tiktok": "Tin nóng'
        partial_2 = '{"schema_version": 1, "title_tiktok": "Tin nóng", "script_voice": "Đang viết tiếp'
        full_json = json.dumps(
            {
                "schema_version": 1,
                "title_tiktok": "Tin nóng mới nhất",
                "hook": "Câu mở đầu bài báo hoàn chỉnh.",
                "script_voice": "Toàn bộ nội dung bài báo được ChatGPT trả về đầy đủ.",
            },
            ensure_ascii=False,
        )
        timeline = [
            (True, partial_1),
            (True, partial_2),
            (False, full_json),
            (False, full_json),
            (False, full_json),
            (False, full_json),
        ]
        state = {"idx": 0}

        def fake_generating(_page):
            return timeline[min(state["idx"], len(timeline) - 1)][0]

        def fake_read(_page, *_args, **_kwargs):
            val = timeline[min(state["idx"], len(timeline) - 1)][1]
            state["idx"] += 1
            return val

        with (
            patch.object(art_cgpt, "dismiss_rate_limit_dialog", return_value=False),
            patch.object(art_cgpt, "_assistant_is_generating", side_effect=fake_generating),
            patch.object(art_cgpt, "_read_latest_assistant_text", side_effect=fake_read),
            patch.object(art_cgpt, "RESPONSE_POLL_INTERVAL_SECONDS", 0.01),
            patch.object(art_cgpt, "COMPLETE_RESPONSE_STABLE_SECONDS", 0.02),
            patch.object(art_cgpt, "ACTIVE_STREAMING_MAX_EXTRA_SECONDS", 5),
        ):
            # Đặt timeout_seconds rất nhỏ (0.015s) để xác minh cơ chế gia hạn khi đang stream hoạt động.
            raw_text, rate_limited = art_cgpt.wait_for_assistant_response(
                object(),
                previous_assistant_count=0,
                timeout_seconds=0.015,
                previous_json_text="",
            )

        self.assertFalse(rate_limited)
        self.assertEqual(raw_text, full_json)


if __name__ == "__main__":
    unittest.main()

