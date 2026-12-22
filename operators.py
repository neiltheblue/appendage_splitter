from mathutils import Vector
import os
import bpy
import bmesh

from .utils import (
    frame_viewport_75,
    get_or_create_collection,
    move_object_to_collection,
    move_object_to_scene_root,
    remove_empty_collections,
    sanitize_filename,
    update_ui_progress,
)
from .geometry import (
    apply_voxel_remesh,
    check_mesh_overlap,
    count_non_manifold_edges_in_mesh,
    get_world_bvh,
    repair_bmesh_safe,
    solidify_open_shell_mesh,
    write_binary_stl,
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



class OBJECT_OT_spawn_cutter_plane(bpy.types.Operator):
    """Spawns a movable, rotatable cutter plane sized to the target mesh"""
    bl_idname = "object.splitter_spawn_cutter_plane"
    bl_label = "Spawn Cutter Plane"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        target = scene.plane_cut_target_obj
        if target is None:
            selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
            if selected_meshes:
                target = selected_meshes[0]
                scene.plane_cut_target_obj = target

        if target is not None:
            bbox_corners = [target.matrix_world @ Vector(corner) for corner in target.bound_box]
            center = sum(bbox_corners, Vector((0.0, 0.0, 0.0))) / 8.0
            max_dim = max(target.dimensions.x, target.dimensions.y, target.dimensions.z)
            plane_size = max(max_dim * 1.4, 1.0)
        else:
            center = scene.cursor.location.copy()
            plane_size = 10.0

        # Remove old cutter plane if re-spawning
        old_plane = scene.plane_cut_plane_obj
        if old_plane is not None and old_plane.name in bpy.data.objects:
            old_mesh = old_plane.data
            bpy.data.objects.remove(old_plane, do_unlink=True)
            if old_mesh and old_mesh.users == 0:
                bpy.data.meshes.remove(old_mesh)

        bpy.ops.mesh.primitive_plane_add(size=plane_size, location=center)
        plane_obj = context.view_layer.objects.active
        plane_obj.name = "Splitter_Cutter_Plane"

        # Subdivide plane directly via BMesh so bends and folds curve smoothly
        bm_plane = bmesh.new()
        bm_plane.from_mesh(plane_obj.data)
        bmesh.ops.subdivide_edges(
            bm_plane,
            edges=bm_plane.edges[:],
            cuts=32,
            use_grid_fill=True,
        )
        bm_plane.to_mesh(plane_obj.data)
        plane_obj.data.update()
        bm_plane.free()

        plane_obj.display_type = 'SOLID'
        plane_obj.show_wire = True
        plane_obj.color = (1.0, 0.25, 0.65, 0.55)

        mat_name = "Splitter_Cutter_Pink_Mat"
        mat = bpy.data.materials.get(mat_name)
        if mat is None:
            mat = bpy.data.materials.new(name=mat_name)
        mat.diffuse_color = (1.0, 0.25, 0.65, 0.55)
        mat.use_nodes = True
        if mat.node_tree:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (1.0, 0.25, 0.65, 1.0)
                if "Alpha" in bsdf.inputs:
                    bsdf.inputs["Alpha"].default_value = 0.55
        if hasattr(mat, "blend_method"):
            mat.blend_method = 'BLEND'
        plane_obj.data.materials.clear()
        plane_obj.data.materials.append(mat)
        move_object_to_scene_root(plane_obj)

        scene.plane_cut_plane_obj = plane_obj
        self.report({'INFO'}, "Spawned Cutter Plane. Use G (Move) and R (Rotate) to position it.")
        return {'FINISHED'}


class OBJECT_OT_slice_at_plane(bpy.types.Operator):
    """Slices the Target Item strictly within the boundary of the Cutter Plane, caps holes, and separates loose parts"""
    bl_idname = "object.splitter_slice_at_plane"
    bl_label = "Slice & Split at Plane"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        scene = context.scene
        t = scene.plane_cut_target_obj
        p = scene.plane_cut_plane_obj
        return (
            t is not None
            and p is not None
            and t != p
            and t.type == 'MESH'
            and p.type == 'MESH'
            and not scene.appendage_is_working
        )

    def _cleanup_cutter_plane(self, scene, plane):
        """Removes the cutter plane object, its mesh datablock, and unused pink cutter material."""
        if plane is not None and plane.name in bpy.data.objects:
            plane_mesh = plane.data
            bpy.data.objects.remove(plane, do_unlink=True)
            if plane_mesh and plane_mesh.users == 0:
                bpy.data.meshes.remove(plane_mesh)
        mat = bpy.data.materials.get("Splitter_Cutter_Pink_Mat")
        if mat and mat.users == 0:
            bpy.data.materials.remove(mat)
        scene.plane_cut_plane_obj = None

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        target = scene.plane_cut_target_obj
        plane = scene.plane_cut_plane_obj
        cap_holes = scene.plane_cut_cap_holes
        delete_plane = scene.plane_cut_delete_plane

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        slab_mesh = None
        slab_obj = None

        try:
            update_ui_progress(context, wm, f"Preparing cutter slab for '{target.name}'...", 0.15)

            max_dim = max(target.dimensions.x, target.dimensions.y, target.dimensions.z)
            kerf_thickness = max(max_dim * 0.0005, 1e-4)

            depsgraph = context.evaluated_depsgraph_get()
            eval_plane = plane.evaluated_get(depsgraph)
            slab_mesh = bpy.data.meshes.new_from_object(eval_plane)
            slab_obj = bpy.data.objects.new("Splitter_Temp_Cutter_Slab", slab_mesh)
            slab_obj.matrix_world = plane.matrix_world.copy()
            scene.collection.objects.link(slab_obj)

            solid_mod = slab_obj.modifiers.new(name="Cutter_Kerf", type='SOLIDIFY')
            solid_mod.thickness = kerf_thickness
            solid_mod.offset = 0.0

            bpy.ops.object.select_all(action='DESELECT')
            slab_obj.select_set(True)
            context.view_layer.objects.active = slab_obj
            bpy.ops.object.modifier_apply(modifier=solid_mod.name)

            if target.hide_viewport:
                target.hide_viewport = False
            if target.hide_get():
                target.hide_set(False)
            if target.data.users > 1:
                target.data = target.data.copy()

            update_ui_progress(context, wm, f"Slicing '{target.name}' along cutter plane...", 0.40)

            bpy.ops.object.select_all(action='DESELECT')
            target.select_set(True)
            context.view_layer.objects.active = target

            bool_mod = target.modifiers.new(name="Plane_Bounded_Cut", type='BOOLEAN')
            bool_mod.operation = 'DIFFERENCE'
            bool_mod.object = slab_obj
            bool_mod.solver = 'EXACT'

            try:
                bpy.ops.object.modifier_apply(modifier=bool_mod.name)
            except RuntimeError:
                target.modifiers.remove(bool_mod)
                bool_mod = target.modifiers.new(name="Plane_Bounded_Cut_Fast", type='BOOLEAN')
                bool_mod.operation = 'DIFFERENCE'
                bool_mod.object = slab_obj
                bool_mod.solver = 'FAST'
                bpy.ops.object.modifier_apply(modifier=bool_mod.name)

            # Remove temporary solidified slab immediately
            if slab_obj.name in bpy.data.objects:
                bpy.data.objects.remove(slab_obj, do_unlink=True)
            if slab_mesh and slab_mesh.users == 0:
                bpy.data.meshes.remove(slab_mesh)
            slab_obj = None
            slab_mesh = None

            update_ui_progress(context, wm, "Separating sliced parts...", 0.65)

            base_name = target.name
            bpy.ops.object.select_all(action='DESELECT')
            target.select_set(True)
            context.view_layer.objects.active = target

            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.separate(type='LOOSE')
            bpy.ops.object.mode_set(mode='OBJECT')

            split_parts = [o for o in context.selected_objects if o.type == 'MESH']

            if len(split_parts) < 2:
                if delete_plane:
                    self._cleanup_cutter_plane(scene, plane)
                self.report(
                    {'WARNING'},
                    "Cut did not separate the mesh into two pieces. Ensure the pink plane completely covers the cross-section you want to sever.",
                )
                return {'CANCELLED'}

            total_parts = len(split_parts)
            for idx, part in enumerate(split_parts):
                frac = 0.70 + 0.22 * (idx / max(1, total_parts))
                update_ui_progress(context, wm, f"Capping & finalizing part {idx + 1}/{total_parts}...", frac)
                if part.data.users > 1:
                    part.data = part.data.copy()
                if cap_holes:
                    solidify_open_shell_mesh(part.data)
                suffix = "PartA" if idx == 0 else ("PartB" if idx == 1 else f"Part{idx + 1}")
                part.name = f"{base_name}_{suffix}"
                if part.data:
                    part.data.name = part.name

            update_ui_progress(context, wm, "Centering origins...", 0.95)
            bpy.ops.object.select_all(action='DESELECT')
            for part in split_parts:
                part.select_set(True)
            context.view_layer.objects.active = split_parts[0]
            bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='MEDIAN')

            scene.plane_cut_target_obj = None

            if delete_plane:
                self._cleanup_cutter_plane(scene, plane)

            self.report({'INFO'}, f"Sliced within cutter bounds into {len(split_parts)} part(s).")
            return {'FINISHED'}

        except Exception as e:
            self.report({'ERROR'}, f"Plane slice failed: {e}")
            return {'CANCELLED'}
        finally:
            if slab_obj is not None and slab_obj.name in bpy.data.objects:
                bpy.data.objects.remove(slab_obj, do_unlink=True)
            if slab_mesh is not None and slab_mesh.users == 0:
                bpy.data.meshes.remove(slab_mesh)
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

