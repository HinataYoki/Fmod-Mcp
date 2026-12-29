# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
import asyncio
import os
import wave
from pathlib import Path

from fmod_direct.error_codes import ErrorCode, FmodMCPError
from fmod_direct.path_safety import safe_path
from fmod_direct.tools._common import check_name

# Supported audio import formats + instrument types. Both validated up front
# so a typo fails fast with a typed error instead of an opaque Studio message.
ALLOWED_AUDIO_EXTENSIONS = {".wav", ".aiff", ".aif", ".flac", ".mp3", ".ogg"}
ALLOWED_SOUND_TYPES = {
    "SingleSound",
    "MultiSound",
    "ProgrammerSound",
    "SoundScatterer",
    "EventSound",
}


def _check_wav_not_silent(path: str) -> None:
    """Scan supported PCM in small chunks, stopping at the first non-silent sample."""
    try:
        with wave.open(path, "rb") as wav:
            if wav.getcomptype() != "NONE":
                return
            width = wav.getsampwidth()
            silence = 128 if width == 1 else 0
            frames = max(1, 131072 // (width * wav.getnchannels()))
            if not wav.getnframes():
                raise FmodMCPError(ErrorCode.INVALID_FORMAT, f"WAV has no samples: {path}")
            while chunk := wav.readframes(frames):
                if chunk.count(silence) != len(chunk):
                    return
    except (wave.Error, EOFError, OSError):
        # Let Studio decode WAV formats unsupported by this Python version.
        return
    raise FmodMCPError(ErrorCode.INVALID_FORMAT, f"WAV contains only digital silence: {path}")


def _check_import(path: str) -> str:
    """Validate an audio import path and return its resolved, safe form.

    The source file may be outside the project. Reject traversal and system
    paths, check the file type, and inspect supported PCM WAVs for silence.
    """
    resolved = safe_path(path)
    if not os.path.isfile(resolved):
        raise FmodMCPError(ErrorCode.INVALID_PATH, f"audio file not found: {resolved}")
    ext = os.path.splitext(resolved)[1].lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise FmodMCPError(
            ErrorCode.INVALID_FORMAT,
            f"unsupported audio format {ext!r}; supported: {sorted(ALLOWED_AUDIO_EXTENSIONS)}",
        )
    if not os.path.getsize(resolved):
        raise FmodMCPError(ErrorCode.INVALID_FORMAT, "Empty audio file")
    if ext == ".wav":
        _check_wav_not_silent(resolved)
    return resolved


def register(mcp, client):

    @mcp.tool()
    async def audio_import(
        file_path: str, replace_audio_guid: str | None = None
    ) -> dict[str, object]:
        """Import an audio file. External files copy into Assets at once, before saving.

        Inspect audio_assets and audio_usage before intentionally replacing an existing
        asset. If the source already points to that asset in the project, reuse it.

        Args:
            file_path: Absolute path to a .wav/.aiff/.aif/.flac/.mp3/.ogg file.
            replace_audio_guid: Only for an approved overwrite. Must match the GUID
                of the existing AudioFile at the exact import destination.
        """
        source = Path(await asyncio.to_thread(_check_import, file_path))
        return await client.execute_long(
            """
            var root=norm(project.workspace.masterAssetFolder.getAbsoluteAssetPath());
            if(!root)throw Error("Cannot determine the asset directory");
            if(root.slice(-1)!=="/")root+="/";
            var inside=norm(p.file_path).indexOf(root)===0;
            var relative=inside?p.file_path.slice(root.length):p.name;
            var dest=inside?p.file_path:root+relative;
            var matches=project.model.AudioFile.findInstances().filter(function(a){
              return a.assetPath.toLowerCase()===relative.toLowerCase();
            });
            if(matches.length>1)throw Error("Ambiguous asset destination: "+relative);
            var prior=matches[0],file=studio.system.getFile(dest);
            if(prior && norm(prior.getAbsoluteAssetPath())!==norm(dest))
              throw Error("Conflicting asset path: "+prior.assetPath);
            if(p.replace!==null && (!prior || G(prior).toLowerCase()!==p.replace.toLowerCase()))
              throw Error("Replacement GUID does not match the import destination: "+relative);
            if(!inside && (prior||file.exists()) && p.replace===null)
              throw Error("Import would overwrite "+relative+
                (prior?" ("+G(prior)+"). Check audio_usage before providing replace_audio_guid":
                ". File exists outside the asset index; choose another name"));
            var reuse=!!(inside&&prior);
            var a=reuse?prior:project.importAudioFile(p.file_path);
            if(!a||!G(a)||norm(a.getAbsoluteAssetPath())!==norm(dest)||
               (prior&&G(a)!==G(prior))||!file.exists()||file.size()!==studio.system.getFile(p.file_path).size())
              throw Error("Import read-back failed; inspect Assets before retrying");
            return {guid:G(a),name:N(a)||a.assetPath.split("/").pop(),path:P(a),
                    reused:reuse,replaced:!!prior&&!inside};
            """,
            file_path=source.as_posix(),
            name=source.name,
            replace=replace_audio_guid,
        )

    @mcp.tool()
    async def sound_add_to_track(
        event_target: str,
        track_target: str,
        sound_type: str,
        start: float = 0.0,
        length: float = 0.0,
        name: str | None = None,
    ) -> dict[str, object]:
        """Place an instrument on an event's track timeline. Returned {guid}
        is for follow-up calls (sound_set_audio_file, sound_set_owner).

        Args:
            event_target: event:/ path or {guid}.
            track_target: trackGuid (not mixerGroupGuid) from event_list_tracks.
            sound_type: SingleSound | MultiSound | ProgrammerSound |
                        SoundScatterer | EventSound.
            start: Start position, seconds.
            length: Length in seconds (0 = untrimmed).
            name: Optional instrument name.
        """
        if sound_type not in ALLOWED_SOUND_TYPES:
            raise FmodMCPError(ErrorCode.INVALID_TYPE, f"invalid sound_type {sound_type!r}")
        if start < 0 or length < 0:
            raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, "start and length must be >= 0")
        body = (
            "var e=L(p.event_target,'Event');var t=L(p.track_target);"
            "if(!t.event||G(t.event)!==G(e))throw Error('Track does not belong to this event');"
            "var inst=t.addSound(e.timeline,p.sound_type,p.start,p.length);"
        )
        if name:
            check_name(name, path_segment=False)
            body += "inst.name=p.name;"
        body += "return {guid:G(inst),name:N(inst)};"
        return await client.execute(
            body,
            event_target=event_target,
            track_target=track_target,
            sound_type=sound_type,
            start=start,
            length=length,
            name=name,
        )

    @mcp.tool()
    async def sound_create(sound_type: str, name: str | None = None) -> dict[str, object]:
        """Create a standalone instrument (usually a SingleSound for a Multi's playlist).

        Args:
            sound_type: SingleSound | MultiSound | ProgrammerSound |
                        SoundScatterer | EventSound.
            name: Optional instrument name.
        """
        if sound_type not in ALLOWED_SOUND_TYPES:
            raise FmodMCPError(ErrorCode.INVALID_TYPE, f"invalid sound_type {sound_type!r}")
        body = "var s=studio.project.create(p.sound_type);"
        if name:
            check_name(name, path_segment=False)
            body += "s.name=p.name;"
        body += "return {guid:G(s),name:N(s)};"
        return await client.execute(body, sound_type=sound_type, name=name)

    @mcp.tool()
    async def sound_set_audio_file(target: str, audio: str) -> dict[str, object]:
        """Assign an imported audio asset to an instrument.

        Reads the assignment back before returning — a `guid` alone isn't
        proof the audio actually attached, only that the JS call didn't
        throw. If `audioFileGuid` comes back null, the assignment silently
        didn't take (this raises instead of reporting a false success).

        Args:
            target: Instrument {guid} or path.
            audio: Asset {guid} from audio_import.
        """
        return await client.execute(
            "var s=L(p.target,'SingleSound');var a=L(p.audio,'AudioFile');s.audioFile=a;"
            "var af=s.audioFile;"
            "if(!af || G(af)!==G(a))throw new Error("
            "'audioFile assignment did not take effect on '+p.target+"
            "' — this instrument type may not support an audioFile relationship.');"
            "return {guid:G(s),audioFileGuid:G(af),audioFileName:P(af)};",
            target=target,
            audio=audio,
        )

    @mcp.tool()
    async def sound_set_owner(target: str, owner: str) -> dict[str, object]:
        """Set a sound's owning instrument (e.g. a SingleSound into a MultiSound).

        Reads the assignment back before returning — see sound_set_audio_file.

        Args:
            target: SingleSound {guid}.
            owner: Owner MultiSound/Scatterer {guid}.
        """
        return await client.execute(
            "var s=L(p.target,'SingleSound');var o=L(p.owner,['MultiSound','SoundScatterer']);"
            "if(s.audioTrack || (s.owner && G(s.owner)!==G(o)))throw Error('Sound already has a different owner or track');"
            "s.owner=o;"
            "var actual=s.owner;"
            "if(!actual||G(actual)!==G(o))throw new Error("
            "'owner assignment did not take effect on '+p.target+'.');"
            "return {guid:G(s),ownerGuid:G(actual)};",
            target=target,
            owner=owner,
        )

    @mcp.tool()
    async def sound_set_name(target: str, name: str) -> dict[str, object]:
        """Rename an instrument.

        Args:
            target: Instrument {guid} or path.
            name: New name.
        """
        check_name(name, path_segment=False)
        return await client.execute(
            "var s=L(p.target);if(!s.isOfType('Sound'))throw Error('Expected an instrument');s.name=p.name;return {guid:G(s),name:N(s)};",
            target=target,
            name=name,
        )

    @mcp.tool()
    async def sound_info(target: str) -> dict[str, object]:
        """Get an instrument's guid, name, path, and whether it actually has
        an audio asset attached (hasAudioFile / audioFileName) — a SingleSound
        with no audio assigned shows an empty box with no waveform in Studio
        and plays silence; check this after sound_set_audio_file rather than
        assuming the assignment stuck.

        Args:
            target: Instrument {guid} or path.
        """
        return await client.execute(
            "var s=L(p.target);if(!s.isOfType('Sound'))throw Error('Expected an instrument');var af=s.audioFile;"
            "return {guid:G(s),name:N(s),path:P(s),"
            "hasAudioFile:!!af,"
            "audioFileGuid:af?G(af):null,"
            "audioFileName:af?P(af):null};",
            target=target,
        )
