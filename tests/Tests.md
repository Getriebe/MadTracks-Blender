# Tests

How to run the tests: see [Tests in the README](../README.md#tests).

## Differences the round trip ignores

The round trip (`test_roundtrip.py`) compares a file with its re-imported export in `ldo_compare.py`. These differences are intended and not counted:

| Difference | Why | Where |
|---|---|---|
| `Textcoord0uvw` (ID 11) is exported as `Textcoord0uv` (ID 7) | W is unused, U and V are kept. See [Why UVW is unused](../docs/ldo.md#why-uvw-is-unused) | `exported_vertex_format()` |
| `Textcoord1uvw` (ID 12) is not exported | A placeholder no shader reads. The importer does not import it | `exported_vertex_format()`, `MeshArrays.uvs` |
| Low byte of `Mesh.flags` | It is the number of vertex format IDs, which changes with the two rows above | `compare_mesh()` |
| `Normal` of vertices whose triangles all have zero area | Blender cannot store a custom normal there, and such triangles are invisible. 3 vertices each in 34 files, e.g. the `New_Bug_*` cars | `zero_area_vertices()`, `compare_mesh()` |
