# Appendage Splitter (Blender Add-on)

**Appendage Splitter** is a Blender Python (`bpy`) add-on designed for 3D printing and kitbashing workflows. It streamlines importing STL models, separating loose mesh parts, isolating appendages, carving out overlapping geometry via Boolean difference cuts, repairing non-manifold edges, and batch-exporting every final object as an individual Binary STL file.

---

## Features

Adds a dedicated **Appendage Splitter** tab to the 3D Viewport sidebar (`N` key) organized into five sequential stages:

### 0. Scene Setup
* **Delete Scene:** Clears all objects, empty collections, and orphaned data blocks (with confirmation prompt) to start with a clean scene.
* **Load STL:** Opens a file browser to import `.stl` models, automatically centers each imported mesh's origin (`Origin to Geometry`), and frames the model to fill ~75% of the active 3D Viewport.
* **Zoom to Selected (75%):** Frames currently selected objects so they occupy ~75% of the viewport window.

### 1. Prepare Mesh
* **Split into Loose Parts:** Separates a selected mesh into individual objects by disconnected geometry, centers each piece's origin to its geometry, moves all parts into a target collection (defaulting to `main`), and frames the viewport at 75% with live progress feedback.

### 2. Join Target & Cut
* **Join & Cut Overlapping:** Combines target preparation, overlap detection, and Boolean carving into a single step with both a live panel status banner and a Blender cursor progress bar:
  * Joins your selected target pieces into a single named mesh (defaulting to `Target_Mesh`) and moves it to the top of the Outliner (`Scene Collection`).
  * Detects all overlapping parts in the chosen collection using world-space `BVHTree` intersection checks and raycast full-containment checks.
  * Automatically converts linked/multi-user mesh data to single-user before applying `DIFFERENCE` Boolean modifiers (`Exact` or `Fast` solver).
  * Optionally deletes zero-vertex leftover meshes (`Delete Empty Meshes`) and hides the target mesh (`Hide Target After Cut`) once finished.

### 3. Join Collection
* **Join Collection:** Merges all remaining mesh parts in the selected collection into a single named object (defaulting to `Joined_Collection`), moves it to the top of the Outliner (`Scene Collection`), and deletes the empty collection.

### 4. Export Scene STLs
* **Export All Objects as STL:** Selects each mesh object in the scene individually and writes `<Object_Name>.stl` using a self-contained Binary STL writer (no external STL add-on dependencies).
* **Include Hidden Objects:** Exports hidden meshes (such as target meshes hidden after Step 2) alongside visible meshes while restoring their original visibility states afterward.
* **Fix Non-Manifold Edges:** Optional iterative `bmesh` cleanup pass that welds microscopic duplicate vertices, dissolves degenerate geometry, removes wire and multi-face (`>2`) non-manifold edges, caps simple isolated boundary loops, recalculates outward normals, and logs before/after non-manifold edge counts.

---

## Requirements

* **Blender 3.0+** (compatible with Blender 3.x and Blender 4.x / 5.x)
* No third-party Python dependencies required.

---

## Installation & Auto-Load Setup

1. Download `appendage_splitter.py` from this repository.
2. Open Blender and navigate to **Edit > Preferences > Add-ons**.
3. Install the script:
   * **Blender 4.2 and newer:** Click the **down-arrow (`⌄`)** in the top-right corner of the Add-ons panel and select **Install from Disk...**
   * **Blender 4.1 and older:** Click **Install...** at the top of the Preferences window.
4. Select `appendage_splitter.py` and click **Install Add-on**.
5. Enable the checkbox next to **Object: Appendage Splitter**.
6. Click the **menu icon (`≡`)** in the bottom-left corner of Preferences and select **Save Preferences** so the add-on loads automatically every time Blender starts.

---

## Typical Workflow

1. Open the 3D Viewport sidebar by pressing **`N`** and select the **Appendage Splitter** tab.
2. In **0. Scene Setup**, click **Delete Scene** to clear default objects, then click **Load STL** to import your model.
3. In **1. Prepare Mesh**, choose the imported object and click **Split into Loose Parts** to separate disconnected pieces into the `main` collection.
4. In the 3D Viewport, select the parts that form the appendage/target you want to isolate.
5. In **2. Join Target & Cut**, set your desired **Target Name** and click **Join & Cut Overlapping**. The target is joined, placed at the top of the Outliner, subtracted from all overlapping parts in `main`, and hidden.
6. In **3. Join Collection**, set a **Joined Name** and click **Join Collection** to merge the carved main body into a single object at the top of the Outliner.
7. In **4. Export Scene STLs**, enable **Fix Non-Manifold Edges** if desired, click **Export All Objects as STL**, and select an output folder to save each object as its own `.stl` file.
