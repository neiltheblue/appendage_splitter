import bpy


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
    """Creates the Splitter Tools Panel (Join, Uniform Scale & Boolean Cutter) in the 3D Viewport N-Panel"""

    bl_label = "Splitter Tools"
    bl_idname = "VIEW3D_PT_mesh_tools"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Splitter Tools'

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

        # --- Quick View ---
        row_zoom = layout.row()
        row_zoom.scale_y = 1.15
        row_zoom.operator("object.appendage_zoom_selected", icon='VIEW_ZOOM')

        layout.separator()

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



        layout.separator()

        # --- SECTION 4: Plane Cut & Split ---
        box_plane = layout.box()
        box_plane.label(text="4. Plane Cut & Split", icon='MOD_SOLIDIFY')

        col_plane = box_plane.column(align=True)
        col_plane.prop(scene, "plane_cut_target_obj", text="Target Item")
        col_plane.prop(scene, "plane_cut_plane_obj", text="Cutter Plane")

        row_spawn = box_plane.row()
        row_spawn.scale_y = 1.2
        row_spawn.operator("object.splitter_spawn_cutter_plane", icon='MESH_PLANE')

        row_deform = box_plane.row(align=True)
        row_deform.scale_y = 1.2
        is_sculpting = (
            context.mode == 'SCULPT'
            and scene.plane_cut_plane_obj is not None
            and context.view_layer.objects.active == scene.plane_cut_plane_obj
        )
        is_editing = (
            context.mode == 'EDIT_MESH'
            and scene.plane_cut_plane_obj is not None
            and context.view_layer.objects.active == scene.plane_cut_plane_obj
        )
        row_deform.operator(
            "object.splitter_toggle_sculpt_plane",
            text="Done Sculpting" if is_sculpting else "Push / Sculpt Plane",
            icon='SCULPTMODE_HLT',
            depress=is_sculpting,
        )
        row_deform.operator(
            "object.splitter_toggle_edit_plane",
            text="Done Editing" if is_editing else "Edit / Fold Plane",
            icon='EDITMODE_HLT',
            depress=is_editing,
        )

        box_plane.prop(scene, "plane_cut_cap_holes", text="Cap Cut Faces (Solid)")
        box_plane.prop(scene, "plane_cut_delete_plane", text="Delete Cutter Plane After Cut")

        row_slice = box_plane.row()
        row_slice.scale_y = 1.3
        btn_slice_text = "Working..." if scene.appendage_is_working else "Slice & Split at Plane"
        row_slice.operator("object.splitter_slice_at_plane", text=btn_slice_text, icon='SCULPTMODE_HLT')

        layout.separator()

        # --- SECTION 5: Split Along Selected Loop ---
        box_loop = layout.box()
        box_loop.label(text="5. Split Along Selected Loop", icon='EDGESEL')
        box_loop.label(text="Select a closed edge loop in Edit Mode:", icon='INFO')
        box_loop.prop(scene, "plane_cut_cap_holes", text="Cap Cut Faces (Solid)")

        row_loop = box_loop.row()
        row_loop.scale_y = 1.3
        btn_loop_text = "Working..." if scene.appendage_is_working else "Split & Cap Selected Loop"
        row_loop.operator("object.splitter_split_selected_loop", text=btn_loop_text, icon='MOD_EDGESPLIT')

classes = (
    VIEW3D_PT_appendage_splitter,
    VIEW3D_PT_mesh_tools,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


# ui.py
