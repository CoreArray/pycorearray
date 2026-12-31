# Changelog

All notable changes to pycorearray are documented in this file. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `gdsfile.open()` and `cloud.open()` have the argument `allow_error`, as
  `allow.error` of `openfn.gds()` in R, to open a damaged GDS file as far as
  possible for data recovery, e.g., a file cut off at the end after a system
  crash. With `readonly=False`, the damaged block information is corrected in
  the file, so that new data can be written to it.
- `gdsfile.diagnosis()` also returns 'log', the event log of the file as in
  R, e.g., the damage found by `open(allow_error=True)`.
- `cleanup_gds()` has the argument `sort`, as `cleanup.gds()` in R, to
  rearrange the data blocks: the header blocks of all nodes first, followed by
  the data blocks grouped by node. It is True by default, as in R.
- New storage types "sp.real8", "sp.real8u", "sp.real16" and "sp.real16u":
  sparse arrays of packed real numbers, stored as 8-bit or 16-bit integers
  with the `scale` of `add()` (by default 0.01 for 8 bits and 0.0001 for 16
  bits) and without an offset.
- `gdsnode.compression()` has the argument `nthread`, for compressing the data
  with multiple threads, if the new compression method supports random access
  (e.g., "ZIP_RA").

### Changed

- The bundled CoreArray library is updated to the version in the R package
  gdsfmt v1.50.4, which fixes most of the bugs below; those on node objects,
  `delete()` and `unload()` are fixed in pycorearray.
- The bundled code of cloud access is updated to the version in the R package
  gdscloud v1.1.1. Requests are sent with the User-Agent "pycorearray (Python
  package; +https://github.com/CoreArray/pycorearray)" instead of the one of
  gdscloud.
- New "sp.*" nodes are stored in a new format of sparse arrays, which makes
  the files smaller, but the nodes cannot be read by pycorearray 0.2.3 or
  earlier (and gdsfmt before v1.50.4); their trait is, e.g., "SpInt32"
  instead of "SparseInt32". The existing nodes keep their format and can still
  be read and appended to. To create a node in the old format, give its class
  name as `storage`, e.g., "dSparseInt32".
- `gdsnode.unload()` makes the node object invalid, as `delete()` does; get
  the node again by `index()`.
- Reading a variable-length string node at many positions that are close but
  not adjacent (e.g., `read()` of every third string) is faster: the offset
  index in the GDS file is read only when it can move the position forward.
- `summarize()` gives the minimum and maximum of integers as int instead of
  float, so that they are exact also for 64-bit integers beyond 2^53 (e.g.,
  2^63-1 was given as 9.223372036854776e+18).
- The docstrings of `gdsfile.sync()`, `gdsnode.readmode()` and
  `gdsnode.compression()` describe the new behavior below.

### Fixed

- A node object of a closed file could be taken for a node of a file opened
  later, and then read or change that file, since the new file often gets the
  memory address of the closed one. It now gives the error "Invalid GDS node
  object (it was closed, deleted or unloaded)."
- Using a node after `unload()`, through another object of the same node,
  crashed Python.
- A compressed node still in writing mode could not be read if Python stopped
  unexpectedly, even after `sync()`; now it has the data added before the last
  call of `sync()`, and more data can still be appended to it.
- `compression()` lost the data of a node still in writing mode or of a node
  added by `addfile()`; it could also make a compressed node unreadable if the
  compression method was invalid.
- Reading a node of variable-length strings or integers ("vl_int" and
  "vl_uint") with damaged data could return wrong values without an error,
  also for its undamaged part; it now gives an error such as "Damaged strings
  found before element 65537."
- After a failed reading of a damaged node, its undamaged elements could be
  read incorrectly without an error.
- `readex()` with a selection could return wrong values or crash on "vl_int"
  and "vl_uint" nodes with 9-byte values (e.g., at least 2^56 in "vl_uint").
- Reading a node compressed with a random-access method could return wrong
  values without an error, if a damaged block was longer than expected.
- Reading a node with damaged compressed data might never return, or use a
  huge amount of memory; reading a run-length encoded or sparse node might
  never return if the size of its index was damaged.
- Damaged ZIP compressed data gave the error "Writable only and please call
  'readmode()' before reading." instead of the real one.
- Python was terminated if the data could not be saved (e.g., disk full) by
  `close()`, `getfile()` or `unload()`; now there is an error, and `close()`
  closes the file anyway.
- `putattr()` gives an error on a node that could not be loaded from the file.
- When the description of a folder, a label, a virtual folder or a node added
  by `addfile()` was damaged in the GDS file, Python was terminated when the
  file was closed, and until then the node looked like an empty one; now it is
  shown as an unknown node, as a damaged array is.
- Python could crash on a node with damaged attributes.
- `delete()` crashed Python in a damaged GDS file, if the data of the node were
  also the data or the description of another node or the description of the
  node itself.
- `show()` never returned if a folder contained itself in a damaged GDS file.
- A virtual folder linking to its own GDS file, directly or via other files, is
  not opened any more, since it opened the file again inside itself;
  `description()` gives the reason.
