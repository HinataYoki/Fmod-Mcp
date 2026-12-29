# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
# Read-side context-size caps — protect the calling model's context window,
# not FMOD's responsiveness.
MAX_OBJECTS_READ = 500  # `*_get_all` style listing ceilings
MAX_SOUNDS_READ = 1000  # instruments/sounds per event listing

# Write-side hard ceilings for single-call operations, mirroring Reaper-MCP's
# conservative per-call limits. Large batch scripts block Studio's main thread
# while they run — keep any one command small.
MAX_BATCH_CREATE = 100  # events/instruments created per call
MAX_NAME_LENGTH = 200  # FMOD shouldn't accept unbounded names either

# Automation curves: a parameter-driven crossfade is typically a handful of
# points (map parameter -> db), so this cap is generous while keeping a single
# batch small enough not to pin Studio's main thread.
MAX_AUTOMATION_POINTS = 100

# A wrong type name alerts immediately rather than creating a broken object.
ALLOWED_CREATE_TYPES = frozenset(
    {
        "Event",
        "EventFolder",
        "AssetFolder",
        "Bank",
        "MixerGroup",
        "MixerVCA",
        "Snapshot",
        "Preset",
        "Parameter",
        "GameParameterSetup",
        "SingleSound",
        "MultiSound",
        "ProgrammerSound",
        "SoundScatterer",
        "GroupTrack",
        "Modulator",
        "AutomationCurve",
        "MixerEffect",
        "Relationship",
    }
)
