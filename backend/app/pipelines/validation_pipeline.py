"""
Validation Framework for Segmentation Accuracy and Clinical Consistency.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.ndimage import distance_transform_edt, binary_erosion
from scipy.spatial.distance import directed_hausdorff

logger = logging.getLogger(__name__)


class ValidationFramework:
    """Comprehensive validation of segmentation results against ground truth
    or clinical consistency metrics."""

    def __init__(self, spacing: Tuple[float, ...] = (0.5, 0.5, 0.5)):
        self.spacing = np.array(spacing)

    def full_validation(self, prediction: np.ndarray, ground_truth: np.ndarray,
                        centerlines_pred: Optional[Dict] = None,
                        centerlines_gt: Optional[Dict] = None) -> Dict:
        """Run complete validation suite.

        Args:
            prediction: Predicted segmentation mask (multi-label)
            ground_truth: Ground truth segmentation mask
            centerlines_pred: Predicted centerlines (optional)
            centerlines_gt: Ground truth centerlines (optional)
        """
        results = {
            "overall": {},
            "per_vessel": [],
        }

        # Overall metrics (binary: vessel vs background)
        pred_binary = (prediction > 0).astype(np.uint8)
        gt_binary = (ground_truth > 0).astype(np.uint8)

        results["overall"]["dice_coefficient"] = self.dice_score(pred_binary, gt_binary)
        results["overall"]["hausdorff_distance_mm"] = self.hausdorff_distance(pred_binary, gt_binary)
        results["overall"]["avg_surface_distance_mm"] = self.average_surface_distance(pred_binary, gt_binary)
        results["overall"]["sensitivity"] = self.sensitivity(pred_binary, gt_binary)
        results["overall"]["specificity"] = self.specificity(pred_binary, gt_binary)
        results["overall"]["precision"] = self.precision(pred_binary, gt_binary)
        results["overall"]["volumetric_overlap"] = self.volumetric_overlap_error(pred_binary, gt_binary)
        results["overall"]["relative_volume_difference"] = self.relative_volume_difference(pred_binary, gt_binary)

        # Per-vessel metrics
        for label_id in range(1, 6):
            pred_vessel = (prediction == label_id).astype(np.uint8)
            gt_vessel = (ground_truth == label_id).astype(np.uint8)

            if gt_vessel.sum() == 0 and pred_vessel.sum() == 0:
                continue

            vessel_metrics = {
                "label": label_id,
                "dice": self.dice_score(pred_vessel, gt_vessel),
                "hausdorff_mm": self.hausdorff_distance(pred_vessel, gt_vessel),
                "avg_surface_distance_mm": self.average_surface_distance(pred_vessel, gt_vessel),
                "sensitivity": self.sensitivity(pred_vessel, gt_vessel),
                "precision": self.precision(pred_vessel, gt_vessel),
                "volume_pred_mm3": float(pred_vessel.sum() * np.prod(self.spacing)),
                "volume_gt_mm3": float(gt_vessel.sum() * np.prod(self.spacing)),
            }
            results["per_vessel"].append(vessel_metrics)

        # Centerline overlap
        if centerlines_pred and centerlines_gt:
            results["overall"]["centerline_overlap"] = self.centerline_overlap(
                centerlines_pred, centerlines_gt
            )
        else:
            results["overall"]["centerline_overlap"] = None

        # Clinical consistency score
        results["overall"]["clinical_consistency"] = self._compute_clinical_consistency(results)

        logger.info(f"Validation complete. Dice: {results['overall']['dice_coefficient']:.4f}")
        return results

    def dice_score(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """Compute Dice similarity coefficient."""
        intersection = np.sum(pred * gt)
        union = np.sum(pred) + np.sum(gt)
        if union == 0:
            return 1.0 if np.sum(pred) == 0 else 0.0
        return float(2.0 * intersection / union)

    def hausdorff_distance(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """Compute 95th percentile Hausdorff distance in mm."""
        pred_surface = self._extract_surface(pred)
        gt_surface = self._extract_surface(gt)

        if len(pred_surface) == 0 or len(gt_surface) == 0:
            return float("inf")

        # Scale to physical coordinates
        pred_coords = pred_surface * self.spacing
        gt_coords = gt_surface * self.spacing

        # Compute directed distances
        d_pred_to_gt = self._directed_distances(pred_coords, gt_coords)
        d_gt_to_pred = self._directed_distances(gt_coords, pred_coords)

        # 95th percentile (more robust than max)
        hd95 = max(
            np.percentile(d_pred_to_gt, 95),
            np.percentile(d_gt_to_pred, 95)
        )
        return float(hd95)

    def average_surface_distance(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """Compute average symmetric surface distance in mm."""
        pred_surface = self._extract_surface(pred)
        gt_surface = self._extract_surface(gt)

        if len(pred_surface) == 0 or len(gt_surface) == 0:
            return float("inf")

        pred_coords = pred_surface * self.spacing
        gt_coords = gt_surface * self.spacing

        d_pred_to_gt = self._directed_distances(pred_coords, gt_coords)
        d_gt_to_pred = self._directed_distances(gt_coords, pred_coords)

        asd = (d_pred_to_gt.mean() + d_gt_to_pred.mean()) / 2.0
        return float(asd)

    def sensitivity(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """True positive rate (recall)."""
        tp = np.sum(pred * gt)
        fn = np.sum((1 - pred) * gt)
        if tp + fn == 0:
            return 1.0
        return float(tp / (tp + fn))

    def specificity(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """True negative rate."""
        tn = np.sum((1 - pred) * (1 - gt))
        fp = np.sum(pred * (1 - gt))
        if tn + fp == 0:
            return 1.0
        return float(tn / (tn + fp))

    def precision(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """Positive predictive value."""
        tp = np.sum(pred * gt)
        fp = np.sum(pred * (1 - gt))
        if tp + fp == 0:
            return 1.0
        return float(tp / (tp + fp))

    def volumetric_overlap_error(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """1 - Jaccard index."""
        intersection = np.sum(pred * gt)
        union = np.sum(pred) + np.sum(gt) - intersection
        if union == 0:
            return 0.0
        return float(1.0 - intersection / union)

    def relative_volume_difference(self, pred: np.ndarray, gt: np.ndarray) -> float:
        """Relative volume difference (signed)."""
        vol_pred = float(np.sum(pred))
        vol_gt = float(np.sum(gt))
        if vol_gt == 0:
            return 0.0 if vol_pred == 0 else float("inf")
        return float((vol_pred - vol_gt) / vol_gt)

    def centerline_overlap(self, pred_centerlines: Dict, gt_centerlines: Dict,
                           tolerance_mm: float = 2.0) -> float:
        """Compute overlap between predicted and ground truth centerlines."""
        total_gt_points = 0
        matched_points = 0

        for label_id, gt_points in gt_centerlines.items():
            if label_id not in pred_centerlines:
                total_gt_points += len(gt_points)
                continue

            pred_points = pred_centerlines[label_id]
            gt_coords = np.array([[p["x"], p["y"], p["z"]] for p in gt_points])
            pred_coords = np.array([[p["x"], p["y"], p["z"]] for p in pred_points])

            if len(pred_coords) == 0:
                total_gt_points += len(gt_coords)
                continue

            from scipy.spatial import KDTree
            tree = KDTree(pred_coords)
            distances, _ = tree.query(gt_coords)

            matched_points += np.sum(distances <= tolerance_mm)
            total_gt_points += len(gt_coords)

        if total_gt_points == 0:
            return 1.0
        return float(matched_points / total_gt_points)

    def _extract_surface(self, mask: np.ndarray) -> np.ndarray:
        """Extract surface voxels from a binary mask."""
        eroded = binary_erosion(mask)
        surface = mask.astype(bool) & ~eroded
        return np.argwhere(surface)

    def _directed_distances(self, source: np.ndarray, target: np.ndarray) -> np.ndarray:
        """Compute directed point-to-set distances."""
        from scipy.spatial import KDTree
        tree = KDTree(target)
        distances, _ = tree.query(source)
        return distances

    def _compute_clinical_consistency(self, results: Dict) -> float:
        """Compute an aggregate clinical consistency score (0-1)."""
        overall = results["overall"]
        scores = []

        # Weight components
        dice = overall.get("dice_coefficient", 0)
        scores.append(dice * 0.3)

        # Sensitivity
        sens = overall.get("sensitivity", 0)
        scores.append(sens * 0.2)

        # Precision
        prec = overall.get("precision", 0)
        scores.append(prec * 0.2)

        # Hausdorff (lower is better, normalize)
        hd = overall.get("hausdorff_distance_mm", 10)
        hd_score = max(0, 1 - hd / 10.0)
        scores.append(hd_score * 0.15)

        # Centerline overlap
        cl = overall.get("centerline_overlap")
        if cl is not None:
            scores.append(cl * 0.15)
        else:
            scores.append(0.15 * dice)  # fallback

        return float(min(sum(scores), 1.0))


class SegmentationReporter:
    """Generate human-readable validation reports."""

    @staticmethod
    def generate_report(validation_results: Dict, study_id: str) -> str:
        """Generate a text report from validation results."""
        overall = validation_results["overall"]
        per_vessel = validation_results.get("per_vessel", [])

        lines = [
            "=" * 60,
            "CARDIAC CTA SEGMENTATION VALIDATION REPORT",
            "=" * 60,
            f"Study ID: {study_id}",
            "",
            "--- Overall Metrics ---",
            f"  Dice Coefficient:           {overall['dice_coefficient']:.4f}",
            f"  Hausdorff Distance (95%):   {overall['hausdorff_distance_mm']:.2f} mm",
            f"  Avg Surface Distance:       {overall['avg_surface_distance_mm']:.2f} mm",
            f"  Sensitivity (Recall):       {overall['sensitivity']:.4f}",
            f"  Specificity:                {overall['specificity']:.4f}",
            f"  Precision:                  {overall['precision']:.4f}",
            f"  Volumetric Overlap Error:   {overall['volumetric_overlap']:.4f}",
            f"  Relative Volume Difference: {overall['relative_volume_difference']:.4f}",
            f"  Clinical Consistency Score: {overall['clinical_consistency']:.4f}",
        ]

        if overall.get("centerline_overlap") is not None:
            lines.append(f"  Centerline Overlap:         {overall['centerline_overlap']:.4f}")

        if per_vessel:
            lines.extend(["", "--- Per-Vessel Metrics ---"])
            from app.pipelines.centerline_pipeline import VESSEL_NAMES
            for vm in per_vessel:
                name = VESSEL_NAMES.get(vm["label"], f"Label {vm['label']}")
                lines.extend([
                    f"\n  {name}:",
                    f"    Dice:                {vm['dice']:.4f}",
                    f"    Hausdorff (95%):     {vm['hausdorff_mm']:.2f} mm",
                    f"    Avg Surface Dist:    {vm['avg_surface_distance_mm']:.2f} mm",
                    f"    Sensitivity:         {vm['sensitivity']:.4f}",
                    f"    Precision:           {vm['precision']:.4f}",
                    f"    Volume (pred):       {vm['volume_pred_mm3']:.1f} mm³",
                    f"    Volume (GT):         {vm['volume_gt_mm3']:.1f} mm³",
                ])

        lines.extend(["", "=" * 60])
        return "\n".join(lines)
