"""Round-trip and read tests for pycorearray.

Run directly (``python tests/test_pycorearray.py``) or under pytest.
Covers: open/read of the bundled example, create/write/read round-trips for
all common numeric types and string data, every compressor (ZIP / LZMA / LZ4
and their _RA variants), appending to compressed nodes, compressed and
damaged nodes in a file opened again, resizing variable-length nodes, nodes
assigned or copied to themselves, UTF-16 strings, nodes of closed files or
unloaded, damaged variable-length data, the dtype of 'vl_uint' nodes, sync()
of compressed nodes, compression() of nodes in writing mode, virtual folders,
errors in saving data, opening damaged files, cleanup_gds(sort=True),
incomplete last rows, sync() and appending after a crash, sparse packed real
numbers, compression(nthread=), multi-dimensional arrays, sub-region writes,
append,
folders, attributes, setdim, exist and delete, and the run-length encoded
("rle.*"), sparse ("sp.*") and unsigned packed real ("packedreal*u") storage
types.
"""

import os
import tempfile

import numpy as np

import pycorearray


# ---------------------------------------------------------------------------

def test_open_example():
	f = pycorearray.gdsfile()
	f.open(pycorearray.get_example_path('ceu_exon.gds'))
	try:
		root = f.root()
		names = root.ls()
		assert 'sample.id' in names and 'genotype' in names
		sid = root.index('sample.id').read()
		assert list(sid[:2]) == ['NA06984', 'NA06985']
		pos = root.index('position').read()
		assert pos.dtype == np.int32 and pos.shape == (1348,)
		geno = root.index('genotype/data').read()
		assert geno.shape == (1348, 90, 2)
		assert int(np.asarray(geno).sum()) == 84331
		# factor decoded to strings
		filt = root.index('annotation/filter').read()
		assert filt[0] == 'PASS'
	finally:
		f.close()


def test_numeric_types():
	fn = os.path.join(tempfile.mkdtemp(), 'num.gds')
	cases = {
		'i8':  np.arange(-5, 5, dtype=np.int8),
		'u8':  np.arange(0, 10, dtype=np.uint8),
		'i16': np.arange(1000, 1010, dtype=np.int16),
		'i32': np.arange(100000, dtype=np.int32),
		'i64': np.arange(5, dtype=np.int64) * 10_000_000_000,
		'f32': (np.arange(20, dtype=np.float32) / 7),
		'f64': np.linspace(-1, 1, 333),
	}
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for nm, v in cases.items():
			r.add(nm, v)
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for nm, v in cases.items():
			got = r.index(nm).read()
			assert np.array_equal(got, v), (nm, got[:5], v[:5])
	finally:
		f.close()


def test_compressors():
	fn = os.path.join(tempfile.mkdtemp(), 'comp.gds')
	data = np.tile(np.arange(2000, dtype=np.int32), 3)  # compressible
	methods = ['', 'ZIP', 'ZIP_RA', 'LZMA', 'LZMA_RA', 'LZ4', 'LZ4_RA']
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for m in methods:
			r.add('c_' + (m or 'none'), data, compress=m)
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for m in methods:
			got = r.index('c_' + (m or 'none')).read()
			assert np.array_equal(got, data), m
	finally:
		f.close()


def test_multidim_and_subregion():
	fn = os.path.join(tempfile.mkdtemp(), 'md.gds')
	a = np.arange(24, dtype=np.int32).reshape(2, 3, 4)
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		n = r.add('cube', a, compress='LZMA_RA')
		# a sub-region write needs a writable (non-compressed) node
		m = r.add('mat', np.zeros((4, 4), dtype=np.int32))
		m.write(np.array([7, 7], dtype=np.int32), start=[1, 1], count=[1, 2])
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		cube = r.index('cube').read()
		assert cube.shape == (2, 3, 4) and np.array_equal(cube, a)
		mat = r.index('mat').read()
		assert mat[1, 1] == 7 and mat[1, 2] == 7 and mat[0, 0] == 0
	finally:
		f.close()


