"""Specialist workers for the Talent Guard workbench."""

from .workers import AudioAgent, CrossModalAgent, ResumeAgent, VideoAgent

__all__ = ["ResumeAgent", "VideoAgent", "AudioAgent", "CrossModalAgent"]
