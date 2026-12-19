"""Ears must hear known test signals correctly before it is trusted on music.

Copied from sonic-bin tests/test_ears.py (9 Dec 2026); the tests that need sonic-bin's engine
(offline renders, live tap, event chunks, dream sources) stay there."""
import json
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

from ears import features as fx

SR = 48000
rng = np.random.default_rng(7)


def stereo(m):
    return np.column_stack([m, m]).astype(np.float32)


def sine(hz, secs, amp=0.3):
    t = np.arange(int(secs * SR)) / SR
    return amp * np.sin(2 * np.pi * hz * t)


class TestKnownSignals(unittest.TestCase):
    def test_sine_sweep_raises_the_centroid(self):
        secs = 10
        t = np.arange(secs * SR) / SR
        f0, f1 = 100, 10000
        phase = 2 * np.pi * f0 * secs / np.log(f1 / f0) * (np.exp(t / secs * np.log(f1 / f0)) - 1)
        F = fx.analyse(stereo(0.3 * np.sin(phase)), SR)
        c = np.array(F["series"]["centroid"], float)
        c = c[np.isfinite(c)]
        self.assertGreater(np.corrcoef(np.arange(len(c)), np.log(c))[0, 1], 0.98)   # rises steadily
        self.assertLess(np.median(c[:5]), 200)
        self.assertGreater(np.median(c[-5:]), 7000)

    def test_click_train_density_and_periodicity(self):
        x = np.zeros(10 * SR)
        pos = np.arange(0, 10 * SR, 6000) + 1000               # 8 per second
        x[pos] = 0.5
        F = fx.analyse(stereo(x), SR)
        rh = F["summary"]["rhythm"]
        self.assertEqual(rh["count"], len(pos))
        self.assertAlmostEqual(rh["per_second"], 8.0, delta=0.1)
        self.assertAlmostEqual(rh["periods"][0]["lag_s"], 0.125, delta=0.003)
        self.assertGreater(rh["regularity"], 0.8)
        self.assertEqual(F["summary"]["onset_kinds"]["click"], len(pos))
        got = np.array([o["sample"] for o in F["onsets"]])
        self.assertEqual(int(np.max(np.abs(got - pos))), 0)    # sample-exact

    def test_clicks_under_a_loud_sustained_tone(self):
        x = sine(1000, 6, 0.3) + sine(14000, 6, 0.05)
        pos = np.arange(SR // 4, 6 * SR - 100, SR // 2)
        x[pos] += 0.3
        F = fx.analyse(stereo(x), SR)
        got = np.array([o["sample"] for o in F["onsets"] if o["sample"] > 1000])
        self.assertEqual(len(got), len(pos))
        self.assertLessEqual(int(np.max(np.abs(got - pos))), 1)

    def test_white_noise_reads_as_flat(self):
        F = fx.analyse(np.column_stack([rng.uniform(-0.3, 0.3, 8 * SR), rng.uniform(-0.3, 0.3, 8 * SR)]).astype(np.float32), SR)
        s = F["summary"]
        self.assertGreater(s["spectrum"]["flatness_median"], 0.4)
        self.assertLess(abs(s["stereo"]["correlation"]), 0.05)          # independent channels
        self.assertAlmostEqual(s["stereo"]["width"], 0.5, delta=0.05)
        tone = fx.analyse(stereo(sine(1000, 4)), SR)["summary"]
        self.assertLess(tone["spectrum"]["flatness_median"], 0.01)
        self.assertGreater(tone["stereo"]["correlation"], 0.99)          # mono
        self.assertLess(tone["stereo"]["width"], 0.01)

    def test_hard_panned_tone_and_clicks_read_one_sided(self):
        x = np.zeros((4 * SR, 2), np.float32)
        x[:, 0] = sine(1000, 4)
        s = fx.analyse(x, SR)["summary"]
        self.assertLess(s["stereo"]["pan"], -0.99)
        y = np.zeros((4 * SR, 2), np.float32)
        y[np.arange(10, 4 * SR, SR // 2), 1] = 0.5                     # clicks hard right only
        F = fx.analyse(y, SR)
        self.assertTrue(all(o["pan"] > 0.99 for o in F["onsets"]))

    def test_silent_gap_measured_to_the_right_length(self):
        a = rng.uniform(-0.2, 0.2, 2 * SR)
        x = np.concatenate([a, np.zeros(int(0.25 * SR)), a])
        cuts = fx.analyse(stereo(x), SR)["summary"]["silence"]["cuts"]
        self.assertEqual(len(cuts), 1)
        self.assertAlmostEqual(cuts[0]["t"], 2.0, delta=0.001)
        self.assertAlmostEqual(cuts[0]["ms"], 250.0, delta=0.1)

    def test_loudness_calibration(self):
        # a 1 kHz sine at -20 dBFS in both channels reads -20 LUFS (ITU-R BS.1770)
        s = fx.analyse(stereo(sine(1000, 6, 0.1)), SR)["summary"]
        self.assertAlmostEqual(s["loudness"]["lufs_integrated"], -20.0, delta=0.2)
        self.assertAlmostEqual(s["loudness"]["crest_db"], 3.0, delta=0.1)   # a sine's crest factor

    def test_beating_pair_and_partials(self):
        s = fx.analyse(stereo(sine(1000, 12, 0.2) + sine(1003, 12, 0.2)), SR)["summary"]
        b = s["pitch"]["beating"]
        self.assertTrue(b)
        self.assertAlmostEqual(b[0]["rate"], 3.0, delta=0.05)
        self.assertGreater(b[0]["depth"], 0.9)
        p = fx.analyse(stereo(sine(440, 6, 0.2) + sine(2000, 6, 0.1)), SR)["summary"]["pitch"]
        hz = [g["hz"] for g in p["partials"]]
        self.assertTrue(any(abs(h - 440) < 1 for h in hz) and any(abs(h - 2000) < 2 for h in hz))
        self.assertFalse(p["beating"])                                   # steady tones do not beat

    def test_stereo_flip_found(self):
        x = np.zeros((10 * SR, 2), np.float32)
        x[: 5 * SR, 0] = sine(1000, 5)
        x[: 5 * SR, 1] = sine(1003, 5)                                   # split: one tone per ear
        m = sine(1000, 5) + sine(1003, 5)
        x[5 * SR:, 0] = x[5 * SR:, 1] = 0.5 * m                          # then mono
        flips = fx.analyse(x, SR)["summary"]["stereo"]["flips"]
        self.assertEqual(len(flips), 1)
        self.assertAlmostEqual(flips[0], 5.0, delta=0.3)

    def test_onset_kinds(self):
        x = np.zeros(6 * SR)
        x[SR] = 0.5                                                       # click
        x[2 * SR:2 * SR + 480] = rng.uniform(-0.3, 0.3, 480)              # 10 ms noise burst
        t = np.arange(4800) / SR
        x[3 * SR:3 * SR + 4800] = 0.3 * np.sin(2 * np.pi * 800 * t) * np.minimum(1, np.arange(4800) / 48)   # tone
        on = fx.analyse(stereo(x), SR)["onsets"]
        self.assertEqual([o["kind"] for o in on], ["click", "noise", "tone"])
        self.assertAlmostEqual(on[2]["hz"], 800, delta=10)
        self.assertAlmostEqual(on[1]["length_ms"], 10, delta=2)

    def test_repetition_and_novelty(self):
        bar = np.concatenate([sine(500, 0.5), sine(1500, 0.5)])
        rep = np.tile(bar, 10)                                            # repeats every 1 s
        st = fx.analyse(stereo(rep), SR)["summary"]["structure"]
        self.assertGreater(st["repetition"], 0.9)
        self.assertAlmostEqual(st["repeat_lags"][0]["lag_s"] % 1.0, 0.0, delta=0.01)
        change = np.concatenate([sine(300, 6), rng.uniform(-0.3, 0.3, 6 * SR)])   # one big change at 6 s
        b = fx.analyse(stereo(change), SR)["summary"]["structure"]["boundaries"]
        self.assertTrue(any(abs(x - 6.0) <= 0.5 for x in b))

    def test_silence_still_gets_its_summary_sentences(self):
        from ears import describe
        from ears.capture import Capture
        cap = Capture(np.zeros((2 * SR, 2), np.float32), SR, "file", "silent")
        F = fx.analyse(cap.audio, cap.sr)
        self.assertTrue(describe.bullets(F, cap))


class TestS4Measures(unittest.TestCase):
    """The s4 measures in analyse()'s summary (docs/ears.md)."""
    def test_low_correlation_reads_the_bass_alone(self):
        from tests import s4_signals as S
        t = S.t_(20)
        low = 0.1 * np.sin(2 * np.pi * 80 * t)
        wide = np.column_stack([0.3 * S.band_noise(20, 1500, 2500, 1), 0.3 * S.band_noise(20, 1500, 2500, 2)])
        st = fx.analyse((wide + np.column_stack([low, low])).astype(np.float32), SR)["summary"]["stereo"]
        self.assertGreater(st["low_correlation"], 0.9)                 # the bass is mono ...
        self.assertGreater(st["width"], 0.4)                           # ... under a wide top
        st = fx.analyse(np.column_stack([low, -low]).astype(np.float32), SR)["summary"]["stereo"]
        self.assertLess(st["low_correlation"], -0.8)

    def test_swell_and_loudness_range_and_jumps(self):
        from tests import s4_signals as S
        ld = fx.analyse(S.pad(60, swell_db=10.0), SR)["summary"]["loudness"]
        self.assertGreater(ld["lra_lu"], 6.0)                          # a 10 dB swell, 10-90th percentile
        self.assertGreater(ld["swell_lu"], 3.0)                        # the slow curve moves too
        self.assertLess(ld["max_jump_db"], 2.0)                        # smoothly
        c = S.clicks(30) + 0.01 * np.sin(2 * np.pi * 220 * S.t_(30))
        self.assertGreater(fx.analyse(stereo(c), SR)["summary"]["loudness"]["max_jump_db"], 10.0)

    def test_sub_and_air_shares(self):
        from tests import s4_signals as S
        sub = fx.analyse(stereo(sine(18, 10) + sine(220, 10, 0.1)), SR)["summary"]["spectrum"]
        self.assertGreater(sub["sub25_share"], 0.5)
        air = fx.analyse(stereo(S.band_noise(10, 11000, 20000, 3) * 0.2 + sine(220, 10, 0.05)), SR)["summary"]["spectrum"]
        self.assertGreater(air["air10k_share"], 0.5)
        self.assertLess(air["sub25_share"], 0.01)

    def test_timbral_motion(self):
        t = np.arange(int(30 * SR)) / SR
        sweep = 0.2 * np.sin(2 * np.pi * np.cumsum(300 * 2 ** (2 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 15)))) / SR)
        moving = fx.analyse(stereo(sweep), SR)["summary"]["spectrum"]["timbral_motion_oct"]
        still = fx.analyse(stereo(sine(440, 30)), SR)["summary"]["spectrum"]["timbral_motion_oct"]
        self.assertGreater(moving, 1.0)
        self.assertLess(still, 0.15)


class TestPrune(unittest.TestCase):
    def test_old_audio_goes_everything_else_stays(self):
        from ears.session import prune
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("20261120-120000_old", "20261201-120000_new"):
                (root / name).mkdir()
                (root / name / "audio.wav").write_bytes(b"x" * 1000)
                (root / name / "summary.md").write_text("s")
            now = time.mktime(time.strptime("20261202-120000", "%Y%m%d-%H%M%S"))
            n, mb = prune(7, root, now)
            self.assertEqual(n, 1)
            self.assertFalse((root / "20261120-120000_old" / "audio.wav").exists())
            self.assertTrue((root / "20261120-120000_old" / "summary.md").exists())
            self.assertTrue((root / "20261201-120000_new" / "audio.wav").exists())


    def test_sessions_with_a_keep_file_keep_their_audio(self):
        from ears.session import protected, prune
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = ("20261120-120000_plain", "20261120-130000_kept")
            for name in names:
                (root / name).mkdir()
                (root / name / "audio.wav").write_bytes(b"x" * 1000)
            (root / names[1] / "keep").write_text("kept")
            keep = protected(names, root)
            self.assertEqual(keep, {names[1]})
            now = time.mktime(time.strptime("20261202-120000", "%Y%m%d-%H%M%S"))
            n, mb = prune(7, root, now, keep)
            self.assertEqual(n, 1)
            self.assertTrue((root / names[1] / "audio.wav").exists())


class TestFilesAndSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        from ears import session
        self._old = session.SESSIONS
        session.SESSIONS = self.dir / "sessions"
        from ears import compare
        self._oldc = compare.COMPARE_DIR
        compare.COMPARE_DIR = self.dir / "compare"

    def tearDown(self):
        from ears import session, compare
        session.SESSIONS, compare.COMPARE_DIR = self._old, self._oldc
        self.tmp.cleanup()

    def clicks(self, per_s, secs=6.0):
        x = np.zeros(int(secs * SR))
        x[(np.arange(0, secs, 1 / per_s) * SR).astype(int)] = 0.8
        return stereo(x + sine(220, secs, 0.05))

    def test_any_format_is_read_and_trimmed(self):
        import shutil
        import subprocess
        from scipy.io import wavfile
        from ears.capture import from_file
        wav = self.dir / "a.wav"
        wavfile.write(wav, SR, self.clicks(4, 8))
        cap = from_file(str(wav), start=2, seconds=3)
        self.assertAlmostEqual(cap.seconds, 3.0, places=3)
        if shutil.which("ffmpeg"):
            flac = self.dir / "a.flac"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), str(flac)], check=True)
            cap = from_file(str(flac), seconds=5)
            self.assertAlmostEqual(cap.seconds, 5.0, places=2)
            F = fx.analyse(cap.audio, cap.sr)
            self.assertAlmostEqual(F["summary"]["rhythm"]["per_second"], 4.0, delta=0.3)

    def test_eight_bit_unsigned_wav_reads_at_its_true_level(self):
        from scipy.io import wavfile
        from ears.capture import from_wav
        u8 = np.round(sine(440, 1.0, 0.5) * 127 + 128).astype(np.uint8)
        wav = self.dir / "tone8.wav"
        wavfile.write(wav, SR, np.column_stack([u8, u8]))
        cap = from_wav(str(wav))
        self.assertAlmostEqual(float(np.abs(cap.audio).max()), 0.5, delta=0.02)

    def test_an_ambiguous_session_name_is_refused(self):
        from ears import session
        for name in ("20261120-120000_take", "20261121-120000_take"):
            (session.SESSIONS / name).mkdir(parents=True)
            (session.SESSIONS / name / "features.json").write_text("{}")
        with self.assertRaises(SystemExit):
            session.resolve("take")
        self.assertEqual(session.resolve("20261121").name, "20261121-120000_take")

    def test_a_full_session_name_resolves_to_its_own_folder_even_with_a_suffixed_twin(self):
        from ears import session
        for name in ("20261122-120000_twin", "20261122-120000_twin-2"):
            (session.SESSIONS / name).mkdir(parents=True)
            (session.SESSIONS / name / "features.json").write_text("{}")
        self.assertEqual(session.resolve("20261122-120000_twin").name, "20261122-120000_twin")
        self.assertEqual(session.resolve("20261122-120000_twin-2").name, "20261122-120000_twin-2")

    def test_keep_says_so_when_the_audio_is_already_pruned(self):
        from ears import session
        from ears.__main__ import main
        d = session.SESSIONS / "20200103-000000_pruned"
        d.mkdir(parents=True)
        (d / "features.json").write_text("{}")
        self.assertEqual(main(["keep", "pruned"]), 1)
        self.assertFalse((d / "keep").exists())

    def test_session_files_and_compare(self):
        from ears import session, compare as cmp
        from ears.capture import Capture
        a = session.save(Capture(self.clicks(8), SR, "file", "eight"), "unittest-a")
        b = session.save(Capture(self.clicks(2), SR, "file", "two"), "unittest-b")
        for f in ("audio.wav", "capture.json", "features.json", "aspects.json", "summary.md",
                  "spectrogram.png", "waveform.png", "features.png", "selfsimilarity.png", "stereo_rhythm.png"):
            self.assertTrue((a / f).exists(), f)
        self.assertNotIn("error", json.loads((a / "aspects.json").read_text()))
        out = cmp.compare(str(a), str(b), "unittest")
        md = (out / "compare.md").read_text()
        self.assertIn("sparser", md)


class OddFiles(unittest.TestCase):
    def test_a_flipped_channel_and_a_broken_sample_still_give_numbers(self):
        import contextlib, io, tempfile
        import numpy as np
        from scipy.io import wavfile
        from ears import capture, features
        tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000).astype(np.float32)
        flipped = features.analyse(np.column_stack([tone, -tone]), 48000)
        same = features.analyse(np.column_stack([tone, tone]), 48000)
        self.assertAlmostEqual(flipped["summary"]["spectrum"]["centroid_hz"], same["summary"]["spectrum"]["centroid_hz"], delta=1)
        tone[1000] = np.nan
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()) as err:
            wavfile.write(f"{tmp}/a.wav", 48000, np.column_stack([tone, tone]))
            x = capture.from_wav(f"{tmp}/a.wav").audio
        self.assertTrue(np.isfinite(x).all())
        self.assertIn("2 broken samples", err.getvalue())


if __name__ == "__main__":
    unittest.main()
