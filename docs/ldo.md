# LDO file format

`.ldo` files contain 3D objects: materials, meshes and a node hierarchy. The names below match the dataclasses in [`ldo.py`](../ldo.py).

There are two versions of the format, which differ in a few field sizes:

| | `atomic_version` | `mesh_version` | `material_version` |
|---|:-:|:-:|:-:|
| **Original** release | 2 | 1 | 2 |
| **Steam** release | 3 | 2 | 3 |

The layout was checked by reading 771 original and 777 Steam files to their last byte. Modded files are not included. Statements like "always" and "never" refer to these files.

## Conventions

- All values are **little-endian** and tightly packed, there is no padding.
- **Offset** is relative to the start of the structure. <code>&#8594;</code> means the field directly follows the previous one, because something before it has a variable size.
- Coordinates are **Y up**.
- &#9888;&#65039; marks **connected values**. They have to agree with other data in the file.

| Type | Size | Description |
|---|:-:|---|
| `u8`, `u16`, `u32` | 1, 2, 4 | Unsigned integer |
| `f32` | 4 | Float |
| `color` | 4 | `u8` red, green, blue, alpha |
| `sphere` | 16 | Bounding sphere: `f32` center x, y, z, then radius. The center is the middle of the bounding box, the radius the distance to the farthest vertex plus 0.1% |
| `string` | 2+n | `u8` length n (without the terminator), n ASCII characters, `u8` zero terminator |

## Overview

<pre>
Object
&#9492;&#9472;&#9472; Atomic              &#215; atomic_count
    &#9500;&#9472;&#9472; Material        &#215; material_count
    &#9500;&#9472;&#9472; Mesh            &#215; mesh_count
    &#9474;   &#9500;&#9472;&#9472; vertex format ID  &#215; vertex_format_count
    &#9474;   &#9500;&#9472;&#9472; VertexGroup       &#215; vertex_count
    &#9474;   &#9492;&#9472;&#9472; IndexGroup        &#215; index_group_count
    &#9474;       &#9492;&#9472;&#9472; triangle      &#215; triangle_count
    &#9492;&#9472;&#9472; Node (root)
        &#9492;&#9472;&#9472; Node        &#215; child_count, recursive
</pre>

## Object

The whole file.

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u8` | `object_version` | Always 1 |
| 1 | `u8` | `atomic_version` | 3 Steam, 2 original |
| 2 | `u8` | `mesh_version` | 2 Steam, 1 original |
| 3 | `u8` | `material_version` | 3 Steam, 2 original |
| 4 | Steam: `u16`<br>Original: `u32` | `atomic_count` | &#9888;&#65039; **Number of `Atomic` structures that follow** |
| &#8594; | `Atomic` &#215; `atomic_count` | `atomics` | |

The object name isn't stored, it is the file name. The game refuses other version numbers ("Found mesh version %d, expecting version %d (export again)").

Most objects have one atomic. Cars have three: body, front wheel (`ROUE_AVANT`) and rear wheel (`ROUE_ARRIERE`).

## Atomic

**Steam**

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u16` | `mesh_count` | &#9888;&#65039; **Number of `Mesh` structures that follow**, except if `end_of_file` is 1 |
| 2 | `u16` | `material_count` | &#9888;&#65039; **Number of `Material` structures that follow**, except if `end_of_file` is 1 |
| 4 | `u8` | `end_of_file` | &#9888;&#65039; **If 1, the atomic ends here**, even though both counts are 1. See below |
| 5 | `u8` | `is_animated` | 0 or 1 |
| 6 | `sphere` | `bounds` | Around all meshes, with the node transforms applied |
| 22 | `Material` &#215; `material_count` | `materials` | |
| &#8594; | `Mesh` &#215; `mesh_count` | `meshes` | |
| &#8594; | `Node` | `hierarchy` | Root node |

