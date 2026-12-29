import os
import sys
import unittest
from unittest.mock import patch

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE not in sys.path:
    sys.path.insert(0, WORKSPACE)

import core
import intent_planner
import system_tools
import tools


class TestIntentFirstRouter(unittest.TestCase):
    def test_whatsapp_copy_message_never_copies_literal_command(self):
        prompt = "open whatsapp and copy the message from cd group"
        plan = intent_planner.classify_user_intent(prompt)
        self.assertEqual(plan.intent, "read_app_message")
        self.assertEqual(plan.app, "whatsapp")
        self.assertEqual(plan.target.lower(), "cd group")

        # Legacy tools.py must NEVER copy the string "the message from cd group"
        copied = []
        with patch("tools.set_clipboard_text", side_effect=lambda t, *a, **kw: (copied.append(t), "copied")[1]):
            ok_legacy, _ = tools.execute_system_command("copy the message from cd group")
            self.assertFalse(ok_legacy)
            self.assertEqual(copied, [])

        # Core router must invoke real WhatsApp reader (not literal clipboard copy)
        called = []
        with patch("system_tools.open_whatsapp_chat_and_copy_latest", side_effect=lambda tgt, call_me="Sir": (called.append(tgt), (True, f"{call_me}, copied real msg from {tgt}"))[1]):
            handled, cat, tool_name, reply = core.check_deterministic_intent(prompt)
        self.assertTrue(handled)
        self.assertEqual(cat, "whatsapp")
        self.assertEqual(tool_name, "open_whatsapp_chat_and_copy_latest")
        self.assertEqual(called, ["cd group"])
        self.assertIn("copied real msg", reply)

    def test_literal_copy_still_works(self):
        plan = intent_planner.classify_user_intent("copy hello world")
        self.assertEqual(plan.intent, "copy_literal")
        self.assertEqual(plan.payload, "hello world")

        copied = []
        with patch("tools.set_clipboard_text", side_effect=lambda t, *a, **kw: (copied.append(t), f"copied {t}")[1]):
            ok, msg = tools.execute_system_command("copy hello world")
        self.assertTrue(ok)
        self.assertEqual(copied, ["hello world"])
        self.assertIn("hello world", msg)

    def test_reference_copy_without_app_defers_to_planner(self):
        self.assertTrue(tools.is_reference_copy_request("the message from cd group"))
        self.assertTrue(tools.is_reference_copy_request("last message"))
        self.assertTrue(tools.is_reference_copy_request("that link"))
        self.assertFalse(tools.is_reference_copy_request("hello world"))
        self.assertFalse(tools.is_reference_copy_request('"the message from cd group"'))

    def test_real_world_user_prompts_classification(self):
        p_ig = intent_planner.classify_user_intent("open Instagram on Chrome")
        self.assertEqual(p_ig.intent, "open_in_browser")
        self.assertEqual(p_ig.browser, "chrome")
        self.assertEqual(p_ig.target.lower(), "instagram")

        p_essay = intent_planner.classify_user_intent("open notepad write an essay for about 100 words about artificial intelligence")
        self.assertEqual(p_essay.intent, "generate_and_open")
        self.assertEqual(p_essay.app, "notepad")
        self.assertTrue(p_essay.needs_llm)

        p_np = intent_planner.classify_user_intent("open note pad")
        self.assertEqual(p_np.intent, "launch_app")
        self.assertEqual(p_np.app, "notepad")

        p_mem = intent_planner.classify_user_intent("remember that my viva is on May 12")
        self.assertEqual(p_mem.intent, "mind_space")

        p_chat = intent_planner.classify_user_intent("what is the future of AI")
        self.assertEqual(p_chat.intent, "direct_answer")
        self.assertTrue(p_chat.needs_llm)

    def test_whatsapp_read_honest_when_offline(self):
        with patch("system_tools._activate_whatsapp_window", return_value=True), \
             patch("system_tools.is_whatsapp_focused", return_value=True), \
             patch("system_tools._press_key_hardware", return_value=None), \
             patch("system_tools._hotkey_ctrl", return_value=None), \
             patch("system_tools._send_hardware_key", return_value=None), \
             patch("system_tools._set_clipboard_text", return_value=None) as mock_clip, \
             patch("system_tools.time.sleep", return_value=None), \
             patch("screen_brain.reason_over_screen", return_value={"status": "offline", "reply": "offline"}):
            ok, msg = system_tools.open_whatsapp_chat_and_copy_latest("cd group")
        self.assertTrue(ok)
        self.assertIn("NOT overwritten", msg)
        # Only the search term 'cd group' was pasted to find the chat — never the fake command string
        for call in mock_clip.call_args_list:
            self.assertNotIn("the message from", str(call))

    def test_trailing_app_stripped_in_read_message(self):
        plan = intent_planner.classify_user_intent("read message from mom on whatsapp")
        self.assertEqual(plan.intent, "read_app_message")
        self.assertEqual(plan.app, "whatsapp")
        self.assertEqual(plan.target.lower(), "mom")

        plan_ig = intent_planner.classify_user_intent("check latest msg from sanju in instagram")
        self.assertEqual(plan_ig.intent, "read_app_message")
        self.assertEqual(plan_ig.app, "instagram")
        self.assertEqual(plan_ig.target.lower(), "sanju")

    def test_circle_search_strict_crop_gating_and_plain_reply(self):
        import circle_search
        import screen_brain

        # Code/text/error/OCR/translate must NOT leak full-screen Image 2 context
        self.assertFalse(screen_brain.should_send_full_context("explain the code"))
        self.assertFalse(screen_brain.should_send_full_context("debug this error"))
        self.assertFalse(screen_brain.should_send_full_context("ocr text"))
        self.assertFalse(screen_brain.should_send_full_context("translate this"))

        # Identity/product/blank default may use surrounding context for disambiguation
        self.assertTrue(screen_brain.should_send_full_context("who is this person?"))
        self.assertTrue(screen_brain.should_send_full_context("identify this logo"))
        self.assertTrue(screen_brain.should_send_full_context(""))

        # Plain-text formatter removes stray markdown markers inside Circle Search popup
        self.assertEqual(
            circle_search.clean_plain_reply("Sir, this uses **Tkinter** `Canvas`."),
            "Sir, this uses Tkinter Canvas.",
        )


if __name__ == "__main__":
    unittest.main()
