#!/usr/bin/env python3
"""Collect third-party Rust crate license and notice texts from cargo metadata."""
import argparse
import collections
import json
import hashlib
from pathlib import Path
import re
import subprocess
import sys

PLACEHOLDER_RE = re.compile(
    r"(?i)(^|[^A-Za-z0-9_])(PENDING|TODO|FIXME)([^A-Za-z0-9_]|$)|MISSING LICENSE|DO NOT PUBLISH|VERIFY BEFORE"
)
LICENSE_FILE_RE = re.compile(r"(?i)^(license|copying|notice|copyright)([._-].*)?$")


def read_regular_text(path, label):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or symlinked {label}: {path}")
    raw = path.read_bytes()
    if not raw:
        raise ValueError(f"empty {label}: {path}")
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError(f"blank {label}: {path}")
    return text


def dep5_body(text):
    return "\n".join(" ." if line == "" else " " + line for line in text.rstrip("\n").split("\n"))


def normalize_key(text):
    return " ".join(text.split())


def collect_notices(manifest_path, target, package_name, rust_stdlib_dir=None, apache_ref_path=None):
    cmd = [
        "cargo", "metadata", "--locked", "--format-version", "1",
        "--filter-platform", target, "--manifest-path", str(manifest_path),
    ]
    meta = json.loads(subprocess.check_output(cmd, universal_newlines=True))
    packages = {pkg["id"]: pkg for pkg in meta["packages"]}
    resolve = meta.get("resolve") or {}
    nodes = {node["id"]: node for node in resolve.get("nodes", [])}

    root_id = None
    for pkg in meta["packages"]:
        if pkg["name"] == package_name:
            root_id = pkg["id"]
            break
    if not root_id or root_id not in nodes:
        raise ValueError(f"root package {package_name!r} not found in cargo metadata resolve graph")

    # Walk ONLY normal (runtime/static-link) dependencies; exclude dev/build-only unless linked.
    reachable = set()
    queue = collections.deque([root_id])
    while queue:
        cur = queue.popleft()
        node = nodes.get(cur)
        if not node:
            raise ValueError("dependency absent from the cargo resolution graph")
        for dep in node.get("deps", []):
            dep_kinds = dep.get("dep_kinds", [])
            # Include normal dependencies (kind is None).
            if dep_kinds and not any(k.get("kind") is None for k in dep_kinds):
                continue
            dep_id = dep["pkg"]
            if dep_id not in reachable and dep_id != root_id:
                reachable.add(dep_id)
                queue.append(dep_id)

    ext_pkgs = sorted(
        (packages[pid] for pid in reachable),
        key=lambda p: (p["name"], p["version"], p["id"]),
    )
    if not ext_pkgs:
        raise ValueError(f"no runtime dependencies resolved for {package_name}")

    apache_key = None
    if apache_ref_path and apache_ref_path.is_file():
        apache_key = normalize_key(read_regular_text(apache_ref_path, "Apache-2.0 reference"))

    chunks = []
    # Rust 1.93 ships a library-specific attribution list and the underlying license texts.
    if rust_stdlib_dir is None:
        sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], universal_newlines=True).strip())
        rust_stdlib_dir = sysroot / "share/doc/rust"
    rustc_ver = subprocess.check_output(["rustc", "--version"], universal_newlines=True).strip()
    notice = read_regular_text(rust_stdlib_dir / "COPYRIGHT-library.html", "Rust standard library notice")
    if "Copyright notices for The Rust Standard Library" not in notice:
        raise ValueError("missing Rust standard library attribution list")
    license_dir = rust_stdlib_dir / "licenses"
    if license_dir.is_symlink() or not license_dir.is_dir():
        raise ValueError("missing Rust standard library licenses")
    names = sorted(f.name for f in license_dir.iterdir() if f.suffix == ".txt")
    needed = {"MIT.txt", "Apache-2.0.txt"} | set(re.findall(r'licenses/([A-Za-z0-9.+-]+\.txt)', notice))
    if not needed.issubset(names):
        raise ValueError("incomplete Rust standard library license set")
    chunks.append("Files: rust-stdlib/*")
    chunks.append("Copyright: Rust contributors and the authors in the library notices")
    chunks.append(f"Comment: Statically linked Rust standard library ({rustc_ver}).")
    chunks.append("License: Apache-2.0 or MIT")
    chunks.append(dep5_body("--- COPYRIGHT-library.html ---\n" + notice))
    for name in names:
        text = read_regular_text(license_dir / name, name)
        chunks.append(dep5_body("--- licenses/" + name + " ---\n" + text))
    for pkg in ext_pkgs:
        crate_root = Path(pkg["manifest_path"]).parent
        found = []
        for f in sorted(crate_root.iterdir()):
            if f.is_file() and not f.is_symlink() and LICENSE_FILE_RE.match(f.name):
                found.append(f)
        if not found:
            raise ValueError(
                f"Rust crate {pkg['name']} {pkg['version']} lacks LICENSE/COPYING/NOTICE files in {crate_root}"
            )
        authors = ", ".join(pkg.get("authors") or []) or f"{pkg['name']} contributors"
        spdx = pkg.get("license") or "Third-Party"
        inline_parts = []
        deduped_apache = False
        for f in found:
            t = read_regular_text(f, f"{pkg['name']} {pkg['version']}:{f.name}")
            if (
                apache_key
                and re.match(r"(?i)^(license|copying)([._-].*)?$", f.name)
                and normalize_key(t) == apache_key
            ):
                deduped_apache = True
                continue
            inline_parts.append(f"--- {f.name} ---\n{t.rstrip()}")

        chunks.append("")
        chunks.append(f"Files: rust-crate/{pkg['name']}-{pkg['version']}/*")
        chunks.append(f"Copyright: {authors}")
        if pkg.get("repository"):
            chunks.append(f"Comment: Upstream crate {pkg['name']} {pkg['version']} ({pkg['repository']})")
        else:
            chunks.append(f"Comment: Upstream crate {pkg['name']} {pkg['version']}")
        chunks.append(f"License: {spdx}")
        if deduped_apache and not inline_parts:
            chunks.append(" Full Apache License 2.0 text appears in the standalone Apache-2.0 stanza below.")
        elif deduped_apache and inline_parts:
            chunks.append(" Full Apache License 2.0 text appears in the standalone Apache-2.0 stanza below.")
            chunks.append(" .")
            chunks.append(dep5_body("\n\n".join(inline_parts)))
        else:
            chunks.append(dep5_body("\n\n".join(inline_parts)))

    result = "\n".join(chunks) + "\n"
    if "\r" in result:
        raise ValueError("generated Rust notices contain CR")
    if PLACEHOLDER_RE.search(result):
        raise ValueError("generated Rust notices contain forbidden placeholder token")
    if "rust-crate/xgc-xrpc-" not in result:
        raise ValueError("generated Rust notices missing required dependency rust-crate/xgc-xrpc-*")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-path", required=True, type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--package", default="xgc-module")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--rust-stdlib-dir", type=Path)
    args = parser.parse_args()
    apache_ref = args.manifest_path.resolve().parent / "LICENSE"
    text = collect_notices(args.manifest_path, args.target, args.package, args.rust_stdlib_dir, apache_ref)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    lock = args.manifest_path.resolve().parent / "Cargo.lock"
    if args.binary.is_symlink() or not args.binary.is_file() or args.binary.read_bytes()[:4] != b"\x7fELF":
        raise ValueError("a regular ELF host binary is required")
    binding = "Comment: Target " + args.target + "\n"
    binding += " Host SHA256 " + hashlib.sha256(args.binary.read_bytes()).hexdigest() + "\n"
    binding += " Cargo.lock SHA256 " + hashlib.sha256(lock.read_bytes()).hexdigest() + "\n"
    binding += " Notices SHA256 " + hashlib.sha256(text.encode("utf-8")).hexdigest() + "\n"
    args.output.write_text(binding + "\n" + text, encoding="utf-8")
    print(f"Wrote Rust third-party notices to {args.output} ({len(text)} bytes)")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"collect_rust_notices failed: {exc}")