def test_strings_and_append():
	fn = os.path.join(tempfile.mkdtemp(), 'str.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		r.add('s', ['alpha', 'beta', 'gamma'], compress='LZ4_RA')
		n = r.add('grow', np.arange(3, dtype=np.int32))
		n.append(np.arange(3, 6, dtype=np.int32))
		n.append(np.arange(6, 9, dtype=np.int32))
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		assert list(r.index('s').read()) == ['alpha', 'beta', 'gamma']
		assert list(r.index('grow').read()) == list(range(9))
	finally:
		f.close()


def test_read_empty_selection():
	f = pycorearray.gdsfile()
	f.open(pycorearray.get_example_path('ceu_exon.gds'))
	try:
		for nm in ('sample.id', 'allele', 'position', 'annotation/filter'):
			n = f.root().index(nm)
			m = n.description()['dim'][0]
			v = n.readex([np.zeros(m, dtype=bool)])
			assert v.shape == (0,) and v.dtype == n.read().dtype, nm
	finally:
		f.close()


def test_read_no_leak():
	# the str objects should be released with the array
	import gc, sys
	f = pycorearray.gdsfile()
	f.open(pycorearray.get_example_path('ceu_exon.gds'))
	try:
		for nm in ('sample.id', 'annotation/filter'):
			n = f.root().index(nm)
			for i in range(5): n.read()
			gc.collect()
			b = sys.getallocatedblocks()
			for i in range(50): n.read()
			gc.collect()
			assert sys.getallocatedblocks() - b < 40, nm
	finally:
		f.close()


def test_folders_attrs_exist_delete():
	fn = os.path.join(tempfile.mkdtemp(), 'tree.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		g = r.addfolder('grp')
		g.add('x', np.arange(4, dtype=np.int32))
		n = r.add('y', np.arange(4, dtype=np.int32))
		n.putattr('unit', 'm')
		n.putattr('k', 7)
		n.putattr('flag', True)
		n.putattr('vec', [1, 2, 3])
		n.putattr('drop', 'gone')
		n.delattr('drop')
		r.add('tmp', np.arange(3, dtype=np.int32))
		r.index('tmp').delete()
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		assert r.exist('grp/x') and not r.exist('grp/zzz')
		assert list(r.index('grp/x').read()) == [0, 1, 2, 3]
		at = r.index('y').getattr()
		assert at['unit'] == 'm' and at['k'] == 7 and at['flag'] is True
		assert at['vec'] == [1, 2, 3] and 'drop' not in at
		assert r.index('tmp', silent=True) is None
	finally:
		f.close()


def test_apply():
	fn = os.path.join(tempfile.mkdtemp(), 'apply.gds')
	mat = np.arange(24, dtype=np.int32).reshape(4, 6)  # 4 rows x 6 cols
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		f.root().add('m', mat)
		f.root().add('v', np.arange(4, dtype=np.int32))
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		m = f.root().index('m')
		# row sums (iterate axis 0): each slice is a length-6 row
		rs = m.apply(0, lambda x: int(x.sum()), as_is='list')
		assert rs == [np.sum(mat[i]) for i in range(4)], rs
		# column sums (iterate axis 1): each slice is a length-4 column
		cs = m.apply(1, lambda x: int(x.sum()), as_is='list')
		assert cs == [int(mat[:, j].sum()) for j in range(6)], cs
		# unlist
		u = m.apply(0, lambda x: x.astype(np.int64) * 0 + 1, as_is='unlist')
		assert u.size == mat.size
		# multi-node lock-step apply over matching margins
		v = f.root().index('v')
		out = pycorearray.apply_gdsn([m, v], [0, 0],
			lambda row, sv: int(row.sum()) + int(sv), as_is='list')
		assert out == [int(mat[i].sum()) + i for i in range(4)], out
	finally:
		f.close()


def test_digest_summarize_diagnosis():
	import hashlib
	fn = os.path.join(tempfile.mkdtemp(), 'dig.gds')
	v = np.arange(1000, dtype=np.int32)
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		f.root().add('v', v, compress='LZMA_RA')
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		n = f.root().index('v')
		md5 = n.digest('md5')
		assert md5 == hashlib.md5(v.tobytes()).hexdigest()
		assert n.digest('sha256') == hashlib.sha256(v.tobytes()).hexdigest()
		s = n.summarize()
		assert s['min'] == 0 and s['max'] == 999 and s['n'] == 1000
		assert type(s['min']) is int and type(s['max']) is int
		assert abs(s['mean'] - 499.5) < 1e-9
		diag = f.diagnosis()
		assert diag['num_fragment'] >= 1 and diag['size'] > 0
		assert diag['log'][0].startswith('INFO: Open a GDS file')
		# no warning or error
		assert all(x.startswith('INFO: ') for x in diag['log'])
	finally:
		f.close()


def test_moveto_copyto_assign_addfile():
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'mv.gds')
	# an external file to embed
	ext = os.path.join(d, 'payload.bin')
	payload = bytes(range(256)) * 4
	with open(ext, 'wb') as fh:
		fh.write(payload)

	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		r.add('a', np.arange(3, dtype=np.int32))
		r.add('b', np.arange(3, 6, dtype=np.int32))
		# copy a -> a_copy
		r.copyto('a_copy', r.index('a'))
		# assign: make c an empty node then assign from b
		c = r.add('c', np.array([0], dtype=np.int32))
		c.assign(r.index('b'))
		# move a to before b
		r.index('a').moveto(r.index('b'), 'before')
		# embed external file, then extract it
		r.addfile('payload', ext, compress='ZIP')
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		assert list(r.index('a_copy').read()) == [0, 1, 2]
		assert list(r.index('c').read()) == [3, 4, 5]
		out = os.path.join(d, 'out.bin')
		r.index('payload').getfile(out)
		with open(out, 'rb') as fh:
			assert fh.read() == payload
	finally:
		f.close()


def test_rle_types():
	fn = os.path.join(tempfile.mkdtemp(), 'rle.gds')
	# runs of one value, an arithmetic progression and a block of literals
	lit = (np.arange(300, dtype=np.int64) ** 2) % 1000
	mix = np.concatenate([np.full(500, 7), np.arange(10, 1010, 5), lit])
	prog = np.arange(0, 1.0001, 0.01)
	strs = ['A'] * 200 + ['s%d' % i for i in range(150)] + ['B'] * 100
	cases = {
		'u8':  ('rle.uint8',   (mix % 200).astype(np.uint8),  'RleUInt8'),
		'i32': ('rle.int32',   mix.astype(np.int32),          'RleInt32'),
		'i64': ('rle.int64',   mix.astype(np.int64) * 10**10, 'RleInt64'),
		'f32': ('rle.float32', prog.astype(np.float32),       'RleReal32'),
		'f64': ('rle.float64', prog,                          'RleReal64'),
	}
	# alternative storage names and the trait each should map to
	aliases = {'rle.int': 'RleInt32', 'rle.float': 'RleReal32',
		'rle.real': 'RleReal64', 'rle.double': 'RleReal64'}
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for nm, (st, v, _tr) in cases.items():
			r.add(nm, v, storage=st)
		r.add('str', strs, storage='rle.string')
		r.index('i32').append(np.full(50, -3, dtype=np.int32))
		for k, st in enumerate(aliases):
			r.add('alias%d' % k, np.array([1, 1, 2], dtype=np.int32), storage=st)
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		cases['i32'] = (None, np.concatenate([cases['i32'][1],
			np.full(50, -3, dtype=np.int32)]), 'RleInt32')
		for nm, (_st, v, tr) in cases.items():
			n = r.index(nm)
			got = n.read()
			assert got.dtype == v.dtype and np.array_equal(got, v), nm
			assert n.description()['trait'] == tr, (nm, n.description()['trait'])
		# random access across run / progression / literal boundaries
		i32 = cases['i32'][1]
		got = r.index('i32').read(start=[495], count=[300])
		assert np.array_equal(got, i32[495:795])
		# an arithmetic progression is stored compactly
		assert r.index('f64').description()['size'] < 0.05 * prog.nbytes
		assert list(r.index('str').read()) == strs
		assert r.index('str').description()['trait'] == 'RleStr8'
		for k, st in enumerate(aliases):
			assert r.index('alias%d' % k).description()['trait'] == aliases[st], st
	finally:
		f.close()


def test_sparse_types():
	fn = os.path.join(tempfile.mkdtemp(), 'sp.gds')
	v = np.zeros(1000)
	v[[3, 77, 500, 999]] = [1, -2, 3, 4]
	cases = {
		'sp.int8': np.int8, 'sp.int16': np.int16, 'sp.int32': np.int32,
		'sp.int64': np.int64, 'sp.uint8': np.uint8, 'sp.uint16': np.uint16,
		'sp.uint32': np.uint32, 'sp.uint64': np.uint64,
		'sp.real32': np.float32, 'sp.real64': np.float64,
	}
	mat = np.zeros((4, 6), dtype=np.int32)
	mat[1, 2] = 5
	mat[3, 5] = -9
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st, dt in cases.items():
			x = np.abs(v) if np.dtype(dt).kind == 'u' else v
			r.add(st, x.astype(dt), storage=st)
		r.add('sp.int', np.array([0, 2, 0], dtype=np.int32), storage='sp.int')
		n = r.add('old', np.array([0, 2, 0], dtype=np.int32),
			storage='dSparseInt32')
		n.append(np.array([0, 5], dtype=np.int32))
		r.add('sp.real', np.array([0, 0.5, 0]), storage='sp.real')
		r.add('mat', mat, storage='sp.int32')
		n = r.add('grow', np.array([0, 0, 3, 0], dtype=np.int16), storage='sp.int16')
		n.append(np.array([0, 4], dtype=np.int16))
		r.add('dense', np.arange(3, dtype=np.int32))
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for st, dt in cases.items():
			x = (np.abs(v) if np.dtype(dt).kind == 'u' else v).astype(dt)
			n = r.index(st)
			got = n.read()
			assert n.is_sparse() and np.array_equal(got, x), st
		# the format of sparse arrays since gdsfmt v1.50.4
		assert r.index('sp.int').description()['trait'] == 'SpInt32'
		assert r.index('sp.real').description()['trait'] == 'SpReal64'
		# the previous format
		n = r.index('old')
		assert n.description()['trait'] == 'SparseInt32' and n.is_sparse()
		assert list(n.read()) == [0, 2, 0, 0, 5]
		got = r.index('mat').read()
		assert got.shape == (4, 6) and np.array_equal(got, mat)
		assert list(r.index('grow').read()) == [0, 0, 3, 0, 0, 4]
		assert not r.index('dense').is_sparse()
	finally:
		f.close()


def test_packedreal_unsigned():
	fn = os.path.join(tempfile.mkdtemp(), 'pr.gds')
	v = np.array([0.0, 0.25, 0.5, 1.0, 1.5])
	scale = 0.01
	traits = {'packedreal8u': 'PackedReal8U', 'packedreal16u': 'PackedReal16U',
		'packedreal24u': 'PackedReal24U', 'packedreal32u': 'PackedReal32U'}
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st in traits:
			r.add(st, v, storage=st, offset=0.0, scale=scale)
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for st, tr in traits.items():
			n = r.index(st)
			assert n.description()['trait'] == tr, st
			assert np.allclose(n.read(), v, atol=scale / 2), st
	finally:
		f.close()


def test_compressed_append():
	# appending to compressed nodes, and the read / write modes as in R
	fn = os.path.join(tempfile.mkdtemp(), 'app.gds')
	x = np.arange(2000, dtype=np.int32)
	methods = ['ZIP', 'ZIP_RA', 'LZMA', 'LZMA_RA', 'LZ4', 'LZ4_RA']
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for m in methods:
			# an empty compressed node
			n = r.add('e_' + m, storage='int32', compress=m)
			for i in range(20): n.append(x)
			# the compression stays open after the initial data (closezip=False)
			n = r.add('v_' + m, x, compress=m)
			n.append(x)
		# reading needs readmode() first
		n = r.index('v_ZIP')
		try:
			n.read()
			assert False, 'read() should fail before readmode()'
		except RuntimeError as e:
			assert 'readmode' in str(e)
		n.readmode()
		assert np.array_equal(n.read(), np.tile(x, 2))
		# appending to a closed compressed node needs compression('') first
		n = r.add('c', x, compress='ZIP', closezip=True)
		try:
			n.append(x)
			assert False, 'append() should fail after closezip=True'
		except RuntimeError as e:
			assert 'compression' in str(e)
		n.compression('')
		n.append(x)
		# the dimensions of an empty node
		assert r.add('d', storage='int32', valdim=[0, 3]).description()['dim'] == [0, 3]
	finally:
		f.close()

	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for m in methods:
			n = r.index('e_' + m)
			assert n.description()['compress'].split('.')[0] == m, m
			assert np.array_equal(n.read(), np.tile(x, 20)), m
			assert np.array_equal(r.index('v_' + m).read(), np.tile(x, 2)), m
		assert np.array_equal(r.index('c').read(), np.tile(x, 2))
	finally:
		f.close()


def test_copyto_vl_int():
	# a copy of more than 8192 elements failed, and a smaller one could not
	# be read after the file was opened again (gdsfmt 1.50.2)
	fn = os.path.join(tempfile.mkdtemp(), 'vl.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for nm, st, x in (('a', 'vl_int', np.arange(-5000, 5000)),
				('b', 'vl_uint', np.arange(20000)), ('c', 'vl_int', np.arange(100))):
			n = r.add(nm, x, storage=st)
			assert np.array_equal(r.copyto(nm + '2', n).read(), x), nm
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		r = f.root()
		for nm in ('a', 'b', 'c'):
			n = r.index(nm + '2')
			assert n.description()['storage'] == r.index(nm).description()['storage']
			assert np.array_equal(n.read(), r.index(nm).read()), nm
	finally:
		f.close()


def test_compressed_reopen():
	# in a file opened again for writing, appending to a compressed node gave
	# no error but crashed when the file was closed; compression() on a node
	# with no element did not save the new method (gdsfmt 1.50.2, #15)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'z.gds')
	x = np.arange(100, dtype=np.int32)
	methods = ['', 'ZIP', 'LZ4_RA']
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		r.add('x', x, compress='ZIP')
		for m in methods:
			r.add('e_' + m, storage='int32', compress='ZIP_RA').compression(m)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn, readonly=False)
	try:
		n = f.root().index('x')
		try:
			n.append(x)
			assert False, 'append() should fail on a compressed node'
		except RuntimeError as e:
			assert 'compression' in str(e)
		for m in methods:
			n = f.root().index('e_' + m)
			assert n.description()['compress'].split('.')[0] == m, m
			assert n.read().shape == (0,), m
		f.root().index('e_').append(x)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		assert np.array_equal(f.root().index('x').read(), x)
		assert np.array_equal(f.root().index('e_').read(), x)
	finally:
		f.close()


