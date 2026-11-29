import unittest
from urllib.parse import urlparse, parse_qs

from jellyfin_api import playback as pb

ITEM = {
    "Id": "item1", "Name": "Some Movie",
    "MediaSources": [{
        "Id": "src1", "Container": "mkv",
        "MediaStreams": [
            {"Type": "Video", "Index": 0, "Codec": "hevc"},
            {"Type": "Audio", "Index": 1, "Language": "eng", "DisplayTitle": "English - DTS 5.1", "IsDefault": True},
            {"Type": "Audio", "Index": 2, "Language": "spa", "DisplayTitle": "Spanish - AC3 5.1"},
            {"Type": "Subtitle", "Index": 3, "Language": "eng", "DisplayTitle": "English - Forced - SUBRIP", "IsForced": True},
            {"Type": "Subtitle", "Index": 4, "Language": "eng", "DisplayTitle": "English - SUBRIP"},
            {"Type": "Subtitle", "Index": 5, "Language": "spa", "DisplayTitle": "Spanish - PGSSUB"},
            {"Type": "Subtitle", "Index": 6, "Language": "und", "IsExternal": True, "Title": "Commentary"},
        ],
    }],
}


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.media = pb.parse_media_info(ITEM)

    def test_tracks(self):
        self.assertEqual([t.index for t in self.media.audio], [1, 2])
        self.assertEqual([t.index for t in self.media.subtitles], [3, 4, 5, 6])
        self.assertEqual(self.media.media_source_id, "src1")
        self.assertEqual(self.media.default_audio_index, 1)

    def test_unknown_language_and_external_label(self):
        track = self.media.get_subtitle(6)
        self.assertEqual(track.language, "")
        self.assertIn("external", track.label)

    def test_language_match_prefers_full_over_forced(self):
        self.assertEqual(pb.find_by_language(self.media.subtitles, "eng").index, 4)
        self.assertIsNone(pb.find_by_language(self.media.subtitles, "fre"))
        self.assertIsNone(pb.find_by_language(self.media.subtitles, ""))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.media = pb.parse_media_info(ITEM)

    def test_asks_when_nothing_remembered(self):
        sel = pb.resolve_selection(self.media, None, None, None, None)
        self.assertTrue(sel.ask_audio)
        self.assertFalse(sel.complete)

    def test_remembered_languages_skip_prompts(self):
        sel = pb.resolve_selection(self.media, None, None, "spa", "spa")
        self.assertEqual((sel.audio, sel.subtitle, sel.complete), (2, 5, True))

    def test_remembered_no_subtitles(self):
        sel = pb.resolve_selection(self.media, 1, None, None, pb.NO_PREFERENCE)
        self.assertEqual((sel.audio, sel.subtitle, sel.complete), (1, pb.NO_SUBTITLE, True))

    def test_explicit_choice_wins(self):
        sel = pb.resolve_selection(self.media, 2, 4, "eng", "spa")
        self.assertEqual((sel.audio, sel.subtitle, sel.complete), (2, 4, True))

    def test_subtitle_prompt_keeps_audio(self):
        sel = pb.resolve_selection(self.media, 1, None, None, None)
        self.assertEqual((sel.audio, sel.ask_subtitle, sel.ask_audio), (1, True, False))

    def test_no_tracks_at_all(self):
        media = pb.parse_media_info({"Id": "x", "Name": "n", "MediaSources": [{"Id": "s", "MediaStreams": []}]})
        sel = pb.resolve_selection(media, None, None, None, None)
        self.assertTrue(sel.complete)
        self.assertEqual(sel.subtitle, pb.NO_SUBTITLE)

    def test_single_audio_and_subs_asks_only_subtitles(self):
        item = {"Id": "x", "Name": "n", "MediaSources": [{"Id": "s", "MediaStreams": [
            {"Type": "Audio", "Index": 1, "Language": "eng"},
            {"Type": "Subtitle", "Index": 2, "Language": "eng"},
        ]}]}
        sel = pb.resolve_selection(pb.parse_media_info(item), None, None, None, None)
        self.assertEqual((sel.audio, sel.ask_audio, sel.ask_subtitle), (1, False, True))


class UrlTests(unittest.TestCase):
    def setUp(self):
        self.media = pb.parse_media_info(ITEM)

    def hls(self, audio, sub):
        url = pb.build_hls_url("http://192.168.0.232:8096/", "TOKEN", self.media, "dev1", audio, sub,
                               "h264", "aac,mp3,ac3", 20_000_000, 2, play_session_id="ps")
        parsed = urlparse(url)
        return parsed, {k: v[0] for k, v in parse_qs(parsed.query).items()}

    def test_hls_with_burned_subtitle(self):
        parsed, q = self.hls(2, 5)
        self.assertEqual(parsed.path, "/Videos/item1/master.m3u8")
        self.assertEqual(q["api_key"], "TOKEN")
        self.assertEqual(q["SubtitleStreamIndex"], "5")
        self.assertEqual(q["SubtitleMethod"], "Encode")
        self.assertEqual(q["AudioStreamIndex"], "2")
        self.assertEqual(q["VideoCodec"], "h264")
        self.assertEqual(q["MediaSourceId"], "src1")

    def test_hls_without_subtitle_has_no_subtitle_params(self):
        _, q = self.hls(1, pb.NO_SUBTITLE)
        self.assertNotIn("SubtitleStreamIndex", q)
        self.assertNotIn("SubtitleMethod", q)

    def test_direct_url_is_authenticated(self):
        url = pb.build_direct_url("http://h:8096", "TOKEN", self.media, "dev1")
        q = parse_qs(urlparse(url).query)
        self.assertEqual(q["api_key"], ["TOKEN"])
        self.assertEqual(q["static"], ["true"])

    def test_needs_transcode(self):
        self.assertFalse(pb.needs_transcode(self.media, 1, pb.NO_SUBTITLE))
        self.assertTrue(pb.needs_transcode(self.media, 2, pb.NO_SUBTITLE))
        self.assertTrue(pb.needs_transcode(self.media, 1, 4))



class AudioBitrateTests(unittest.TestCase):
    def test_multichannel_gets_higher_audio_bitrate(self):
        media = pb.parse_media_info(ITEM)
        stereo = parse_qs(urlparse(pb.build_hls_url("http://h", "T", media, "d", 1, pb.NO_SUBTITLE, "h264", "aac", 1, 2)).query)
        surround = parse_qs(urlparse(pb.build_hls_url("http://h", "T", media, "d", 1, pb.NO_SUBTITLE, "h264", "aac", 1, 6)).query)
        self.assertEqual(stereo["AudioBitRate"], ["192000"])
        self.assertEqual(surround["AudioBitRate"], ["384000"])


class ReportTests(unittest.TestCase):
    def test_payload(self):
        p = pb.build_report_payload("item1", "src1", "ps", 90.5, True, 2, 5)
        self.assertEqual(p["PositionTicks"], 905_000_000)
        self.assertEqual(p["PlaySessionId"], "ps")
        self.assertEqual(p["AudioStreamIndex"], 2)
        self.assertEqual(p["SubtitleStreamIndex"], 5)
        self.assertTrue(p["IsPaused"])
        self.assertEqual(p["PlayMethod"], "Transcode")

    def test_no_subtitle_and_negative_position(self):
        p = pb.build_report_payload("i", "s", "p", -3, False, None, pb.NO_SUBTITLE)
        self.assertEqual(p["PositionTicks"], 0)
        self.assertNotIn("SubtitleStreamIndex", p)
        self.assertNotIn("AudioStreamIndex", p)


if __name__ == "__main__":
    unittest.main()
