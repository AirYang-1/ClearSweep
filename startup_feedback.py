"""Report real startup milestones before the expensive Qt imports begin."""
import sys

STAGES=('components','interface','window')


def report_stage(stage):
    if stage not in STAGES:raise ValueError('Unknown startup stage: '+stage)
    if not getattr(sys,'frozen',False):return False
    try:
        import pyi_splash
        pyi_splash.update_text('cs:'+stage)
        return True
    except (ImportError,RuntimeError,OSError):return False


def close_splash():
    if not getattr(sys,'frozen',False):return
    try:
        import pyi_splash
        pyi_splash.close()
    except (ImportError,RuntimeError,OSError):pass
