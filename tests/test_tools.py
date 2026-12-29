import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE not in sys.path:
    sys.path.insert(0, WORKSPACE)

import system_tools
import tools


class TestToolsAndNotes(unittest.TestCase):
    def test_calculator_and_unit_converter(self):
        ok, res = tools.evaluate_math("calculate 15 * 4 + 2")
        self.assertTrue(ok)
        self.assertIn("62", res)

        ok_u, res_u = tools.convert_units("convert 10 km to miles")
        self.assertTrue(ok_u)
        self.assertIn("6.21", res_u)

    def test_weather_parsing_mocked(self):
        payload = json.dumps({"current_condition": [{"temp_C": "30", "weatherDesc": [{"value": "Clear"}]}]}).encode("utf-8")

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        with patch("urllib.request.urlopen", return_value=_FakeResp(payload)):
            ok, msg = tools.get_weather("weather in coimbatore")
        self.assertTrue(ok)
        self.assertIn("30", msg)

    def test_persistent_notes_crud_isolated(self):
        with tempfile.TemporaryDirectory() as td:
            temp_notes = os.path.join(td, "notes.json")
            with patch.object(system_tools, "NOTES_FILE", temp_notes):
                ok, entry, msg = tools.take_note("DBMS Exam", "Unit 1 and 2 on Monday")
                self.assertTrue(ok)
                self.assertIn("id", entry)
                self.assertEqual(entry["title"], "DBMS Exam")

                listed = tools.list_notes()
                self.assertIn("DBMS Exam", listed)

                found = tools.search_notes("Monday")
                self.assertIn("DBMS Exam", found)

                del_ok, _ = tools.delete_note(entry["id"])
                self.assertTrue(del_ok)
                self.assertIn("no saved notes", tools.list_notes().lower())

    def test_control_media_does_not_hijack_questions(self):
        self.assertFalse(tools.control_media("how to play chess")[0])
        self.assertFalse(tools.control_media("what is the next step")[0])
        with patch("ctypes.windll.user32.keybd_event", return_value=None):
            self.assertTrue(tools.control_media("pause music")[0])

    def test_compound_open_and_type(self):
        launches = []
        typed = []
        with patch("tools.launch_desktop_app", side_effect=lambda app, call_me="Sir", **kw: (launches.append(app), (True, f"{call_me}, launching {app}."))[1]), \
             patch("system_tools.type_text_into_window", side_effect=lambda txt, app_query="", press_enter=False, wait_seconds=3.5, call_me="Sir": (typed.append((txt, app_query)), (True, f"{call_me}, typed '{txt}'."))[1]):
            ok, msg = tools.execute_system_command("open Notepad and type hi Sanju hello")
        self.assertTrue(ok)
        self.assertEqual(launches, ["notepad"])
        self.assertEqual(typed, [("hi Sanju hello", "notepad")])
        self.assertIn("hi Sanju hello", msg)

        # Generative topic/essay/word-count prompts must defer to LLM instead of typing the prompt verbatim
        self.assertTrue(tools.is_generative_type_request("about nepolian history and 6 contry victory for about 200 words"))
        self.assertFalse(tools.is_generative_type_request("hi Sanju hello"))
        launches.clear()
        typed.clear()
        with patch("tools.launch_desktop_app", side_effect=lambda app, call_me="Sir", **kw: (launches.append(app), (True, ""))[1]), \
             patch("system_tools.type_text_into_window", side_effect=lambda *a, **kw: (typed.append(a), (True, ""))[1]):
            ok_gen, _ = tools.execute_system_command("open notepad and type about nepolian history and 6 contry victory for about 200 words")
        self.assertFalse(ok_gen)
        self.assertEqual(launches, [])
        self.assertEqual(typed, [])

        # Missing 'and' ("open notepad write an essay...") must also defer to LLM, never search for an app by sentence name
        with patch("tools.launch_desktop_app", side_effect=lambda app, call_me="Sir", **kw: (launches.append(app), (True, ""))[1]), \
             patch("system_tools.type_text_into_window", side_effect=lambda *a, **kw: (typed.append(a), (True, ""))[1]):
            ok_no_and, _ = tools.execute_system_command("open notepad write an essay for about 100 words about artificial intelligence")
        self.assertFalse(ok_no_and)
        self.assertEqual(launches, [])
        self.assertEqual(typed, [])

    def test_type_text_uses_lossless_paste(self):
        pasted = []
        with patch("system_tools.find_window_by_app_query", return_value=12345), \
             patch("system_tools.force_foreground_window", return_value=True), \
             patch("system_tools.time.sleep", return_value=None), \
             patch("system_tools._paste_via_clipboard", side_effect=lambda p: (pasted.append(p), True)[1]):
            ok, msg = system_tools.type_text_into_window("Napoleon Bonaparte led France...", app_query="notepad")
        self.assertTrue(ok)
        self.assertEqual(pasted, ["Napoleon Bonaparte led France..."])
        self.assertIn("Notepad", msg)

        # Long/multi-line essays for Notepad bypass keystroke typing & open exact UTF-8 file directly
        essay = "Napoleon Bonaparte rose to power during the French Revolution.\nHe defeated Austria, Prussia, Russia, Spain, Italy, and Egypt."
        opened = []
        with patch("system_tools._open_text_in_notepad_file", side_effect=lambda p, call_me="Sir": (opened.append(p), (True, f"{call_me}, opened exact content in Notepad."))[1]):
            ok_e, msg_e = system_tools.type_text_into_window(essay, app_query="notepad")
        self.assertTrue(ok_e)
        self.assertEqual(opened, [essay])
        self.assertIn("exact content", msg_e)

        # Long text into a non-Notepad app must NEVER fall back to raw keystrokes if clipboard fails
        with patch("system_tools.find_window_by_app_query", return_value=12345), \
             patch("system_tools.force_foreground_window", return_value=True), \
             patch("system_tools.time.sleep", return_value=None), \
             patch("system_tools._paste_via_clipboard", return_value=False):
            ok_blk, msg_blk = system_tools.type_text_into_window(essay, app_query="chrome")
        self.assertFalse(ok_blk)
        self.assertIn("refused raw keystroke", msg_blk)

    def test_brave_default_url_open(self):
        urls = []
        with patch("os.startfile", side_effect=lambda u: urls.append(u)), \
             patch("tools._get_default_browser_name", return_value="brave"):
            ok, msg = tools.execute_system_command("open youtube")
        self.assertTrue(ok)
        self.assertEqual(urls, ["https://www.youtube.com"])
        self.assertIn("Youtube", msg)

    def test_normalize_app_name_and_web_fallback(self):
        self.assertEqual(tools.normalize_app_name("note pad"), "notepad")
        self.assertEqual(tools.normalize_app_name("Note-Pad"), "notepad")
        self.assertEqual(tools.normalize_app_name("you tube"), "youtube")
        self.assertEqual(tools.normalize_app_name("whats app"), "whatsapp")
        self.assertEqual(tools.normalize_app_name("vs code"), "visual studio code")

        opened_urls = []
        with patch("tools.find_installed_app", return_value=None), \
             patch("tools.switch_to_app_window", return_value=(False, "")), \
             patch("tools._open_url_visible", side_effect=lambda u, *a, **kw: opened_urls.append(u)):
            ok, msg = tools.launch_desktop_app("mycustomunknownapp")
        self.assertTrue(ok)
        self.assertEqual(len(opened_urls), 1)
        self.assertIn("google.com/search?q=mycustomunknownapp", opened_urls[0])
        self.assertIn("web search", msg.lower())

        # "open Instagram on Chrome" / "using Brave" must target the requested browser & exact URL (not Brave web search!)
        calls = []
        with patch("tools._open_url_visible", side_effect=lambda u, target_browser="": (calls.append((u, target_browser)), target_browser or "chrome")[1]):
            ok_ig, msg_ig = tools.execute_system_command("open Instagram on Chrome")
            ok_yt, _ = tools.execute_system_command("open you tube using Brave")
        self.assertTrue(ok_ig)
        self.assertTrue(ok_yt)
        self.assertEqual(calls[0], ("https://www.instagram.com", "chrome"))
        self.assertIn("Google Chrome", msg_ig)
        self.assertEqual(calls[1], ("https://www.youtube.com", "brave"))


if __name__ == "__main__":
    unittest.main()