class OBJECT_OT_toggle_sculpt_cutter_plane(bpy.types.Operator):
    """Switches directly into Sculpt Mode (Grab brush) on the Cutter Plane so you can push and pull it into shape"""
    bl_idname = "object.splitter_toggle_sculpt_plane"
    bl_label = "Push / Sculpt Plane"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        p = context.scene.plane_cut_plane_obj
        return p is not None and p.name in bpy.data.objects and p.type == 'MESH'

    def execute(self, context):
        plane = context.scene.plane_cut_plane_obj

        if context.mode == 'SCULPT' and context.view_layer.objects.active == plane:
            bpy.ops.object.mode_set(mode='OBJECT')
            self.report({'INFO'}, "Returned to Object Mode. Ready to slice!")
            return {'FINISHED'}

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        if plane.hide_viewport:
            plane.hide_viewport = False
        if plane.hide_get():
            plane.hide_set(False)

        bpy.ops.object.select_all(action='DESELECT')
        plane.select_set(True)
        context.view_layer.objects.active = plane

        bpy.ops.object.mode_set(mode='SCULPT')
        try:
            bpy.ops.wm.tool_set_by_id(name="builtin_brush.Grab")
        except Exception:
            pass

        self.report({'INFO'}, "Sculpt Mode active: drag to push/pull plane (F = brush size). Click button again or Slice when done.")
        return {'FINISHED'}

