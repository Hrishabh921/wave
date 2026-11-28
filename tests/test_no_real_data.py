"""No test writes into Wave's real data folder or reads the real screen.

Every test imports settings.config, and with nothing set its DATA_DIR is the
project folder itself - where the real app keeps its database, log,
screenshots and settings. A full run wrote ~85 audit rows into the real
action_log (fake "turned wifi off" / "volume up" entries on the owner's
Activity page, pushing real ones out), ~800 lines into the real
wave_system.log, a capture of the real screen into screenshots/, rewrote
model_router.json and appended to data/unmatched_utterances.jsonl.
tests/_phase4_support.py now gives the run - and every process a test starts -
its own temp data folder (WAVE_DATA_DIR), the unmatched-utterance log a temp
path, and pyautogui a screenshot() that never reads the screen; these tests
keep it that way.

Run: python -m unittest discover -s tests -p "test_no_real_data.py"
"""
import json
import logging
import os
import subprocess
import sys
import unittest

import _phase4_support as S
from settings import logging_config as lc
from settings.config import config

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP = os.path.abspath(S._TEST_DATA)


def _log_files():
    return [os.path.abspath(h.baseFilename) for h in logging.getLogger().handlers
            if isinstance(h, logging.FileHandler)]


class NoRealDataTests(unittest.TestCase):
    def test_the_data_folder_is_the_runs_temp_folder(self):
        self.assertEqual(os.path.abspath(config.DATA_DIR), TEMP)
        self.assertNotEqual(os.path.abspath(config.DATA_DIR), REPO)
        self.assertTrue(os.path.abspath(config.DB_PATH).startswith(TEMP + os.sep), config.DB_PATH)
        self.assertEqual(os.environ.get("WAVE_DATA_DIR"), S._TEST_DATA)      # what child processes inherit

    def test_the_log_is_written_in_the_temp_folder(self):
        self.assertEqual(_log_files(), [os.path.join(TEMP, lc.LOG_FILENAME)])
        marker = "tier61-log-isolation-marker"
        logging.getLogger("Tier61").warning(marker)
        for h in logging.getLogger().handlers:
            h.flush()
        with open(os.path.join(TEMP, lc.LOG_FILENAME), encoding="utf-8") as f:
            self.assertIn(marker, f.read())

    def test_importing_settings_config_again_does_not_take_the_log_back(self):
        lc.setup(os.path.join(REPO))          # what importing settings.config does - a no-op once configured
        self.assertNotIn(os.path.join(REPO, lc.LOG_FILENAME), _log_files())

    def test_the_unmatched_utterance_log_is_in_the_temp_folder(self):
        from brain import unmatched_log  # noqa: PLC0415
        self.assertTrue(os.path.abspath(unmatched_log.log_path()).startswith(TEMP + os.sep), unmatched_log.log_path())

    def test_a_screenshot_never_reads_the_real_screen(self):
        import pyautogui  # noqa: PLC0415
        path = os.path.join(TEMP, "tier61_shot.png")
        image = pyautogui.screenshot(path)
        self.addCleanup(os.remove, path)
        self.assertEqual(image.size, (64, 36))
        self.assertEqual(image.getextrema(), ((0, 0), (0, 0), (0, 0)))       # all black: nothing captured
        self.assertTrue(os.path.isfile(path))

    def test_a_process_a_test_starts_gets_the_temp_folder_too(self):
        code = ("import json, logging; from settings.config import config; "
                "print(json.dumps([config.DATA_DIR, [getattr(h, 'baseFilename', '') "
                "for h in logging.getLogger().handlers]]))")
        out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=120)
        data_dir, log_files = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(os.path.abspath(data_dir), TEMP, out.stderr[-2000:])
        self.assertTrue(all(os.path.abspath(p).startswith(TEMP + os.sep) for p in log_files if p), log_files)


if __name__ == "__main__":
    unittest.main()
