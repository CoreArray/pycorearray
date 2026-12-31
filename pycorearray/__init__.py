"""Python interface to CoreArray Genomic Data Structure (GDS) files

GDS files store multiple array-oriented data sets in a hierarchical structure,
with compression and relatively efficient random access; they are portable
across platforms, and the same files are used by the R/Bioconductor package
gdsfmt. A GDS file is opened as a `gdsfile`, whose data sets and folders are
`gdsnode` objects. Files on cloud storage can be opened read-only, see
`pycorearray.cloud`.

The examples in the documentation assume ``import numpy as np`` and
``import pycorearray as gds``; the examples writing a file create 'test.gds'
in the current directory, and remove it at the end.

Examples
--------
>>> f = gds.gdsfile()
>>> f.create('test.gds')
>>> n = f.root().add('x', np.arange(5, dtype=np.int32), compress='ZIP')
>>> n.append(np.arange(5, 10, dtype=np.int32))
>>> n.readmode().read()
array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], dtype=int32)
>>> f.close()
>>> import os
>>> os.remove('test.gds')
"""

# import numpy
import numpy as np
# import os
import numbers
import os
# import c library
import pycorearray.ccall as cc


## export version number
__version__ = '0.2.3'



# ===========================================================================

def cleanup_gds(filename, verbose=True, sort=True):
	"""Clean up fragments

	Clean up the fragments of a CoreArray Genomic Data Structure (GDS) file.

	Parameters
	----------
	filename : str
			the file name of an existing GDS file
	verbose : bool
		if True, show information
	sort : bool
		if True, rearrange the data blocks: the header blocks of all nodes
		are placed first, in depth-first order with the folders first,
		followed by the data blocks grouped by node, the nodes with less data
		first. The structure of the file is then at its beginning, which is
		fast to navigate, and the data of each node are kept together.

	Returns
	-------
	None
	"""
	cc.tidy_up(filename, verbose, sort)


def get_include():
	"""
	Return the directory that contains the pycorearray \\*.h header files.
	Extension modules that need to compile against pycorearray should use this
	function to locate the appropriate include directory.
	Notes
	-----
	When using ``distutils``, for example in ``setup.py``.
	::
		import pycorearray as gds
		...
		Extension('pkg_name', ...
			include_dirs=[ gds.get_include() ])
		...
	"""
	import pycorearray
	return os.path.join(os.path.dirname(pycorearray.__file__), 'include')


def get_example_path(filename=None):
	"""Example files

	Return a file name in the folder of example data.

	Parameters
	----------
	filename : str
		a file name in the folder of example data, or None for returning the path of example folder

	Returns
	-------
	string

	Examples
	--------
	>>> f = gds.gdsfile()
	>>> f.open(gds.get_example_path('ceu_exon.gds'))
	>>> f.close()
	"""
	import pycorearray
	s = os.path.dirname(pycorearray.__file__)
	if filename is None:
		return os.path.join(s, 'data')
	else:
		return os.path.join(s, 'data', filename)


# ---------------------------------------------------------------------------
# Internal helpers for writing data
# ---------------------------------------------------------------------------

# numpy dtype kind -> GDS storage name (used when storage is not specified)
def _infer_storage(val):
	if isinstance(val, str):
		return 'string'
	arr = np.asarray(val)
	k = arr.dtype.kind
	if k in ('U', 'S', 'O'):
		return 'string'
	if k == 'b':
		return 'int8'
	return str(arr.dtype)


def _prepare_value(val):
	"""Normalise 'val' for the C layer.

	Returns (obj, dim, is_string) where obj is either a C-contiguous numpy
	array (numeric) or a flat list of str (character), dim is the C-order
	shape as a list, and is_string indicates the kind.
	"""
	if isinstance(val, str):
		return ([val], [1], True)
	arr = np.asarray(val)
	if arr.ndim == 0:
		arr = arr.reshape(1)
	if arr.dtype.kind in ('U', 'S', 'O'):
		flat = ['' if x is None else str(x) for x in arr.ravel(order='C').tolist()]
		return (flat, list(arr.shape), True)
	arr = np.ascontiguousarray(arr)
	return (arr, list(arr.shape), False)