class OBJECT_OT_toggle_edit_cutter_plane(bpy.types.Operator):
    """Switches directly into Edit Mode with Proportional Editing enabled on the Cutter Plane"""
    bl_idname = "object.splitter_toggle_edit_plane"
    bl_label = "Edit / Fold Plane"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        p = context.scene.plane_cut_plane_obj
        return p is not None and p.name in bpy.data.objects and p.type == 'MESH'

    def execute(self, context):
        plane = context.scene.plane_cut_plane_obj

        if context.mode == 'EDIT_MESH' and context.view_layer.objects.active == plane:
            bpy.ops.object.mode_set(mode='OBJECT')
            self.report({'INFO'}, "Returned to Object Mode. Ready to slice!")
            return {'FINISHED'}

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        if plane.hide_viewport:
            plane.hide_viewport = False
        if plane.hide_get():
            plane.hide_set(False)

        bpy.ops.object.select_all(action='DESELECT')
        plane.select_set(True)
        context.view_layer.objects.active = plane

        bpy.ops.object.mode_set(mode='EDIT')
        context.scene.tool_settings.use_proportional_edit = True
        bpy.ops.mesh.select_mode(type='VERT')
        bpy.ops.mesh.select_all(action='DESELECT')

        self.report({'INFO'}, "Edit Mode + Proportional Editing active: select a point/edge and press G (scroll wheel = radius).")
        return {'FINISHED'}

