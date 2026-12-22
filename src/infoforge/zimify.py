"""Turn a folder of Markdown/HTML docs into a .zim the kiwix container can serve.

Port of the ~/localwiki `zimify` bash script.  Behaviour kept: convert Markdown
with pandoc when it is available, copy everything else through, write a minimal
index page, then build with zimwriterfs — and when zimwriterfs is missing,
prepare the directory and print the exact command to finish the job later
rather than failing with nothing to show for the work.

All subprocess calls use fixed argv lists; no shell interpolation of paths.
"""

from __future__ import annotations

import html
import shutil
import struct
import subprocess
import urllib.parse
import zlib
from pathlib import Path

from .config import InfoForgeError

MARKDOWN_SUFFIXES = (".md", ".markdown")

#: zimwriterfs (zim-tools >= 3) refuses to build without a 48x48 PNG
#: illustration; this is the file written into the prepared directory unless
#: the input folder already provides one of that name.
ILLUSTRATION_NAME = "illustration.png"
ILLUSTRATION_SIZE = 48


#: libzim's hard limits on the mandatory ZIM metadata.
MAX_TITLE_CHARS = 30
MAX_DESCRIPTION_CHARS = 80


class ZimifyError(InfoForgeError):
    """Input directory missing, or the zim build failed."""

    code = "zimify_failed"


def _have(tool: str) -> bool:
    return shutil.which(tool) is not None


def _output_names(files: list[Path]) -> dict[Path, str]:
    """The filename each input gets in the prepared directory, all different.

    ``notes.md`` and ``notes.html`` both become ``notes.html``, and the
    generated welcome page is ``index.html``: the later one used to replace the
    earlier without a word.  Names are compared without case (Windows, macOS).
    """
    names: dict[Path, str] = {}
    used = {"index.html"}
    pandoc = _have("pandoc")
    for src in files:
        name = src.stem + ".html" if src.suffix.lower() in MARKDOWN_SUFFIXES and pandoc \
            else src.name
        stem, suffix, n = Path(name).stem, Path(name).suffix, 1
        while name.lower() in used:
            n += 1
            name = f"{stem}-{n}{suffix}"
        used.add(name.lower())
        names[src] = name
    return names


def _convert(src: Path, out: Path) -> None:
    """Copy or convert one input file to ``out``."""
    if src.suffix.lower() in MARKDOWN_SUFFIXES and _have("pandoc"):
        subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "html5", "-s",
             str(src), "-o", str(out)],
            check=True, capture_output=True, text=True,
        )
    else:
        shutil.copy2(src, out)


def _write_index(prep_dir: Path, names: dict[Path, str], title: str, description: str) -> None:
    items = "\n".join(
        f'    <li><a href="{html.escape(urllib.parse.quote(name))}">'
        f"{html.escape(src.name)}</a></li>"
        for src, name in names.items()
    )
    prep_dir.joinpath("index.html").write_text(
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n  <meta charset="utf-8">\n'
        f"  <title>{html.escape(title)}</title>\n</head>\n<body>\n"
        f"  <h1>{html.escape(title)}</h1>\n"
        f"  <p>{html.escape(description)}</p>\n  <ul>\n{items}\n  </ul>\n"
        "</body>\n</html>\n",
        encoding="utf-8",
    )


