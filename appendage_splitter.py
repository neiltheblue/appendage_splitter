bl_info = {
    "name": "Appendage Splitter",
    "author": "AI Assistant",
    "version": (2, 2),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar (N) > Appendage Splitter / Mesh Tools",
    "description": "Splits STL meshes, caps open shells into solid parts, carves overlapping appendages via Boolean cuts, scales/joins/cuts meshes, and exports STLs",
    "category": "Object",
}

import os
import re
import struct
import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

# ==============================================================================
# HELPER FUNCTIONS
# ==============================================================================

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

def filter_mesh_objects(self, obj):
    """Filters object picker dropdowns to only show Mesh objects."""
    return obj.type == 'MESH'

def get_or_create_collection(col_name):
    """Gets an existing collection by name or creates and links it to the scene root."""
    clean_name = col_name.strip() or "main"
    col = bpy.data.collections.get(clean_name)
    if col is None:
        col = bpy.data.collections.new(clean_name)
        bpy.context.scene.collection.children.link(col)
    elif clean_name not in bpy.context.scene.collection.children and not any(
        clean_name in c.children for c in bpy.data.collections
    ):
        bpy.context.scene.collection.children.link(col)
    return col

def move_object_to_collection(obj, target_col):
    """Unlinks an object from all current collections and links it exclusively to target_col."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    if obj.name not in target_col.objects:
        target_col.objects.link(obj)

def move_object_to_scene_root(obj):
    """Unlinks an object from all collections and links it to the root Scene Collection."""
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    root_col = bpy.context.scene.collection
    if obj.name not in root_col.objects:
        root_col.objects.link(obj)

def remove_empty_collections(col):
    """Recursively removes empty child collections and the collection itself if empty."""
    for child in list(col.children):
        remove_empty_collections(child)
    if len(col.objects) == 0 and len(col.children) == 0:
        bpy.data.collections.remove(col)

def frame_viewport_75(context, use_selected=False):
    """Frames either the entire scene or selected objects so they occupy ~75% of the active 3D Viewport."""
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            space = area.spaces.active
            if region and space and space.region_3d:
                with context.temp_override(area=area, region=region):
                    if use_selected:
                        bpy.ops.view3d.view_selected(use_all_regions=False)
                    else:
                        bpy.ops.view3d.view_all(center=False)
                space.region_3d.view_distance *= (1.0 / 0.75)
                break

def update_ui_progress(context, wm, message, step_fraction):
    """Updates both the panel status message and the Blender cursor progress bar."""
    context.scene.appendage_status_msg = message
    wm.progress_update(step_fraction)
    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)

def sanitize_filename(name):
    """Sanitizes an object name into a safe cross-platform filename."""
    cleaned = re.sub(r'[\\/*?:"<>|]+', "_", name).strip()
    return cleaned or "mesh_object"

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

# ==============================================================================
# OPERATORS - TAB 1: APPENDAGE SPLITTER
# ==============================================================================

class OBJECT_OT_delete_scene(bpy.types.Operator):
    """Deletes all objects and empty collections from the scene"""
    bl_idname = "object.appendage_delete_scene"
    bl_label = "Delete Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        obj_count = len(bpy.data.objects)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)

        col_count = 0
        for col in list(context.scene.collection.children):
            before = len(bpy.data.collections)
            remove_empty_collections(col)
            col_count += max(0, before - len(bpy.data.collections))

        for block_collection in (bpy.data.meshes, bpy.data.materials, bpy.data.images):
            for block in list(block_collection):
                if block.users == 0:
                    block_collection.remove(block)

        self.report({'INFO'}, f"Deleted {obj_count} object(s) and {col_count} empty collection(s).")
        return {'FINISHED'}

class OBJECT_OT_load_stl(bpy.types.Operator):
    """Imports an STL file, centers origins on imported parts, and frames the scene at 75%"""
    bl_idname = "object.appendage_load_stl"
    bl_label = "Load STL"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.stl;*.STL", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.filepath or not os.path.isfile(self.filepath):
            self.report({'ERROR'}, "Invalid STL file path.")
            return {'CANCELLED'}

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        existing_objs = set(bpy.data.objects)

        if hasattr(bpy.ops.wm, "stl_import") and bpy.ops.wm.stl_import.poll():
            bpy.ops.wm.stl_import(filepath=self.filepath)
        else:
            if not hasattr(bpy.ops.import_mesh, "stl"):
                bpy.ops.preferences.addon_enable(module="io_mesh_stl")
            bpy.ops.import_mesh.stl(filepath=self.filepath)

        imported_meshes = [
            obj for obj in bpy.data.objects
            if obj not in existing_objs and obj.type == 'MESH'
        ]

        if imported_meshes:
            bpy.ops.object.select_all(action='DESELECT')
            for obj in imported_meshes:
                obj.select_set(True)
            context.view_layer.objects.active = imported_meshes[0]
            bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='MEDIAN')

            if len(imported_meshes) == 1:
                context.scene.appendage_split_obj = imported_meshes[0]

        frame_viewport_75(context, use_selected=False)
        self.report({'INFO'}, f"Imported {len(imported_meshes)} mesh object(s) from STL.")
        return {'FINISHED'}

class OBJECT_OT_zoom_selected_75(bpy.types.Operator):
    """Frames the currently selected objects at 75% of the active 3D Viewport"""
    bl_idname = "object.appendage_zoom_selected"
    bl_label = "Zoom to Selected (75%)"
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        return len(context.selected_objects) > 0

    def execute(self, context):
        frame_viewport_75(context, use_selected=True)
        return {'FINISHED'}

class OBJECT_OT_prepare_mesh(bpy.types.Operator):
    """Splits the chosen mesh into loose parts, optionally caps open shells into solids, centers origins, and moves to collection"""
    bl_idname = "object.appendage_prepare_mesh"
    bl_label = "Split into Loose Parts"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.scene.appendage_split_obj
        return obj is not None and obj.type == 'MESH' and not context.scene.appendage_is_working

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        obj = scene.appendage_split_obj
        col_name = scene.appendage_prep_col_name
        make_solid = scene.appendage_make_parts_solid

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Separating loose parts...", 0.15)
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.separate(type='LOOSE')
            bpy.ops.object.mode_set(mode='OBJECT')

            split_parts = [o for o in context.selected_objects if o.type == 'MESH']

            capped_parts_count = 0
            if make_solid and split_parts:
                total_parts = len(split_parts)
                for idx, part in enumerate(split_parts):
                    if idx % 5 == 0:
                        frac = 0.25 + 0.35 * (idx / max(1, total_parts))
                        update_ui_progress(
                            context,
                            wm,
                            f"Capping open shells ({idx + 1}/{total_parts})...",
                            frac,
                        )
                    if part.data.users > 1:
                        part.data = part.data.copy()
                    capped_edges = solidify_open_shell_mesh(part.data)
                    if capped_edges > 0:
                        capped_parts_count += 1

            update_ui_progress(context, wm, "Centering origins on parts...", 0.65)
            if split_parts:
                bpy.ops.object.select_all(action='DESELECT')
                for part in split_parts:
                    part.select_set(True)
                context.view_layer.objects.active = split_parts[0]
                bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='MEDIAN')

            update_ui_progress(context, wm, f"Moving {len(split_parts)} parts to '{col_name}'...", 0.85)
            target_col = get_or_create_collection(col_name)
            for part in split_parts:
                move_object_to_collection(part, target_col)

            scene.appendage_target_col = target_col
            scene.appendage_split_obj = None

            update_ui_progress(context, wm, "Framing viewport...", 0.96)
            frame_viewport_75(context, use_selected=False)

            msg = f"Split into {len(split_parts)} part(s) inside '{target_col.name}'"
            if make_solid:
                msg += f" (capped {capped_parts_count} open shell(s))"
            self.report({'INFO'}, msg + ".")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

class OBJECT_OT_join_and_cut(bpy.types.Operator):
    """Joins selected target parts, moves target to top, cuts overlapping collection objects, and hides target"""
    bl_idname = "object.appendage_join_and_cut"
    bl_label = "Join & Cut Overlapping"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
        return (
            scene.appendage_target_col is not None
            and len(selected_meshes) > 0
            and not scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        col = scene.appendage_target_col
        target_name = scene.appendage_target_name.strip() or "Target_Mesh"
        include_sub = scene.appendage_include_subcollections
        solver = scene.appendage_boolean_solver
        delete_empty = scene.appendage_delete_empty_meshes
        hide_target = scene.appendage_hide_target_after_cut

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            update_ui_progress(context, wm, "Joining target mesh...", 0.10)
            selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
            bpy.ops.object.select_all(action='DESELECT')
            for m in selected_meshes:
                m.select_set(True)
            context.view_layer.objects.active = selected_meshes[0]

            if len(selected_meshes) > 1:
                bpy.ops.object.join()

            target = context.view_layer.objects.active
            target.name = target_name
            if target.data:
                target.data.name = target_name
            move_object_to_scene_root(target)

            update_ui_progress(context, wm, "Finding overlapping parts...", 0.25)
            depsgraph = context.evaluated_depsgraph_get()
            target_bvh = get_world_bvh(target, depsgraph)

            candidates = [
                o for o in (col.all_objects if include_sub else col.objects)
                if o.type == 'MESH' and o != target and not o.hide_viewport
            ]

            overlapping = []
            total_cand = max(1, len(candidates))
            for idx, obj in enumerate(candidates):
                if idx % 10 == 0:
                    frac = 0.25 + 0.25 * (idx / total_cand)
                    update_ui_progress(context, wm, f"Checking overlap ({idx + 1}/{len(candidates)})...", frac)
                obj_bvh = get_world_bvh(obj, depsgraph)
                if check_mesh_overlap(obj, obj_bvh, target, target_bvh):
                    overlapping.append(obj)

            cut_count = 0
            deleted_count = 0
            surviving = []
            total_ov = max(1, len(overlapping))

            for idx, obj in enumerate(overlapping):
                frac = 0.50 + 0.45 * (idx / total_ov)
                update_ui_progress(context, wm, f"Cutting part {idx + 1} of {len(overlapping)}...", frac)

                if obj.data.users > 1:
                    obj.data = obj.data.copy()

                bpy.ops.object.select_all(action='DESELECT')
                obj.select_set(True)
                context.view_layer.objects.active = obj

                mod = obj.modifiers.new(name="Appendage_Cut", type='BOOLEAN')
                mod.operation = 'DIFFERENCE'
                mod.object = target
                mod.solver = solver

                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                    cut_count += 1
                except RuntimeError as e:
                    obj.modifiers.remove(mod)
                    self.report({'WARNING'}, f"Skipped '{obj.name}': {e}")
                    surviving.append(obj)
                    continue

                if delete_empty and len(obj.data.vertices) == 0:
                    mesh_data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if mesh_data.users == 0:
                        bpy.data.meshes.remove(mesh_data)
                    deleted_count += 1
                else:
                    surviving.append(obj)

            update_ui_progress(context, wm, "Finalizing...", 0.98)
            bpy.ops.object.select_all(action='DESELECT')
            for obj in surviving:
                obj.select_set(True)
            if surviving:
                context.view_layer.objects.active = surviving[0]

            if hide_target:
                target.hide_set(True)

            msg = f"Cut {cut_count} overlapping part(s)"
            if deleted_count > 0:
                msg += f", deleted {deleted_count} empty mesh(es)"
            self.report({'INFO'}, msg + ".")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

class OBJECT_OT_join_collection(bpy.types.Operator):
    """Joins all meshes in the chosen collection into one object, moves it to top, and deletes the empty collection"""
    bl_idname = "object.appendage_join_collection"
    bl_label = "Join Collection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (
            context.scene.appendage_target_col is not None
            and not context.scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        col = scene.appendage_target_col
        joined_name = scene.appendage_joined_col_name.strip() or "Joined_Collection"
        include_sub = scene.appendage_include_subcollections

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        meshes = [
            o for o in (col.all_objects if include_sub else col.objects)
            if o.type == 'MESH'
        ]

        if not meshes:
            self.report({'WARNING'}, f"No mesh objects found in '{col.name}'.")
            return {'CANCELLED'}

        bpy.ops.object.select_all(action='DESELECT')
        for m in meshes:
            if m.hide_viewport:
                m.hide_viewport = False
            if m.hide_get():
                m.hide_set(False)
            m.select_set(True)

        context.view_layer.objects.active = meshes[0]

        if len(meshes) > 1:
            bpy.ops.object.join()

        joined_obj = context.view_layer.objects.active
        joined_obj.name = joined_name
        if joined_obj.data:
            joined_obj.data.name = joined_name

        move_object_to_scene_root(joined_obj)
        scene.appendage_target_col = None
        remove_empty_collections(col)

        self.report({'INFO'}, f"Joined {len(meshes)} mesh(es) into '{joined_obj.name}' at scene root.")
        return {'FINISHED'}

class OBJECT_OT_repair_individual_item(bpy.types.Operator):
    """Applies non-manifold edge repair and/or Voxel Remesh directly to a single selected object"""
    bl_idname = "object.appendage_repair_individual"
    bl_label = "Repair / Remesh Item"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        obj = scene.appendage_repair_target_obj
        return (
            obj is not None
            and obj.type == 'MESH'
            and (scene.appendage_fix_non_manifold or scene.appendage_use_voxel_remesh)
            and not scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        obj = scene.appendage_repair_target_obj
        fix_non_manifold = scene.appendage_fix_non_manifold
        use_voxel_remesh = scene.appendage_use_voxel_remesh
        voxel_size = scene.appendage_voxel_size

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        orig_hide_vp = obj.hide_viewport
        orig_hide_get = obj.hide_get()

        try:
            if orig_hide_vp:
                obj.hide_viewport = False
            if orig_hide_get:
                obj.hide_set(False)

            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            nm_before = count_non_manifold_edges_in_mesh(obj.data)

            if obj.data.users > 1:
                obj.data = obj.data.copy()

            if fix_non_manifold:
                update_ui_progress(context, wm, f"Fixing non-manifold edges on '{obj.name}'...", 0.30)
                bm_repair = bmesh.new()
                bm_repair.from_mesh(obj.data)
                repair_bmesh_safe(bm_repair)
                bm_repair.to_mesh(obj.data)
                obj.data.update()
                bm_repair.free()

            if use_voxel_remesh:
                update_ui_progress(context, wm, f"Voxel remeshing '{obj.name}'...", 0.70)
                apply_voxel_remesh(context, obj, voxel_size)

            nm_after = count_non_manifold_edges_in_mesh(obj.data)
            update_ui_progress(context, wm, "Finalizing mesh...", 0.98)

            self.report(
                {'INFO'},
                f"Repaired '{obj.name}' (non-manifold edges: {nm_before} -> {nm_after}).",
            )
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"Mesh repair failed on '{obj.name}': {e}")
            return {'CANCELLED'}
        finally:
            obj.hide_viewport = orig_hide_vp
            obj.hide_set(orig_hide_get)
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

class OBJECT_OT_export_scene_stls(bpy.types.Operator):
    """Selects each mesh in the scene individually and exports it as <Name>.stl"""
    bl_idname = "object.appendage_export_scene_stls"
    bl_label = "Export All Objects as STL"
    bl_options = {'REGISTER'}

    directory: bpy.props.StringProperty(subtype='DIR_PATH')

    @classmethod
    def poll(cls, context):
        return (
            any(o.type == 'MESH' for o in bpy.data.objects)
            and not context.scene.appendage_is_working
        )

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.directory or not os.path.isdir(self.directory):
            self.report({'ERROR'}, "Invalid export folder selected.")
            return {'CANCELLED'}

        scene = context.scene
        wm = context.window_manager
        include_hidden = scene.appendage_export_include_hidden

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        mesh_objects = [
            o for o in scene.objects
            if o.type == 'MESH' and (include_hidden or (not o.hide_viewport and not o.hide_get()))
        ]

        if not mesh_objects:
            self.report({'WARNING'}, "No eligible mesh objects found to export.")
            return {'CANCELLED'}

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        exported_count = 0
        used_filenames = set()

        try:
            depsgraph = context.evaluated_depsgraph_get()
            total = len(mesh_objects)

            for idx, obj in enumerate(mesh_objects):
                frac = idx / max(1, total)
                update_ui_progress(context, wm, f"Exporting {idx + 1}/{total}: {obj.name}...", frac)

                orig_hide_vp = obj.hide_viewport
                orig_hide_get = obj.hide_get()
                if orig_hide_vp:
                    obj.hide_viewport = False
                if orig_hide_get:
                    obj.hide_set(False)

                try:
                    bpy.ops.object.select_all(action='DESELECT')
                    obj.select_set(True)
                    context.view_layer.objects.active = obj

                    eval_obj = obj.evaluated_get(depsgraph)
                    eval_mesh = eval_obj.to_mesh()

                    bm_export = bmesh.new()
                    bm_export.from_mesh(eval_mesh)
                    bm_export.transform(obj.matrix_world)

                    base_name = sanitize_filename(obj.name)
                    candidate = base_name
                    suffix = 1
                    while candidate.lower() in used_filenames:
                        candidate = f"{base_name}_{suffix}"
                        suffix += 1
                    used_filenames.add(candidate.lower())

                    out_path = os.path.join(self.directory, f"{candidate}.stl")
                    write_binary_stl(out_path, bm_export)

                    bm_export.free()
                    eval_obj.to_mesh_clear()
                    exported_count += 1

                except Exception as e:
                    self.report({'ERROR'}, f"STL export failed on '{obj.name}': {e}")
                finally:
                    obj.hide_viewport = orig_hide_vp
                    obj.hide_set(orig_hide_get)

            self.report({'INFO'}, f"Exported {exported_count} STL file(s).")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

# ==============================================================================
# OPERATORS - TAB 2: MESH TOOLS (SCALE, JOIN & BOOLEAN CUTTER)
# ==============================================================================

class OBJECT_OT_mesh_tools_join_root(bpy.types.Operator):
    """Joins selected mesh objects, moves the result to the root Scene Collection, and renames it"""
    bl_idname = "object.mesh_tools_join_root"
    bl_label = "Join & Move to Root"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
        return len(selected_meshes) > 0 and not context.scene.appendage_is_working

    def execute(self, context):
        scene = context.scene
        new_name = scene.bool_cutter_joined_name.strip() or "Joined_Item"

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
        bpy.ops.object.select_all(action='DESELECT')
        for m in selected_meshes:
            m.select_set(True)
        context.view_layer.objects.active = selected_meshes[0]

        if len(selected_meshes) > 1:
            bpy.ops.object.join()

        joined_obj = context.view_layer.objects.active
        joined_obj.name = new_name
        if joined_obj.data:
            joined_obj.data.name = new_name

        move_object_to_scene_root(joined_obj)

        self.report(
            {'INFO'},
            f"Joined {len(selected_meshes)} object(s) into '{joined_obj.name}' at scene root.",
        )
        return {'FINISHED'}

class OBJECT_OT_mesh_tools_uniform_scale(bpy.types.Operator):
    """Scales the chosen object equally along X, Y, and Z by the specified factor"""
    bl_idname = "object.mesh_tools_uniform_scale"
    bl_label = "Apply Uniform Scale"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        obj = scene.mesh_tools_scale_obj
        return (
            obj is not None
            and obj.type == 'MESH'
            and scene.mesh_tools_scale_factor > 0.0
            and not scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        obj = scene.mesh_tools_scale_obj
        factor = scene.mesh_tools_scale_factor
        apply_transform = scene.mesh_tools_apply_scale_transform

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        orig_hide_vp = obj.hide_viewport
        orig_hide_get = obj.hide_get()
        if orig_hide_vp:
            obj.hide_viewport = False
        if orig_hide_get:
            obj.hide_set(False)

        try:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            obj.scale = (
                obj.scale.x * factor,
                obj.scale.y * factor,
                obj.scale.z * factor,
            )

            if apply_transform:
                bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

            self.report({'INFO'}, f"Scaled '{obj.name}' uniformly by {factor:.4f}x.")
            return {'FINISHED'}
        finally:
            obj.hide_viewport = orig_hide_vp
            obj.hide_set(orig_hide_get)

class OBJECT_OT_mesh_tools_diff(bpy.types.Operator):
    """Applies a Boolean Difference modifier to subtract the Cut Item from the Main Item"""
    bl_idname = "object.mesh_tools_apply_diff"
    bl_label = "Cut Main Item"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        main_obj = scene.bool_cutter_main_obj
        cut_obj = scene.bool_cutter_cut_obj
        return (
            main_obj is not None
            and cut_obj is not None
            and main_obj != cut_obj
            and main_obj.type == 'MESH'
            and cut_obj.type == 'MESH'
            and not scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        main_obj = scene.bool_cutter_main_obj
        cut_obj = scene.bool_cutter_cut_obj
        solver = scene.bool_cutter_solver
        hide_cut = scene.bool_cutter_hide_cut_obj

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, f"Cutting '{main_obj.name}' with '{cut_obj.name}'...", 0.40)

            if main_obj.data.users > 1:
                main_obj.data = main_obj.data.copy()

            if main_obj.hide_viewport:
                main_obj.hide_viewport = False
            if main_obj.hide_get():
                main_obj.hide_set(False)

            bpy.ops.object.select_all(action='DESELECT')
            main_obj.select_set(True)
            context.view_layer.objects.active = main_obj

            mod = main_obj.modifiers.new(name="Boolean_Cutter_Diff", type='BOOLEAN')
            mod.operation = 'DIFFERENCE'
            mod.object = cut_obj
            mod.solver = solver

            try:
                bpy.ops.object.modifier_apply(modifier=mod.name)
            except RuntimeError as e:
                main_obj.modifiers.remove(mod)
                self.report({'ERROR'}, f"Boolean Difference failed: {e}")
                return {'CANCELLED'}

            update_ui_progress(context, wm, "Finalizing cut...", 0.95)
            if hide_cut:
                cut_obj.hide_set(True)

            self.report({'INFO'}, f"Subtracted '{cut_obj.name}' from '{main_obj.name}'.")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

# ==============================================================================
# UI PANELS
# ==============================================================================

class VIEW3D_PT_appendage_splitter(bpy.types.Panel):
    """Creates the Appendage Splitter Panel in the 3D Viewport N-Panel"""
    bl_label = "Appendage Splitter"
    bl_idname = "VIEW3D_PT_appendage_splitter"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Appendage Splitter'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        if scene.appendage_is_working:
            status_box = layout.box()
            status_box.alert = True
            status_box.label(
                text=scene.appendage_status_msg or "Working...",
                icon='SORTTIME',
            )

        # --- SECTION 0: Scene Setup ---
        box_setup = layout.box()
        box_setup.label(text="0. Scene Setup", icon='SCENE_DATA')
        row_top = box_setup.row(align=True)
        row_top.scale_y = 1.2
        row_top.operator("object.appendage_delete_scene", icon='TRASH')
        row_top.operator("object.appendage_load_stl", icon='IMPORT')

        row_zoom = box_setup.row()
        row_zoom.operator("object.appendage_zoom_selected", icon='VIEW_ZOOM')

        layout.separator()

        # --- SECTION 1: Prepare Mesh ---
        box_prep = layout.box()
        box_prep.label(text="1. Prepare Mesh", icon='MOD_EXPLODE')
        col_prep = box_prep.column(align=True)
        col_prep.prop(scene, "appendage_split_obj", text="Object")
        col_prep.prop(scene, "appendage_prep_col_name", text="Collection")
        box_prep.prop(scene, "appendage_make_parts_solid", text="Make Parts Solid (Cap Holes)")

        row_prep = box_prep.row()
        row_prep.scale_y = 1.25
        btn_prep_text = "Working..." if scene.appendage_is_working else "Split into Loose Parts"
        row_prep.operator("object.appendage_prepare_mesh", text=btn_prep_text, icon='UNLINKED')

        layout.separator()

        # --- SECTION 2: Join Target & Cut ---
        box_cut = layout.box()
        box_cut.label(text="2. Join Target & Cut", icon='SELECT_INTERSECT')
        col_cut = box_cut.column(align=True)
        col_cut.prop(scene, "appendage_target_name", text="Target Name")
        col_cut.prop(scene, "appendage_target_col", text="Collection")
        col_cut.prop(scene, "appendage_boolean_solver", text="Solver")

        box_cut.prop(scene, "appendage_include_subcollections", text="Include Sub-Collections")
        box_cut.prop(scene, "appendage_delete_empty_meshes", text="Delete Empty Meshes")
        box_cut.prop(scene, "appendage_hide_target_after_cut", text="Hide Target After Cut")

        row_cut = box_cut.row()
        row_cut.scale_y = 1.3
        btn_cut_text = "Working..." if scene.appendage_is_working else "Join & Cut Overlapping"
        row_cut.operator("object.appendage_join_and_cut", text=btn_cut_text, icon='SELECT_SUBTRACT')

        layout.separator()

        # --- SECTION 3: Join Collection ---
        box_join_col = layout.box()
        box_join_col.label(text="3. Join Collection", icon='OUTLINER_COLLECTION')
        box_join_col.prop(scene, "appendage_joined_col_name", text="Joined Name")

        row_jcol = box_join_col.row()
        row_jcol.scale_y = 1.25
        row_jcol.operator("object.appendage_join_collection", icon='AUTOMERGE_ON')

        layout.separator()

        # --- SECTION 4: Repair & Remesh Item ---
        box_repair = layout.box()
        box_repair.label(text="4. Repair & Remesh Item", icon='MOD_REMESH')
        box_repair.prop(scene, "appendage_repair_target_obj", text="Object")
        box_repair.prop(scene, "appendage_fix_non_manifold", text="Fix Non-Manifold Edges")
        box_repair.prop(scene, "appendage_use_voxel_remesh", text="Voxel Remesh (100% Watertight)")

        if scene.appendage_use_voxel_remesh:
            box_repair.prop(scene, "appendage_voxel_size", text="Voxel Size")

        row_rep = box_repair.row()
        row_rep.scale_y = 1.25
        btn_rep_text = "Working..." if scene.appendage_is_working else "Apply Repair / Remesh"
        row_rep.operator("object.appendage_repair_individual", text=btn_rep_text, icon='CHECKMARK')

        layout.separator()

        # --- SECTION 5: Export Scene STLs ---
        box_export = layout.box()
        box_export.label(text="5. Export Scene STLs", icon='EXPORT')
        box_export.prop(scene, "appendage_export_include_hidden", text="Include Hidden Objects")

        row_exp = box_export.row()
        row_exp.scale_y = 1.3
        btn_exp_text = "Working..." if scene.appendage_is_working else "Export All Objects as STL"
        row_exp.operator("object.appendage_export_scene_stls", text=btn_exp_text, icon='FILE_3D')

class VIEW3D_PT_mesh_tools(bpy.types.Panel):
    """Creates the Mesh Tools Panel (Join, Uniform Scale & Boolean Cutter) in the 3D Viewport N-Panel"""
    bl_label = "Mesh Tools"
    bl_idname = "VIEW3D_PT_mesh_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Mesh Tools'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        if scene.appendage_is_working:
            status_box = layout.box()
            status_box.alert = True
            status_box.label(
                text=scene.appendage_status_msg or "Working...",
                icon='SORTTIME',
            )

        # --- SECTION 1: Join Selected to Root ---
        box_join = layout.box()
        box_join.label(text="1. Join Selected to Root", icon='OUTLINER_OB_MESH')
        box_join.prop(scene, "bool_cutter_joined_name", text="Name")

        row_join = box_join.row()
        row_join.scale_y = 1.25
        row_join.operator("object.mesh_tools_join_root", icon='AUTOMERGE_ON')

        layout.separator()

        # --- SECTION 2: Uniform Scale ---
        box_scale = layout.box()
        box_scale.label(text="2. Uniform Scale", icon='FULLSCREEN_ENTER')
        col_scale = box_scale.column(align=True)
        col_scale.prop(scene, "mesh_tools_scale_obj", text="Item")
        col_scale.prop(scene, "mesh_tools_scale_factor", text="Scale Factor")

        box_scale.prop(scene, "mesh_tools_apply_scale_transform", text="Apply Scale to Mesh Data")

        row_scale = box_scale.row()
        row_scale.scale_y = 1.25
        row_scale.operator("object.mesh_tools_uniform_scale", icon='OBJECT_ORIGIN')

        layout.separator()

        # --- SECTION 3: Boolean Difference ---
        box = layout.box()
        box.label(text="3. Boolean Difference", icon='MOD_BOOLEAN')

        col = box.column(align=True)
        col.prop(scene, "bool_cutter_main_obj", text="Main Item")
        col.prop(scene, "bool_cutter_cut_obj", text="Cut Item")
        col.prop(scene, "bool_cutter_solver", text="Solver")

        box.prop(scene, "bool_cutter_hide_cut_obj", text="Hide Cut Item After Cut")

        if (
            scene.bool_cutter_main_obj is not None
            and scene.bool_cutter_cut_obj is not None
            and scene.bool_cutter_main_obj == scene.bool_cutter_cut_obj
        ):
            warn_row = box.row()
            warn_row.alert = True
            warn_row.label(text="Main Item and Cut Item must differ.", icon='ERROR')

        row_btn = box.row()
        row_btn.scale_y = 1.3
        btn_text = "Working..." if scene.appendage_is_working else "Cut Main Item"
        row_btn.operator("object.mesh_tools_apply_diff", text=btn_text, icon='SELECT_SUBTRACT')

# ==============================================================================
# REGISTRATION
# ==============================================================================

classes = (
    OBJECT_OT_delete_scene,
    OBJECT_OT_load_stl,
    OBJECT_OT_zoom_selected_75,
    OBJECT_OT_prepare_mesh,
    OBJECT_OT_join_and_cut,
    OBJECT_OT_join_collection,
    OBJECT_OT_repair_individual_item,
    OBJECT_OT_export_scene_stls,
    OBJECT_OT_mesh_tools_join_root,
    OBJECT_OT_mesh_tools_uniform_scale,
    OBJECT_OT_mesh_tools_diff,
    VIEW3D_PT_appendage_splitter,
    VIEW3D_PT_mesh_tools,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    # Appendage Splitter Properties
    bpy.types.Scene.appendage_split_obj = bpy.props.PointerProperty(
        name="Object to Split",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Mesh object to separate into loose parts",
    )
    bpy.types.Scene.appendage_prep_col_name = bpy.props.StringProperty(
        name="Collection Name",
        default="main",
        description="Name of the collection where separated parts will be placed",
    )
    bpy.types.Scene.appendage_make_parts_solid = bpy.props.BoolProperty(
        name="Make Parts Solid (Cap Holes)",
        default=True,
        description="Cap open boundary loops and recalculate outward normals on each separated part so open shells become solid volumes",
    )
    bpy.types.Scene.appendage_target_name = bpy.props.StringProperty(
        name="Target Name",
        default="Target_Mesh",
        description="Name assigned to the joined target mesh",
    )
    bpy.types.Scene.appendage_target_col = bpy.props.PointerProperty(
        name="Collection",
        type=bpy.types.Collection,
        description="Collection containing parts to cut",
    )
    bpy.types.Scene.appendage_include_subcollections = bpy.props.BoolProperty(
        name="Include Sub-Collections",
        default=True,
        description="Also check objects inside nested child collections",
    )
    bpy.types.Scene.appendage_boolean_solver = bpy.props.EnumProperty(
        name="Boolean Solver",
        items=[
            ('EXACT', "Exact", "Best for clean, manifold meshes and complex intersections"),
            ('FAST', "Fast", "Faster solver; helpful if Exact leaves artifacts on non-manifold meshes"),
        ],
        default='EXACT',
        description="Solver algorithm used for the Difference Boolean cut",
    )
    bpy.types.Scene.appendage_delete_empty_meshes = bpy.props.BoolProperty(
        name="Delete Empty Meshes",
        default=True,
        description="Automatically delete objects that end up with zero vertices after cutting",
    )
    bpy.types.Scene.appendage_hide_target_after_cut = bpy.props.BoolProperty(
        name="Hide Target After Cut",
        default=True,
        description="Automatically hide the Target Mesh in the viewport after cutting",
    )
    bpy.types.Scene.appendage_joined_col_name = bpy.props.StringProperty(
        name="Joined Name",
        default="Joined_Collection",
        description="Name assigned to the merged collection mesh",
    )
    bpy.types.Scene.appendage_repair_target_obj = bpy.props.PointerProperty(
        name="Object to Repair",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Individual mesh object to repair non-manifold edges or Voxel Remesh",
    )
    bpy.types.Scene.appendage_fix_non_manifold = bpy.props.BoolProperty(
        name="Fix Non-Manifold Edges",
        default=True,
        description="Iteratively remove wire/multi-face non-manifold edges, weld doubles, and cap simple loops",
    )
    bpy.types.Scene.appendage_use_voxel_remesh = bpy.props.BoolProperty(
        name="Voxel Remesh (100% Watertight)",
        default=False,
        description="Apply a Voxel Remesh modifier to rebuild the selected mesh into a 100% watertight, zero-non-manifold volume",
    )
    bpy.types.Scene.appendage_voxel_size = bpy.props.FloatProperty(
        name="Voxel Size",
        default=0.1,
        min=0.001,
        soft_min=0.01,
        soft_max=5.0,
        precision=4,
        description="Voxel resolution used when Voxel Remesh is enabled (smaller values preserve finer details)",
    )
    bpy.types.Scene.appendage_export_include_hidden = bpy.props.BoolProperty(
        name="Include Hidden Objects",
        default=True,
        description="Export hidden mesh objects (such as hidden target meshes) alongside visible ones",
    )
    bpy.types.Scene.appendage_is_working = bpy.props.BoolProperty(
        name="Is Working",
        default=False,
    )
    bpy.types.Scene.appendage_status_msg = bpy.props.StringProperty(
        name="Status Message",
        default="",
    )

    # Mesh Tools Properties (Join, Scale & Boolean Cutter)
    bpy.types.Scene.bool_cutter_joined_name = bpy.props.StringProperty(
        name="Name",
        default="Joined_Item",
        description="Name assigned to the joined object at the scene root",
    )
    bpy.types.Scene.mesh_tools_scale_obj = bpy.props.PointerProperty(
        name="Item",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Mesh object to scale uniformly across X, Y, and Z",
    )
    bpy.types.Scene.mesh_tools_scale_factor = bpy.props.FloatProperty(
        name="Scale Factor",
        default=1.0,
        min=0.0001,
        soft_min=0.01,
        soft_max=100.0,
        precision=4,
        description="Multiplier applied equally to X, Y, and Z scale (e.g., 1.05 = +5% larger, 0.95 = 5% smaller)",
    )
    bpy.types.Scene.mesh_tools_apply_scale_transform = bpy.props.BoolProperty(
        name="Apply Scale to Mesh Data",
        default=True,
        description="Bake the new scale into the mesh vertices (resets object scale to 1.0, recommended for Boolean cuts and STL export)",
    )
    bpy.types.Scene.bool_cutter_main_obj = bpy.props.PointerProperty(
        name="Main Item",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Base mesh object to be cut",
    )
    bpy.types.Scene.bool_cutter_cut_obj = bpy.props.PointerProperty(
        name="Cut Item",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Mesh object subtracted from the Main Item",
    )
    bpy.types.Scene.bool_cutter_solver = bpy.props.EnumProperty(
        name="Solver",
        items=[
            ('EXACT', "Exact", "Best for clean, manifold meshes and complex intersections"),
            ('FAST', "Fast", "Faster solver; helpful if Exact leaves artifacts on non-manifold meshes"),
        ],
        default='EXACT',
        description="Solver algorithm used for the Boolean Difference operation",
    )
    bpy.types.Scene.bool_cutter_hide_cut_obj = bpy.props.BoolProperty(
        name="Hide Cut Item After Cut",
        default=True,
        description="Automatically hide the Cut Item after subtracting it from the Main Item",
    )

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    del bpy.types.Scene.appendage_split_obj
    del bpy.types.Scene.appendage_prep_col_name
    del bpy.types.Scene.appendage_make_parts_solid
    del bpy.types.Scene.appendage_target_name
    del bpy.types.Scene.appendage_target_col
    del bpy.types.Scene.appendage_include_subcollections
    del bpy.types.Scene.appendage_boolean_solver
    del bpy.types.Scene.appendage_delete_empty_meshes
    del bpy.types.Scene.appendage_hide_target_after_cut
    del bpy.types.Scene.appendage_joined_col_name
    del bpy.types.Scene.appendage_repair_target_obj
    del bpy.types.Scene.appendage_fix_non_manifold
    del bpy.types.Scene.appendage_use_voxel_remesh
    del bpy.types.Scene.appendage_voxel_size
    del bpy.types.Scene.appendage_export_include_hidden
    del bpy.types.Scene.appendage_is_working
    del bpy.types.Scene.appendage_status_msg

    del bpy.types.Scene.bool_cutter_joined_name
    del bpy.types.Scene.mesh_tools_scale_obj
    del bpy.types.Scene.mesh_tools_scale_factor
    del bpy.types.Scene.mesh_tools_apply_scale_transform
    del bpy.types.Scene.bool_cutter_main_obj
    del bpy.types.Scene.bool_cutter_cut_obj
    del bpy.types.Scene.bool_cutter_solver
    del bpy.types.Scene.bool_cutter_hide_cut_obj

if __name__ == "__main__":
    register()