def test_addfile_compression_reopen():
	# compression() on an embedded file in a file opened again was not saved,
	# getfile() then wrote an empty file, and its data stayed in the file
	# after delete() and cleanup_gds() (gdsfmt 1.50.2)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'af.gds')
	ext = os.path.join(d, 'payload.bin')
	payload = bytes(range(256)) * 400
	with open(ext, 'wb') as fh:
		fh.write(payload)
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		f.root().addfile('payload', ext)
		f.root().add('y', np.arange(10, dtype=np.int32))
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn, readonly=False)
	try:
		n = f.root().index('payload')
		assert n.description()['compress'] == ''
		n.compression('ZIP')
		n.putattr('a', 1)
	finally:
		f.close()
	# the space of the uncompressed data is freed by cleanup_gds()
	pycorearray.cleanup_gds(fn, verbose=False)
	assert os.path.getsize(fn) < len(payload) // 4
	f = pycorearray.gdsfile(); f.open(fn, readonly=False)
	try:
		n = f.root().index('payload')
		d_ = n.description()
		assert d_['encoder'] == 'ZIP' and d_['compress'] == 'ZIP.def'
		assert 0 < d_['cpratio'] < 0.25 and d_['size'] == len(payload)
		out = os.path.join(d, 'out.bin')
		n.getfile(out)
		with open(out, 'rb') as fh:
			assert fh.read() == payload
		f.root().delete('payload')
	finally:
		f.close()
	pycorearray.cleanup_gds(fn, verbose=False)
	assert os.path.getsize(fn) < 1000


def _damage_zra(fn):
	# damage the header of the only ZIP_RA stream in a file
	with open(fn, 'rb') as fh:
		b = fh.read()
	assert b.count(b'ZRA\x10') == 1
	with open(fn, 'wb') as fh:
		fh.write(b.replace(b'ZRA\x10', b'QQQ\x10'))


def test_damaged_compressed_node():
	# a node whose compressed data cannot be decoded is loaded, reading it
	# gives the error, and the file can be closed (gdsfmt 1.50.2)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'bad.gds')
	ext = os.path.join(d, 'payload.bin')
	with open(ext, 'wb') as fh:
		fh.write(b'abc' * 100000)
	for embed in (False, True):
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			r = f.root()
			if embed:
				r.addfile('x', ext, compress='ZIP_RA')
			else:
				r.add('x', np.arange(100000, dtype=np.int32), compress='ZIP_RA',
					closezip=True)
			r.add('y', np.arange(10, dtype=np.int32))
		finally:
			f.close()
		_damage_zra(fn)
		f = pycorearray.gdsfile(); f.open(fn, readonly=False)
		try:
			n = f.root().index('x')
			assert n.description()['compress'].startswith('ZIP_RA'), embed
			try:
				if embed:
					n.getfile(os.path.join(d, 'out.bin'))
				else:
					n.read()
				assert False, 'reading damaged data should fail'
			except (OSError, RuntimeError) as e:
				assert 'random access' in str(e)
			assert list(f.root().index('y').read()) == list(range(10))
			n.delete()
		finally:
			f.close()
		pycorearray.cleanup_gds(fn, verbose=False)
		assert os.path.getsize(fn) < 1000, embed


def _strings(rng, n):
	return ['gene%05d|%s' % (rng.integers(20000), 'éx' * int(rng.integers(8)))
		for i in range(n)]


