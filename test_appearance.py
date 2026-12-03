import json
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QCoreApplication, QRect
from appearance import Appearance, THEMES, fit_window


class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'fixtures')
        self.root=Path(self.temp.name)
        self.file=self.root/'appearance.json'
        self.settings=Appearance(self.file)

    def tearDown(self):
        self.settings._timer.stop()
        self.temp.cleanup()

    def test_defaults_do_not_write_until_user_changes(self):
        self.assertEqual(self.settings.themeId,'smoke')
        self.assertEqual(len(self.settings.themes),6)
        self.assertFalse(self.file.exists())

    def test_every_preset_updates_palette_and_persists(self):
        for theme in THEMES:
            self.settings.selectTheme(theme['id']);self.settings.save()
            restored=Appearance(self.file)
            self.assertEqual(restored.accentColor,theme['accent'].upper())
            self.assertEqual(restored.palette['panel'],theme['panel'])

    def test_custom_settings_round_trip(self):
        for key,value in dict(accentColor='#aabbcc',windowOpacity=.82,glassOpacity=.73,glowStrength=.3,animationsEnabled=False,compactRows=True,backdropEnabled=False).items():
            self.assertTrue(self.settings.setOption(key,value))
        self.settings.save();restored=Appearance(self.file)
        self.assertEqual(restored.accentColor,'#AABBCC')
        self.assertEqual(restored.windowOpacity,.82)
        self.assertEqual(restored.glassOpacity,.73)
        self.assertEqual(restored.glowStrength,.3)
        self.assertFalse(restored.animationsEnabled)
        self.assertTrue(restored.compactRows)

    def test_invalid_types_and_nonfinite_numbers_rejected(self):
        for key,value in [('accentColor','red'),('accentColor','#00000000'),('themeId',[]),('windowOpacity',True),('glowStrength',float('nan')),('glowStrength',float('inf')),('animationsEnabled','false'),('uninstall','anything')]:
            self.assertFalse(self.settings.setOption(key,value),(key,value))
        self.assertEqual(self.settings.accentColor,'#B66BFF')

    def test_opacity_has_readable_lower_limit(self):
        self.settings.setOption('windowOpacity',.05)
        self.assertEqual(self.settings.windowOpacity,.75)
        self.settings.setOption('glassOpacity',2)
        self.assertEqual(self.settings.glassOpacity,1)

    def test_bad_settings_file_is_not_overwritten_on_load(self):
        self.file.write_text('{broken',encoding='utf-8')
        loaded=Appearance(self.file);loaded.save()
        self.assertEqual(loaded.themeId,'smoke')
        self.assertEqual(self.file.read_text(encoding='utf-8'),'{broken')

    def test_import_failure_is_atomic(self):
        incoming=self.root/'bad.json'
        incoming.write_text(json.dumps(dict(format='ClearSweep.Appearance',version=1,appearance=dict(accentColor='#112233',animationsEnabled='yes'))),encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))
        self.assertEqual(self.settings.accentColor,'#B66BFF')
        self.assertFalse(self.file.exists())

    def test_export_import_round_trip_excludes_geometry(self):
        self.settings.selectTheme('jade');self.settings.setOption('glowStrength',.36)
        self.settings._values['windowGeometry']=dict(x=90000,y=90000,width=1200,height=800)
        export=self.root/'theme.json'
        self.assertTrue(self.settings.exportFile(str(export)))
        blob=json.loads(export.read_text(encoding='utf-8'))
        self.assertNotIn('windowGeometry',blob['appearance'])
        self.settings.selectTheme('smoke')
        self.assertTrue(self.settings.importFile(str(export)))
        self.assertEqual(self.settings.themeId,'jade')
        self.assertEqual(self.settings.glowStrength,.36)

    def test_incompatible_theme_and_oversized_file_rejected(self):
        incoming=self.root/'bad.json'
        incoming.write_text(json.dumps(dict(format='ClearSweep.Appearance',version=2,appearance=dict(themeId='jade'))),encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))
        incoming.write_text(' '*65537,encoding='utf-8')
        self.assertFalse(self.settings.importFile(str(incoming)))

    def test_reset_preserves_window_position_and_general_settings(self):
        geometry=dict(x=20,y=30,width=1200,height=800)
        self.settings._values['windowGeometry']=geometry
        self.settings.setOption("language","zh-TW")
        self.settings.setOption("compactRows",True)
        self.settings.selectTheme('rose');self.settings.reset()
        self.assertEqual(self.settings.themeId,'smoke')
        self.assertEqual(self.settings.windowOpacity,1)
        self.assertEqual(self.settings._values['windowGeometry'],geometry)
        self.assertEqual(self.settings.language,"zh-TW")
        self.assertTrue(self.settings.compactRows)

    def test_save_error_keeps_settings_for_retry(self):
        occupied=self.root/'not-a-folder';occupied.write_text('data')
        loaded=Appearance(occupied/'settings.json')
        loaded.selectTheme('ice');loaded.save()
        self.assertIn('保存失败',loaded.saveMessage)
        self.assertTrue(loaded._dirty)
        self.assertEqual(loaded.themeId,'ice')

    def test_first_launch_centers_inside_one_of_two_monitors(self):
        for screen in [QRect(0,0,1920,1040),QRect(1920,0,1920,1040),QRect(-1600,120,1600,860)]:
            rectangle=fit_window({},screen)
            self.assertTrue(screen.contains(rectangle))
            self.assertLessEqual(abs(rectangle.center().x()-screen.center().x()),1)

    def test_straddled_saved_window_is_clamped_to_selected_monitor(self):
        screen=QRect(1920,0,1920,1040)
        rectangle=fit_window(dict(x=1400,y=100,width=1380,height=860),screen)
        self.assertTrue(screen.contains(rectangle))
        self.assertGreater(rectangle.x(),1920)

    def test_small_work_area_and_disconnected_monitor(self):
        screen=QRect(0,0,1024,720)
        rectangle=fit_window(dict(x=90000,y=90000,width=1380,height=860),screen)
        self.assertTrue(screen.contains(rectangle))
        self.assertLessEqual(rectangle.width(),1000)
        self.assertLessEqual(rectangle.height(),696)


if __name__=='__main__':unittest.main(verbosity=2)