class OBJECT_OT_split_along_selected_loop(bpy.types.Operator):
    """Splits the active Edit Mode mesh along the selected edge loop, separates both halves, and caps open holes"""
    bl_idname = "object.splitter_split_selected_loop"
    bl_label = "Split & Cap Selected Loop"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.view_layer.objects.active
        return (
            context.mode == 'EDIT_MESH'
            and obj is not None
            and obj.type == 'MESH'
            and not context.scene.appendage_is_working
        )

    def execute(self, context):
        scene = context.scene
        wm = context.window_manager
        obj = context.view_layer.objects.active
        cap_holes = scene.plane_cut_cap_holes

        bm = bmesh.from_edit_mesh(obj.data)
        selected_edges = [e for e in bm.edges if e.select]

        if len(selected_edges) < 3:
            self.report({'WARNING'}, "Select a closed loop of at least 3 edges in Edit Mode first.")
            return {'CANCELLED'}

        scene.appendage_is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Splitting mesh along selected edge loop...", 0.25)
            bmesh.ops.split_edges(bm, edges=selected_edges)
            bmesh.update_edit_mesh(obj.data)

            update_ui_progress(context, wm, "Separating disconnected parts...", 0.50)
            base_name = obj.name
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.separate(type='LOOSE')
            bpy.ops.object.mode_set(mode='OBJECT')

            split_parts = [o for o in context.selected_objects if o.type == 'MESH']

            if len(split_parts) < 2:
                self.report(
                    {'WARNING'},
                    "Edge selection did not form a complete closed ring around the mesh. Ensure the loop connects all the way around.",
                )
                return {'CANCELLED'}

            total_parts = len(split_parts)
            for idx, part in enumerate(split_parts):
                frac = 0.55 + 0.35 * (idx / max(1, total_parts))
                update_ui_progress(context, wm, f"Capping & finalizing part {idx + 1}/{total_parts}...", frac)
                if part.data.users > 1:
                    part.data = part.data.copy()
                if cap_holes:
                    solidify_open_shell_mesh(part.data)
                suffix = "LoopPartA" if idx == 0 else ("LoopPartB" if idx == 1 else f"LoopPart{idx + 1}")
                part.name = f"{base_name}_{suffix}"
                if part.data:
                    part.data.name = part.name

            update_ui_progress(context, wm, "Centering origins...", 0.95)
            bpy.ops.object.select_all(action='DESELECT')
            for part in split_parts:
                part.select_set(True)
            context.view_layer.objects.active = split_parts[0]
            bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='MEDIAN')

            self.report({'INFO'}, f"Split along selected loop into {len(split_parts)} solid part(s).")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            scene.appendage_is_working = False
            scene.appendage_status_msg = ""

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
    OBJECT_OT_spawn_cutter_plane,
    OBJECT_OT_toggle_sculpt_cutter_plane,
    OBJECT_OT_toggle_edit_cutter_plane,
    OBJECT_OT_slice_at_plane,
    OBJECT_OT_split_along_selected_loop,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


# operators.py