def test_self_reference():
	# assign(x, x) emptied x, and copying a folder into itself never returned
	# (gdsfmt 1.50.2)
	rng = np.random.default_rng(1000)
	fn = os.path.join(tempfile.mkdtemp(), 'self.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st in ('int32', 'float64', 'bit2', 'vl_int', 'string', 'sp.int32'):
			for n in (70003, 10):
				if st == 'string':
					x = [str(v) for v in rng.integers(1, 10**6, n)]
				elif st == 'sp.int32':
					x = np.zeros(n, dtype=np.int32); x[::7] = 1
				else:
					x = rng.integers(0, 4, n).astype(np.float64 if st == 'float64' else np.int32)
				a = r.add('%s_%d' % (st, n), x, storage=st)
				a.assign(a)
				assert list(a.read()) == list(x), (st, n)
		d = r.addfolder('dir')
		d.add('x', np.arange(10, dtype=np.int32))
		s = d.addfolder('sub')
		for target in (d, s):
			try:
				target.copyto('copy', d)
				assert False, 'copying a folder into itself should fail'
			except RuntimeError as e:
				assert 'sub folder' in str(e)
		assert d.ls() == ['x', 'sub'] and s.ls() == []
	finally:
		f.close()


def test_copyto_packedreal():
	# copyto() did not keep the offset and scale of a packed real node
	f = pycorearray.gdsfile(); f.create(os.path.join(tempfile.mkdtemp(), 'pr.gds'))
	try:
		r = f.root()
		x = np.round(np.linspace(100, 101, 1000), 3)
		n = r.add('p', x, storage='packedreal16', offset=100.5, scale=0.0001)
		assert np.array_equal(r.copyto('p2', n).read(), n.read())
	finally:
		f.close()


def test_append_too_long():
	# appending past a length of 2^31-1 saved a wrong dimension (gdsfmt 1.50.2)
	fn = os.path.join(tempfile.mkdtemp(), 'long.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		n = f.root().add('x', storage='sp.int8')
		n.setdim([2**31 - 1])
		try:
			n.append(np.array([1, 2], dtype=np.int8))
			assert False, 'append() should fail'
		except OSError as e:
			assert 'Too many elements' in str(e)
	finally:
		f.close()
	# a few hundred bytes, since a sparse node stores no zero
	assert os.path.getsize(fn) < 4096
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		assert f.root().index('x').description()['dim'] == [2**31 - 1]
	finally:
		f.close()
	os.remove(fn)


def test_vl_int_compression():
	# compression() lost the end of a "vl_int" or "vl_uint" node, and could
	# damage a node just resized by setdim() (gdsfmt 1.50.2)
	fn = os.path.join(tempfile.mkdtemp(), 'vlz.gds')
	x = np.arange(100000, dtype=np.int64) * 1000
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st in ('vl_int', 'vl_uint'):
			r.add(st, x, storage=st)
			assert np.array_equal(r.add(st + '_z', x, storage=st).compression(
				'ZIP').readmode().read(), x), st
			n = r.add(st + '_d', x, storage=st)
			n.setdim([100500])
			n.compression('ZIP').readmode()
			assert np.array_equal(n.read(), np.concatenate([x, np.zeros(500, int)])), st
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn, readonly=False)
	try:
		for st in ('vl_int', 'vl_uint'):
			f.root().index(st).compression('LZ4_RA')
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		for st in ('vl_int', 'vl_uint'):
			assert np.array_equal(f.root().index(st).read(), x), st
			assert np.array_equal(f.root().index(st + '_z').read(), x), st
	finally:
		f.close()


def test_resize_variable_length():
	# changing the length of a variable-length string, "vl_int", "vl_uint" or
	# sparse node, then appending, gave wrong or unreadable data (gdsfmt 1.50.2)
	rng = np.random.default_rng(1000)
	fn = os.path.join(tempfile.mkdtemp(), 'resize.gds')
	ans = {}
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st in ('string', 'cstring', 'string32', 'cstring32', 'vl_int',
				'vl_uint', 'sp.int32', 'sp.real64'):
			if 'string' in st:
				x, y, z = _strings(rng, 70000), _strings(rng, 500), ['']
			else:
				x = rng.integers(0, 10**6, 70000)
				if st.startswith('sp.'): x[x % 13 != 0] = 0
				y, z = x[:500], [0]
				x, y = list(x), list(y)
			a = r.add(st + ' grow', x, storage=st)
			a.setdim([70100]); a.append(y if 'string' in st else np.array(y))
			ans[st + ' grow'] = x + z * 100 + y
			b = r.add(st + ' shrink', x, storage=st)
			b.setdim([69000]); b.append(y if 'string' in st else np.array(y))
			ans[st + ' shrink'] = x[:69000] + y
			c = r.add(st + ' valdim', x, storage=st, valdim=[70010])
			c.append(y if 'string' in st else np.array(y))
			ans[st + ' valdim'] = x + z * 10 + y
			for nm in ('grow', 'shrink', 'valdim'):
				n = r.index(st + ' ' + nm)
				e = ans[st + ' ' + nm]
				assert list(n.read()) == e, (st, nm)
				for i in (len(e) - 3, 65534, 35000, 7):
					assert list(n.read(start=[i], count=[3])) == e[i:i+3], (st, nm, i)
			if 'string' not in st:
				# only the first dimension can be changed with permute=True
				m = r.add(st + ' mat', np.zeros((100, 4), dtype=np.int32), storage=st)
				try:
					m.setdim([100, 5], permute=True)
					assert False, 'setdim() should fail'
				except OSError as e:
					assert 'can be resized' in str(e)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		for nm, e in ans.items():
			assert list(f.root().index(nm).read()) == e, nm
	finally:
		f.close()


def test_write_strings():
	# after write() replaced strings, reading gave wrong strings until the
	# file was opened again, and appending after reopening it could make the
	# node unreadable (gdsfmt 1.50.2)
	rng = np.random.default_rng(1000)
	fn = os.path.join(tempfile.mkdtemp(), 'ws.gds')
	ans = {}
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		for st in ('string', 'cstring'):
			x = _strings(rng, 70000)
			n = f.root().add(st, x, storage=st)
			n.write(['L' * 30] * 100, start=[1000], count=[100])
			n.write(['s'] * 100, start=[50000], count=[100])
			ans[st] = x[:1000] + ['L' * 30] * 100 + x[1100:50000] + ['s'] * 100 + x[50100:]
			assert list(n.read()) == ans[st], st
			assert list(n.read(start=[49999], count=[3])) == ans[st][49999:50002], st
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn, readonly=False)
	try:
		for st in ('string', 'cstring'):
			y = _strings(rng, 300)
			f.root().index(st).append(y)
			ans[st] += y
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		for st in ('string', 'cstring'):
			n = f.root().index(st)
			assert list(n.read()) == ans[st], st
			assert list(n.read(start=[70100], count=[100])) == ans[st][70100:70200], st
	finally:
		f.close()


