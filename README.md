# Appendage Splitter

A modular Blender 4.2+ extension for separating STL assemblies, sealing open shells, cutting intersecting volumes, fixing mesh defects, and exporting binary STLs.

## Overview

This add-on adds two sidebar tabs to the 3D Viewport (`N` key):

* **Appendage Splitter:** Guides you from workspace cleanup and STL import through part separation, Boolean intersection cuts, mesh repair, and batch export.
* **Mesh Tools:** Offers quick object actions to merge selected parts to the scene root, apply uniform scaling, and run Boolean Difference cuts.

## Project Files

* `__init__.py`: Handles extension registration and submodule reloading.
* `blender_manifest.toml`: Defines extension metadata, Blender 4.2+ compatibility, and file access permissions.
* `properties.py`: Registers scene properties for both sidebar panels.
* `operators.py`: Implements all scene, geometry, Boolean, and export operators.
* `geometry.py`: Provides BVH overlap checks, shell capping, mesh cleanup, voxel remeshing, and binary STL writing.
* `ui.py`: Draws the two 3D Viewport sidebar panels.
* `utils.py`: Manages collections, viewport framing, progress updates, and safe filenames.
* `build_addon.sh`: Packages the extension into a zip archive and updates Blender's local extension repository.

## Main Capabilities

1. **Workspace & Import:** Clear existing scene data, load STL files with centered origins, and frame selections to 75% of the viewport.
2. **Part Separation:** Split combined meshes into loose objects, cap boundary loops into closed solids, and organize them into a collection.
3. **Boolean Carving:** Join target pieces, detect overlapping or enclosed objects via BVH trees, subtract the target volume, and optionally hide the cutter or remove empty results.
4. **Collection Merge:** Combine remaining objects in a collection into a single root mesh and remove the empty collection.
5. **Mesh Repair:** Clean up wire or multi-face non-manifold edges, weld close vertices, or run a voxel remesh for watertight output.
6. **Batch STL Export:** Save each scene mesh (including hidden ones if enabled) to its own binary `.stl` file.

## Installation (Blender 4.2+)

1. Package the add-on with `./build_addon.sh` (or download `appendage_splitter.zip` from Releases).
2. In Blender, open **Edit > Preferences > Get Extensions**.
3. Open the top-right menu (`⌄`), choose **Install from Disk...**, and select `appendage_splitter.zip`.
4. Confirm **Appendage Splitter** is enabled in your add-ons list.

## Basic Usage

1. Press `N` in the 3D Viewport and open the **Appendage Splitter** tab.
2. Clear the scene and import your STL model under **Scene Setup**.
3. Run **Split into Loose Parts** with hole capping enabled to create solid individual pieces.
4. Select the parts you want to separate, name the target, and run **Join & Cut Overlapping**.
5. Merge the remaining body pieces with **Join Collection**, repair any problem meshes if needed, and export all parts using **Export All Objects as STL**.
