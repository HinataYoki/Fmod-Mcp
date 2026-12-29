"""Smoke-test the built archives and an isolated wheel installation without Studio."""

import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDES = {
    "index": "SKILL.md",
    **{k: f"references/{k}.md" for k in ("authoring", "mcp", "delivery")},
}


def check_archives(dist):
    (source,) = dist.glob("*.tar.gz")
    (wheel,) = dist.glob("*.whl")
    resources = {f"skills/fmod-studio/{item}" for item in [*GUIDES.values(), "agents/openai.yaml"]}
    with tarfile.open(source) as archive, zipfile.ZipFile(wheel) as package:
        src = {p.split("/", 1)[-1] for p in archive.getnames()}
        binary = set(package.namelist())
        assert {
            "scripts/check_distribution.py",
            "uv.lock",
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
        } <= src
        assert resources <= src
        assert {"fmod_direct/" + p for p in resources} <= binary
        for js in ("live.js", "edits.js"):
            target = f"fmod_direct/tools/{js}"
            assert "src/" + target in src and target in binary
        for name in src | binary:
            assert not name.lower().endswith((".wav", ".bank", ".fspro", ".pyc", ".log"))
            assert not name.startswith((".lab/", ".venv/", "dist/"))
        assert not any(name.startswith(("tests/", "scripts/")) for name in binary)
        assert any(p.endswith(".dist-info/licenses/LICENSE") for p in binary)
        assert any(p.endswith(".dist-info/licenses/THIRD_PARTY_NOTICES.md") for p in binary)
    return wheel


def install_and_test(wheel, target):
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(target / "env"), UV_PYTHON=sys.executable)
    env.pop("PYTHONPATH", None)
    env.pop("VIRTUAL_ENV", None)
    subprocess.run(
        ["uv", "sync", "--locked", "--no-dev", "--no-install-project"],
        check=True,
        cwd=ROOT,
        env=env,
    )
    scripts = target / "env" / ("Scripts" if os.name == "nt" else "bin")
    exe = scripts / ("python.exe" if os.name == "nt" else "python")
    subprocess.run(
        ["uv", "pip", "install", "--no-deps", "--python", exe, wheel],
        check=True,
        cwd=target,
        env=env,
    )
    subprocess.run([exe, "-I", __file__, "--installed"], check=True, cwd=target, env=env)


async def smoke():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    import fmod_direct

    assert Path(fmod_direct.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    cli = Path(sys.executable).parent / (
        "fmod-direct-mcp.exe" if os.name == "nt" else "fmod-direct-mcp"
    )
    project = Path.cwd() / "Probe 工程.fspro"
    project.touch()
    for mode, count in (("inspect", 40), ("edit", 98), ("publish", 101)):
        args = ["--mode", mode, "--project", str(project)]
        opts = StdioServerParameters(command=str(cli), args=args)
        async with stdio_client(opts) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert len(tools) == count
            assert all(t.inputSchema.get("additionalProperties") is False for t in tools.values())
            if mode == "publish":
                assert "replace_audio_guid" in tools["audio_import"].inputSchema["properties"]
            for section in GUIDES:
                r = await session.call_tool("fmod_studio_guide", {"section": section})
                assert not r.isError and r.structuredContent["access"] == mode
                assert r.structuredContent["content"].startswith("# ")
            print(f"Installed {mode}: {count} tools, {len(GUIDES)} chapters")


if __name__ == "__main__":
    if "--installed" in sys.argv:
        import asyncio

        asyncio.run(smoke())
    else:
        folder = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist"
        with tempfile.TemporaryDirectory(prefix="fmod-check-") as work:
            install_and_test(check_archives(folder), Path(work))