def test_utf16_strings():
	# UTF-16 string nodes could not be read: "Data type is not supported."
	x = ['abc', '', 'éx café', '中文字符', 'emoji 😀🧬', 'a' * 300] * 15000
	fn = os.path.join(tempfile.mkdtemp(), 'u16.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		for st in ('string16', 'cstring16', 'fstring16'):
			for cp in ('', 'ZIP_RA'):
				f.root().add(st + cp, x, storage=st, compress=cp, closezip=True)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		for st in ('string16', 'cstring16', 'fstring16'):
			for cp in ('', 'ZIP_RA'):
				n = f.root().index(st + cp)
				v = n.read()
				assert v.dtype == object and list(v) == x, (st, cp)
				assert list(n.read(start=[69998], count=[5])) == x[69998:70003]
				assert list(n.readex([np.arange(len(x)) % 7 == 4])) == x[4::7]
				assert list(n.read(cvt='utf16')) == x and list(n.read(cvt='utf8')) == x
	finally:
		f.close()
	# cvt='utf16' on a UTF-8 node
	f = pycorearray.gdsfile(); f.open(pycorearray.get_example_path('ceu_exon.gds'))
	try:
		n = f.root().index('sample.id')
		assert list(n.read(cvt='utf16')) == list(n.read())
	finally:
		f.close()


def test_stale_node_objects():
	# a node of a closed file could be taken for a node of a file opened later,
	# and using a node after unload() crashed Python
	d = tempfile.mkdtemp()
	def check_invalid(fun):
		try:
			fun()
			assert False, 'the node object should be invalid'
		except RuntimeError as e:
			assert 'Invalid GDS node object' in str(e)
	# a new file often gets the memory address of the closed one
	for i in range(5):
		f = pycorearray.gdsfile(); f.create(os.path.join(d, 'a.gds'))
		r = f.root(); n = r.add('x', np.arange(5))
		f.close()
		f2 = pycorearray.gdsfile(); f2.create(os.path.join(d, 'b.gds'))
		try:
			n2 = f2.root().add('x', np.arange(10))
			check_invalid(r.ls)
			check_invalid(n.read)
			check_invalid(lambda: r.add('y', np.arange(3)))
			assert f2.root().ls() == ['x']
			assert list(n2.read()) == list(range(10))
		finally:
			f2.close()
	f = pycorearray.gdsfile(); f.create(os.path.join(d, 'c.gds'))
	try:
		n = f.root().add('x', np.arange(5))
		m = f.root().index('x')
		n.unload()
		for i in range(50):
			f.root().add('y%d' % i, np.arange(3))
		check_invalid(m.read)
		assert list(f.root().index('x').read()) == list(range(5))
	finally:
		f.close()


def test_node_objects_after_errors():
	# a folder object was invalid after delete() failed, and unload() did
	# nothing on the root
	fn = os.path.join(tempfile.mkdtemp(), 'err.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		d = r.addfolder('dir'); d.add('x', np.arange(3))
		try:
			d.delete()
			assert False, 'deleting a folder with items should fail'
		except (OSError, RuntimeError) as e:
			assert 'delete the item(s)' in str(e)
		assert d.ls() == ['x'] and list(d.index('x').read()) == [0, 1, 2]
		d.delete(force=True)
		assert r.ls() == []
		try:
			r.unload()
			assert False, 'unloading the root should fail'
		except (OSError, RuntimeError) as e:
			assert 'root' in str(e)
		assert r.ls() == []
	finally:
		f.close()


def _vl_int_bytes(v):
	# the bytes of integers stored in a 'vl_int' node
	out = []
	for x in v:
		z = (x << 1) ^ (x >> 63)
		while z >= 0x80:
			out.append((z & 0x7F) | 0x80); z >>= 7
		out.append(z)
	return bytes(out)


def test_damaged_variable_length():
	# damaged strings or 'vl_int' data gave wrong values without an error, also
	# for the elements after the damage (gdsfmt 1.50.3)
	fn = os.path.join(tempfile.mkdtemp(), 'vl.gds')
	for st in ('string', 'cstring', 'vl_int'):
		if st == 'vl_int':
			x = np.tile(np.array([200, 5000], dtype=np.int64), 100000)
		else:
			x = ['rs%d' % (100000 + i) for i in range(1, 200001)]
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			f.root().add('x', x, storage=st)
		finally:
			f.close()
		# change one byte before the 65537th element
		with open(fn, 'rb') as fh:
			b = bytearray(fh.read())
		if st == 'vl_int':
			# the first byte of an integer becomes the only one
			ofs = b.find(_vl_int_bytes([200, 5000, 200, 5000]))
			i = next(k for k in range(ofs + 100000, len(b)) if b[k] >= 0x80)
			b[i] ^= 0x80
		elif st == 'cstring':
			# a string becomes two strings
			ofs = b.find(b'rs100001')
			i = next(k for k in range(ofs + 100000, len(b)) if b[k] != 0)
			b[i] = 0
		else:
			# the length before a string becomes smaller
			ofs = b.find(b'rs100001') - 1
			i = next(k for k in range(ofs + 100000, len(b))
				if b[k+1:k+3] == b'rs')
			b[i] -= 1
		with open(fn, 'wb') as fh:
			fh.write(b)
		f = pycorearray.gdsfile(); f.open(fn)
		try:
			n = f.root().index('x')
			for k in range(2):
				try:
					n.read()
					assert False, 'reading damaged data should fail'
				except (OSError, RuntimeError) as e:
					assert str(e).startswith('Damaged'), (st, str(e))
				# the elements after the damaged part
				v = n.read(start=[69999], count=[100000])
				assert list(v) == list(x[69999:169999]), st
		finally:
			f.close()


def test_sync_compressed_writing():
	# a compressed node still in writing mode could not be read if Python
	# stopped after sync() (gdsfmt 1.50.3)
	import shutil
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'sync.gds'); fn2 = os.path.join(d, 'copy.gds')
	def newval(st, n):
		if st == 'bit2':
			return rng.integers(0, 4, n).astype(np.uint8)
		if st == 'string':
			return [str(v) for v in rng.integers(1, 10**6, n)]
		if st == 'sp.int32':
			return rng.choice(np.r_[0, 0, 0, np.arange(1, 101)], n).astype(np.int32)
		return rng.integers(1, 10**6, n).astype(np.int32)
	sts = ('int32', 'bit2', 'string', 'sp.int32')
	def check(fname, val, msg, closed=False):
		f2 = pycorearray.gdsfile(); f2.open(fname)
		try:
			for st in sts:
				v = val[st]
				# without the values which do not fill a byte
				if st == 'bit2' and not closed:
					v = v[:len(v) // 4 * 4]
				x = f2.root().index(st).read()
				if hasattr(x, 'toarray'):
					x = x.toarray().ravel()
				assert list(x) == list(v), (msg, st)
		finally:
			f2.close()
	for cp in ('ZIP', 'ZIP_RA:16K', 'LZ4', 'LZ4_RA:16K', 'LZMA', 'LZMA_RA:32K'):
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			nodes = {st: f.root().add(st, storage=st, compress=cp) for st in sts}
			val = {st: [] for st in sts}
			def append(n):
				for st in sts:
					v = newval(st, n)
					nodes[st].append(v)
					val[st].extend(list(v))
			append(5003)
			f.sync()
			val1 = {st: list(v) for st, v in val.items()}
			# a copy of the file is what is left if Python stops now
			shutil.copyfile(fn, fn2); check(fn2, val1, cp + ' sync')
			for i in range(2):
				append(30001)
				shutil.copyfile(fn, fn2); check(fn2, val1, cp + ' append')
			f.sync()
			shutil.copyfile(fn, fn2); check(fn2, val, cp + ' sync again')
			append(100)
		finally:
			f.close()
		check(fn, val, cp + ' closed', closed=True)


def test_compression_keeps_data():
	# compression() lost the data of a node in writing mode or of a node added
	# by addfile(), or damaged it with an invalid method (gdsfmt 1.50.3)
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'cp.gds')
	ext = os.path.join(d, 'raw.bin'); out = os.path.join(d, 'out.bin')
	n0 = 20001
	val = {
		'int32': rng.integers(1, 10**6, n0).astype(np.int32),
		'bit2': rng.integers(0, 4, n0).astype(np.uint8),
		'string': [str(v) for v in rng.integers(1, 10**6, n0)],
	}
	raw = rng.integers(0, 256, n0).astype(np.uint8).tobytes()
	with open(ext, 'wb') as fh:
		fh.write(raw)
	def getraw(n):
		n.getfile(out)
		with open(out, 'rb') as fh:
			return fh.read()
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for cp in ('ZIP', 'ZIP_RA', 'LZ4', 'LZ4_RA', 'LZMA_RA'):
			for st, v in val.items():
				# still in writing mode
				for cp2 in ('', 'ZIP_RA:16K'):
					n = r.add('%s %s writing %s' % (cp, st, cp2), v, storage=st,
						compress=cp, closezip=False)
					n.compression(cp2)
					assert list(n.read()) == list(v), (cp, st, cp2)
				# an invalid method, and then the node is saved
				for closezip in (True, False):
					n = r.add('%s %s invalid %s' % (cp, st, closezip), v,
						storage=st, compress=cp, closezip=closezip)
					try:
						n.compression('INVALID')
						assert False, 'an invalid method should fail'
					except (OSError, RuntimeError):
						pass
					n.putattr('attr', 1)
			n = r.addfile('%s file' % cp, ext, compress='')
			n.compression(cp)
			assert getraw(n) == raw, cp
			try:
				n.compression('INVALID')
				assert False, 'an invalid method should fail'
			except (OSError, RuntimeError):
				pass
			n.compression('LZ4_RA:16K')
			assert getraw(n) == raw, cp
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		for nm in f.root().ls():
			n = f.root().index(nm)
			if nm.endswith('file'):
				assert getraw(n) == raw, nm
			else:
				assert list(n.read()) == list(val[nm.split(' ')[1]]), nm
	finally:
		f.close()


def test_damaged_zip_message():
	# damaged ZIP data gave "please call 'readmode()' before reading"
	rng = np.random.default_rng(1000)
	fn = os.path.join(tempfile.mkdtemp(), 'zip.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		f.root().add('x', rng.integers(0, 10**6, 200000).astype(np.int32),
			compress='ZIP', closezip=True)
	finally:
		f.close()
	with open(fn, 'rb') as fh:
		b = bytearray(fh.read())
	for k in range(len(b) // 2, len(b) // 2 + 64):
		b[k] ^= 0x5A
	with open(fn, 'wb') as fh:
		fh.write(b)
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		f.root().index('x').read()
		assert False, 'reading damaged data should fail'
	except (OSError, RuntimeError) as e:
		assert 'ZIP' in str(e) and 'readmode' not in str(e), str(e)
	finally:
		f.close()


def test_virtual_folders():
	# a virtual folder linking to its own file, and one whose linked file does
	# not exist (gdsfmt 1.50.3)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'v.gds'); fn2 = os.path.join(d, 'v2.gds')
	f = pycorearray.gdsfile(); f.create(fn2)
	try:
		f.root().add('y', np.arange(1, 6))
	finally:
		f.close()
	cwd = os.getcwd()
	os.chdir(d)
	try:
		f = pycorearray.gdsfile(); f.create('v.gds')
		try:
			r = f.root()
			r.add('x', np.arange(1, 11))
			r.addfolder('self1', type='virtual', gds_fn='v.gds')
			r.addfolder('self2', type='virtual', gds_fn='./v.gds')
			for nm in ('other', 'v1', 'v2', 'v3'):
				r.addfolder(nm, type='virtual', gds_fn='v2.gds')
		finally:
			f.close()
		f = pycorearray.gdsfile(); f.open('v.gds')
		try:
			r = f.root()
			for nm in ('self1', 'self2'):
				x = r.index(nm).description()
				assert not x['good'] and 'links back' in x['message'], nm
			assert r.index('other').description()['good']
			assert list(r.index('other/y').read()) == [1, 2, 3, 4, 5]
			assert list(r.index('x').read()) == list(range(1, 11))
		finally:
			f.close()
		os.remove('v2.gds')
		f = pycorearray.gdsfile(); f.open('v.gds', readonly=False)
		try:
			r = f.root()
			r.delete('v1')
			r.addfolder('v2', type='virtual', gds_fn='v3.gds', replace=True)
			r.copyto('v3copy', r.index('v3'))
		finally:
			f.close()
		f = pycorearray.gdsfile(); f.open('v.gds')
		try:
			assert f.root().ls() == ['x', 'self1', 'self2', 'other', 'v2', 'v3',
				'v3copy']
		finally:
			f.close()
	finally:
		os.chdir(cwd)


def test_readex_vl_9byte():
	# readex() of 'vl_int' and 'vl_uint' nodes with 9-byte values gave wrong
	# values (gdsfmt 1.50.3)
	fn = os.path.join(tempfile.mkdtemp(), 'vl9.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		x = {'vl_uint': np.array([1, 2**63 + 5, 3, 2**64 - 1, 7, 2**60, 9] * 3000,
				dtype=np.uint64),
			'vl_int': np.array([1, -2**62 - 5, 3, 2**63 - 1, -7, -2**63, 9] * 3000,
				dtype=np.int64)}
		sel = np.zeros(21000, dtype=bool); sel[1::3] = True
		for st, v in x.items():
			n = f.root().add(st, v, storage=st)
			assert np.array_equal(n.readex([sel]), v[sel]), st
	finally:
		f.close()


def test_vl_uint_dtype():
	# a 'vl_uint' node was read as int64, so values of at least 2^63 were
	# negative
	fn = os.path.join(tempfile.mkdtemp(), 'vlu.gds')
	v = np.array([0, 1, 2**53 + 1, 2**63, 2**64 - 1], dtype=np.uint64)
	w = np.array([-2**63, -1, 0, 2**63 - 1], dtype=np.int64)
	sel = np.array([False, True, False, True, True])
	def check(r):
		for nm in ('x', 'copy'):
			n = r.index(nm)
			for got in (n.read(), n.readex([sel]), n.read(start=[3], count=[2])):
				assert got.dtype == np.uint64, (nm, got.dtype)
			assert np.array_equal(n.read(), v), nm
			assert np.array_equal(n.readex([sel]), v[sel]), nm
			assert n.description()['type'] == 'Integer'
			# exact min and max, beyond the 53 bits of a float
			s = n.summarize()
			assert (s['min'], s['max']) == (0, 2**64 - 1), nm
		n = r.index('y')
		assert n.read().dtype == np.int64 and np.array_equal(n.read(), w)
		s = n.summarize()
		assert (s['min'], s['max']) == (-2**63, 2**63 - 1)
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		r.copyto('copy', r.add('x', v, storage='vl_uint'))
		r.add('y', w, storage='vl_int')
		check(r)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		check(f.root())
	finally:
		f.close()


def _with_file_size_limit(size, fun):
	# run fun() with writing to files limited to 'size' bytes, POSIX only
	import resource, signal
	old_sig = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
	old_lim = resource.getrlimit(resource.RLIMIT_FSIZE)
	resource.setrlimit(resource.RLIMIT_FSIZE, (size, old_lim[1]))
	try:
		return fun()
	finally:
		resource.setrlimit(resource.RLIMIT_FSIZE, old_lim)
		signal.signal(signal.SIGXFSZ, old_sig)


def test_save_errors():
	# Python was terminated if the data could not be saved when a file was
	# closed or by getfile() (e.g., disk full); now there is an error
	if os.name != 'posix':
		return
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'full.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	n = f.root().add('x', storage='int32', compress='ZIP')
	for i in range(10):
		n.append(rng.integers(0, 2**31 - 1, 100000).astype(np.int32))
	def close():
		try:
			f.close()
			assert False, 'close() should fail'
		except OSError:
			pass
	_with_file_size_limit(os.path.getsize(fn), close)
	assert f.fileid == -1
	f.close()
	# getfile()
	ext = os.path.join(d, 'raw.bin'); out = os.path.join(d, 'out.bin')
	with open(ext, 'wb') as fh:
		fh.write(os.urandom(3 << 20))
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		n = f.root().addfile('file', ext)
		def getfile():
			try:
				n.getfile(out)
				assert False, 'getfile() should fail'
			except OSError:
				pass
		_with_file_size_limit((3 << 20) - 100, getfile)
	finally:
		f.close()


def test_open_allow_error():
	# open(allow_error=True) opens a file cut off at the end, or with zeros at
	# the end, e.g., after a system crash
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'a.gds'); fn2 = os.path.join(d, 'b.gds')
	val = np.arange(1, 3001, dtype=np.int32)
	st = ['v%d' % i for i in range(1, 70001)]
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		r.add('int', val, compress='ZIP_RA', closezip=True)
		r.add('str', st)
		# 'last' is at the end of the file, so only its data are lost
		r.add('last', rng.uniform(size=5000))
	finally:
		f.close()
	with open(fn, 'rb') as fh:
		dat = fh.read()
	for n in (3, 9, 15, 40, 3000, 30000):
		with open(fn2, 'wb') as fh:
			fh.write(dat[:-n])
		# add a new node and change an old one
		f = pycorearray.gdsfile(); f.open(fn2, readonly=False, allow_error=True)
		try:
			# the damage found
			assert any(x.startswith('ERROR: ') for x in f.diagnosis()['log']), n
			f.root().add('new', np.arange(1, 11, dtype=np.int32))
			f.root().index('int').putattr('attr', 'y' * 500)
		finally:
			f.close()
		# the file can be opened without allow_error
		f = pycorearray.gdsfile(); f.open(fn2, readonly=False)
		try:
			f.root().index('new').append(np.arange(11, 20001, dtype=np.int32))
		finally:
			f.close()
		f = pycorearray.gdsfile(); f.open(fn2)
		try:
			r = f.root()
			assert r.ls() == ['int', 'str', 'last', 'new'], n
			assert np.array_equal(r.index('int').read(), val), n
			assert r.index('int').getattr()['attr'] == 'y' * 500, n
			assert list(r.index('str').read()) == st, n
			assert np.array_equal(r.index('new').read(),
				np.arange(1, 20001, dtype=np.int32)), n
			try:
				r.index('last').read()
				assert False, 'the lost data should not be read'
			except (OSError, RuntimeError):
				pass
		finally:
			f.close()
	# zeros at the end
	with open(fn2, 'wb') as fh:
		fh.write(dat + bytes(5000))
	f = pycorearray.gdsfile(); f.open(fn2, allow_error=True)
	try:
		r = f.root()
		assert np.array_equal(r.index('int').read(), val)
		assert list(r.index('str').read()) == st
		assert len(r.index('last').read()) == 5000
	finally:
		f.close()