def apply_gdsn(nodes, margins, fun, *args, as_is='none', **kwargs):
	"""Apply a function over a margin of one or more array nodes

	Iterate in lock-step over the given margin of each node; for each index,
	call ``fun(slice0[, slice1, ...], *args, **kwargs)`` where each slice is
	the corresponding sub-array with its margin axis removed.

	Parameters
	----------
	nodes : gdsnode or a list of gdsnode
	margins : int or a list of int
		the axis (0-based, numpy C-order) to iterate over, per node
	fun : callable
	as_is : str
		'none', 'list', or 'unlist' (see gdsnode.apply)

	Returns
	-------
	None, list, or numpy array depending on 'as_is'

	Examples
	--------
	>>> f = gds.gdsfile()
	>>> f.open(gds.get_example_path('ceu_exon.gds'))
	>>> chrom, pos = f.index('chromosome'), f.index('position')
	>>> s = gds.apply_gdsn([chrom, pos], [0, 0],
	...     lambda c, p: '%s:%d' % (c, p), as_is='list')
	>>> s[:3]
	['1:1105366', '1:1105411', '1:1110294']
	>>> f.close()
	"""
	single = isinstance(nodes, gdsnode)
	if single:
		nodes = [nodes]
		margins = [margins]
	if len(nodes) != len(margins):
		raise ValueError("'nodes' and 'margins' must have the same length.")

	dims = [n.description()['dim'] for n in nodes]
	counts = [dims[k][margins[k]] for k in range(len(nodes))]
	N = counts[0]
	if any(c != N for c in counts):
		raise ValueError("All nodes must have the same length along their margins.")

	results = []
	for i in range(N):
		slices = []
		for k, n in enumerate(nodes):
			m = margins[k]
			dim = dims[k]
			sel = [None] * len(dim)
			bv = np.zeros(dim[m], dtype=bool)
			bv[i] = True
			sel[m] = bv
			s = n.readex(sel)
			s = np.asarray(s)
			if s.ndim == len(dim) and s.shape[m] == 1:
				s = np.squeeze(s, axis=m)
			slices.append(s)
		r = fun(slices[0], *args, **kwargs) if single \
			else fun(*slices, *args, **kwargs)
		if as_is != 'none':
			results.append(r)

	if as_is == 'list':
		return results
	elif as_is == 'unlist':
		if not results:
			return np.array([])
		return np.concatenate([np.atleast_1d(np.asarray(r)).ravel()
			for r in results])
	return None


# ===========================================================================

