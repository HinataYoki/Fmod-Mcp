import asyncio
import json

import pytest

from fmod_direct.bridge import Settings, StudioClient, encode_command, receive
from fmod_direct.error_codes import FmodMCPError


def packet(line):
    """Read JSON data from our envelope without evaluating any JS."""
    arg = line.decode().rsplit(")(JSON.parse(", 1)[1]
    return json.loads(json.loads(arg.removesuffix("))\n")))


def response(req="1", result="脚步", **fields):
    reply = {"requestId": req, "project": "D:/Demo.fspro", "success": True, "result": result}
    reply.update(fields)
    return b"out(): " + json.dumps(reply, ensure_ascii=False).encode() + b"\r\n\r\n\0"


def test_unicode_and_special_values_are_data():
    values = {"text": "汉字 🥁\r\n ' \" } \u2028", "nested": [None, False, 2.5]}
    wire = encode_command("return p;", values, "C:/音频/测试.fspro", "123")
    assert wire.count(b"\n") == 1
    assert b"\0" not in wire
    assert packet(wire)[3] == values
    assert wire.index(b"Project mismatch") < wire.index(b"return p;")


@pytest.mark.parametrize("item", [float("nan"), float("inf"), "x" * 300000])
def test_invalid_arguments_never_sent(item):
    with pytest.raises(ValueError):
        encode_command("return p;", {"value": item}, None, "1")


async def test_greeting_logs_and_fragmented_utf8():
    reader = asyncio.StreamReader()
    pending = asyncio.create_task(receive(reader, "1"))
    reader.feed_data(b'log(): Connected\r\n\0log(): {"success":true}\r\n\0')
    wire = response()
    split = wire.index("脚".encode()) + 1
    reader.feed_data(wire[:split])
    await asyncio.sleep(0)
    assert not pending.done()
    reader.feed_data(wire[split:])
    assert (await pending)["result"] == "脚步"


@pytest.mark.parametrize(
    "data, message",
    [
        (response("wrong"), "identity"),
        (b"out(): garbage\0", "Invalid Studio"),
        (b"error(): SyntaxError\0", "SyntaxError"),
        (b"out(): {}", "Incomplete"),
        (response(success=False, error="Project mismatch"), "Project mismatch"),
    ],
)
async def test_bad_reply(data, message):
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    with pytest.raises((FmodMCPError, RuntimeError), match=message):
        await receive(reader, "1")


async def test_local_socket_handles_delayed_response(tmp_path):
    project = tmp_path / "demo.fspro"
    project.touch()
    requests = []

    async def serve(reader, writer):
        request = packet(await reader.readline())
        requests.append(request)
        writer.write(b"log(): greeting\r\n\0")
        await writer.drain()
        await asyncio.sleep(0.35)
        writer.write(response(request[0], {"ok": True}, project=request[1]))
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(serve, "127.0.0.1", 0) as listener:
        client = StudioClient(Settings(listener.sockets[0].getsockname()[1], "edit", project))
        answer = await client.execute("return p;", label="ไม้")
    assert answer["result"]["ok"]
    assert len(requests) == 1
    assert requests[0][1] == project.resolve().as_posix()
    assert requests[0][3]["label"] == "ไม้"


async def test_write_timeout_never_retries(monkeypatch):
    client = StudioClient(Settings())
    attempts = []

    async def delayed(*args):
        attempts.append(args)
        await asyncio.sleep(10)

    monkeypatch.setattr(client, "_exchange", delayed)
    with pytest.raises(RuntimeError, match="Outcome unknown"):
        await client._run("return true;", {}, 0.02)
    assert len(attempts) == 1


@pytest.mark.parametrize("project", [None, "", 42, "other.fspro"])
async def test_reply_must_identify_the_bound_project(tmp_path, project):
    reader = asyncio.StreamReader()
    reader.feed_data(response(project=project))
    with pytest.raises(RuntimeError, match="project"):
        await receive(reader, "1", tmp_path / "Demo.fspro")


async def test_lock_covers_other_clients_and_releases_after_failure(monkeypatch):
    async with await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0) as listener:
        settings = Settings(port=listener.sockets[0].getsockname()[1])
        first, second = StudioClient(settings), StudioClient(settings)
        started = asyncio.Event()
        end = asyncio.Event()

        async def hold(*args):
            started.set()
            await end.wait()
            raise ConnectionError("closed")

        async def finish(*args):
            return {"result": True}

        monkeypatch.setattr(first, "_exchange", hold)
        monkeypatch.setattr(second, "_exchange", finish)
        task = asyncio.create_task(first.execute("return true;"))
        await asyncio.wait_for(started.wait(), 2)
        try:
            with pytest.raises(RuntimeError, match="Another local MCP"):
                await second.execute("return true;")
        finally:
            end.set()
            with pytest.raises(ConnectionError):
                await task
        assert (await second.execute("return true;"))["result"]
