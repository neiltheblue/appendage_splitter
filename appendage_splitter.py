bl_info = {
    "name": "Collection Overlap Selector",
    "author": "AI Assistant",
    "version": (1, 15),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar (N) > Overlap Select",
    "description": "Scene cleanup, STL import, mesh splitting, target joining, Boolean overlap cutting, and collection merging",
    "category": "Object",
}

import bpy
import bmesh
from bpy_extras.io_utils import ImportHelper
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


def filter_mesh_objects(self, obj):
    """Filters object picker dropdowns to only show Mesh objects."""
    return obj.type == 'MESH'


def get_or_create_collection(col_name, context):
    """Gets an existing collection by name or creates and links it to the active scene."""
    clean_name = col_name.strip() or "main"
    col = bpy.data.collections.get(clean_name)
    if col is None:
        col = bpy.data.collections.new(clean_name)
        context.scene.collection.children.link(col)
    elif col.name not in context.scene.collection.children:
        is_linked = any(col.name in c.children for c in bpy.data.collections)
        if not is_linked:
            context.scene.collection.children.link(col)
    return col


def remove_collection_recursive(col):
    """Recursively removes a collection and its child collections."""
    for child in list(col.children):
        remove_collection_recursive(child)
    bpy.data.collections.remove(col)


def center_origins_and_frame_view(context, objects, fill_ratio=0.75):
    """Centers origin to geometry on given objects and frames them at fill_ratio of the 3D Viewport."""
    if not objects:
        return

    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    context.view_layer.objects.active = objects[0]

    bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='MEDIAN')

    for window in context.window_manager.windows:
        screen = window.screen
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                region = next((r for r in area.regions if r.type == 'WINDOW'), None)
                space = area.spaces.active
                if region and space and space.region_3d:
                    with context.temp_override(window=window, area=area, region=region):
                        bpy.ops.view3d.view_selected(use_all_regions=False)
                    if fill_ratio > 0:
                        space.region_3d.view_distance *= (1.0 / fill_ratio)
                return


def update_ui_status(context, message):
    """Updates the live status banner in the N-panel and redraws the 3D Viewport."""
    context.scene.overlap_status_message = message
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
    try:
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
    except Exception:
        pass


class OBJECT_OT_delete_scene(bpy.types.Operator):
    """Deletes all objects and empty collections from the current scene"""
    bl_idname = "object.delete_all_scene_items"
    bl_label = "Delete Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        obj_count = len(context.scene.objects)

        for obj in list(context.scene.objects):
            bpy.data.objects.remove(obj, do_unlink=True)

        def remove_empty_collections(parent_col):
            removed = 0
            for child in list(parent_col.children):
                removed += remove_empty_collections(child)
                if len(child.objects) == 0 and len(child.children) == 0:
                    bpy.data.collections.remove(child)
                    removed += 1
            return removed

        col_count = remove_empty_collections(context.scene.collection)

        context.scene.overlap_split_obj = None
        context.scene.overlap_target_col = None
        context.scene.overlap_target_obj = None
        context.scene.overlap_status_message = ""

        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

        self.report({'INFO'}, f"Deleted {obj_count} object(s) and {col_count} empty collection(s).")
        return {'FINISHED'}


class OBJECT_OT_load_stl_file(bpy.types.Operator, ImportHelper):
    """Import an STL file into the scene, center origins, and frame view"""
    bl_idname = "object.load_stl_into_scene"
    bl_label = "Load STL"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".stl"
    filter_glob: bpy.props.StringProperty(
        default="*.stl",
        options={'HIDDEN'},
        maxlen=255,
    )

    def execute(self, context):
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        before_objs = set(context.scene.objects)

        if hasattr(bpy.ops.wm, "stl_import"):
            bpy.ops.wm.stl_import(filepath=self.filepath)
        else:
            bpy.ops.import_mesh.stl(filepath=self.filepath)

        imported_objs = [
            obj for obj in context.scene.objects
            if obj not in before_objs and obj.type == 'MESH'
        ]

        if imported_objs:
            center_origins_and_frame_view(context, imported_objs, fill_ratio=0.75)
            if len(imported_objs) == 1:
                context.scene.overlap_split_obj = imported_objs[0]

        self.report({'INFO'}, f"Imported {len(imported_objs)} mesh object(s) from STL.")
        return {'FINISHED'}


