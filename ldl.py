# SPDX-License-Identifier: GPL-3.0-or-later
import io, struct

from typing import List, Tuple, Optional
from dataclasses import dataclass

from . import utils

@dataclass
class MeshLightmap:
    data        : List[Tuple[float]] # One UV per vertex, or empty

@dataclass
class ObjectLightmap:
    name            : str
    mesh_lightmaps  : List[MeshLightmap] # Reverse order of the meshes in the ldo

@dataclass
class Lightmap:
    precision   : Optional[int] # Bits per float, 16 or 32. None for the old version, which does not store it and always uses 32
    lightmaps   : List[ObjectLightmap]

    def is_old_version(self): # For original Mad Tracks release
        return self.precision is None


def read_file(path):
    with open(path, "rb") as f:
        file = io.BytesIO(f.read())
    return read(file)

def write_file(path, lightmap):
    file = io.BytesIO() # Build in memory, so a failed write never leaves an incomplete .ldl
    write(file, lightmap)
    with open(path, "wb") as f:
        f.write(file.getvalue())

def read(file): # file must be seekable
    start = file.tell()
    precision = utils.read_u32(file)
    if precision in (16, 32):
        try:
            return _read_lightmap(file, precision)
        except (struct.error, IndexError, ValueError):
            pass # Might be an old version file with 16 or 32 objects

    # The old version has no precision and starts with the number of objects
    file.seek(start)
    return _read_lightmap(file, None)

def write(file, lightmap):
    if not lightmap.is_old_version():
        utils.write_u32(file, lightmap.precision)
    utils.write_u32(file, len(lightmap.lightmaps))
    for object_lightmap in lightmap.lightmaps:
        _write_object_lightmap(file, object_lightmap, lightmap.precision)

def _read_lightmap(file, precision):
    object_count = utils.read_u32(file)
    lightmaps = [_read_object_lightmap(file, precision) for _ in range(object_count)]
    if file.read(1):
        raise ValueError("LDL: Unexpected data at the end of the file")
    return Lightmap(precision, lightmaps)

def _read_object_lightmap(file, precision):
    mesh_count = utils.read_u32(file)
    name = utils.read_string(file)
    read_func = utils.read_float16 if precision == 16 else utils.read_float

    mesh_lightmaps = []
    for _ in range(mesh_count):
        uv_count = utils.read_u32(file)
        data = []
        if uv_count > 0:
            values = read_func(file, uv_count * 2)
            data = list(zip(values[0::2], values[1::2]))
        mesh_lightmaps.append(MeshLightmap(data))
    return ObjectLightmap(name, mesh_lightmaps)

def _write_object_lightmap(file, object_lightmap, precision):
    utils.write_u32(file, len(object_lightmap.mesh_lightmaps))
    utils.write_string(file, object_lightmap.name)
    write_func = utils.write_float16 if precision == 16 else utils.write_float

    for mesh_lightmap in object_lightmap.mesh_lightmaps:
        utils.write_u32(file, len(mesh_lightmap.data))
        if mesh_lightmap.data:
            values = []
            for uv in mesh_lightmap.data:
                values.extend(uv)
            write_func(file, values)
