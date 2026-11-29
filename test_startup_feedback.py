import sys
import unittest
from unittest.mock import Mock, patch
from startup_feedback import report_stage, close_splash


class StartupFeedbackTests(unittest.TestCase):
    def test_source_execution_does_not_load_splash(self):
        with patch.object(sys,'frozen',False,create=True),patch.dict(sys.modules,{'pyi_splash':None}):
            self.assertFalse(report_stage('components'));close_splash()

    def test_real_milestones_are_sent_to_bootloader(self):
        splash=Mock()
        with patch.object(sys,'frozen',True,create=True),patch.dict(sys.modules,{'pyi_splash':splash}):
            for stage in ('components','interface','window'):self.assertTrue(report_stage(stage))
            self.assertEqual([c.args[0] for c in splash.update_text.call_args_list],['cs:components','cs:interface','cs:window'])
            close_splash();splash.close.assert_called_once_with()

    def test_unknown_stage_is_rejected(self):
        with self.assertRaises(ValueError):report_stage('100 percent')

    def test_unavailable_splash_cannot_break_startup(self):
        splash=Mock();splash.update_text.side_effect=RuntimeError('unavailable');splash.close.side_effect=OSError('closed')
        with patch.object(sys,'frozen',True,create=True),patch.dict(sys.modules,{'pyi_splash':splash}):
            self.assertFalse(report_stage('components'));close_splash()


if __name__=='__main__':unittest.main(verbosity=2)
