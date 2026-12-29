"""Talk to the local FMOD Studio scripting terminal. MCP never accepts JavaScript."""

import asyncio
import json
import os
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock, Timeout

from .error_codes import ErrorCode, FmodMCPError

MAX_REPLY = 8 * 1024 * 1024
MAX_REQUEST = 256 * 1024


@dataclass(frozen=True)
class Settings:
    port: int = 3663
    mode: str = "inspect"
    project: Path | None = None

    def __post_init__(self):
        if self.mode not in {"inspect", "edit", "publish"} or not 1 <= self.port <= 65535:
            raise ValueError("Invalid mode or port")
        if self.project is None:
            if self.mode != "inspect":
                raise ValueError("Editing requires --project pointing to the expected .fspro")
            return
        path = self.project.expanduser().resolve(strict=True)
        if path.suffix.lower() != ".fspro" or not path.is_file():
            raise ValueError("Expected a local .fspro file")
        object.__setattr__(self, "project", path)


def encode_command(body: str, params: dict, expected: str | None, request_id: str) -> bytes:
    """Bind the project check and action to a single Studio evaluation."""
    packet = json.dumps(
        [request_id, expected, os.name == "nt", params],
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    # G/N/P/L follow the object helpers in Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
    # Our wrapper adds identity, per-command correlation and native type checks.
    head = r"""
    (function(args){
      var project=studio.project,p=args[3],current=String(project.filePath||"");
      function norm(s){s=s.replace(/\\/g,"/");return args[2]?s.toLowerCase():s;}
      function G(o){return o && o.id ? String(o.id):null;}
      function N(o){return o && o.name ? String(o.name):null;}
      function P(o){
        if(!o)return null;
        if(typeof o.getPath==="function")return String(o.getPath());
        if(o.entity==="AudioFile")return o.assetPath;
        if(o.entity==="EventFolder"||o.entity==="MasterEventFolder"){
          var names=[];while(o&&o.entity==="EventFolder"){names.unshift(o.name);o=o.folder;}
          return "event:/"+names.join("/");
        }
        return N(o);
      }
      function uniqueName(siblings,name,self){
        if(siblings.some(function(i){
          return G(i)!==G(self) && N(i) && N(i).toLowerCase()===name.toLowerCase();
        }))throw Error("Name already in use: "+name);
      }
      function busChildren(output){
        return output.input.filter(function(i){return i.entity!=="MixerInput";});
      }
      function L(t,type){
        if(!t)throw Error("Missing target");
        var o=project.lookup(t);
        if(!o)throw Error("Object not found: "+t);
        if(type && (Array.isArray(type)?type.indexOf(o.entity)<0:o.entity!==type))
          throw Error("Expected "+type+" for "+t+", found "+o.entity);
        return o;
      }
      var reply={requestId:args[0],project:current};
      try{
        if(!current)throw Error("Open a saved Studio project first");
        if(args[1] && norm(current)!==norm(args[1]))throw Error("Project mismatch. Active: "+current);
        reply.result=(function(){
    """
    tail = r"""
        })();
        if(typeof reply.result==="undefined")throw Error("Missing Studio result");
        reply.success=true;
        return JSON.stringify(reply);
      }catch(err){
        return JSON.stringify({requestId:args[0],project:current,success:false,error:String(err)});
      }
    })"""
    # Send one physical line. Only local templates are included in body.
    source = " ".join((head + body + tail).splitlines())
    data = (source + "(JSON.parse(" + json.dumps(packet) + "))\n").encode("utf-8")
    if len(data) > MAX_REQUEST or b"\0" in data:
        raise ValueError("Invalid or oversized Studio request; use smaller batches")
    return data


async def receive(
    reader: asyncio.StreamReader, request_id: str, expected: Path | None = None
) -> dict:
    """2.04 sends a greeting, optional console frames and a NUL-terminated out() frame."""
    used = 0
    while True:
        try:
            frame = await reader.readuntil(b"\0")
        except (asyncio.LimitOverrunError, asyncio.IncompleteReadError) as error:
            raise RuntimeError(
                "Incomplete or oversized Studio reply; verify before retrying"
            ) from error
        used += len(frame)
        if used > MAX_REPLY:
            raise RuntimeError("Studio response exceeds limit; use a smaller page")
        try:
            line = frame[:-1].decode("utf-8").strip()
        except UnicodeDecodeError as error:
            raise RuntimeError(
                "Invalid Studio response encoding; verify before retrying"
            ) from error
        if line.startswith(("err():", "error():")):
            raise RuntimeError("Studio script failed: " + line[:1200])
        if not line.startswith("out():"):
            continue
        try:
            reply = json.loads(line[6:].strip())
        except ValueError as error:
            raise RuntimeError("Invalid Studio response; verify the active project") from error
        if not isinstance(reply, dict) or reply.get("requestId") != request_id:
            raise RuntimeError("Unexpected Studio response identity")
        if reply.get("success") is not True:
            raise FmodMCPError(
                ErrorCode.COMMAND_FAILED, reply.get("error", "Studio rejected the request")
            )
        if "result" not in reply:
            raise RuntimeError("Studio response missing result")
        active = reply.get("project")
        if not isinstance(active, str) or not active.strip():
            raise RuntimeError("Studio response missing project identity")
        if expected is not None and os.path.normcase(active) != os.path.normcase(
            expected.as_posix()
        ):
            raise RuntimeError("Unexpected Studio response project; verify before retrying")
        return {"project": active, "result": reply["result"]}


class StudioClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = asyncio.Lock()
        lock_name = Path(tempfile.gettempdir()) / f"fmod-direct-{settings.port}.lock"
        self._process_lock = FileLock(lock_name, thread_local=False)

    async def _exchange(self, request: bytes, request_id: str) -> dict:
        try:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", self.settings.port, limit=MAX_REPLY
            )
        except OSError as error:
            raise ConnectionError(
                f"Studio unavailable on 127.0.0.1:{self.settings.port}. "
                "Open an FMOD Studio project and verify Script Server in Preferences."
            ) from error
        try:
            writer.write(request)
            await writer.drain()
            return await receive(reader, request_id, self.settings.project)
        finally:
            writer.close()

    async def _run(self, body, params, timeout):
        expected = self.settings.project
        request_id = secrets.token_hex(12)
        request = encode_command(
            body, params, expected.as_posix() if expected else None, request_id
        )
        async with self._lock:
            try:
                with self._process_lock.acquire(timeout=0):
                    return await asyncio.wait_for(self._exchange(request, request_id), timeout)
            except Timeout as error:
                raise RuntimeError("Another local MCP process is using this Studio port") from error
            except asyncio.TimeoutError as error:
                raise RuntimeError(
                    "Studio timed out. Outcome unknown; inspect the project before repeating changes."
                ) from error

    async def execute(self, command: str, **params) -> dict:
        return await self._run(command, params, 15)

    async def execute_long(self, command: str, **params) -> dict:
        return await self._run(command, params, 300)