class OBJECT_OT_zoom_to_selected(bpy.types.Operator):
    """Frames the currently selected objects at 75% of the active 3D Viewport"""
    bl_idname = "object.zoom_to_selected_75"
    bl_label = "Zoom to Selected (75%)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.selected_objects) > 0

    def execute(self, context):
        selected = list(context.selected_objects)
        if not selected:
            return {'CANCELLED'}

        for window in context.window_manager.windows:
            screen = window.screen
            for area in screen.areas:
                if area.type == 'VIEW_3D':
                    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
                    space = area.spaces.active
                    if region and space and space.region_3d:
                        with context.temp_override(window=window, area=area, region=region):
                            bpy.ops.view3d.view_selected(use_all_regions=False)
                        space.region_3d.view_distance *= (1.0 / 0.75)
                    self.report({'INFO'}, f"Framed {len(selected)} selected object(s) at 75%.")
                    return {'FINISHED'}

        self.report({'WARNING'}, "No active 3D Viewport found.")
        return {'CANCELLED'}


class OBJECT_OT_split_loose_parts(bpy.types.Operator):
    """Separates the chosen mesh into loose parts, moves them into a collection, centers origins, and frames the view"""
    bl_idname = "object.split_selected_loose_parts"
    bl_label = "Split into Loose Parts"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.scene.overlap_split_obj
        return obj is not None and obj.type == 'MESH' and not context.scene.overlap_is_working

    def execute(self, context):
        obj = context.scene.overlap_split_obj
        col_name = context.scene.overlap_split_col_name
        wm = context.window_manager

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        context.scene.overlap_is_working = True
        wm.progress_begin(0, 100)
        for window in wm.windows:
            window.cursor_set('WAIT')

        try:
            wm.progress_update(10)
            update_ui_status(context, "Step 1: Separating mesh into loose parts...")

            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.separate(type='LOOSE')
            bpy.ops.object.mode_set(mode='OBJECT')

            wm.progress_update(45)
            update_ui_status(context, "Step 1: Centering origins on split pieces...")

            split_objects = list(context.selected_objects)
            center_origins_and_frame_view(context, split_objects, fill_ratio=0.75)

            wm.progress_update(75)
            update_ui_status(context, "Step 1: Moving pieces into collection...")

            target_col = get_or_create_collection(col_name, context)

            total_split = max(len(split_objects), 1)
            for idx, part in enumerate(split_objects):
                for existing_col in list(part.users_collection):
                    existing_col.objects.unlink(part)
                target_col.objects.link(part)
                if idx % 20 == 0:
                    wm.progress_update(75 + int((idx / total_split) * 25))

            context.scene.overlap_target_col = target_col
            context.scene.overlap_split_obj = None

            wm.progress_update(100)
            self.report({'INFO'}, f"Split into {len(split_objects)} object(s) in collection '{target_col.name}'.")
            return {'FINISHED'}

        finally:
            wm.progress_end()
            context.scene.overlap_is_working = False
            update_ui_status(context, "")
            for window in wm.windows:
                window.cursor_set('DEFAULT')