def default_illustration() -> bytes:
    """A plain 48x48 RGB PNG (stdlib only): the mandatory ZIM illustration."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    size = ILLUSTRATION_SIZE
    row = b"\x00" + bytes((70, 130, 180)) * size          # filter byte + steel-blue pixels
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * size, 9))
        + chunk(b"IEND", b"")
    )


def zimify(input_dir: Path, output_zim: Path, title: str = "",
           description: str = "Local knowledge base",
           language: str = "eng", creator: str = "InfoForge",
           publisher: str = "InfoForge") -> dict:
    """Prepare (and if possible build) a .zim from ``input_dir``.

    Returns a report dict: ``{"built": bool, "zim": path, "prep_dir": path,
    "files": n, "skipped": [names], "command": [...]}``.  ``built`` false means the prepared
    directory is on disk and ``command`` is what to run once zimwriterfs is
    installed.
    """
    input_dir = Path(input_dir).expanduser()
    if not input_dir.is_dir():
        raise ZimifyError(f"input directory not found: {input_dir}")

    output_zim = Path(output_zim).expanduser().resolve()
    # resolve(): `zimify .` has an empty .name, and zimwriterfs refuses an
    # empty --title (Title is mandatory ZIM metadata).
    title = title or input_dir.resolve().name
    # libzim caps these; fail here with a clear message, before any prep work,
    # instead of deep inside zimwriterfs.
    if len(title) > MAX_TITLE_CHARS:
        raise ZimifyError(
            f"title is {len(title)} characters; a ZIM title is limited to "
            f"{MAX_TITLE_CHARS} (shorten --title: {title!r})")
    if len(description) > MAX_DESCRIPTION_CHARS:
        raise ZimifyError(
            f"description is {len(description)} characters; a ZIM description is "
            f"limited to {MAX_DESCRIPTION_CHARS} (shorten --description)")
    output_zim.parent.mkdir(parents=True, exist_ok=True)

    entries = sorted(input_dir.iterdir())
    # Hidden files (.env, .DS_Store) are never documents, and a served archive
    # is readable by anyone who reaches kiwix-serve.
    files = [p for p in entries if p.is_file() and not p.name.startswith(".")]
    skipped = [p.name + ("/" if p.is_dir() else "") for p in entries if p not in files]
    if not files:
        raise ZimifyError(f"no files to convert in {input_dir}"
                          + (f" (skipped: {', '.join(skipped)}; subfolders and hidden files "
                             "are not read)" if skipped else ""))
    names = _output_names(files)

    prep_dir = Path(str(output_zim) + ".prep")
    if prep_dir.exists():
        shutil.rmtree(prep_dir)
    prep_dir.mkdir(parents=True)
    for src, name in names.items():
        try:
            _convert(src, prep_dir / name)
        except subprocess.CalledProcessError as exc:
            raise ZimifyError(
                f"pandoc failed on {src}: {(exc.stderr or '').strip()[:300]}"
            ) from None

    _write_index(prep_dir, names, title, description)
    illustration = prep_dir / ILLUSTRATION_NAME
    if not illustration.exists():
        illustration.write_bytes(default_illustration())

    # --creator, --publisher, --illustration and --name are all mandatory in
    # current zim-tools (3.x): without any one of them zimwriterfs refuses the
    # build with "too few arguments".  --name is the version-independent
    # identifier of the content; the output stem is the natural choice.
    # zim-tools 3.2 (Ubuntu 24.04's package) also validates the metadata: a
    # LongDescription shorter than the Description is refused, and with none
    # given the long one counts as empty.  Repeating the description satisfies
    # it for any length.
    command = [
        "zimwriterfs", "--welcome=index.html", f"--illustration={ILLUSTRATION_NAME}",
        f"--language={language}", f"--name={output_zim.stem}",
        f"--title={title}", f"--description={description}",
        f"--longDescription={description}",
        f"--creator={creator}", f"--publisher={publisher}",
        ".", str(output_zim),
    ]

    if not _have("zimwriterfs"):
        return {"built": False, "zim": output_zim, "prep_dir": prep_dir,
                "files": len(files), "skipped": skipped, "command": command}

    result = subprocess.run(command, cwd=prep_dir, capture_output=True, text=True)
    if result.returncode != 0:
        raise ZimifyError(
            f"zimwriterfs failed: {(result.stderr or result.stdout).strip()[:500]}"
        )
    return {"built": True, "zim": output_zim, "prep_dir": prep_dir,
            "files": len(files), "skipped": skipped, "command": command}