def test_cleanup_sort():
	# cleanup_gds(sort=True), the default as in R, places the data blocks of
	# the nodes with less data first
	rng = np.random.default_rng(1)
	fn = os.path.join(tempfile.mkdtemp(), 'clean.gds')
	for sort in (True, False):
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			r = f.root()
			a = r.add('a', storage='int32')
			r.add('tmp', rng.integers(0, 9, 50000).astype(np.int32))
			b = r.add('b', storage='string')
			va, vb = [], []
			# fragmented, since the data of 'a' and 'b' are added in turn
			for i in range(20):
				x = np.full(2000, 1000 + i, dtype=np.int32)
				a.append(x); va.extend(x)
				y = ['zz%04d' % (i*3 + k) for k in range(3)]
				b.append(y); vb.extend(y)
			r.delete('tmp')
		finally:
			f.close()
		size = os.path.getsize(fn)
		pycorearray.cleanup_gds(fn, verbose=False, sort=sort)
		assert os.path.getsize(fn) < size
		f = pycorearray.gdsfile(); f.open(fn)
		try:
			assert list(f.root().index('a').read()) == va
			assert list(f.root().index('b').read()) == vb
		finally:
			f.close()
		if sort:
			with open(fn, 'rb') as fh:
				dat = fh.read()
			# the strings of 'b' are before the integers of 'a'
			assert dat.find(b'zz0000') < dat.find(va[0].tobytes() * 4)