class OBJECT_OT_join_and_cut_overlapping(bpy.types.Operator):
    """Joins selected meshes into Target, moves to top of Outliner, finds overlapping parts in collection, and cuts them"""
    bl_idname = "object.join_and_cut_overlapping"
    bl_label = "Join & Cut Overlapping"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        selected_meshes = [obj for obj in context.selected_objects if obj.type == 'MESH']
        return (
            not context.scene.overlap_is_working and
            len(selected_meshes) > 0 and
            context.scene.overlap_target_col is not None
        )

    def execute(self, context):
        col = context.scene.overlap_target_col
        target_name = context.scene.overlap_join_name.strip() or "Target_Mesh"
        include_sub = context.scene.overlap_include_subcollections
        solver = context.scene.overlap_boolean_solver
        hide_target = context.scene.overlap_hide_target_after_cut
        delete_empty = context.scene.overlap_delete_empty_meshes
        wm = context.window_manager

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        selected_meshes = [obj for obj in context.selected_objects if obj.type == 'MESH']
        if not selected_meshes:
            self.report({'WARNING'}, "No mesh objects selected for the target.")
            return {'CANCELLED'}

        context.scene.overlap_is_working = True
        wm.progress_begin(0, 100)
        for window in wm.windows:
            window.cursor_set('WAIT')

        try:
            # 1. Join selected meshes into Target
            wm.progress_update(5)
            update_ui_status(context, "Step 2: Joining target mesh...")

            active_obj = context.view_layer.objects.active
            if active_obj not in selected_meshes:
                active_obj = selected_meshes[0]

            bpy.ops.object.select_all(action='DESELECT')
            for obj in selected_meshes:
                obj.select_set(True)
            context.view_layer.objects.active = active_obj

            if len(selected_meshes) > 1:
                bpy.ops.object.join()

            target = context.view_layer.objects.active
            target.name = target_name
            if target.data:
                target.data.name = target_name

            # Move joined target to top of Outliner tree (Scene Collection)
            for existing_col in list(target.users_collection):
                existing_col.objects.unlink(target)
            if target.name not in context.scene.collection.objects:
                context.scene.collection.objects.link(target)

            context.scene.overlap_target_obj = target

            # 2. Detect overlapping objects inside collection
            wm.progress_update(20)
            update_ui_status(context, "Step 2: Finding overlapping parts...")

            depsgraph = context.evaluated_depsgraph_get()
            target_bvh = get_world_bvh(target, depsgraph)

            objects_to_check = [
                obj for obj in (col.all_objects if include_sub else col.objects)
                if obj.type == 'MESH' and obj != target and not obj.hide_viewport
            ]
            overlapping_objs = []
            total_check = max(len(objects_to_check), 1)

            for idx, obj in enumerate(objects_to_check):
                obj_bvh = get_world_bvh(obj, depsgraph)
                if check_mesh_overlap(obj, obj_bvh, target, target_bvh):
                    overlapping_objs.append(obj)
                if idx % 10 == 0:
                    wm.progress_update(20 + int((idx / total_check) * 30))

            if not overlapping_objs:
                wm.progress_update(100)
                if hide_target:
                    target.hide_set(True)
                self.report({'INFO'}, f"Joined '{target.name}'. No overlapping objects found in '{col.name}'.")
                return {'FINISHED'}

            # 3. Apply Difference Boolean cut to each overlapping object
            wm.progress_update(50)
            cut_count = 0
            deleted_count = 0
            surviving_objs = []
            total_overlap = len(overlapping_objs)

            for idx, obj in enumerate(overlapping_objs, start=1):
                wm.progress_update(50 + int(((idx - 1) / total_overlap) * 50))
                update_ui_status(context, f"Step 2: Cutting part {idx} of {total_overlap}...")

                if obj.data.users > 1:
                    obj.data = obj.data.copy()

                bpy.ops.object.select_all(action='DESELECT')
                obj.select_set(True)
                context.view_layer.objects.active = obj

                mod = obj.modifiers.new(name="Overlap_Cut", type='BOOLEAN')
                mod.operation = 'DIFFERENCE'
                mod.object = target
                mod.solver = solver

                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                    cut_count += 1

                    if delete_empty and len(obj.data.vertices) == 0:
                        mesh_data = obj.data
                        bpy.data.objects.remove(obj, do_unlink=True)
                        if mesh_data and mesh_data.users == 0:
                            bpy.data.meshes.remove(mesh_data)
                        deleted_count += 1
                    else:
                        surviving_objs.append(obj)

                except RuntimeError as e:
                    obj.modifiers.remove(mod)
                    surviving_objs.append(obj)
                    self.report({'WARNING'}, f"Skipped '{obj.name}': {e}")

            bpy.ops.object.select_all(action='DESELECT')
            for obj in surviving_objs:
                obj.select_set(True)

            if surviving_objs:
                context.view_layer.objects.active = surviving_objs[0]

            if hide_target:
                target.hide_set(True)

            wm.progress_update(100)

            msg = f"Joined '{target.name}' & cut {cut_count} object(s)"
            if deleted_count > 0:
                msg += f" ({deleted_count} empty mesh(es) deleted)"
            self.report({'INFO'}, msg + ".")
            return {'FINISHED'}

        finally:
            wm.progress_end()
            context.scene.overlap_is_working = False
            update_ui_status(context, "")
            for window in wm.windows:
                window.cursor_set('DEFAULT')


