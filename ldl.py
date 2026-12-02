# SPDX-License-Identifier: GPL-3.0-or-later
import mathutils

from typing import List, Tuple
from dataclasses import dataclass

@dataclass
class MeshLightmap:
    data        : List[Tuple[float]] # One UV per vertex, or empty

@dataclass
class ObjectLightmap:
    name            : str
    mesh_lightmaps  : List[MeshLightmap] # Reverse order of the meshes in the ldo
    

@dataclass
class Lightmap:
    precision   : int # Bits per float, 16 or 32. Not stored in old version, which always uses 32
    lightmaps   : List[ObjectLightmap]
    
    