**Original**

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `mesh_count` | &#9888;&#65039; **Number of `Mesh` structures that follow** |
| 4 | `u32` | `material_count` | &#9888;&#65039; **Number of `Material` structures that follow** |
| 8 | `sphere` | `bounds` | Same as Steam |
| 24 | `u8` | `is_animated` | Same as Steam |
| 25 | `Material` &#215; `material_count` | `materials` | |
| &#8594; | `Mesh` &#215; `mesh_count` | `meshes` | |
| &#8594; | `Node` | `hierarchy` | Root node |

`end_of_file` marks objects without any geometry, like `fire04.ldo` and `smoke01.ldo`. Such a file is only 11 bytes long. Most of them are [particle meshes](#particle-meshes-original-only) in the original release.

## Material

Optional fields are **only present if their flag is set**. &#9888;&#65039; **`flags` therefore decides the size of the structure**, so a wrong flag shifts everything after it.

| Offset | Type | Present if | Name | Description |
|:-:|---|---|---|---|
| 0 | `string` | always | `name` | Unique within the atomic |
| &#8594; | `u32` | always | `flags` | See below |
| &#8594; | `color` | `0x001` | `color1` | Multiplied with the texture |
| &#8594; | `color` | `0x002` | `color2` | Never used |
| &#8594; | `f32` | `0x004` | `specularity` | Phong exponent of the sun's highlight. Always 10.0 |
| &#8594; | `string` | `0x008` | `texture` | File name without extension |
| &#8594; | `f32` | `0x040` | `emissive_strength` | |
| &#8594; | `f32` | `0x080` | `envmapcoeff` | How strongly `envmap` is added to the lit color, 0.03 to 1.0, mostly 0.15 |
| &#8594; | `string` | `0x080` | `envmap` | Reflection texture without extension, e.g. `reflet05`. Looked up as a cube map, see [Reflection and highlight](#reflection-and-highlight) |
| &#8594; | `string` | `0x100`, **original only** | | Name of the material animation |

| Flag | Name | Adds data | Description |
|---|---|:-:|---|
| `0x0001` | `FLAG_COLORED1` | yes | |
| `0x0002` | `FLAG_COLORED2` | yes | Never set |
| `0x0004` | `FLAG_SPECULAR` | yes | Car bodies and similar |
| `0x0008` | `FLAG_TEXTURED` | yes | |
| `0x0010` | `FLAG_5` | no | Unknown. Only `Balle_Golf_HaloFace` and `Flag_Unlock_Halo` |
| `0x0020` | `FLAG_TRANSPARENT` | no | Alpha blended, and alpha 0 cut out. The add-on also sets it for an alpha of `color1` below 1 |
| `0x0040` | `FLAG_EMISSIVE` | yes | |
| `0x0080` | `FLAG_ENVMAP` | yes | |
| `0x0100` | | Original: yes<br>Steam: no | Animated material. On Steam, the animation is `<material name>.lda` in `Gfx/Anims/Materials/` |
| `0x0400` | | no | Particle material. Original only |
| `0x0800` | | no | Unknown. Mostly high detail water |
| `0x1000` | | no | Unknown. Only `Bonus_champforce_living` |

### Reflection and highlight

In `BasicEnvMap.fx` of the original release, the reflection texture is looked up with the reflected view direction and
added to the lit color, unlit and without Fresnel, scaled by `g_EnvMapCoeff`. The sun's highlight is Phong, with the exponent
`g_MaterialSpecular` (default 15). Judging by the value ranges, `envmapcoeff` feeds `g_EnvMapCoeff` and `specularity` the exponent.
Where `MadTracks.exe` passes the fields to the shader was not traced.

The highlight is `DirSpecColor × pow(max(0, dot(reflected view, sun)), specularity)`, added unlit and masked by the texture alpha.

`envmap` is a cube map. Every reflective shader (`BasicEnvMap`, `Car`, `CarGlass`, `ShinyIllum`, `BasicBumpEnvMap`) samples it
with `texCUBE`, at the reflected view direction in world space, which has the axes of the `.ldo` and level files. `MadTracks.exe` loads reflection
textures with `D3DXCreateCubeTextureFromFileInMemoryEx` and only falls back to a flat texture if that fails.

| Texture | Uses in Steam models | Steam file | Original file |
|---|---|---|---|
| `reflet05` | 123 | Cube DDS, 256 per face | Flat fish-eye PNG |
| `reflet07`, `reflet08`, `reflet09`, `bubbleenv` | 19 | Cube DDS | Flat PNG, `bubbleenv` is a cube |
| `reflet02`, `reflet03`, `reflet06`, `Cops_env`, `FRA_Musee_Reflet` | 8 | Flat | Flat |

What the game shows for a flat texture isn't known. The cube load fails and a flat texture ends up on a cube sampler.

> The add-on doesn't do the cube lookup. In Blender, every `envmap` is shown as a mirror ball, so reflections from a cube DDS
> look different than in the game. The export isn't affected, as only the name of the texture is written.

### Transparency and self illumination

`FLAG_TRANSPARENT` turns on alpha blending (`SRCALPHA`, `INVSRCALPHA`) and alpha testing for the material, in `MadTracks.exe` (Steam, around `0x573321`).
The alpha test compares with `ALPHAREF` 0 and `GREATER`, set once at startup, so it only discards alpha 0. The alpha is texture alpha × alpha of `color1`.
Without the flag, the material is drawn opaque and the texture alpha is not used.
The alpha of `color1` is then ignored too, so the export of the add-on sets the flag for an alpha below 1.

`emissive_strength` is `g_MaterialSelfIllum`. Without a lightmap the shader computes texture × (lighting × `color1` + strength), so the texture glows without the color.
With a lightmap it computes texture × `color1` × min(1, strength + lightmap).

`FLAG_SPECULAR` and `FLAG_ENVMAP` are independent. About 53 Steam materials have a reflection map without the highlight,
and the `Hunter_*` materials of the original release have the highlight without a reflection map.

## Mesh

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `vertex_count` | &#9888;&#65039; **Number of `VertexGroup` structures that follow** |
| 4 | `u32` | `face_count` | &#9888;&#65039; **Sum of `triangle_count` over all `IndexGroup`s of this mesh** |
| 8 | `u32` | `vertex_size` | Bytes per vertex. &#9888;&#65039; **Sum of the sizes of all vertex format IDs** |
| 12 | `u32` | `flags` | See below. &#9888;&#65039; **The low byte equals `vertex_format_count`** |
| 16 | `sphere` | `bounds` | In the mesh's local space. A few files have wrong values |
| 32 | `u32` | `mesh_ID` | &#9888;&#65039; **`child_ID` of the `Node` this mesh belongs to**. Unique in the atomic, never 0 (the root) |
| 36 | `u8` | `vertex_format_count` | &#9888;&#65039; **Number of vertex format IDs that follow** |
| 37 | `u8` &#215; `vertex_format_count` | `vertex_format` | [Vertex format IDs](#vertex-format-ids) |
| &#8594; | `VertexGroup` &#215; `vertex_count` | `vertex_groups` | |
| &#8594; | `u32` | `index_group_count` | &#9888;&#65039; **Number of `IndexGroup` structures that follow** |
| &#8594; | `IndexGroup` &#215; `index_group_count` | `index_groups` | |

| Flag | Description |
|---|---|
| `0x00FF` | &#9888;&#65039; Number of vertex format IDs |
| `0x0100` | Can be lightmapped. &#9888;&#65039; **Without it, the mesh never has UVs in an [`.ldl`](ldl.md) file** |
| `0x0800` | [Particle mesh](#particle-meshes-original-only). Original only |

The meaning of `0x0100` is derived from the `.ldl` files. It is never set on meshes with UVW.

> `export_ldo.py` sets `0x0100` unless a material of the mesh has `FLAG_ENVMAP`.

### Particle meshes (original only)

If `0x0800` is set, the structure is shorter. All fields other than `flags` are 0, so `mesh_ID` doesn't refer to a node here.

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | | | Same as above, up to and including `mesh_ID` |
| 36 | `string` | | Particle file, e.g. `fire04.ldp` |

## VertexGroup

One vertex. It has no fixed layout: **one value per vertex format ID, in the order the IDs are listed in the mesh**.

&#9888;&#65039; **The IDs aren't always ascending**. Ten Steam and eleven original meshes use `0, 1, 11, 8`, so UVW comes before UV.

Example for `vertex_format` = `0, 1, 7, 8`. &#9888;&#65039; `vertex_size` has to be 40:

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `f32` &#215; 3 | `Vertex` | |
| 12 | `f32` &#215; 3 | `Normal` | |
| 24 | `f32` &#215; 2 | `Textcoord0uv` | |
| 32 | `f32` &#215; 2 | `Textcoord1uv` | |

## Vertex format IDs

| ID | Type | Name | Used | Description |
|:-:|---|---|:-:|---|
| 0 | `f32` &#215; 3 | `Vertex` | &#9989; | |
| 1 | `f32` &#215; 3 | `Normal` | &#9989; | |
| 2 | `color` | `Color` | &#8211; | |
| 3 | `f32` | `Textcoord0u` | &#8211; | |
| 4 | `f32` | `Textcoord1u` | &#8211; | |
| 5 | `f32` | `Textcoord2u` | &#8211; | |
| 6 | `f32` | `Textcoord3u` | &#8211; | |
| 7 | `f32` &#215; 2 | `Textcoord0uv` | &#9989; | Base texture. V points down |
| 8 | `f32` &#215; 2 | `Textcoord1uv` | &#9989; | Lightmap slot, only a [placeholder](#textcoord1-a-placeholder) |
| 9 | `f32` &#215; 2 | `Textcoord2uv` | &#8211; | |
| 10 | `f32` &#215; 2 | `Textcoord3uv` | &#8211; | |
| 11 | `f32` &#215; 3 | `Textcoord0uvw` | &#9989; | Base texture, W is unused |
| 12 | `f32` &#215; 3 | `Textcoord1uvw` | &#9989; | Lightmap slot, only a placeholder, [unused](#why-uvw-is-unused) |
| 13 | `f32` &#215; 3 | `Textcoord2uvw` | &#8211; | |
| 14 | `f32` &#215; 3 | `Textcoord3uvw` | &#8211; | |
| 15 | `f32` &#215; 3 | `Tangent` | &#8211; | |
| 16 | `f32` &#215; 3 | `Binormal` | &#8211; | |

IDs marked &#8211; don't appear in any file. Names derived from `MadTracks.exe` (`E_TEXTCOORD0uvw`, ...).

These are all combinations that exist (number of meshes):

| `vertex_format` | `vertex_size` | Steam | Original | Used for |
|---|:-:|:-:|:-:|---|
| 0, 1, 7, 8 | 40 | 951 | 1054 | Most meshes |
| 0, 1, 7, 12 | 44 | 149 | 132 | Reflection-mapped meshes, e.g. car bodies |
| 0, 1 | 24 | 78 | 72 | Collision meshes |
| 0, 1, 11, 8 | 44 | 10 | 11 | Reflection-mapped meshes, e.g. `FrBis_Soda` |
| 0, 1, 7 | 32 | 2 | 2 | |

### Textcoord1: a placeholder

In `Textcoord1uv` and `Textcoord1uvw`, U and V don't contain texture coordinates. U always equals V, and all three vertices of a triangle share one of six values. It tells which axis the triangle faces most:

| U = V | Faces | | U = V | Faces |
|:-:|:-:|---|:-:|:-:|
| 0.0 | +X | | 0.3 | -X |
| 0.1 | +Y | | 0.4 | -Y |
| 0.2 | +Z | | 0.5 | -Z |

The slot belongs to the lightmap: `BasicShaders.fxo` uses the second texture coordinate to sample `LMTextureSampler`. The real lightmap UVs are stored per level, in [`.ldl`](ldl.md) files.

The six values appear without exception, but the facing doesn't always match: it does for 98% of the triangles with `Textcoord1uvw`, and for 92% (Steam) or 95% (original) with `Textcoord1uv`. On some meshes it is inverted, e.g. the New_Thunderfox wheels. They were probably mirrored afterwards.

### Why UVW is unused

`Textcoord1uvw` exists on reflection-mapped meshes only, but no shader reads it. `Car.fxo` and `CarGlass.fxo` only take position, normal and the first texture coordinate. Reflections are calculated from the normal. No vertex shader in `Bin/shaders/anisotropic` reads W of any texture coordinate.
Furthermore, meshes with `Textcoord1uvw` never have mesh flag `0x0100` (can be lightmapped), and never have lightmap UVs in an `.ldl` file.
In `Textcoord0uvw`, **only W is unused**. U and V are the regular base texture coordinates and must be kept.

## IndexGroup

The triangles of a mesh that share a material.

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u32` | `material_index` | &#9888;&#65039; **Index into the `materials` of the atomic**, has to be below `material_count`. Each index appears only once per mesh |
| 4 | `u32` | `triangle_count` | Never 0. &#9888;&#65039; **Number of triangles that follow**, not the number of indices. All groups of a mesh add up to its `face_count` |
| 8 | Steam: `u16` &#215; 3 &#215; `triangle_count`<br>Original: `u32` &#215; 3 &#215; `triangle_count` | `indices` | Three per triangle. &#9888;&#65039; **Index into the `vertex_groups` of the mesh**, has to be below `vertex_count` |

## Node

The hierarchy, stored depth first. Every atomic has exactly one root node.

| Offset | Type | Name | Description |
|:-:|---|---|---|
| 0 | `u8` | `flags` | See below. &#9888;&#65039; **Decides the size of `translation` and `node_name`** |
| 1 | `u8` | `child_count` | &#9888;&#65039; **Number of child `Node`s that follow** |
| 2 | `f32` &#215; 0, 3 or 12 | `translation` | Relative to the parent, depends on `flags` |
| &#8594; | `u32` | `child_ID` | ID of this node. &#9888;&#65039; **Same as `mesh_ID` of its `Mesh`.** If no mesh has this ID, the node is a dummy, e.g. `DUMMY_OUT` |
| &#8594; | `u32` | `parent_ID` | &#9888;&#65039; **`child_ID` of the node that contains this one** |
| &#8594; | ASCII character &#215; (`flags & 0x3F`) | `node_name` | &#9888;&#65039; **Not a `string`: no length byte, no terminator** |
| &#8594; | `Node` &#215; `child_count` | `children` | |

| `flags` | Name | Description |
|---|---|---|
| `0x3F` | `MASK_NAMELENGTH` | &#9888;&#65039; Length of `node_name`, at most 63 |
| `0xC0` | `MASK_TRANSLATETYPE` | `0x00`: no transform<br>`0x40`: position, `f32` &#215; 3<br>`0x80`: matrix, `f32` &#215; 12 |

The matrix consists of four vectors in this order: **position, Z axis, Y axis, X axis**. They are the columns of a 3&#215;4 matrix, in reverse order.

&#9888;&#65039; IDs are assigned in file order: the root has `child_ID` 0 and `parent_ID` 0, the next node in the file is 1, then 2 and so on. The root has no name and no transform.

## Checklist for writing

| Value | Has to match |
|---|---|
| `Object.atomic_count` | Number of atomics |
| `Atomic.mesh_count`, `material_count` | Number of meshes and materials |
| `Material.flags` | Which optional fields are written |
| `Mesh.vertex_count` | Number of vertices |
| `Mesh.face_count` | Sum of all `IndexGroup.triangle_count` |
| `Mesh.vertex_size` | Sum of the vertex format ID sizes |
| `Mesh.flags & 0xFF` | `vertex_format_count` |
| `Mesh.mesh_ID` | `Node.child_ID` of exactly one node |
| `Mesh.index_group_count` | Number of index groups |
| `IndexGroup.material_index` | < `Atomic.material_count` |
| `IndexGroup.indices` | < `Mesh.vertex_count` |
| `Node.flags` | Length of `node_name` and kind of `translation` |
| `Node.child_count` | Number of children |
| `Node.parent_ID` | `child_ID` of the parent |