class gdsfile:
	"""
	Common base class for GDS files
	"""

	def __init__(self):
		self.filename = ''
		self.fileid = -1

	def __del__(self):
		self.close()


	def create(self, filename, allow_dup=False):
		"""Create a GDS file

		Create a new CoreArray Genomic Data Structure (GDS) file.

		The file is closed automatically when this object is garbage
		collected, even if nodes obtained from it are still in use, and these
		nodes become invalid. Keep this object while using its nodes, or close
		the file by close().

		Parameters
		----------
		filename : str
			the file name of a new GDS file to be created
		allow_dup : bool
			if True, it is allowed to open a GDS file with read-only mode when it has been opened in the same session

		Returns
		-------
		None

		See Also
		--------
		open : open an existing GDS file
		close: close a GDS file

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('x', np.arange(5, dtype=np.int32))
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		self.fileid = cc.create_gds(filename, allow_dup)
		self.filename = os.path.abspath(filename)


	def open(self, filename, readonly=True, allow_dup=False, allow_error=False):
		"""Open an GDS file

		Open an existing file of CoreArray Genomic Data Structure (GDS) for reading or writing.

		The file is closed automatically when this object is garbage
		collected, even if nodes obtained from it are still in use, and these
		nodes become invalid. Keep this object while using its nodes, or close
		the file by close().

		allow_error=True opens a damaged file as far as possible, e.g., a file
		cut off at the end after a system crash. With readonly=False, the
		damaged block information is corrected in the file, so that new data
		can be written to it. Make a copy of the file before that.

		Parameters
		----------
		filename : str
			the file name of an existing GDS file, or a URL of a GDS file on
			cloud storage ('http://', 'https://', 's3://', 'gs://' or 'az://',
			see pycorearray.cloud), which is read-only
		readonly : bool
			if True, the file is opened read-only; otherwise, it is allowed to write data to the file
		allow_dup : bool
			if True, it is allowed to open a GDS file with read-only mode when it has been opened in the same session
		allow_error : bool
			if True, for data recovery from a damaged GDS file

		Returns
		-------
		None

		See Also
		--------
		create : create a GDS file
		close: close a GDS file

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.root().ls()
		['description', 'sample.id', 'variant.id', 'position', 'chromosome',
		 'allele', 'genotype', 'phase', 'annotation', 'sample.annotation']
		>>> f.close()

		A file on cloud storage:

		>>> f.open('s3://gds-stat/download/hapmap/hapmap_r23a.gds')  # doctest: +SKIP
		>>> f.close()                                                # doctest: +SKIP
		"""
		if cloud._is_url(filename):
			if not readonly:
				raise ValueError('A GDS file on cloud storage can only be '
					'opened read-only.')
			cloud._open_into(self, filename, allow_error)
			return
		self.fileid = cc.open_gds(filename, readonly, allow_dup, allow_error)
		self.filename = os.path.abspath(filename)


	def close(self):
		"""Close a GDS file

		Close a CoreArray Genomic Data Structure (GDS) file.

		A GDS file is also closed automatically, with its data written to
		disk, when its gdsfile object is garbage collected, i.e., when no
		variable refers to the object any more. Nodes obtained from the file
		do not keep it open, and they become invalid once it is closed.

		If the data cannot be saved (e.g., the disk is full), an error is
		given, and the file is closed anyway.

		Returns
		-------
		None

		See Also
		--------
		create : create a GDS file
		open : open an existing GDS file
		"""
		# the file is closed even if there is an error in saving its data
		fileid = self.fileid
		self.fileid = -1
		self.filename = ''
		cc.close_gds(fileid)


	def sync(self):
		"""Synchronize a GDS file

		Write the data cached in memory to disk.

		A compressed node still in writing mode (see gdsnode.readmode()) is
		also saved, and more data can be appended to it afterwards. If Python
		stops unexpectedly later, the node has the data added before the last
		call of sync(); if its values do not use whole bytes (e.g., 'bit2'),
		the last few values, or the last row of a matrix, may be missing. The
		file may have to be opened by open(..., allow_error=True) in such a
		case.
		Calling sync() often, e.g., each time after appending a few values,
		makes the compressed data larger, since the data cannot be compressed
		together.

		Returns
		-------
		None
		"""
		cc.sync_gds(self.fileid)


	def filesize(self):
		"""Get the file size

		Get the size of a GDS file.

		Returns
		-------
		double
		"""
		return cc.filesize(self.fileid)


	def root(self):
		"""GDS root node

		Get the root of a GDS file.

		Returns
		-------
		gdsnode
		"""
		v = gdsnode()
		(v.idx, v.pid) = cc.root_gds(self.fileid)
		return v


	def index(self, path, silent=False):
		"""Get a GDS node

		Get a specified GDS node with a given path

		Parameters
		----------
		path : str
			the path specifying a GDS node with '/' as a separator
		silent : bool
			if True, return None if the specified node does not exist; otherwise raise an error

		Returns
		-------
		gdsnode

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('genotype/data').description()['dim']
		[1348, 90, 2]
		>>> f.index('genotype/xyz', silent=True) is None
		True
		>>> f.close()
		"""
		v = gdsnode()
		v.idx, v.pid = cc.index_gds(self.fileid, path, silent)
		if v.idx >= 0:
			return v
		else:
			return None


	def show(self, attribute=False, all=False):
		r"""Display a GDS file

		Display the structure of a GDS file: a folder is shown as '[ ]', and
		a data set as '{ }' with its data type, dimensions, compression method
		and ratio, and stored size; '*' marks a node with attributes.

		Parameters
		----------
		attribute : bool
			if True, show the attribute(s)
		all : bool
			if False, hide GDS nodes with an attribute "R.invisible"

		Returns
		-------
		None

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.show()
		File: ...ceu_exon.gds (32.5K)
		+    [  ] *
		|--+ description   [  ] *
		|--+ sample.id   { Str8 90 LZMA_ra(35.8%), 258B } *
		|--+ variant.id   { Int32 1348 LZMA_ra(16.8%), 906B } *
		|--+ position   { Int32 1348 LZMA_ra(64.6%), 3.4K } *
		|--+ chromosome   { Str8 1348 LZMA_ra(4.63%), 158B } *
		|--+ allele   { Str8 1348 LZMA_ra(16.7%), 902B } *
		|--+ genotype   [  ] *
		|  |--+ data   { Bit2 1348x90x2 LZMA_ra(26.3%), 15.6K } *
		|  |--+ extra.index   { Int32 0x3 LZMA_ra, 19B } *
		|  \--+ extra   { Int16 0 LZMA_ra, 19B }
		|--+ phase   [  ]
		|  |--+ data   { Bit1 1348x90 LZMA_ra(0.91%), 138B } *
		|  |--+ extra.index   { Int32 0x3 LZMA_ra, 19B } *
		|  \--+ extra   { Bit1 0 LZMA_ra, 19B }
		|--+ annotation   [  ]
		|  |--+ id   { Str8 1348 LZMA_ra(38.4%), 5.5K } *
		|  |--+ qual   { Float32 1348 LZMA_ra(2.26%), 122B } *
		|  \--+ filter   { Int32,factor 1348 LZMA_ra(2.26%), 122B } *
		\--+ sample.annotation   [  ]
		   \--+ family   { Str8 90 LZMA_ra(57.1%), 222B }
		>>> f.close()
		"""
		sz = self.filesize()
		if sz >= 1073741824:
			s = '(%.1fG)' % (sz/1073741824)
		elif sz >= 1048576:
			s = '(%.1fM)' % (sz/1048576)
		elif sz >= 1024:
			s = '(%.1fK)' % (sz/1024)
		else:
			s = '(%gB)' % sz
		print('File:', self.filename, s)
		self.root().show(attribute, all)


	def diagnosis(self):
		"""Diagnose the GDS file

		Returns
		-------
		dict : {num_fragment, size, log} - the number of data fragments, the
		total file size in bytes, and the event log of the file as a list of
		str, e.g., the damage found by open(allow_error=True)
		"""
		return cc.diagnosis_gds(self.fileid)





# ===========================================================================

# TODO: require Py_ssize_t (Python >=2.5)


class gdsnode:
	"""
	Common base class for GDS node
	"""

	def __init__(self):
		self.idx = -1
		self.pid = 0


	def ls(self, inc_hidden=False):
		"""Get a list of names

		Get a list of names for its child nodes.

		Parameters
		----------
		inc_hidden : bool
			whether including hidden variables or folders

		Returns
		-------
		a list of strings

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('genotype').ls()
		['data', 'extra.index', 'extra']
		>>> f.close()
		"""
		return cc.ls_gdsn(self.idx, self.pid, inc_hidden)


	def index(self, path, silent=False):
		"""Get a GDS node

		Get a specified GDS node with a given path

		Parameters
		----------
		path : str
			the path specifying a GDS node with '/' as a separator
		silent : bool
			if True, return None if the specified node does not exist; otherwise raise an error

		Returns
		-------
		gdsnode
		"""
		v = gdsnode()
		v.idx, v.pid = cc.index_gdsn(self.idx, self.pid, path, silent)
		if v.idx >= 0:
			return v
		else:
			return None


	def name(self, full=False):
		"""Get the node name

		Get the variable name of a GDS node.

		Parameters
		----------
		full : bool
			if False, return the node name; otherwise the name with a full path

		Returns
		-------
		string
		"""
		return cc.name_gdsn(self.idx, self.pid, full)


	def rename(self, newname):
		"""Rename a GDS node

		Rename a GDS node.

		Parameters
		----------
		newname : str
			the new name of a specified node

		Returns
		-------
		None
		"""
		cc.rename_gdsn(self.idx, self.pid, newname)


	def description(self):
		"""Variable description

		Get the description of a GDS node.

		Returns
		-------
		dictionary:
		    name: the variable name of a specified node
		    fullname: the full name of a specified node
		    storage: the storage mode in the GDS file
		    trait: the description of data field, like "Int8"
		    type: a factor indicating the storage mode
		        Label -- a label node,
		        Folder -- a directory,
		        VFolder -- a virtual folder linking to another GDS file,
		        Raw -- raw data
		        Integer -- integers,
		        Factor -- factor values,
		        Logical -- logical values
		        Real -- floating numbers,
		        String -- characters,
		    Unknown -- unknown type
		    dim: the dimension of data field
		    encoder: encoder for compressed data, such like "ZIP"
		    compress: the compression method: "", "ZIP.max", etc
		    cpratio: data compression ratio, NaN indicates no compression
		    size: the size of data stored in the GDS file
		    good: logical, indicates the state of GDS file, e.g., False if the virtual folder fails to link the target GDS file
		    hidden: logical, True if it is a hidden node
		    message: if applicable, messages of the GDS node, such like error messages, log information

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> d = f.index('genotype/data').description()
		>>> d['trait'], d['dim'], d['compress']
		('Bit2', [1348, 90, 2], 'LZMA_RA.def:256K')
		>>> f.close()
		"""
		return cc.desp_gdsn(self.idx, self.pid)


	def getattr(self):
		"""Get attributes

		Get the attributes of a GDS node.

		Returns
		-------
		dictionary of attributes

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('annotation/filter').getattr()['R.levels']
		['PASS', 'q10']
		>>> f.close()
		"""
		return cc.getattr_gdsn(self.idx, self.pid)


	def read(self, start=None, count=None, cvt=''):
		"""Read data

		Read data field of a GDS node.

		Parameters
		----------
		start : a list of integers
			starting from 0 for each dimension component
		count : a list of integers
			the length of each dimnension, -1 indicates that all entries along that dimension should be read, starting from 'start'
		cvt : str
			'': no conversion; 'int8', 'uint8', 'int16', 'uint16', 'int32', 'uint32', 'int64', 'uint64': signed and unsigned integer;
			'utf8' or 'utf16': strings (str objects, whatever the encoding in the file)

		Returns
		-------
		a numpy array object

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('position').read(start=[0], count=[5])
		array([1105366, 1105411, 1110294, 3537996, 3538692], dtype=int32)
		>>> f.index('sample.id').read(start=[0], count=[3])
		array(['NA06984', 'NA06985', 'NA06986'], dtype=object)

		The first two variants of the first three samples, all alleles:

		>>> f.index('genotype/data').read(start=[0, 0, 0], count=[2, 3, -1])
		array([[[3, 3],
		        [3, 3],
		        [0, 0]],
		<BLANKLINE>
		       [[3, 3],
		        [3, 3],
		        [0, 0]]], dtype=uint8)
		>>> f.close()
		"""
		return cc.read_gdsn(self.idx, self.pid, start, count, cvt)


	def readex(self, sel, cvt=''):
		"""Read data with selection

		Read data field of a GDS node with selection

		Parameters
		----------
		sel : a list of bool vectors
			bool vectors indicating dimension selection, or None for all entries along that dimension
		cvt : str
			'': no conversion; 'int8', 'uint8', 'int16', 'uint16', 'int32', 'uint32', 'int64', 'uint64': signed and unsigned integer;
			'utf8' or 'utf16': strings (str objects, whatever the encoding in the file)

		Returns
		-------
		a numpy array object

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> n = f.index('genotype/data')     # variant x sample x allele
		>>> sel = [ np.arange(1348) < 10, None, np.array([True, False]) ]
		>>> n.readex(sel).shape
		(10, 90, 1)
		>>> f.close()
		"""
		return cc.read2_gdsn(self.idx, self.pid, sel, cvt)


	# -------------------------------------------------------------------
	# Node creation and data writing
	# -------------------------------------------------------------------

	def add(self, name, val=None, storage='', compress='', valdim=None,
			closezip=False, replace=False, visible=True, check=True,
			maxlen=0, offset=float('nan'), scale=float('nan')):
		"""Add a new GDS node

		Create a new GDS node under this folder, optionally writing data.

		Parameters
		----------
		name : str
			the name of the new node
		val : array-like, optional
			initial data (a numpy array, a sequence, or a list of strings);
			if None, an empty node is created
		storage : str
			the storage mode, e.g. 'int8', 'int32', 'float64', 'string',
			'packedreal16', 'fstring', 'sp.int32' (sparse), 'sp.real8'; if '',
			it is inferred from 'val'. New sparse nodes are stored in a more
			compact format, which cannot be read by pycorearray 0.2.3 or
			earlier (gdsfmt before v1.50.4); the existing nodes keep the old
			format and can still be read and appended to. To create a node
			readable by the earlier versions, use the class name of the old
			format as storage, e.g., 'dSparseInt32' or 'dSparseReal64'.
		compress : str
			the compression method, e.g. '', 'ZIP', 'ZIP_RA', 'LZMA',
			'LZMA_RA', 'LZ4', 'LZ4_RA'
		valdim : a list of ints, optional
			reset the dimensions after writing, or the dimensions of an empty
			node
		closezip : bool
			if True, close the compression after writing the initial data;
			if False (the default, as in R), more data can be appended and
			readmode() should be called before reading
		replace : bool
			if True, replace an existing node of the same name
		visible : bool
			if False, mark the node hidden (R.invisible)
		maxlen : int
			maximum length for fixed-length strings (fstring*)
		offset, scale : float
			offset / scale for packed real numbers (packedreal*); for the
			sparse arrays of packed real numbers ('sp.real8', 'sp.real8u',
			'sp.real16' and 'sp.real16u'), only scale, since offset is always
			0 (by default, scale=0.01 for 'sp.real8' and 'sp.real8u', and
			0.0001 for 'sp.real16' and 'sp.real16u')

		Returns
		-------
		gdsnode

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> r = f.root()
		>>> n = r.add('int', np.arange(10, dtype=np.int32), compress='LZMA_RA')
		>>> n = r.add('str', ['a', 'bc', 'def'])
		>>> n.description()['storage']
		'dStr8'
		>>> n = r.add('real', storage='packedreal16', offset=0, scale=0.01)
		>>> n = r.add('mat', storage='float64', valdim=[0, 3])   # empty
		>>> n.description()['dim']
		[0, 3]
		>>> r.ls()
		['int', 'str', 'real', 'mat']
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		if storage == '' or storage is None:
			storage = _infer_storage(val) if val is not None else ''
		v = gdsnode()
		v.idx, v.pid = cc.add_gdsn(self.idx, self.pid, name, storage, compress,
			bool(visible), bool(replace), int(maxlen),
			float(offset), float(scale))
		if val is not None:
			obj, dim, is_str = _prepare_value(val)
			cc.writeall_gdsn(v.idx, v.pid, obj, [int(d) for d in dim])
			if compress != '' and closezip:
				cc.readmode_gdsn(v.idx, v.pid)
			if valdim is not None:
				cc.setdim_gdsn(v.idx, v.pid, [int(d) for d in valdim], False)
		elif valdim is not None:
			cc.setdim_gdsn(v.idx, v.pid, [int(d) for d in valdim], False)
		return v


	def addfolder(self, name, type='directory', gds_fn='', replace=False,
			visible=True):
		"""Add a new folder node

		Parameters
		----------
		name : str
			the name of the new folder
		type : str
			'directory' for a sub folder, or 'virtual' to link another GDS file
		gds_fn : str
			the file name of an existing GDS file (when type='virtual')
		replace : bool
			if True, replace an existing node of the same name
		visible : bool
			if False, mark the folder hidden

		Returns
		-------
		gdsnode

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> d = f.root().addfolder('sample')
		>>> n = d.add('id', ['s1', 's2', 's3'])
		>>> f.index('sample/id').read()
		array(['s1', 's2', 's3'], dtype=object)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		v = gdsnode()
		v.idx, v.pid = cc.addfolder_gdsn(self.idx, self.pid, name, type, gds_fn,
			bool(visible), bool(replace))
		return v


	def delete(self, child=None, force=False):
		"""Delete a GDS node

		Delete this node, or a named child node when 'child' is given.

		Parameters
		----------
		child : str, optional
			the name of a child node to delete; if None, delete this node
		force : bool
			if True, also delete a non-empty folder

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> r = f.root()
		>>> n = r.add('x', np.arange(5, dtype=np.int32))
		>>> n = r.add('y', np.arange(5, dtype=np.int32))
		>>> r.delete('x')       # or r.index('x').delete()
		>>> r.ls()
		['y']
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		if child is not None:
			n = self.index(child)
			if n is not None:
				n.delete(force=force)
			return
		cc.delete_gdsn(self.idx, self.pid, bool(force))
		self.idx = -1
		self.pid = 0


	def append(self, val):
		"""Append data to an array node

		The data are appended along the first dimension (numpy C-order).

		Parameters
		----------
		val : array-like
			a numpy array, a sequence, or a list of strings

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('x', storage='int32', valdim=[0, 3])
		>>> for i in range(4):
		...     n.append(np.full((1, 3), i, dtype=np.int32))
		>>> n.read()
		array([[0, 0, 0],
		       [1, 1, 1],
		       [2, 2, 2],
		       [3, 3, 3]], dtype=int32)

		A compressed node needs readmode() before reading:

		>>> n = f.root().add('z', storage='int32', compress='ZIP')
		>>> n.append(np.arange(3, dtype=np.int32))
		>>> n.append(np.arange(3, dtype=np.int32))
		>>> n.readmode().read()
		array([0, 1, 2, 0, 1, 2], dtype=int32)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		obj, _dim, _is_str = _prepare_value(val)
		cc.append_gdsn(self.idx, self.pid, obj)


	def write(self, val, start=None, count=None):
		"""Write data to a node

		Write data to the whole array, or to a sub-region when both 'start'
		and 'count' are given.

		Parameters
		----------
		val : array-like
			a numpy array, a sequence, or a list of strings
		start : a list of ints, optional
			0-based starting position for each dimension
		count : a list of ints, optional
			the length along each dimension

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('m', np.zeros((3, 4), dtype=np.int32))
		>>> n.write(np.array([[1, 2], [3, 4]], dtype=np.int32),
		...     start=[1, 1], count=[2, 2])
		>>> n.read()
		array([[0, 0, 0, 0],
		       [0, 1, 2, 0],
		       [0, 3, 4, 0]], dtype=int32)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		obj, dim, _is_str = _prepare_value(val)
		if start is None and count is None:
			cc.writeall_gdsn(self.idx, self.pid, obj, [int(d) for d in dim])
		elif start is not None and count is not None:
			cc.write_gdsn(self.idx, self.pid, obj,
				[int(s) for s in start], [int(c) for c in count])
		else:
			raise ValueError("'start' and 'count' should be both None or both set.")


	def setdim(self, dim, permute=False):
		"""Set the dimensions of an array node

		Parameters
		----------
		dim : a list of ints
			the new dimensions
		permute : bool
			if True, permute the data when reshaping

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('x', np.arange(6, dtype=np.int32))
		>>> n.setdim([2, 3])
		>>> n.read()
		array([[0, 1, 2],
		       [3, 4, 5]], dtype=int32)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		cc.setdim_gdsn(self.idx, self.pid, [int(d) for d in dim], bool(permute))


	def compression(self, compress='', nthread=1):
		"""Set the compression mode of a node

		If a compressed node is still in writing mode, the writing is finished
		first (see readmode()). The node is not changed if there is an error,
		e.g., an invalid compression method.

		With nthread > 1, multiple threads are used if the new compression
		method supports random access (e.g., 'ZIP_RA'), and the current data
		are not compressed or can also be accessed randomly. One thread is
		used if there are not enough data (e.g., less than 8MB before
		compression with the default block size), or for 'LZMA_RA.ultra' and
		'LZMA_RA.ultra_max'. The data are the same, but the compressed data
		and their size are slightly different from nthread=1; they do not
		depend on the number of threads if it is more than one. Each thread
		needs its own memory, e.g., about 93MB for 'LZMA_RA' and 673MB for
		'LZMA_RA.max'.

		Parameters
		----------
		compress : str
			the compression method, e.g. '', 'ZIP', 'LZMA_RA', 'LZ4_RA'
		nthread : int
			the number of threads

		Returns
		-------
		gdsnode (self)

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('x', np.arange(5, dtype=np.int32))
		>>> n.compression('ZIP').readmode().description()['compress']
		'ZIP.def'

		Appending to a node whose compression is closed (closezip=True)
		needs it decompressed first:

		>>> n = f.root().add('y', np.arange(5, dtype=np.int32),
		...     compress='ZIP', closezip=True)
		>>> n.compression('').append(np.arange(5, 8, dtype=np.int32))
		>>> n.read()
		array([0, 1, 2, 3, 4, 5, 6, 7], dtype=int32)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		if isinstance(nthread, bool) or not isinstance(nthread, numbers.Integral) \
				or nthread < 1:
			raise ValueError("'nthread' should be a positive integer.")
		cc.compression_gdsn(self.idx, self.pid, compress, int(nthread))
		return self


	def readmode(self):
		"""Close the compression and switch to read mode

		A compressed node stays open for appending after add() (closezip=False,
		as in R), and readmode() should be called before reading it.

		In writing mode, the compressed data in the file are complete only
		after readmode() or gdsfile.close() is called. If Python stops
		unexpectedly before that, only the data added before the last call of
		gdsfile.sync() can be read from the file. Calling readmode() once all
		data have been added avoids this.

		Returns
		-------
		gdsnode (self)

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('x', np.arange(5, dtype=np.int32), compress='ZIP')
		>>> n.append(np.arange(5, 8, dtype=np.int32))
		>>> n.readmode().read()
		array([0, 1, 2, 3, 4, 5, 6, 7], dtype=int32)
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		cc.readmode_gdsn(self.idx, self.pid)
		return self


	def putattr(self, name, val):
		"""Add or set an attribute

		Parameters
		----------
		name : str
			the attribute name
		val : int, float, bool, str, or a list of these
			the attribute value

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.create('test.gds')
		>>> n = f.root().add('position', np.arange(5, dtype=np.int32))
		>>> n.putattr('unit', 'bp')
		>>> n.putattr('tags', [1, 2, 3])
		>>> n.getattr()
		{'unit': 'bp', 'tags': [1, 2, 3]}
		>>> f.close()
		>>> import os
		>>> os.remove('test.gds')
		"""
		cc.putattr_gdsn(self.idx, self.pid, name, val)


	def delattr(self, name):
		"""Delete an attribute

		Parameters
		----------
		name : str
			the attribute name
		"""
		cc.delattr_gdsn(self.idx, self.pid, name)


	def exist(self, path):
		"""Test whether a path exists under this folder node

		Parameters
		----------
		path : str
			the path with '/' as a separator

		Returns
		-------
		bool

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.root().exist('genotype/data'), f.root().exist('genotype/xyz')
		(True, False)
		>>> f.close()
		"""
		return cc.exist_gdsn(self.idx, self.pid, path)


	def is_sparse(self):
		"""Test whether this node is a sparse array

		Returns
		-------
		bool
		"""
		return cc.is_sparse_gdsn(self.idx, self.pid)


	# -------------------------------------------------------------------
	# Relocation, copy, caching and embedded files
	# -------------------------------------------------------------------

	def moveto(self, loc_node, relpos='after'):
		"""Move this node relative to another node

		Parameters
		----------
		loc_node : gdsnode
			the reference node (must be in the same folder unless relpos='into')
		relpos : str
			'after', 'before', 'replace', 'replace+rename', or 'into'
			(move into the folder 'loc_node')
		"""
		cc.moveto_gdsn(self.idx, self.pid, loc_node.idx, loc_node.pid, relpos)


	def copyto(self, name, source):
		"""Copy a source node into this folder under a new name

		Parameters
		----------
		name : str
			the name of the copy
		source : gdsnode
			the node to copy

		Returns
		-------
		gdsnode
		"""
		v = gdsnode()
		v.idx, v.pid = cc.copyto_gdsn(self.idx, self.pid, name,
			source.idx, source.pid)
		return v


	def assign(self, source):
		"""Assign (deep copy) the content of a source node to this node

		Parameters
		----------
		source : gdsnode
			the source node
		"""
		cc.assign_gdsn(self.idx, self.pid, source.idx, source.pid)


	def cache(self):
		"""Cache the data associated with this node in memory"""
		cc.cache_gdsn(self.idx, self.pid)


	def unload(self):
		"""Unload this node from memory

		This node object can not be used afterwards; get the node again by
		index(). The root can not be unloaded.
		"""
		cc.unload_gdsn(self.idx, self.pid)
		self.idx = -1
		self.pid = 0


	def addfile(self, name, filename, compress='', replace=False, visible=True):
		"""Embed an external file as a stream container under this folder

		Parameters
		----------
		name : str
			the name of the new node
		filename : str
			the path of the external file to embed
		compress : str
			the compression method
		replace : bool
			if True, replace an existing node of the same name
		visible : bool
			if False, mark the node hidden

		Returns
		-------
		gdsnode
		"""
		v = gdsnode()
		v.idx, v.pid = cc.addfile_gdsn(self.idx, self.pid, name, filename,
			compress, bool(replace), bool(visible))
		return v


	def getfile(self, out_filename):
		"""Extract an embedded file node to an external file

		Parameters
		----------
		out_filename : str
			the path of the output file
		"""
		cc.getfile_gdsn(self.idx, self.pid, out_filename)


	# -------------------------------------------------------------------
	# Computation over the data
	# -------------------------------------------------------------------

	def apply(self, margin, fun, *args, as_is='none', **kwargs):
		"""Apply a function over a margin of this array node

		Iterate over axis 'margin' (0-based, in numpy C-order), calling
		``fun(slice, *args, **kwargs)`` for each index, where 'slice' is the
		sub-array with the margin axis removed.

		Parameters
		----------
		margin : int
			the axis to iterate over (0-based)
		fun : callable
			the function applied to each slice
		as_is : str
			'none' (return None), 'list' (collect results into a list), or
			'unlist' (concatenate results into a single numpy array)

		Returns
		-------
		None, list, or numpy array depending on 'as_is'

		Examples
		--------
		The number of reference alleles (coded as 0) of the first variants:

		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> n = f.index('genotype/data')     # variant x sample x allele
		>>> n.apply(0, lambda g: int((g == 0).sum()), as_is='unlist')[:5]
		array([110, 105, 148,  18, 165])
		>>> f.close()
		"""
		return apply_gdsn(self, margin, fun, *args, as_is=as_is, **kwargs)


	def digest(self, algorithm='md5'):
		"""Compute a hash digest of this node's data

		The digest is computed over the bytes of the data as read by read(),
		in storage order (little-endian for numeric data; UTF-8 for strings).
		For 32-bit integers, integers of up to 8 bits and 64-bit floating
		numbers, it is the same as ``digest.gdsn(node, action="Robject")`` of
		R gdsfmt (not the default action, which digests the stored, possibly
		compressed, bytes).

		Parameters
		----------
		algorithm : str
			a hashlib algorithm name, e.g. 'md5', 'sha1', 'sha256', 'sha512'

		Returns
		-------
		str : the hex digest

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('position').digest()
		'3149ab9bd8ae18ba8b33e61deedeb204'
		>>> f.close()
		"""
		import hashlib
		data = self.read()
		arr = np.asarray(data)
		if arr.dtype.kind in ('U', 'S', 'O'):
			flat = arr.ravel(order='C').tolist()
			b = ''.join('' if x is None else str(x) for x in flat).encode('utf-8')
		else:
			b = np.ascontiguousarray(arr).tobytes()
		h = hashlib.new(algorithm)
		h.update(b)
		return h.hexdigest()


	def summarize(self):
		"""Summarize the data of this node

		Returns
		-------
		dict : for numeric data {min, max, mean, num_na, n}; otherwise {n}.
		For integers, min and max are int and exact, also for 64-bit
		integers beyond 2^53; mean is a float.

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> s = f.index('position').summarize()
		>>> s['min'], s['max'], s['num_na'], s['n']
		(610217, 237954571, 0, 1348)
		>>> f.close()
		"""
		d = self.description()
		data = self.read()
		arr = np.asarray(data)
		if d['type'] in ('Integer', 'Factor', 'Logical', 'Real') and \
				arr.dtype.kind not in ('U', 'S', 'O'):
			v = arr.astype(float, copy=False)
			finite = v[np.isfinite(v)]
			n = int(v.size)
			if finite.size:
				if arr.dtype.kind in ('i', 'u'):
					# exact, while a float has 53 bits for 64-bit integers
					mn, mx = int(arr.min()), int(arr.max())
				else:
					mn, mx = float(finite.min()), float(finite.max())
				return dict(min=mn, max=mx, mean=float(finite.mean()),
					num_na=n - int(finite.size), n=n)
			return dict(min=float('nan'), max=float('nan'), mean=float('nan'),
				num_na=n, n=n)
		return dict(n=int(arr.size))


	def show(self, attribute=False, all=False, expand=True):
		r"""Display a GDS node

		Display the structure of a GDS node, see gdsfile.show().

		Parameters
		----------
		attribute : bool
			if True, show the attribute(s)
		all : bool
			if False, hide GDS nodes with an attribute "R.invisible"
		expand : bool
			if True, show the nodes in a folder

		Returns
		-------
		None

		Examples
		--------
		>>> f = gds.gdsfile()
		>>> f.open(gds.get_example_path('ceu_exon.gds'))
		>>> f.index('genotype').show()
		+ genotype   [  ] *
		|--+ data   { Bit2 1348x90x2 LZMA_ra(26.3%), 15.6K } *
		|--+ extra.index   { Int32 0x3 LZMA_ra, 19B } *
		\--+ extra   { Int16 0 LZMA_ra, 19B }
		>>> f.close()
		"""

		def enum(node, prefix, fullname, last, attr, expand):
			d = node.description()
			if d['type'] == 'Label':
				lText = ' '; rText = ' '
			elif d['type'] == 'VFolder':
				if d['good']:
					lText = '[ -->'; rText = ']'
				else:
					lText = '[ -X-'; rText = ']'; expand = False
			elif d['type'] == 'Folder':
				lText = '['; rText = ']'
			elif d['type'] == 'Unknown':
				lText = '   -X-'; rText = ''; expand = False
			else:
				lText = '{'; rText = '}'

			s = ''.join([ prefix, '+ ', node.name(fullname), '   ', lText,
				' ', d['trait'] ])

			# if logical, factor, list, or data.frame
			if d['type'] == 'Logical':
				s = s + ',logical'
			elif d['type'] == 'Factor':
				s = s + ',factor'

			# show the dimension
			if d['dim'] != None:
				s = s + ' ' + ('x'.join([str(i) for i in d['dim']]))

			# show compression
			if d['encoder'] != '':
				if attribute:
					s = s + ' ' + d['compress']
				else:
					s = s + ' ' + d['encoder']

			if np.isfinite(d['cpratio']):
				if d['cpratio'] >= 0.10:
					s = s + ('(%0.1f%%)' % (100*d['cpratio']))
				else:
					s = s + ('(%0.2f%%)' % (100*d['cpratio']))

			sz = d['size']
			if np.isfinite(sz):
				if sz >= 1073741824:
					s = s + ', %.1fG' % (sz/1073741824)
				elif sz >= 1048576:
					s = s + ', %.1fM' % (sz/1048576)
				elif sz >= 1024:
					s = s + ', %.1fK' % (sz/1024)
				else:
					s = s + ', %gB' % sz

			s = s + ' ' + rText

			# attributes
			at = node.getattr()
			if at != None:
				s = s + ' *'
				if attr:
					s = s + '< ' + str(at)

			print(s)

			if expand and d['type']=='Folder':
				nm = node.ls(all)
				for i in range(len(nm)):
					n = len(prefix)
					if i < len(nm)-1:
						if n >= 3:
							if last:
								s = prefix[:n-3] + '   |--'
							else:
								s = prefix[:n-3] + '|  |--'
						else:
							s = '|--'
					else:
						if n >= 3:
							if last:
								s = prefix[:n-3] + '   \\--'
							else:
								s = prefix[:n-3] + '|  \\--'
						else:
							s = '\\--'
					enum(node.index(nm[i]), s, False, i>=len(nm)-1, attr, expand)

			return None

		enum(self, "", True, True, attribute, expand)




# cloud access (pycorearray.cloud), used by gdsfile.open()
from pycorearray import cloud
