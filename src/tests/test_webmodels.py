import unittest

from jellyfin_api import webmodels as wm


class CardTests(unittest.TestCase):
    def test_movie_card(self):
        item = {"Id": "m1", "Type": "Movie", "Name": "Film", "ProductionYear": 1999, "ImageTags": {"Primary": "abc"}}
        card = wm.to_card(item, "http://h:8096/", 400, 80)
        self.assertEqual(card["type"], "video")
        self.assertEqual(card["subtitle"], "1999")
        self.assertFalse(card["wide"])
        self.assertTrue(card["image"].startswith("http://h:8096/Items/m1/Images/Primary?"))
        self.assertIn("maxHeight=400", card["image"])

    def test_episode_card_is_numbered_and_wide(self):
        item = {"Id": "e1", "Type": "Episode", "Name": "Pilot", "IndexNumber": 1, "SeriesName": "Show"}
        card = wm.to_card(item, "http://h")
        self.assertEqual(card["title"], "1. Pilot")
        self.assertEqual(card["subtitle"], "Show")
        self.assertTrue(card["wide"])
        self.assertEqual(card["image"], "")

    def test_folders_and_unsupported(self):
        self.assertEqual(wm.to_card({"Id": "s", "Type": "Series", "Name": "S"}, "http://h")["type"], "folder")
        self.assertEqual(wm.to_card({"Id": "c", "Type": "CollectionFolder", "Name": "Movies"}, "http://h")["type"], "folder")
        self.assertIsNone(wm.to_card({"Id": "a", "Type": "Audio", "Name": "Song"}, "http://h"))

    def test_sort(self):
        self.assertEqual(wm.sort_for_parent("Season")[1], "Ascending")
        self.assertEqual(wm.sort_for_parent("Series")[1], "Ascending")
        self.assertEqual(wm.sort_for_parent("CollectionFolder"), ("DateCreated", "Descending"))
        self.assertEqual(wm.sort_for_parent(None), ("DateCreated", "Descending"))


if __name__ == "__main__":
    unittest.main()


class ResumeTests(unittest.TestCase):
    def test_progress_and_resume_info(self):
        item = {"Id": "m", "Type": "Movie", "Name": "F", "RunTimeTicks": 6000 * 10_000_000,
                "UserData": {"PlaybackPositionTicks": 1500 * 10_000_000}}
        self.assertEqual(wm.watch_progress(item), 25)
        self.assertEqual(wm.resume_info(item), (1500.0, 6000.0))
        self.assertEqual(wm.to_card(item, "http://h")["progress"], 25)

    def test_nothing_saved(self):
        item = {"Id": "m", "Type": "Movie", "Name": "F", "RunTimeTicks": 100}
        self.assertEqual(wm.watch_progress(item), 0)
        self.assertEqual(wm.resume_info(item)[0], 0)

    def test_runtime_fallback_to_media_source(self):
        item = {"Id": "m", "MediaSources": [{"RunTimeTicks": 20_000_000}]}
        self.assertEqual(wm.resume_info(item), (0.0, 2.0))

    def test_row_cards_prefer_landscape_art_and_label_episodes(self):
        movie = {"Id": "m", "Type": "Movie", "Name": "F", "ImageTags": {"Primary": "p", "Thumb": "t"}}
        self.assertIn("/Images/Thumb?", wm.to_card(movie, "http://h", landscape=True)["image"])
        self.assertIn("/Images/Primary?", wm.to_card(movie, "http://h")["image"])
        backdrop = {"Id": "m", "Type": "Movie", "Name": "F", "ImageTags": {"Primary": "p"}, "BackdropImageTags": ["b"]}
        self.assertIn("/Images/Backdrop/0?", wm.to_card(backdrop, "http://h", landscape=True)["image"])
        ep = {"Id": "e", "Type": "Episode", "Name": "Pilot", "IndexNumber": 3, "ParentIndexNumber": 2, "ImageTags": {"Primary": "p"}}
        self.assertEqual(wm.to_card(ep, "http://h", landscape=True)["title"], "S2E3 - Pilot")
        self.assertEqual(wm.to_card(ep, "http://h")["title"], "3. Pilot")
        self.assertIn("/Images/Primary?", wm.to_card(ep, "http://h", landscape=True)["image"])
