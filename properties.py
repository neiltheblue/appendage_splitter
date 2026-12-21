import bpy
from .utils import filter_mesh_objects



def register():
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



    # Plane Cut Properties
    bpy.types.Scene.plane_cut_target_obj = bpy.props.PointerProperty(
        name="Target Item",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Mesh object to slice along the cutter plane",
    )
    bpy.types.Scene.plane_cut_plane_obj = bpy.props.PointerProperty(
        name="Cutter Plane",
        type=bpy.types.Object,
        poll=filter_mesh_objects,
        description="Plane object defining the slice position and angle",
    )
    bpy.types.Scene.plane_cut_cap_holes = bpy.props.BoolProperty(
        name="Cap Cut Faces (Solid)",
        default=True,
        description="Automatically seal both sliced ends into closed watertight solids",
    )
    bpy.types.Scene.plane_cut_delete_plane = bpy.props.BoolProperty(
        name="Delete Cutter Plane After Cut",
        default=True,
        description="Remove the temporary cutter plane object after slicing",
    )

def unregister():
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

    del bpy.types.Scene.plane_cut_target_obj
    del bpy.types.Scene.plane_cut_plane_obj
    del bpy.types.Scene.plane_cut_cap_holes
    del bpy.types.Scene.plane_cut_delete_plane