class OBJECT_OT_join_collection_to_top(bpy.types.Operator):
    """Joins all mesh objects in the collection into one object at the top of the tree and deletes the empty collection"""
    bl_idname = "object.join_collection_to_single_object"
    bl_label = "Join Collection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (
            not context.scene.overlap_is_working and
            context.scene.overlap_target_col is not None
        )

    def execute(self, context):
        col = context.scene.overlap_target_col
        include_sub = context.scene.overlap_include_subcollections
        joined_name = context.scene.overlap_collection_join_name.strip() or "Joined_Collection"
        wm = context.window_manager

        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        source_objects = list(col.all_objects if include_sub else col.objects)
        mesh_objects = [obj for obj in source_objects if obj.type == 'MESH']

        if not mesh_objects:
            self.report({'WARNING'}, f"No mesh objects found in collection '{col.name}'.")
            return {'CANCELLED'}

        context.scene.overlap_is_working = True
        wm.progress_begin(0, 100)
        for window in wm.windows:
            window.cursor_set('WAIT')

        try:
            wm.progress_update(25)
            update_ui_status(context, f"Step 3: Joining {len(mesh_objects)} object(s) in '{col.name}'...")

            bpy.ops.object.select_all(action='DESELECT')
            for obj in mesh_objects:
                if obj.hide_viewport:
                    obj.hide_viewport = False
                if obj.hide_get():
                    obj.hide_set(False)
                obj.select_set(True)

            context.view_layer.objects.active = mesh_objects[0]

            if len(mesh_objects) > 1:
                bpy.ops.object.join()

            wm.progress_update(65)
            update_ui_status(context, "Step 3: Moving joined mesh to top of Outliner...")

            joined_obj = context.view_layer.objects.active
            joined_obj.name = joined_name
            if joined_obj.data:
                joined_obj.data.name = joined_name

            # Unlink from all collections and link directly to top-level Scene Collection
            for existing_col in list(joined_obj.users_collection):
                existing_col.objects.unlink(joined_obj)
            if joined_obj.name not in context.scene.collection.objects:
                context.scene.collection.objects.link(joined_obj)

            # Delete the collection if it is now empty
            wm.progress_update(85)
            update_ui_status(context, "Step 3: Cleaning up empty collection...")

            col_deleted = False
            old_col_name = col.name
            remaining_objs = col.all_objects if include_sub else col.objects
            if len(remaining_objs) == 0:
                context.scene.overlap_target_col = None
                if include_sub:
                    remove_collection_recursive(col)
                elif len(col.children) == 0:
                    bpy.data.collections.remove(col)
                col_deleted = True

            bpy.ops.object.select_all(action='DESELECT')
            joined_obj.select_set(True)
            context.view_layer.objects.active = joined_obj

            wm.progress_update(100)
            status_msg = f"Joined {len(mesh_objects)} object(s) into '{joined_obj.name}' at top of tree"
            if col_deleted:
                status_msg += f" and deleted empty collection '{old_col_name}'"
            self.report({'INFO'}, status_msg + ".")
            return {'FINISHED'}

        finally:
            wm.progress_end()
            context.scene.overlap_is_working = False
            update_ui_status(context, "")
            for window in wm.windows:
                window.cursor_set('DEFAULT')


class VIEW3D_PT_overlap_selector(bpy.types.Panel):
    """Creates a Panel in the 3D Viewport N-Panel"""
    bl_label = "Collection Overlap Selector"
    bl_idname = "VIEW3D_PT_overlap_selector"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Overlap Select'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        if scene.overlap_is_working:
            status_box = layout.box()
            status_box.alert = True
            status_box.label(text=scene.overlap_status_message or "Working...", icon='TIME')
            layout.separator()

        # --- SECTION 0: Scene Setup ---
        box_cleanup = layout.box()
        box_cleanup.label(text="0. Scene Setup", icon='SCENE_DATA')
        row_clean = box_cleanup.row(align=True)
        row_clean.scale_y = 1.2
        row_clean.operator("object.delete_all_scene_items", icon='TRASH')
        row_clean.operator("object.load_stl_into_scene", icon='IMPORT')

        row_zoom = box_cleanup.row()
        row_zoom.scale_y = 1.15
        row_zoom.operator("object.zoom_to_selected_75", icon='VIEWZOOM')

        layout.separator()

        # --- SECTION 1: Split Object ---
        box_split = layout.box()
        box_split.label(text="1. Prepare Mesh", icon='MOD_EXPLODE')
        col_split = box_split.column(align=True)
        col_split.prop(scene, "overlap_split_obj", text="Object")
        col_split.prop(scene, "overlap_split_col_name", text="Collection")

        row_split = box_split.row()
        row_split.scale_y = 1.2
        btn_split_text = "Working..." if scene.overlap_is_working else "Split into Loose Parts"
        row_split.operator("object.split_selected_loose_parts", text=btn_split_text, icon='UNLINKED')

        layout.separator()

        # --- SECTION 2: Join Target & Cut Overlapping ---
        box_action = layout.box()
        box_action.label(text="2. Join Target & Cut", icon='MOD_BOOLEAN')

        col_settings = box_action.column(align=True)
        col_settings.prop(scene, "overlap_join_name", text="Target Name")
        col_settings.prop(scene, "overlap_target_col", text="Collection")
        col_settings.prop(scene, "overlap_boolean_solver", text="Solver")

        box_action.prop(scene, "overlap_include_subcollections", text="Include Sub-Collections")
        box_action.prop(scene, "overlap_hide_target_after_cut", text="Hide Target After Cut")
        box_action.prop(scene, "overlap_delete_empty_meshes", text="Delete Empty Meshes")

        row_action = box_action.row()
        row_action.scale_y = 1.35
        btn_text = "Working..." if scene.overlap_is_working else "Join & Cut Overlapping"
        row_action.operator("object.join_and_cut_overlapping", text=btn_text, icon='SELECT_SUBTRACT')

        layout.separator()

        # --- SECTION 3: Join Collection ---
        box_merge = layout.box()
        box_merge.label(text="3. Join Collection", icon='OUTLINER_OB_GROUP_INSTANCE')

        col_merge = box_merge.column(align=True)
        col_merge.prop(scene, "overlap_target_col", text="Collection")
        col_merge.prop(scene, "overlap_collection_join_name", text="Joined Name")

        row_merge = box_merge.row()
        row_merge.scale_y = 1.3
        btn_merge_text = "Working..." if scene.overlap_is_working else "Join Collection"
        row_merge.operator("object.join_collection_to_single_object", text=btn_merge_text, icon='AUTOMERGE_ON')