def _values(st, v):
	# the values 'v' for the storage mode 'st'
	if 'string' in st:
		return [str(int(a)) for a in v]
	if 'real' in st or 'float' in st:
		return np.asarray(v, dtype=np.float64)
	if st == 'bit8':
		return np.asarray(v, dtype=np.uint8)
	if st in ('vl_int', 'vl_uint'):
		return np.asarray(v, dtype=np.int64 if st == 'vl_int' else np.uint64)
	return np.asarray(v, dtype=np.int32)


def _concat(*a):
	return sum((list(x) for x in a), []) if isinstance(a[0], list) else \
		np.concatenate(a)


def _same(x, y):
	x = np.asarray(x).ravel()
	return x.dtype == object and list(x) == list(y) or \
		x.dtype != object and np.array_equal(x, np.asarray(y))


def test_append_incomplete_row():
	# if the last row of a sparse, run-length encoded, 'vl_int', 'vl_uint' or
	# variable-length string node was incomplete when the file was closed,
	# appending more data or copying the node after reopening the file could
	# damage the data; the incomplete row is now removed (gdsfmt 1.50.4)
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'a.gds'); fn2 = os.path.join(d, 'b.gds')
	NR = 1000
	def check(n, val, msg):
		assert n.description()['dim'] == [len(val) // NR, NR], msg
		assert _same(n.read(), val), msg
		for j in sorted({len(val) // NR, 1, 150, 101, 250}):
			if j <= len(val) // NR:
				assert _same(n.read(start=[j-1, 0], count=[1, NR]),
					val[(j-1)*NR:j*NR]), (msg, j)
	for st in ('int32', 'bit8', 'vl_int', 'vl_uint', 'string', 'cstring',
			'string16', 'sp.int32', 'sp.real64', 'dSparseInt32', 'rle.int32',
			'rle.float64', 'rle.string'):
		# 101.5 rows: the values and zeros go on in the incomplete row
		x = rng.choice(np.r_[0, 0, np.arange(1, 201)], 101*NR + NR//2)
		i = 101*NR
		x[i-21:i+20] = 0 if st in ('sp.int32', 'rle.int32') else 7
		x = _values(st, x); xx = x[:i]
		y = _values(st, rng.choice(np.r_[0, np.arange(1, 201)], 200*NR))
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			for nm in ('a', 'c'):
				f.root().add(nm, storage=st, valdim=[0, NR]).append(x)
			f.root().add('zero', storage=st, valdim=[0, NR]).append(x[:900])
			f.root().add('y', y, storage=st, valdim=[200, NR])
		finally:
			f.close()
		# copy the node to another file, and append more to the new node
		f = pycorearray.gdsfile(); f.open(fn)
		f2 = pycorearray.gdsfile(); f2.create(fn2)
		try:
			check(f.root().index('a'), xx, st + ' reopened')
			n = f2.root().copyto('a', f.root().index('a'))
			n.append(y)
			check(n, _concat(xx, y), st + ' copied')
		finally:
			f2.close(); f.close()
		f = pycorearray.gdsfile(); f.open(fn, readonly=False)
		try:
			r = f.root()
			r.index('a').append(y)
			r.index('zero').append(y)
			if st != 'cstring':
				r.index('c').setdim([150, NR])
				r.index('c').append(y)
			zero = [''] * (49*NR) if 'string' in st else _values(st, [0] * (49*NR))
			for k in (1, 2):
				r = f.root()
				check(r.index('a'), _concat(xx, y), '%s append %d' % (st, k))
				check(r.index('zero'), y, '%s no complete row %d' % (st, k))
				if st != 'cstring':
					check(r.index('c'), _concat(xx, zero, y),
						'%s longer %d' % (st, k))
				f.close()
				f = pycorearray.gdsfile(); f.open(fn)
		finally:
			f.close()


def test_append_incomplete_row_setdim():
	# the dimension is changed when the last row is incomplete, and a node
	# without columns (gdsfmt 1.50.4)
	fn = os.path.join(tempfile.mkdtemp(), 'a.gds')
	for st in ('int32', 'vl_int', 'string', 'sp.int32', 'dSparseInt32',
			'rle.int32', 'rle.string'):
		for val in (np.arange(101, 115), np.full(14, 7)):
			v10 = _values(st, val[:10])
			v13 = _values(st, np.r_[val[:10], 1:4])
			for cp in ('', 'ZIP_RA'):
				msg = (st, cp, int(val[0]))
				f = pycorearray.gdsfile(); f.create(fn)
				try:
					f.root().add('x', storage=st, valdim=[0, 5],
						compress=cp).append(_values(st, val))
				finally:
					f.close()
				# the same number of elements
				for dm in ([10], [5, 2], [10]):
					f = pycorearray.gdsfile(); f.open(fn, readonly=False)
					try:
						n = f.root().index('x')
						n.setdim(dm)
						assert _same(n.read(), v10), msg + (dm,)
					finally:
						f.close()
				f = pycorearray.gdsfile(); f.open(fn, readonly=False)
				try:
					n = f.root().index('x')
					k = f.root().copyto('copy', n)
					if cp:
						k.compression('')
					k.append(_values(st, [1, 2, 3]))
					assert _same(k.read(), v13), msg + ('copy',)
					if cp:
						n.compression('')
					n.append(_values(st, [1, 2, 3]))
					for i in (1, 2):
						assert _same(n.read(), v13), msg + (i,)
						f.close()
						f = pycorearray.gdsfile(); f.open(fn)
						n = f.root().index('x')
				finally:
					f.close()
		# no column: nothing can be appended
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			n = f.root().add('x', storage=st, valdim=[3, 0])
			try:
				n.append(_values(st, [1, 2, 3]))
				assert False, 'appending to a node without columns should fail'
			except OSError as e:
				assert 'length of another dimension is zero' in str(e)
			assert n.description()['dim'] == [3, 0], st
		finally:
			f.close()


def test_sync_append_after_crash():
	# data appended to a file left by Python stopping after sync() were saved
	# at a wrong position in a sparse, 'vl_int' or string node (gdsfmt 1.50.4)
	import shutil
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'a.gds'); fn2 = os.path.join(d, 'b.gds')
	val2 = np.tile([7, 7, 0, 3], 50000)
	for st in ('int32', 'vl_int', 'string', 'cstring', 'sp.int32',
			'dSparseInt32', 'rle.int32', 'rle.string'):
		for v1 in (np.full(1000, 7), rng.integers(0, 10, 100000)):
			f = pycorearray.gdsfile(); f.create(fn)
			try:
				n = f.root().add('x', storage=st)
				n.append(_values(st, v1))
				f.sync()
				# the first value continues the last one before sync()
				n.append(_values(st, np.r_[np.full(300, v1[-1]), val2]))
				# what is left if Python stops now
				shutil.copyfile(fn, fn2)
			finally:
				f.close()
			ref = np.r_[v1, 1:10, val2]
			f = pycorearray.gdsfile(); f.open(fn2, readonly=False, allow_error=True)
			try:
				n = f.root().index('x')
				assert _same(n.read(), _values(st, v1)), st
				n.append(_values(st, np.arange(1, 10)))
				n.append(_values(st, val2))
				for k in (1, 2):
					assert _same(n.read(), _values(st, ref)), (st, k)
					assert _same(n.read(start=[131072], count=[5]),
						_values(st, ref[131072:131077])), (st, k)
					f.close()
					f = pycorearray.gdsfile(); f.open(fn2)
					n = f.root().index('x')
			finally:
				f.close()


def test_sync_write():
	# sync() did not save the values replaced by write() with 'start' and
	# 'count' (gdsfmt 1.50.4)
	import shutil
	d = tempfile.mkdtemp()
	fn = os.path.join(d, 'a.gds'); fn2 = os.path.join(d, 'b.gds')
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		n1 = r.add('int', np.arange(1, 11, dtype=np.int32))
		n2 = r.add('str', ['a', 'b', 'c'])
		n3 = r.add('zero', np.array([1, 0, 0], dtype=np.int32), storage='sp.int32')
		f.sync()
		n1.write(np.array([99], dtype=np.int32), start=[4], count=[1])
		n2.write(['z'], start=[1], count=[1])
		n3.append(np.array([0, 0], dtype=np.int32))
		n3.read()
		f.sync()
		shutil.copyfile(fn, fn2)
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn2)
	try:
		r = f.root()
		assert list(r.index('int').read()) == [1, 2, 3, 4, 99, 6, 7, 8, 9, 10]
		assert list(r.index('str').read()) == ['a', 'z', 'c']
		assert list(r.index('zero').read()) == [1, 0, 0, 0, 0]
	finally:
		f.close()


def test_damaged_string_length():
	# reading a string with a damaged length might take very long and use a
	# huge amount of memory (gdsfmt 1.50.4)
	fn = os.path.join(tempfile.mkdtemp(), 'a.gds')
	s = 'ABCDEFGHIJKLMNO'
	for st in ('string', 'rle.string'):
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			f.root().add('x', ['a', s, 'b'], storage=st)
		finally:
			f.close()
		with open(fn, 'rb') as fh:
			b = bytearray(fh.read())
		i = b.find(s.encode()) - 1
		assert b[i] == len(s)
		b[i:i+7] = bytes([255]*6 + [1])
		with open(fn, 'wb') as fh:
			fh.write(b)
		f = pycorearray.gdsfile(); f.open(fn)
		try:
			n = f.root().index('x')
			try:
				n.read()
				assert False, 'reading a damaged string should fail'
			except (OSError, RuntimeError):
				pass
			assert list(n.read(start=[0], count=[1])) == ['a'], st
		finally:
			f.close()


def test_read_real_as_int():
	# the last one to three values were truncated instead of rounded, when
	# real numbers were read as integers (gdsfmt 1.50.4)
	fn = os.path.join(tempfile.mkdtemp(), 'a.gds')
	x = np.arange(1, 1001) + 0.75
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		n = f.root().add('x', x)
		for cvt in ('int32', 'int16', 'int64'):
			for m in (1, 2, 3, 5, 1000):
				v = n.read(start=[0], count=[m], cvt=cvt)
				assert np.array_equal(v, np.round(x[:m])), (cvt, m)
	finally:
		f.close()


def test_sparse_compressed_append():
	# appending zeros to a compressed sparse node in the reading mode gave no
	# error, but damaged the node (gdsfmt 1.50.4)
	fn = os.path.join(tempfile.mkdtemp(), 'a.gds')
	for st in ('sp.int32', 'dSparseInt32'):
		f = pycorearray.gdsfile(); f.create(fn)
		try:
			n = f.root().add('z', np.array([1, 0, 2], dtype=np.int32),
				storage=st, compress='ZIP_RA', closezip=True)
			for i in (1, 2):
				for v in ([0, 0], [0, 5]):
					try:
						n.append(np.array(v, dtype=np.int32))
						assert False, 'appending to compressed data should fail'
					except (OSError, RuntimeError) as e:
						assert "compression" in str(e)
				assert list(n.read()) == [1, 0, 2], (st, i)
				f.close()
				f = pycorearray.gdsfile(); f.open(fn, readonly=False)
				n = f.root().index('z')
		finally:
			f.close()


def test_sparse_packedreal():
	# 'sp.real8', 'sp.real8u', 'sp.real16' and 'sp.real16u': sparse arrays of
	# packed real numbers, with a scale and without an offset (gdsfmt 1.50.4)
	rng = np.random.default_rng(1000)
	fn = os.path.join(tempfile.mkdtemp(), 'a.gds')
	v = np.zeros(1000)
	v[::7] = np.round(rng.uniform(-1.2, 1.2, len(v[::7])), 2)
	v[11] = np.nan
	m = np.zeros(50); m[::3] = np.arange(17) / 127
	f = pycorearray.gdsfile(); f.create(fn)
	try:
		r = f.root()
		for st, scale in (('sp.real8', 0.01), ('sp.real8u', 0.01),
				('sp.real16', 0.0001), ('sp.real16u', 0.0001)):
			x = np.abs(v) if st.endswith('u') else v
			n = r.add(st, x, storage=st)
			assert n.is_sparse() and n.description()['trait'] == \
				'Sp' + {'8': 'Real8', '8u': 'Real8U', '16': 'Real16',
					'16u': 'Real16U'}[st[7:]], st
			assert np.allclose(n.read(), np.round(x / scale) * scale,
				equal_nan=True), st
		r.add('m', m, storage='sp.real8', scale=1/127)
		r.copyto('m2', r.index('m'))
		try:
			r.add('bad', storage='sp.real8', offset=1)
			assert False, 'a nonzero offset should fail'
		except RuntimeError as e:
			assert 'offset' in str(e)
		assert not r.exist('bad')
	finally:
		f.close()
	f = pycorearray.gdsfile(); f.open(fn)
	try:
		# the scale is kept
		for nm in ('m', 'm2'):
			assert np.allclose(f.root().index(nm).read(), m, rtol=0, atol=1e-12)
	finally:
		f.close()


def test_compression_nthread():
	# compression(nthread=) with multiple threads (gdsfmt 1.50.4)
	import hashlib
	rng = np.random.default_rng(1000)
	d = tempfile.mkdtemp()
	# multiple threads need at least 8MB before compression
	v = np.tile(rng.integers(1, 10**6, 5003).astype(np.int32), 440)[:2200001]
	md5 = {}
	cwd = os.getcwd()
	os.chdir(d)
	try:
		for k in (1, 2, 3):
			fn = 'n%d.gds' % k
			f = pycorearray.gdsfile(); f.create(fn)
			try:
				n = f.root().add('x', v, closezip=True)
				n.compression('ZIP_RA', nthread=k)
				assert np.array_equal(n.read(), v), k
			finally:
				f.close()
			f = pycorearray.gdsfile(); f.open(fn)
			try:
				n = f.root().index('x')
				assert np.array_equal(n.read(), v), k
				for i in (2200000 - 9, 1000000, 0):
					assert np.array_equal(n.read(start=[i], count=[10]),
						v[i:i+10]), (k, i)
			finally:
				f.close()
			with open(fn, 'rb') as fh:
				md5[k] = hashlib.md5(fh.read()).hexdigest()
		# the same for any number of threads more than one
		assert md5[2] == md5[3] and md5[1] != md5[2]
		# no temporary file is left
		assert sorted(os.listdir('.')) == ['n1.gds', 'n2.gds', 'n3.gds']
		f = pycorearray.gdsfile(); f.open('n1.gds', readonly=False)
		try:
			n = f.root().index('x')
			for k in (0, -1, 1.5, True, '2'):
				try:
					n.compression('LZ4_RA', nthread=k)
					assert False, 'an invalid nthread should fail'
				except ValueError:
					pass
			assert n.description()['compress'].startswith('ZIP_RA')
		finally:
			f.close()
	finally:
		os.chdir(cwd)


def test_c_api_capsule():
	# the capsule read by Init_GDS_Routines() in PyGDS2.h; update the expected
	# version and function count together with PYCOREARRAY_C_API_* in PyGDS.h
	import ctypes
	get_pointer = ctypes.pythonapi.PyCapsule_GetPointer
	get_pointer.restype = ctypes.c_void_p
	get_pointer.argtypes = [ctypes.py_object, ctypes.c_char_p]
	p = get_pointer(pycorearray.ccall._GDS_C_API, b'pycorearray.ccall._GDS_C_API')
	major, minor, count = (ctypes.c_int * 3).from_address(p)
	assert (major, minor, count) == (1, 0, 47)


def _run_all():
	import traceback
	fns = [v for k, v in sorted(globals().items())
		if k.startswith('test_') and callable(v)]
	ok = 0
	for fn in fns:
		try:
			fn()
			print('PASS', fn.__name__)
			ok += 1
		except Exception:
			print('FAIL', fn.__name__)
			traceback.print_exc()
	print('\n%d/%d passed' % (ok, len(fns)))
	return ok == len(fns)


if __name__ == '__main__':
	import sys
	sys.exit(0 if _run_all() else 1)
