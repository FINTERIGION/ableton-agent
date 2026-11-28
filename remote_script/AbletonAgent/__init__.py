"""AbletonAgent — Modular Python 3.11 Remote Script for Ableton Live 12.1+."""

SCRIPT_VERSION = "0.1.0"
PROTOCOL_VERSION = 1


def create_instance(c_instance):
    """Ableton Live Control Surface entry point."""
    from .control_surface import AbletonAgentControlSurface

    return AbletonAgentControlSurface(c_instance)