classes = (
    OBJECT_OT_delete_scene,
    OBJECT_OT_load_stl_file,
    OBJECT_OT_zoom_to_selected,
    OBJECT_OT_split_loose_parts,
    OBJECT_OT_join_and_cut_overlapping,
    OBJECT_OT_join_collection_to_top,
    VIEW3D_PT_overlap_selector,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.overlap_is_working = bpy.props.BoolProperty(
        name="Is Working",
        default=False,
        options={'SKIP_SAVE'},
        description="Internal flag indicating an operation is currently running"
    )
    bpy.types.Scene.overlap_status_message = bpy.props.StringProperty(
        name="Status Message",
        default="",
        options={'SKIP_SAVE'},
        description="Current operation status displayed in the UI panel"
    )
    bpy.types.Scene.overlap_split_obj = bpy.props.PointerProperty(
        name="Object to Split",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Mesh object to separate into loose parts"
    )
    bpy.types.Scene.overlap_split_col_name = bpy.props.StringProperty(
        name="Destination Collection",
        default="main",
        description="Name of the collection where separated parts will be placed"
    )
    bpy.types.Scene.overlap_join_name = bpy.props.StringProperty(
        name="Target Name",
        default="Target_Mesh",
        description="Name assigned to the joined target object"
    )
    bpy.types.Scene.overlap_target_col = bpy.props.PointerProperty(
        name="Collection",
        type=bpy.types.Collection,
        description="Collection to search inside"
    )
    bpy.types.Scene.overlap_target_obj = bpy.props.PointerProperty(
        name="Target Object",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Joined target mesh used for Boolean cuts"
    )
    bpy.types.Scene.overlap_include_subcollections = bpy.props.BoolProperty(
        name="Include Sub-Collections",
        default=True,
        description="Also check objects inside nested child collections"
    )
    bpy.types.Scene.overlap_boolean_solver = bpy.props.EnumProperty(
        name="Boolean Solver",
        items=[
            ('EXACT', "Exact", "Best for clean, manifold meshes and complex intersections"),
            ('FAST', "Fast", "Faster solver; helpful if Exact leaves artifacts on non-manifold meshes"),
        ],
        default='EXACT',
        description="Solver algorithm used for the Difference Boolean cut"
    )
    bpy.types.Scene.overlap_hide_target_after_cut = bpy.props.BoolProperty(
        name="Hide Target After Cut",
        default=True,
        description="Automatically hide the Target Mesh in the viewport after applying the cut"
    )
    bpy.types.Scene.overlap_delete_empty_meshes = bpy.props.BoolProperty(
        name="Delete Empty Meshes",
        default=True,
        description="Automatically delete objects that end up with zero vertices after a Boolean cut"
    )
    bpy.types.Scene.overlap_collection_join_name = bpy.props.StringProperty(
        name="Joined Collection Name",
        default="Joined_Collection",
        description="Name assigned to the single object created when joining the collection"
    )


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    del bpy.types.Scene.overlap_is_working
    del bpy.types.Scene.overlap_status_message
    del bpy.types.Scene.overlap_split_obj
    del bpy.types.Scene.overlap_split_col_name
    del bpy.types.Scene.overlap_join_name
    del bpy.types.Scene.overlap_target_col
    del bpy.types.Scene.overlap_target_obj
    del bpy.types.Scene.overlap_include_subcollections
    del bpy.types.Scene.overlap_boolean_solver
    del bpy.types.Scene.overlap_hide_target_after_cut
    del bpy.types.Scene.overlap_delete_empty_meshes
    del bpy.types.Scene.overlap_collection_join_name


if __name__ == "__main__":
    register()
