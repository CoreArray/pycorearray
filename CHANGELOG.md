# Changelog

All notable changes to pycorearray are documented in this file. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.2.3] - 2026-12-22

### Changed

- The bundled CoreArray library is updated to the version in the R package
  gdsfmt v1.50.2, which fixes the first five bugs below.
- The docstrings of `gdsfile.create()`, `gdsfile.open()` and `gdsfile.close()`
  explain that a GDS file is closed when its `gdsfile` object is garbage
  collected, even if nodes obtained from it are still in use, and these nodes
  become invalid.
- The docstrings of `gdsfile.sync()` and `gdsnode.readmode()` explain that the
  data of a compressed node still in writing mode are complete only after
  `readmode()` or `close()`, not after `sync()`.

### Fixed

- `copyto()` did not copy "vl_int" and "vl_uint" nodes correctly: a copy of
  more than 8192 elements failed with "Invalid position for writing data.",
  and a smaller copy could not be read after the file was opened again.
- In a file opened again for writing, `append()` on a compressed node seemed
  to succeed, but Python was terminated when the file was closed, and
  `write()` on it terminated Python. Both now give the error "Read-only and
  please call 'compression("")' before writing."
- `compression()` on a node with no element did not save the new compression
  method in the file: after the file was opened again, the node still had the
  previous method, and a node changed from a random-access method (e.g.,
  "ZIP_RA") to another one could not be read.
- A node added by `addfile()` did not work correctly once the GDS file was
  opened again: `compression()` on it did not change the compression method in
  the file, and if the node was saved afterwards (e.g., by `putattr()`),
  `getfile()` wrote an empty file. `delete()` on it left its data in the GDS
  file, even after `cleanup_gds()`.
- A node whose compressed data could not be decoded (e.g., the header of
  "ZIP_RA" data was damaged) could not be loaded, and Python was terminated
  when the file was closed. Now such a node is loaded as usual, reading its
  data gives the error, the other nodes are not affected, and deleting it
  removes its data.
- `description()` of a node added by `addfile()` did not give its "encoder",
  "compress" and "cpratio", and `show()` did not show its compression method.

## [0.2.2] - 2026-12-12

### Fixed

- Reading a string or factor node leaked the memory of the strings returned.
- `readex()` with an empty selection of a string node failed with
  "CdStreamIndex::Set(): index is out of range."; it now returns an empty
  array.
- The package failed to compile on Linux with musl libc (e.g., Alpine Linux).

## [0.2.1] - 2026-11-08

### Changed

- pycorearray is licensed under LGPL-3 instead of GPL-3. pycorearray is a
  Python interface to the CoreArray library, which it bundles and which has
  always been licensed under LGPL-3 (as in the R package gdsfmt), so the
  package now uses the same license as the library.

## [0.2.0] - 2026-11-08

### Added

- Releases on PyPI, with wheels for Linux (x86_64, aarch64) and macOS (x86_64,
  arm64).
- GDS files can be modified: new methods of `gdsnode` include `add()`,
  `addfolder()`, `append()`, `write()`, `setdim()`, `compression()`,
  `readmode()`, `putattr()`, `delattr()`, `delete()`, `moveto()`, `copyto()`,
  `assign()`, `addfile()` and `getfile()`.
- New functions `apply()`, `apply_gdsn()`, `digest()`, `summarize()` and
  `gdsfile.diagnosis()`.
- GDS files on cloud storage can be opened read-only by `gdsfile.open()`:
  `http://`, `https://`, `s3://`, `gs://` and `az://` (see
  `help(pycorearray.cloud)`).
- The sparse (`sp.*`) and run-length encoded (`rle.*`) storage types.
- A C API for other extension modules: `import_pycorearray()`.

### Changed

- The package is renamed from `pygds` (v0.1, 2017) to `pycorearray`.
- The bundled CoreArray library is updated to the version in the R package
  gdsfmt.
- Python 3.10 or later and NumPy 1.25 or later are required.

### Removed

- Support for Python 2.7.

[Unreleased]: https://github.com/CoreArray/pycorearray/compare/v0.2.3...HEAD
[0.2.3]: https://github.com/CoreArray/pycorearray/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/CoreArray/pycorearray/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/CoreArray/pycorearray/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/CoreArray/pycorearray/releases/tag/v0.2.0
