"""Tier 70 - the cloned voice is rendered on the GPU.

The owner: the reply's text comes quickly, but Wave speaks it a while later.
Wave's log said why: on the CPU XTTS-v2 took 2-3 seconds per second of
speech ("Voice clone: 5.9s of audio in 16.1s"), so a reply's first sentence
was heard ~16 s after its text. Wave's own environment has PyTorch for the
CPU only; the lifelike avatar's environment (AVATAR_LIVE_PYTHON) has CUDA
PyTorch, and with Wave's own packages after its own it runs XTTS-v2 on the
RTX 3050 at ~0.4 s per second of speech. All offline: fake processes, a
fake worker, made-up paths.
"""
import io
import os
import sys
import unittest
from unittest import mock

import _phase4_support as S
import test_tier25_voice_clone as t25


class WorkerPythonTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_client
        self.cc = clone_client
        self.tmp = S.make_tmpdir(self)
        self.gpu = os.path.join(self.tmp, "gpu_env", "Scripts", "python.exe")
        os.makedirs(os.path.dirname(self.gpu))
        open(self.gpu, "wb").close()

    def test_auto_takes_the_gpu_environment_unless_the_cpu_is_asked_for(self):
        self.assertEqual(self.cc.worker_python("auto", "auto", self.gpu), self.gpu)
        self.assertEqual(self.cc.worker_python("auto", "cuda", self.gpu), self.gpu)
        self.assertIsNone(self.cc.worker_python("auto", "cpu", self.gpu))
        self.assertIsNone(self.cc.worker_python("auto", "auto", ""))
        self.assertIsNone(self.cc.worker_python("auto", "auto", os.path.join(self.tmp, "missing", "python.exe")))

    def test_waves_own_python_when_asked_or_when_it_is_the_same_one(self):
        for setting in ("", "wave", "  "):
            self.assertIsNone(self.cc.worker_python(setting, "auto", self.gpu))
        self.assertIsNone(self.cc.worker_python(sys.executable, "auto", ""))

    def test_a_python_named_outright_and_a_windowed_one_swapped_for_its_console_twin(self):
        self.assertEqual(self.cc.worker_python('"' + self.gpu + '"', "auto", ""), self.gpu)
        windowed = os.path.join(os.path.dirname(self.gpu), "pythonw.exe")
        open(windowed, "wb").close()
        self.assertEqual(self.cc.worker_python(windowed, "auto", ""), self.gpu)


class WorkerCommandTests(unittest.TestCase):
    def _command(self, **kw):
        from voice import clone_client
        proc = clone_client.CloneVoiceProcess("xtts_v2", "voice.wav", device="auto",
                                              log_path=os.path.join(S.make_tmpdir(self), "l.log"), **kw)
        with mock.patch.object(clone_client.clone_licence, "accepted", return_value=None), \
                mock.patch.object(clone_client.subprocess, "Popen", side_effect=OSError("simulated")) as popen:
            with self.assertRaises(clone_client.CloneProcessError):
                proc.start(timeout=1)
        return popen.call_args[0][0], clone_client

    def test_another_python_gets_waves_packages_after_its_own(self):
        command, cc = self._command(python=r"D:\made_up_env\Scripts\python.exe")
        self.assertEqual(command[0], r"D:\made_up_env\Scripts\python.exe")
        self.assertEqual(command[-2:], ["--site-packages", cc.wave_site_packages()])
        self.assertTrue(os.path.isdir(cc.wave_site_packages()))

    def test_waves_own_python_needs_nothing_more(self):
        command, cc = self._command()
        self.assertEqual(command[0], cc._python_executable())
        self.assertNotIn("--site-packages", command)


class WorkerSitePackagesTests(unittest.TestCase):
    def test_the_folder_is_added_after_the_pythons_own(self):
        from voice import clone_worker
        folder = os.path.join(S.make_tmpdir(self), "made_up_site_packages")
        before = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), before))

        class _Voice:
            device, sample_rate, temperature, trim_reference = "cpu", 24000, None, False

            def set_reference(self, path):
                pass

        code = clone_worker.main(["--model", "xtts", "--reference", "voice.wav", "--site-packages", folder],
                                 stdin=io.BytesIO(b""), stdout=io.BytesIO(), load=lambda name, device: _Voice())
        self.assertEqual(code, 0)
        self.assertEqual(sys.path[-1], folder)
        self.assertEqual(sys.path[:len(before)], before)


def _process_cls(record, fail_with_python=True):
    class _Process:
        def __init__(self, model_name, reference_path, device="auto", temperature=None, trim_reference=False,
                     python=None):
            self.python = python
            self.alive, self.reference_path = True, reference_path
            record.append(python)

        def start(self):
            if self.python is not None and fail_with_python:
                raise RuntimeError("simulated: that environment's PyTorch couldn't load coqui-tts")
            return {"ready": True, "device": "cuda" if self.python else "cpu", "load_s": 1.0, "latents_s": 0.1}

        def close(self):
            self.alive = False

    return _Process


class EngineStartTests(t25._BaseCloneTestCase):
    def _start(self, gpu, record, fail_with_python):
        with self._cfg(TTS_CLONE_PYTHON="auto", TTS_CLONE_DEVICE="auto", AVATAR_LIVE_PYTHON=gpu), \
                mock.patch.object(self.ttsmod, "HAS_COQUI_TTS", True), \
                mock.patch.object(self.ttsmod, "CloneVoiceProcess", _process_cls(record, fail_with_python)):
            return self.engine._get_clone_engine()

    def _gpu_python(self):
        gpu = os.path.join(self.tmpdir, "gpu_env", "Scripts", "python.exe")
        os.makedirs(os.path.dirname(gpu))
        open(gpu, "wb").close()
        return gpu

    def test_the_gpu_environment_is_tried_first(self):
        record = []
        engine = self._start(self._gpu_python(), record, fail_with_python=False)
        self.assertEqual(len(record), 1)
        self.assertIsNotNone(record[0])
        self.assertIsNotNone(engine)

    def test_if_it_doesnt_start_waves_own_python_does(self):
        record = []
        with self.assertLogs("TTS", level="WARNING") as logs:
            engine = self._start(self._gpu_python(), record, fail_with_python=True)
        self.assertEqual(len(record), 2)
        self.assertIsNone(record[1])
        self.assertIsNotNone(engine)
        self.assertFalse(self.engine._clone_load_failed)
        self.assertTrue(any("Wave's own Python (CPU)" in line for line in logs.output))

    def test_no_gpu_environment_means_one_start_as_before(self):
        record = []
        self.assertIsNotNone(self._start("", record, fail_with_python=True))
        self.assertEqual(record, [None])


if __name__ == "__main__":
    unittest.main()
