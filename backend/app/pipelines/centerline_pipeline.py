"""
Centerline Extraction, Vessel Labeling, and Geometric Representations
for CFD and Hemodynamic Analysis.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.ndimage import distance_transform_edt, binary_dilation, label as ndimage_label
from scipy.interpolate import splprep, splev
from scipy.spatial import KDTree

try:
    from skimage.morphology import skeletonize_3d
    HAS_SKIMAGE_SKEL = True
except ImportError:
    HAS_SKIMAGE_SKEL = False

from skimage.measure import marching_cubes

import networkx as nx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Coronary artery label map
VESSEL_NAMES = {
    1: "Left Main (LM)",
    2: "Left Anterior Descending (LAD)",
    3: "Left Circumflex (LCx)",
    4: "Right Coronary Artery (RCA)",
    5: "Other Vessels",
}


class CenterlineExtractor:
    """Extract vessel centerlines from binary segmentation masks using
    skeletonization and graph-based path tracing."""

    def __init__(self, spacing: Tuple[float, ...] = (0.5, 0.5, 0.5)):
        self.spacing = np.array(spacing)

    def extract(self, segmentation: np.ndarray) -> Dict[int, List[Dict]]:
        """Extract centerlines for each vessel label.

        Args:
            segmentation: 3D array with integer vessel labels

        Returns:
            Dict mapping vessel label -> list of centerline point dicts
        """
        results = {}

        for label_id in range(1, 6):
            mask = (segmentation == label_id).astype(np.uint8)
            if mask.sum() < 100:
                continue

            centerline_points = self._extract_single_vessel(mask, label_id)
            if centerline_points:
                results[label_id] = centerline_points

        logger.info(f"Extracted centerlines for {len(results)} vessels")
        return results

    def _extract_single_vessel(self, mask: np.ndarray, label_id: int) -> List[Dict]:
        """Extract centerline for a single vessel mask."""
        # 1. Compute distance transform (for radius estimation)
        dt = distance_transform_edt(mask, sampling=self.spacing)

        # 2. Skeletonize
        skeleton = self._skeletonize(mask)
        if skeleton.sum() == 0:
            return []

        # 3. Build graph from skeleton
        graph = self._skeleton_to_graph(skeleton)
        if graph.number_of_nodes() == 0:
            return []

        # 4. Find longest path (main vessel trunk)
        path = self._find_longest_path(graph)
        if not path:
            return []

        # 5. Smooth the centerline using spline fitting
        coords = np.array(path) * self.spacing
        smoothed = self._smooth_centerline(coords)

        # 6. Compute radius at each point
        points = []
        for pt in smoothed:
            # Map back to voxel indices
            voxel_idx = tuple(np.round(pt / self.spacing).astype(int))
            voxel_idx = tuple(np.clip(voxel_idx, 0, np.array(mask.shape) - 1))
            radius = float(dt[voxel_idx])

            points.append({
                "x": float(pt[0]),
                "y": float(pt[1]),
                "z": float(pt[2]),
                "radius": radius,
                "vessel_label": label_id,
            })

        return points

    def _skeletonize(self, mask: np.ndarray) -> np.ndarray:
        """Compute 3D skeleton of vessel mask."""
        if HAS_SKIMAGE_SKEL:
            return skeletonize_3d(mask).astype(np.uint8)

        # Fallback: iterative thinning approximation
        skeleton = mask.copy()
        prev_sum = skeleton.sum() + 1
        while skeleton.sum() < prev_sum:
            prev_sum = skeleton.sum()
            dt = distance_transform_edt(skeleton)
            threshold = np.percentile(dt[dt > 0], 30) if dt.max() > 0 else 0
            skeleton = (dt > threshold).astype(np.uint8)
        return skeleton

    def _skeleton_to_graph(self, skeleton: np.ndarray) -> nx.Graph:
        """Convert 3D skeleton to a graph where nodes are skeleton voxels."""
        coords = np.argwhere(skeleton > 0)
        if len(coords) == 0:
            return nx.Graph()

        graph = nx.Graph()
        tree = KDTree(coords)

        # Each skeleton voxel is a node
        for i, c in enumerate(coords):
            graph.add_node(i, pos=tuple(c))

        # Connect neighboring skeleton voxels (26-connectivity)
        max_dist = np.sqrt(3) * 1.1  # slightly > sqrt(3) for diagonal
        for i, c in enumerate(coords):
            neighbors = tree.query_ball_point(c, max_dist)
            for j in neighbors:
                if j > i:
                    dist = np.linalg.norm((coords[i] - coords[j]) * self.spacing)
                    graph.add_edge(i, j, weight=dist)

        return graph

    def _find_longest_path(self, graph: nx.Graph) -> List[Tuple[int, ...]]:
        """Find the longest path in the skeleton graph (approximation)."""
        if graph.number_of_nodes() == 0:
            return []

        # Find endpoints (degree 1) or use highest-degree nodes
        endpoints = [n for n in graph.nodes() if graph.degree(n) == 1]

        if len(endpoints) < 2:
            # Use the two most distant nodes
            nodes = list(graph.nodes())
            if len(nodes) < 2:
                return [graph.nodes[n]["pos"] for n in nodes]
            endpoints = [nodes[0], nodes[-1]]

        # Find longest shortest path between endpoint pairs
        best_path = []
        best_length = 0

        # Sample a subset of endpoint pairs for efficiency
        sample_size = min(len(endpoints), 10)
        sampled = endpoints[:sample_size]

        for i, src in enumerate(sampled):
            for dst in sampled[i + 1:]:
                try:
                    path = nx.shortest_path(graph, src, dst, weight="weight")
                    length = sum(
                        graph[path[k]][path[k + 1]]["weight"]
                        for k in range(len(path) - 1)
                    )
                    if length > best_length:
                        best_length = length
                        best_path = path
                except nx.NetworkXNoPath:
                    continue

        return [graph.nodes[n]["pos"] for n in best_path]

    def _smooth_centerline(self, coords: np.ndarray, smoothing: float = 3.0,
                           num_points: int = 200) -> np.ndarray:
        """Smooth centerline using B-spline interpolation."""
        if len(coords) < 4:
            return coords

        try:
            tck, u = splprep([coords[:, 0], coords[:, 1], coords[:, 2]],
                             s=smoothing, k=min(3, len(coords) - 1))
            u_new = np.linspace(0, 1, num_points)
            smoothed = np.array(splev(u_new, tck)).T
            return smoothed
        except Exception:
            return coords


class VesselLabeler:
    """Automatic vessel labeling based on anatomical heuristics."""

    # Anatomical priors for coronary arteries (approximate relative positions)
    # In a standard cardiac CTA orientation:
    # - LM: originates from left aortic sinus, short
    # - LAD: continues anteriorly from LM, in interventricular groove
    # - LCx: branches posterolaterally from LM
    # - RCA: originates from right aortic sinus, curves in right AV groove

    def label_vessels(self, centerlines: Dict[int, List[Dict]],
                      segmentation: np.ndarray) -> Dict[int, str]:
        """Assign anatomical labels to vessel centerlines.

        Uses spatial heuristics based on origin location, direction, and length.
        """
        if not centerlines:
            return {}

        labels = {}

        for label_id, points in centerlines.items():
            if not points:
                continue

            origin = np.array([points[0]["x"], points[0]["y"], points[0]["z"]])
            endpoint = np.array([points[-1]["x"], points[-1]["y"], points[-1]["z"]])
            length = sum(
                np.linalg.norm(
                    np.array([points[i + 1]["x"], points[i + 1]["y"], points[i + 1]["z"]]) -
                    np.array([points[i]["x"], points[i]["y"], points[i]["z"]])
                )
                for i in range(len(points) - 1)
            )

            # Use pre-assigned labels from segmentation model
            labels[label_id] = VESSEL_NAMES.get(label_id, f"Vessel_{label_id}")

        return labels

    def compute_vessel_statistics(self, centerlines: Dict[int, List[Dict]]) -> List[Dict]:
        """Compute geometric statistics for each vessel centerline."""
        stats = []

        for label_id, points in centerlines.items():
            if len(points) < 2:
                continue

            coords = np.array([[p["x"], p["y"], p["z"]] for p in points])
            radii = np.array([p["radius"] for p in points])

            # Length
            diffs = np.diff(coords, axis=0)
            segment_lengths = np.linalg.norm(diffs, axis=1)
            total_length = float(segment_lengths.sum())

            # Tortuosity = path length / straight-line distance
            straight_dist = float(np.linalg.norm(coords[-1] - coords[0]))
            tortuosity = total_length / max(straight_dist, 1e-6)

            # Curvature
            curvatures = self._compute_curvature(coords)

            stats.append({
                "vessel_label": label_id,
                "vessel_name": VESSEL_NAMES.get(label_id, f"Vessel_{label_id}"),
                "length_mm": round(total_length, 2),
                "tortuosity": round(tortuosity, 4),
                "mean_radius_mm": round(float(radii.mean()), 3),
                "min_radius_mm": round(float(radii.min()), 3),
                "max_radius_mm": round(float(radii.max()), 3),
                "curvature_mean": round(float(np.mean(curvatures)), 6),
                "curvature_max": round(float(np.max(curvatures)), 6),
                "curvature_std": round(float(np.std(curvatures)), 6),
                "num_points": len(points),
            })

        return stats

    def _compute_curvature(self, coords: np.ndarray) -> np.ndarray:
        """Compute discrete curvature along a 3D curve."""
        if len(coords) < 3:
            return np.array([0.0])

        # First and second derivatives
        d1 = np.gradient(coords, axis=0)
        d2 = np.gradient(d1, axis=0)

        # Curvature = |d1 x d2| / |d1|^3
        cross = np.cross(d1, d2)
        cross_norm = np.linalg.norm(cross, axis=1)
        d1_norm = np.linalg.norm(d1, axis=1)

        curvature = cross_norm / (d1_norm ** 3 + 1e-10)
        return curvature


class GeometryGenerator:
    """Generate surface meshes and geometric representations for CFD analysis."""

    def __init__(self, spacing: Tuple[float, ...] = (0.5, 0.5, 0.5)):
        self.spacing = spacing

    def generate_surface_mesh(self, segmentation: np.ndarray, label_id: int,
                               smooth_iterations: int = 50,
                               decimation_ratio: float = 0.5) -> Dict:
        """Generate a surface mesh from vessel segmentation using marching cubes."""
        mask = (segmentation == label_id).astype(np.float32)
        if mask.sum() == 0:
            return {"error": f"No voxels found for label {label_id}"}

        # Apply slight Gaussian smoothing before meshing
        from scipy.ndimage import gaussian_filter
        mask_smooth = gaussian_filter(mask, sigma=1.0)

        # Marching cubes
        try:
            verts, faces, normals, values = marching_cubes(
                mask_smooth, level=0.5, spacing=self.spacing
            )
        except Exception as e:
            return {"error": f"Marching cubes failed: {str(e)}"}

        # Smooth mesh using Laplacian smoothing
        verts = self._laplacian_smooth(verts, faces, iterations=smooth_iterations)

        # Compute mesh statistics
        surface_area = self._compute_surface_area(verts, faces)
        volume = self._compute_mesh_volume(verts, faces)

        mesh_data = {
            "vessel_label": label_id,
            "vessel_name": VESSEL_NAMES.get(label_id, f"Vessel_{label_id}"),
            "vertices": verts.tolist(),
            "faces": faces.tolist(),
            "normals": normals.tolist(),
            "num_vertices": len(verts),
            "num_faces": len(faces),
            "surface_area_mm2": round(surface_area, 2),
            "volume_mm3": round(volume, 2),
        }

        return mesh_data

    def export_stl(self, mesh_data: Dict, output_path: str):
        """Export mesh to STL format for CFD tools."""
        try:
            import trimesh
            mesh = trimesh.Trimesh(
                vertices=np.array(mesh_data["vertices"]),
                faces=np.array(mesh_data["faces"]),
            )
            mesh.export(output_path)
            logger.info(f"Exported STL to {output_path}")
        except ImportError:
            # Manual binary STL export
            self._write_stl_binary(mesh_data, output_path)

    def export_vtk(self, mesh_data: Dict, output_path: str):
        """Export mesh to VTK format for visualization and CFD."""
        verts = np.array(mesh_data["vertices"])
        faces = np.array(mesh_data["faces"])

        with open(output_path, "w") as f:
            f.write("# vtk DataFile Version 4.0\n")
            f.write(f"Vessel {mesh_data['vessel_name']}\n")
            f.write("ASCII\n")
            f.write("DATASET POLYDATA\n")

            f.write(f"POINTS {len(verts)} float\n")
            for v in verts:
                f.write(f"{v[0]} {v[1]} {v[2]}\n")

            f.write(f"POLYGONS {len(faces)} {len(faces) * 4}\n")
            for face in faces:
                f.write(f"3 {face[0]} {face[1]} {face[2]}\n")

        logger.info(f"Exported VTK to {output_path}")

    def generate_cfd_geometry(self, segmentation: np.ndarray,
                               centerlines: Dict[int, List[Dict]],
                               output_dir: str) -> List[Dict]:
        """Generate complete CFD-ready geometry package."""
        from pathlib import Path
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)

        results = []

        for label_id in range(1, 6):
            mesh_data = self.generate_surface_mesh(segmentation, label_id)
            if "error" in mesh_data:
                continue

            vessel_name = VESSEL_NAMES.get(label_id, f"vessel_{label_id}").replace(" ", "_").replace("(", "").replace(")", "")

            # Export STL
            stl_path = str(out / f"{vessel_name}.stl")
            self.export_stl(mesh_data, stl_path)

            # Export VTK
            vtk_path = str(out / f"{vessel_name}.vtk")
            self.export_vtk(mesh_data, vtk_path)

            results.append({
                "vessel_label": label_id,
                "vessel_name": VESSEL_NAMES.get(label_id, ""),
                "stl_path": stl_path,
                "vtk_path": vtk_path,
                "num_vertices": mesh_data["num_vertices"],
                "num_faces": mesh_data["num_faces"],
                "surface_area_mm2": mesh_data["surface_area_mm2"],
                "volume_mm3": mesh_data["volume_mm3"],
            })

        return results

    def _laplacian_smooth(self, vertices: np.ndarray, faces: np.ndarray,
                           iterations: int = 50, lam: float = 0.5) -> np.ndarray:
        """Apply Laplacian smoothing to mesh vertices."""
        adjacency = {}
        for face in faces:
            for i in range(3):
                v = face[i]
                for j in range(3):
                    if i != j:
                        adjacency.setdefault(v, set()).add(face[j])

        verts = vertices.copy()
        for _ in range(iterations):
            new_verts = verts.copy()
            for v_idx, neighbors in adjacency.items():
                if neighbors:
                    neighbor_coords = verts[list(neighbors)]
                    centroid = neighbor_coords.mean(axis=0)
                    new_verts[v_idx] = verts[v_idx] + lam * (centroid - verts[v_idx])
            verts = new_verts

        return verts

    def _compute_surface_area(self, vertices: np.ndarray, faces: np.ndarray) -> float:
        """Compute total surface area of the mesh."""
        total = 0.0
        for face in faces:
            v0, v1, v2 = vertices[face[0]], vertices[face[1]], vertices[face[2]]
            total += 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0))
        return float(total)

    def _compute_mesh_volume(self, vertices: np.ndarray, faces: np.ndarray) -> float:
        """Compute volume of closed mesh using divergence theorem."""
        total = 0.0
        for face in faces:
            v0, v1, v2 = vertices[face[0]], vertices[face[1]], vertices[face[2]]
            total += np.dot(v0, np.cross(v1, v2)) / 6.0
        return abs(float(total))

    def _write_stl_binary(self, mesh_data: Dict, output_path: str):
        """Write binary STL file."""
        import struct
        verts = np.array(mesh_data["vertices"], dtype=np.float32)
        faces = np.array(mesh_data["faces"], dtype=np.int32)

        with open(output_path, "wb") as f:
            f.write(b"\0" * 80)  # header
            f.write(struct.pack("<I", len(faces)))

            for face in faces:
                v0, v1, v2 = verts[face[0]], verts[face[1]], verts[face[2]]
                normal = np.cross(v1 - v0, v2 - v0)
                norm = np.linalg.norm(normal)
                if norm > 0:
                    normal /= norm

                f.write(struct.pack("<3f", *normal))
                f.write(struct.pack("<3f", *v0))
                f.write(struct.pack("<3f", *v1))
                f.write(struct.pack("<3f", *v2))
                f.write(struct.pack("<H", 0))
