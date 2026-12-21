import struct
import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def get_world_bvh(obj, depsgraph):
    """Creates a BVHTree for an object in world space, including modifiers."""
    eval_obj = obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.transform(obj.matrix_world)

    bvh = BVHTree.FromBMesh(bm)

    bm.free()
    eval_obj.to_mesh_clear()
    return bvh


def is_point_inside_bvh(point, bvh):
    """Uses raycasting to check if a 3D world point is completely inside a closed BVHTree."""
    direction = Vector((1.0, 0.0, 0.0))
    intersections = 0
    origin = point.copy()

    while True:
        hit_loc, _, _, _ = bvh.ray_cast(origin, direction)
        if hit_loc is None:
            break
        intersections += 1
        origin = hit_loc + direction * 1e-4

    return (intersections % 2) == 1


def check_mesh_overlap(obj, obj_bvh, target, target_bvh):
    """Checks surface intersection first, then checks if one mesh is completely inside the other."""
    if target_bvh.overlap(obj_bvh):
        return True

    if len(obj.data.vertices) > 0:
        world_pt = obj.matrix_world @ obj.data.vertices[0].co
        if is_point_inside_bvh(world_pt, target_bvh):
            return True

    if len(target.data.vertices) > 0:
        world_pt = target.matrix_world @ target.data.vertices[0].co
        if is_point_inside_bvh(world_pt, obj_bvh):
            return True

    return False


def count_non_manifold_edges_in_mesh(mesh_data):
    """Counts non-manifold edges directly from a Mesh datablock."""
    bm = bmesh.new()
    bm.from_mesh(mesh_data)
    count = sum(1 for e in bm.edges if not e.is_manifold)
    bm.free()
    return count


def solidify_open_shell_mesh(mesh_data):
    """
    Caps open boundary holes on a separated shell mesh and recalculates outward normals
    so it behaves as a solid closed volume in downstream Boolean operations.
    Returns the number of boundary edges capped.
    """
    bm = bmesh.new()
    bm.from_mesh(mesh_data)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])

    wire_edges = [e for e in bm.edges if len(e.link_faces) == 0]
    if wire_edges:
        bmesh.ops.delete(bm, geom=wire_edges, context='EDGES')

    loose_verts = [v for v in bm.verts if len(v.link_edges) == 0]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context='VERTS')

    boundary_edges = [e for e in bm.edges if len(e.link_faces) == 1]
    initial_boundary_count = len(boundary_edges)

    if boundary_edges:
        visited = set()
        for start_edge in list(boundary_edges):
            if not start_edge.is_valid or start_edge in visited:
                continue
            loop_edges = []
            stack = [start_edge]
            while stack:
                curr = stack.pop()
                if curr in visited or not curr.is_valid:
                    continue
                visited.add(curr)
                loop_edges.append(curr)
                for v in curr.verts:
                    for linked_e in v.link_edges:
                        if linked_e not in visited and len(linked_e.link_faces) == 1:
                            stack.append(linked_e)

            loop_verts = {v for e in loop_edges for v in e.verts}
            is_simple_loop = (
                len(loop_edges) >= 3
                and all(
                    sum(1 for e in v.link_edges if e in loop_edges) == 2
                    for v in loop_verts
                )
            )
            if is_simple_loop:
                try:
                    bmesh.ops.contextual_create(bm, geom=loop_edges)
                except Exception:
                    pass

        remaining_boundary = [e for e in bm.edges if e.is_valid and len(e.link_faces) == 1]
        if remaining_boundary:
            try:
                bmesh.ops.holes_fill(bm, edges=remaining_boundary, sides=0)
            except Exception:
                pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    final_boundary_count = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    capped_edges = max(0, initial_boundary_count - final_boundary_count)

    bm.to_mesh(mesh_data)
    mesh_data.update()
    bm.free()

    return capped_edges


def repair_bmesh_safe(bm):
    """
    Iteratively repairs non-manifold geometry without aggressive hole-bridging
    that can introduce self-intersecting faces.
    """
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bm.normal_update()

    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
    bm.normal_update()

    for _ in range(5):
        changed = False

        wire_edges = [e for e in bm.edges if len(e.link_faces) == 0]
        if wire_edges:
            bmesh.ops.delete(bm, geom=wire_edges, context='EDGES')
            changed = True

        multi_edges = [e for e in bm.edges if len(e.link_faces) > 2]
        if multi_edges:
            bmesh.ops.delete(bm, geom=multi_edges, context='EDGES')
            changed = True

        loose_verts = [v for v in bm.verts if len(v.link_edges) == 0]
        if loose_verts:
            bmesh.ops.delete(bm, geom=loose_verts, context='VERTS')
            changed = True

        if not changed:
            break

    boundary_edges = [e for e in bm.edges if len(e.link_faces) == 1]
    if boundary_edges:
        visited = set()
        for start_edge in boundary_edges:
            if start_edge in visited:
                continue
            loop_edges = []
            stack = [start_edge]
            while stack:
                curr = stack.pop()
                if curr in visited:
                    continue
                visited.add(curr)
                loop_edges.append(curr)
                for v in curr.verts:
                    for linked_e in v.link_edges:
                        if linked_e not in visited and len(linked_e.link_faces) == 1:
                            stack.append(linked_e)

            loop_verts = {v for e in loop_edges for v in e.verts}
            is_simple_loop = (
                len(loop_edges) >= 3
                and all(
                    sum(1 for e in v.link_edges if e in loop_edges) == 2
                    for v in loop_verts
                )
            )
            if is_simple_loop:
                try:
                    bmesh.ops.contextual_create(bm, geom=loop_edges)
                except Exception:
                    pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()


def apply_voxel_remesh(context, obj, requested_voxel_size):
    """Applies a Voxel Remesh modifier to produce a 100% watertight manifold volume."""
    max_dim = max(obj.dimensions.x, obj.dimensions.y, obj.dimensions.z)
    safe_floor = max_dim / 600.0 if max_dim > 0 else 1e-4
    effective_voxel = max(requested_voxel_size, safe_floor)

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    context.view_layer.objects.active = obj

    mod = obj.modifiers.new(name="Watertight_Voxel_Remesh", type='REMESH')
    mod.mode = 'VOXEL'
    mod.voxel_size = effective_voxel
    mod.use_smooth_shade = False

    bpy.ops.object.modifier_apply(modifier=mod.name)


def write_binary_stl(filepath, bm):
    """Writes a triangulated BMesh directly to a standard Binary STL file without null-byte literals."""
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.normal_update()

    raw_header = b"Exported by Appendage Splitter (Blender)"
    pad_len = max(0, 80 - len(raw_header))
    header = raw_header[:80] + (b" " * pad_len)

    tri_faces = [f for f in bm.faces if len(f.verts) == 3]

    with open(filepath, "wb") as f:
        f.write(header)
        f.write(struct.pack("<I", len(tri_faces)))
        for face in tri_faces:
            n = face.normal
            v0, v1, v2 = face.verts[0].co, face.verts[1].co, face.verts[2].co
            f.write(
                struct.pack(
                    "<12fH",
                    n.x, n.y, n.z,
                    v0.x, v0.y, v0.z,
                    v1.x, v1.y, v1.z,
                    v2.x, v2.y, v2.z,
                    0,
                )
            )
