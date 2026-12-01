"""Build the native JSON extension from a local LFM3ngine checkout."""

import argparse
from contextlib import contextmanager
from fcntl import flock, LOCK_EX
from filecmp import cmp
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent
BUILD = ROOT / ".build"
LIBRARY = BUILD / "LFM3ngine-csjson.so"
SOURCE_PATH = BUILD / "engine-source"


@contextmanager
def prepare_build(source: Path):
    """Assemble a candidate module and publish it when activation succeeds."""
    source = source.expanduser().resolve()
    staging = BUILD / "engine"
    if source.is_relative_to(BUILD) or BUILD.is_relative_to(source):
        raise ValueError("The LFM3ngine checkout and build directory must be separate.")
    for name in ("CMakeLists.txt", "src", "cmake", "third_party"):
        if not (source / name).exists():
            raise ValueError(f"Incomplete LFM3ngine checkout. Missing {source / name}")

    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD / "build.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        with TemporaryDirectory(dir=BUILD) as temp:
            assembled = Path(temp)
            for name in ("src", "cmake", "third_party"):
                shutil.copytree(source / name, assembled / name)
            shutil.copyfile(source / "CMakeLists.txt", assembled / "CMakeLists.txt")
            try:
                subprocess.run(
                    ["git", "apply", str(PACKAGE / "native/grammar.patch")], cwd=assembled, check=True
                )
            except subprocess.CalledProcessError as error:
                raise RuntimeError("The checkout is incompatible with the extension. Use LFM3ngine commit a94b8c3.") from error
            shutil.copyfile(PACKAGE / "native/bridge.c", assembled / "src/bridge.c")
            with (assembled / "CMakeLists.txt").open("a") as cmake:
                cmake.write("""
add_library(LFM3ngine-csjson MODULE src/bridge.c)
target_link_libraries(LFM3ngine-csjson PRIVATE mini-engine)
target_compile_options(LFM3ngine-csjson PRIVATE -Wall -Wextra -Wpedantic)
target_link_options(LFM3ngine-csjson PRIVATE LINKER:--exclude-libs,ALL)
set_target_properties(LFM3ngine-csjson PROPERTIES PREFIX ""
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/native")
""")
                probe = ROOT / "tests/native/grammar_probe.cpp"
                if probe.is_file():
                    shutil.copyfile(probe, assembled / "src/grammar_probe.cpp")
                    cmake.write("""
add_library(csjson-grammar-probe MODULE EXCLUDE_FROM_ALL src/grammar_probe.cpp)
target_include_directories(csjson-grammar-probe PRIVATE "${llama_cpp_SOURCE_DIR}/src")
target_link_libraries(csjson-grammar-probe PRIVATE llama)
set_target_properties(csjson-grammar-probe PROPERTIES PREFIX "")
""")
            # Update modified files in place so CMake can reuse the compiled checkout.
            files = {path.relative_to(assembled) for path in assembled.rglob("*") if path.is_file()}
            for previous in staging.rglob("*"):
                if previous.is_file() and previous.relative_to(staging) not in files:
                    previous.unlink()
            for relative in files:
                target = staging / relative
                incoming = assembled / relative
                if not target.is_file() or not cmp(target, incoming, shallow=False):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    incoming.replace(target)

        try:
            subprocess.run(
                ["cmake", "-S", str(staging), "-B", str(BUILD), "-DCMAKE_BUILD_TYPE=Release",
                 "-DMINI_TERMINAL_UI=OFF"],
                check=True,
            )
            subprocess.run(
                ["cmake", "--build", str(BUILD), "--target", "LFM3ngine-csjson", "--parallel", "4"],
                check=True,
            )
        except subprocess.CalledProcessError as error:
            raise RuntimeError("Could not build LFM3ngine. See the server terminal for CMake output.") from error
        with TemporaryDirectory(dir=BUILD) as temp:
            pending = Path(temp)
            module = pending / LIBRARY.name
            preference = pending / SOURCE_PATH.name
            shutil.copyfile(BUILD / "native" / LIBRARY.name, module)
            preference.write_text(str(source))
            yield module
            module.replace(LIBRARY)
            preference.replace(SOURCE_PATH)


def build(source: Path) -> Path:
    with prepare_build(source):
        pass
    return LIBRARY


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = os.environ.get("LFM3NGINE_SOURCE", str(ROOT.parent / "LFM3ngine"))
    parser.add_argument("source", type=Path, nargs="?", default=default, help="LFM3ngine checkout")
    args = parser.parse_args()
    try:
        build(args.source)
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