- A virtual folder could not be deleted, replaced or copied if its linked file
  did not exist.
- `read()` and `readex()` gave int64 instead of uint64 for a "vl_uint" node,
  so values of at least 2^63 were negative.
- When `delete()` failed (e.g., on a folder with items, without `force=True`),
  the node object could not be used any more, although the node was kept.
- `unload()` on the root did nothing; it now gives the error "Can not unload
  the root."
- If the last row of a sparse, run-length encoded, "vl_int", "vl_uint" or
  variable-length string node was incomplete when the file was closed,
  appending more data or copying the node after reopening the file could
  damage the data; the incomplete row is now removed, as in the nodes of the
  other storage types.
- If Python stopped unexpectedly after `sync()`, data appended later to a
  sparse, "vl_int", "vl_uint" or variable-length string node in the file
  opened again were saved at a wrong position.
- `sync()` did not save the values replaced by `write()` with `start` and
  `count`, until the file was closed.
- Appending zeros to a compressed sparse node in the reading mode gave no
  error, but damaged the node.
- Appending data to a node with a zero-length dimension other than the first
  one (e.g., `valdim=[3, 0]`) seemed to succeed, but changed its dimension; it
  now gives an error.
- Reading a string with a damaged length might take very long and use a huge
  amount of memory.
- The last one to three values were truncated instead of rounded, when real
  numbers were read as integers (e.g., `read(cvt='int32')`).
- Random access to a sparse node was slow if the file had been closed and
  opened again between many small appends.
- Reading a damaged "ZIP_RA" or "LZMA_RA" node might return incorrect values
  without an error, if the reading stopped exactly at the end of a compressed
  block.
- The C function `GDS_Array_ReadDataEx()` in the C API might fail on a
  variable-length string node, if no string was selected up to the end of the
  node.
- The hints in the error messages of cloud access named the R functions of
  gdscloud (e.g., `gdsCloudConfigS3()`) instead of
  `pycorearray.cloud.config_s3()` and the like.
- In a process forked after more than one file on cloud storage had been
  opened (e.g., by `multiprocessing` with the "fork" start method), only the
  file read first got a new connection; the others kept using the connections
  of the parent process.

## [0.2.3] - 2026-12-24

### Changed

- The bundled CoreArray library is updated to the version in the R package
  gdsfmt v1.50.2, which fixes the bugs below, except the two on copying a
  folder into itself and on `description()`, which are fixed in pycorearray.
- `copyto()` copies the compressed blocks of a variable-length string node of
  at least 65536 elements as they are, when the node uses a random-access
  compression method (e.g., "ZIP_RA"), instead of decompressing and
  compressing them again.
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
- `copyto()` did not keep the offset and scale of a packed real node (e.g.,
  "packedreal16"): the new node had the default ones, so its values were
  rounded to a different precision, or NaN if out of range.
- `node.assign(node)` emptied the node; it now leaves the node as it is.
- `folder.copyto(name, folder)`, copying a folder into itself, did not stop:
  it filled the GDS file with nested copies of the folder until Python
  crashed. It now gives the error "Should not copy the node(s) into its sub
  folder."
- Appending data to a node saved a wrong dimension without an error if the
  length of the first dimension (the one that grows) exceeded 2^31-1: the
  node could not be loaded after the file was opened again, or had far fewer
  elements. It now gives the error "Too many elements to append: ..." before
  writing any data.
- `compression()` on an existing "vl_int" or "vl_uint" node lost the last
  part of its data, unless every value took one byte (e.g., from -64 to 63
  for "vl_int").
- `compression()` could damage the data of a node of any storage type, when
  the data had just been written by `write()` or `setdim()` and were still in
  the memory buffer.
- The values of a variable-length string node could be wrong or unreadable if
  its length was changed (by `valdim` in `add()`, by `setdim()`, or by
  `write()` without `start` and `count`), usually after more data were
  appended.
- Appending data to a variable-length string node saved without the offset
  index (by gdsfmt before v1.49.12, or by `pygds`) could give wrong values in
  random access, if its compression method or dimension had been changed by
  `compression()` or `setdim()` before.
- After `write(val, start, count)` replaced strings in a variable-length
  string node, reading the node could return wrong strings until the file was
  opened again; if the new strings were shorter, data appended after
  reopening the file made the node unreadable.
- Changing the length of a "vl_int", "vl_uint" or sparse ("sp.*") node (by
  `valdim` in `add()`, by `setdim()`, or by `write()` without `start` and
  `count`) could overwrite its data or make it unreadable. With
  `permute=True`, `setdim()` on such a node can only change the first
  dimension, and gives an error otherwise.
- UTF-16 string nodes ("string16", "cstring16" and "fstring16") could not be
  read: `read()` and `readex()` gave the error "Data type is not supported."
  `cvt='utf16'` gave the same error on any string node; it now gives the
  strings, as `cvt='utf8'` does.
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
