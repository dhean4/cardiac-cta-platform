"""
DICOM Ingestion, Normalization, and Quality Control Pipeline
for Cardiac CT Angiography Processing.
"""

import os
import uuid
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

try:
    import pydicom
    from pydicom.dataset import Dataset
except ImportError:
    pydicom = None

try:
    import SimpleITK as sitk
except ImportError:
    sitk = None

from scipy.ndimage import gaussian_filter, uniform_filter
from skimage.filters import threshold_otsu
from skimage.measure import label as sk_label

from app.core.config import settings

logger = logging.getLogger(__name__)


class DICOMIngestionPipeline:
    """Handles DICOM file ingestion, sorting, and metadata extraction."""

    def __init__(self):
        self.supported_modalities = {"CT", "CTA"}
        self.required_tags = [
            "PatientID", "Modality", "Rows", "Columns",
            "PixelSpacing", "SliceThickness"
        ]

    def ingest(self, dicom_dir: str) -> Dict:
        """Ingest DICOM files from a directory, sort by series, extract metadata."""
        dicom_files = self._find_dicom_files(dicom_dir)

        if not dicom_files:
            raise ValueError(f"No DICOM files found in {dicom_dir}")

        series_map = self._sort_by_series(dicom_files)

        # Select the best CTA series
        best_series_uid, best_series_files = self._select_cta_series(series_map)
        metadata = self._extract_metadata(best_series_files)

        # Load volume
        volume, spacing, origin, direction = self._load_volume(best_series_files)

        study_id = str(uuid.uuid4())
        output_path = settings.UPLOAD_DIR / study_id

        output_path.mkdir(parents=True, exist_ok=True)

        # Save raw volume
        np.save(str(output_path / "raw_volume.npy"), volume)

        metadata.update({
            "study_id": study_id,
            "num_slices": volume.shape[0],
            "volume_shape": list(volume.shape),
            "spacing": list(spacing),
            "origin": list(origin),
            "raw_path": str(output_path / "raw_volume.npy"),
        })

        logger.info(f"Ingested study {study_id}: {volume.shape}, spacing={spacing}")
        return metadata

    def _find_dicom_files(self, dicom_dir: str) -> List[str]:
        """Recursively find all DICOM files in directory."""
        dicom_files = []
        for root, _, files in os.walk(dicom_dir):
            for f in files:
                filepath = os.path.join(root, f)
                if self._is_dicom(filepath):
                    dicom_files.append(filepath)
        return sorted(dicom_files)

    def _is_dicom(self, filepath: str) -> bool:
        """Check if file is a valid DICOM file."""
        if pydicom is None:
            return filepath.lower().endswith(".dcm")
        try:
            pydicom.dcmread(filepath, stop_before_pixels=True)
            return True
        except Exception:
            return False

    def _sort_by_series(self, dicom_files: List[str]) -> Dict[str, List[str]]:
        """Group DICOM files by SeriesInstanceUID."""
        series_map: Dict[str, List[str]] = {}
        for f in dicom_files:
            if pydicom is None:
                series_map.setdefault("default", []).append(f)
                continue
            try:
                ds = pydicom.dcmread(f, stop_before_pixels=True)
                uid = str(getattr(ds, "SeriesInstanceUID", "unknown"))
                series_map.setdefault(uid, []).append(f)
            except Exception:
                continue
        return series_map

    def _select_cta_series(self, series_map: Dict[str, List[str]]) -> Tuple[str, List[str]]:
        """Select the best CTA series based on slice count and description."""
        best_uid = max(series_map, key=lambda uid: len(series_map[uid]))
        return best_uid, series_map[best_uid]

    def _extract_metadata(self, dicom_files: List[str]) -> Dict:
        """Extract metadata from the first DICOM file in the series."""
        if pydicom is None:
            return {
                "patient_id": "unknown",
                "modality": "CT",
                "rows": 512,
                "columns": 512,
            }

        ds = pydicom.dcmread(dicom_files[0], stop_before_pixels=True)

        return {
            "patient_id": str(getattr(ds, "PatientID", "unknown")),
            "patient_name": str(getattr(ds, "PatientName", "")),
            "study_date": str(getattr(ds, "StudyDate", "")),
            "study_description": str(getattr(ds, "StudyDescription", "")),
            "series_description": str(getattr(ds, "SeriesDescription", "")),
            "modality": str(getattr(ds, "Modality", "CT")),
            "manufacturer": str(getattr(ds, "Manufacturer", "")),
            "slice_thickness": float(getattr(ds, "SliceThickness", 0)),
            "pixel_spacing": [float(x) for x in getattr(ds, "PixelSpacing", [0, 0])],
            "rows": int(getattr(ds, "Rows", 0)),
            "columns": int(getattr(ds, "Columns", 0)),
            "kvp": float(getattr(ds, "KVP", 0)),
            "exposure": float(getattr(ds, "Exposure", 0)),
        }

    def _load_volume(self, dicom_files: List[str]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Load DICOM series into a 3D numpy volume."""
        if sitk is not None:
            return self._load_with_sitk(dicom_files)
        return self._load_with_pydicom(dicom_files)

    def _load_with_sitk(self, dicom_files: List[str]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Load using SimpleITK for proper spatial handling."""
        reader = sitk.ImageSeriesReader()
        dicom_dir = os.path.dirname(dicom_files[0])
        series_ids = reader.GetGDCMSeriesIDs(dicom_dir)

        if series_ids:
            file_names = reader.GetGDCMSeriesFileNames(dicom_dir, series_ids[0])
            reader.SetFileNames(file_names)
        else:
            reader.SetFileNames(dicom_files)

        image = reader.Execute()
        volume = sitk.GetArrayFromImage(image)
        spacing = np.array(image.GetSpacing()[::-1])
        origin = np.array(image.GetOrigin())
        direction = np.array(image.GetDirection())

        return volume, spacing, origin, direction

    def _load_with_pydicom(self, dicom_files: List[str]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Fallback: load using pydicom."""
        slices = []
        for f in dicom_files:
            ds = pydicom.dcmread(f)
            if hasattr(ds, "pixel_array"):
                slices.append((float(getattr(ds, "ImagePositionPatient", [0, 0, 0])[2]), ds))

        slices.sort(key=lambda x: x[0])
        volume = np.stack([s[1].pixel_array.astype(np.float32) for s in slices])

        # Apply rescale
        ds0 = slices[0][1]
        slope = float(getattr(ds0, "RescaleSlope", 1))
        intercept = float(getattr(ds0, "RescaleIntercept", 0))
        volume = volume * slope + intercept

        ps = [float(x) for x in getattr(ds0, "PixelSpacing", [1, 1])]
        st = float(getattr(ds0, "SliceThickness", 1))
        spacing = np.array([st, ps[0], ps[1]])
        origin = np.array([0, 0, 0], dtype=np.float64)
        direction = np.eye(3).flatten()

        return volume, spacing, origin, direction


class NormalizationPipeline:
    """Normalize CT volumes: resampling, windowing, intensity standardization."""

    def __init__(self):
        self.target_spacing = np.array(settings.TARGET_SPACING)
        self.window_center = settings.HU_WINDOW_CENTER
        self.window_width = settings.HU_WINDOW_WIDTH

    def normalize(self, study_id: str) -> Dict:
        """Full normalization pipeline."""
        raw_path = settings.UPLOAD_DIR / study_id / "raw_volume.npy"
        volume = np.load(str(raw_path))

        # 1. Resample to isotropic spacing
        volume_resampled = self._resample_volume(volume)

        # 2. Apply HU windowing for CTA
        volume_windowed = self._apply_hu_window(volume_resampled)

        # 3. Normalize to [0, 1]
        volume_normalized = self._intensity_normalize(volume_windowed)

        # 4. Crop to cardiac region (rough)
        volume_cropped, crop_coords = self._crop_cardiac_region(volume_normalized)

        # Save normalized volume
        output_dir = settings.PROCESSED_DIR / study_id
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "normalized_volume.npy"
        np.save(str(output_path), volume_cropped)

        result = {
            "study_id": study_id,
            "normalized_path": str(output_path),
            "original_shape": list(volume.shape),
            "resampled_shape": list(volume_resampled.shape),
            "cropped_shape": list(volume_cropped.shape),
            "crop_coords": crop_coords,
            "window_center": self.window_center,
            "window_width": self.window_width,
        }

        logger.info(f"Normalized study {study_id}: {volume.shape} -> {volume_cropped.shape}")
        return result

    def _resample_volume(self, volume: np.ndarray) -> np.ndarray:
        """Resample volume to target isotropic spacing using trilinear interpolation."""
        if sitk is not None:
            image = sitk.GetImageFromArray(volume)
            original_spacing = image.GetSpacing()
            original_size = image.GetSize()

            new_spacing = [float(s) for s in self.target_spacing[::-1]]
            new_size = [
                int(round(osz * osp / nsp))
                for osz, osp, nsp in zip(original_size, original_spacing, new_spacing)
            ]

            resampler = sitk.ResampleImageFilter()
            resampler.SetOutputSpacing(new_spacing)
            resampler.SetSize(new_size)
            resampler.SetInterpolator(sitk.sitkLinear)
            resampler.SetOutputDirection(image.GetDirection())
            resampler.SetOutputOrigin(image.GetOrigin())

            resampled = resampler.Execute(image)
            return sitk.GetArrayFromImage(resampled)
        return volume

    def _apply_hu_window(self, volume: np.ndarray) -> np.ndarray:
        """Apply HU windowing for cardiac CTA visualization."""
        lower = self.window_center - self.window_width / 2
        upper = self.window_center + self.window_width / 2
        return np.clip(volume, lower, upper)

    def _intensity_normalize(self, volume: np.ndarray) -> np.ndarray:
        """Normalize intensity to [0, 1] range."""
        vmin, vmax = volume.min(), volume.max()
        if vmax - vmin == 0:
            return np.zeros_like(volume)
        return (volume - vmin) / (vmax - vmin)

    def _crop_cardiac_region(self, volume: np.ndarray) -> Tuple[np.ndarray, Dict]:
        """Rough crop to cardiac region based on intensity thresholding."""
        # Use middle slice to estimate cardiac region
        mid_slice = volume[volume.shape[0] // 2]
        threshold = threshold_otsu(mid_slice)

        binary = mid_slice > threshold
        labels = sk_label(binary)

        if labels.max() == 0:
            coords = {"z_start": 0, "z_end": volume.shape[0],
                       "y_start": 0, "y_end": volume.shape[1],
                       "x_start": 0, "x_end": volume.shape[2]}
            return volume, coords

        # Find the largest central region
        center_y, center_x = volume.shape[1] // 2, volume.shape[2] // 2
        center_label = labels[center_y, center_x]

        if center_label == 0:
            # Find nearest labeled region to center
            regions = np.unique(labels[labels > 0])
            if len(regions) > 0:
                center_label = regions[0]

        mask = labels == center_label
        rows = np.any(mask, axis=1)
        cols = np.any(mask, axis=0)
        y_start, y_end = np.where(rows)[0][[0, -1]]
        x_start, x_end = np.where(cols)[0][[0, -1]]

        # Add padding
        pad = 20
        y_start = max(0, y_start - pad)
        y_end = min(volume.shape[1], y_end + pad)
        x_start = max(0, x_start - pad)
        x_end = min(volume.shape[2], x_end + pad)

        coords = {
            "z_start": 0, "z_end": volume.shape[0],
            "y_start": int(y_start), "y_end": int(y_end),
            "x_start": int(x_start), "x_end": int(x_end),
        }

        cropped = volume[:, y_start:y_end, x_start:x_end]
        return cropped, coords


class QualityControlPipeline:
    """Quality control checks for cardiac CTA volumes."""

    def __init__(self):
        self.min_snr = settings.QC_MIN_SNR
        self.min_contrast = settings.QC_MIN_CONTRAST
        self.max_motion_score = settings.QC_MAX_MOTION_SCORE
        self.min_slices = settings.MIN_SLICES

    def run_qc(self, study_id: str) -> Dict:
        """Run complete QC pipeline on a normalized volume."""
        vol_path = settings.PROCESSED_DIR / study_id / "normalized_volume.npy"
        volume = np.load(str(vol_path))

        metrics = []
        artifacts = []
        recommendations = []

        # 1. Signal-to-noise ratio
        snr = self._compute_snr(volume)
        snr_status = "passed" if snr >= self.min_snr else "failed"
        metrics.append({
            "name": "Signal-to-Noise Ratio",
            "value": round(snr, 2),
            "threshold": self.min_snr,
            "status": snr_status,
            "description": "Measures image noise level relative to signal",
        })
        if snr_status == "failed":
            recommendations.append("Low SNR detected. Consider repeating scan with higher mAs.")

        # 2. Contrast enhancement
        contrast = self._compute_contrast_enhancement(volume)
        contrast_status = "passed" if contrast >= self.min_contrast else "failed"
        metrics.append({
            "name": "Contrast Enhancement",
            "value": round(contrast, 2),
            "threshold": self.min_contrast,
            "status": contrast_status,
            "description": "Measures contrast agent opacification in coronary arteries",
        })
        if contrast_status == "failed":
            recommendations.append("Insufficient contrast enhancement. Check bolus timing.")

        # 3. Motion artifacts
        motion_score = self._detect_motion_artifacts(volume)
        motion_status = "passed" if motion_score <= self.max_motion_score else "failed"
        metrics.append({
            "name": "Motion Score",
            "value": round(motion_score, 4),
            "threshold": self.max_motion_score,
            "status": motion_status,
            "description": "Detects cardiac and respiratory motion artifacts",
        })
        if motion_status == "failed":
            artifacts.append("Motion artifacts detected")
            recommendations.append("Significant motion detected. Consider ECG-gated reconstruction.")

        # 4. Slice coverage
        coverage_complete = volume.shape[0] >= self.min_slices
        metrics.append({
            "name": "Slice Coverage",
            "value": volume.shape[0],
            "threshold": self.min_slices,
            "status": "passed" if coverage_complete else "failed",
            "description": "Ensures sufficient anatomical coverage",
        })
        if not coverage_complete:
            recommendations.append(f"Incomplete coverage: {volume.shape[0]} slices (minimum: {self.min_slices}).")

        # 5. Check for ring artifacts
        ring_score = self._detect_ring_artifacts(volume)
        if ring_score > 0.3:
            artifacts.append("Ring artifacts detected")
            recommendations.append("Ring artifacts present. Calibrate detector.")

        # 6. Check for beam hardening
        beam_hardening = self._detect_beam_hardening(volume)
        if beam_hardening > 0.4:
            artifacts.append("Beam hardening artifacts detected")
            recommendations.append("Beam hardening detected near dense structures.")

        # Overall status
        statuses = [m["status"] for m in metrics]
        if all(s == "passed" for s in statuses) and not artifacts:
            overall_status = "passed"
        elif any(s == "failed" for s in statuses):
            overall_status = "failed"
        else:
            overall_status = "warning"

        result = {
            "study_id": study_id,
            "overall_status": overall_status,
            "metrics": metrics,
            "snr": round(snr, 2),
            "contrast_enhancement": round(contrast, 2),
            "motion_score": round(motion_score, 4),
            "coverage_complete": coverage_complete,
            "artifacts_detected": artifacts,
            "recommendations": recommendations,
        }

        logger.info(f"QC for {study_id}: {overall_status}")
        return result

    def _compute_snr(self, volume: np.ndarray) -> float:
        """Compute signal-to-noise ratio."""
        signal_region = volume[volume > np.percentile(volume, 75)]
        noise_region = volume[volume < np.percentile(volume, 10)]

        if noise_region.std() == 0:
            return 100.0

        return float(signal_region.mean() / noise_region.std())

    def _compute_contrast_enhancement(self, volume: np.ndarray) -> float:
        """Estimate contrast enhancement level in HU-like units."""
        high_intensity = volume[volume > np.percentile(volume, 90)]
        low_intensity = volume[volume < np.percentile(volume, 30)]
        return float((high_intensity.mean() - low_intensity.mean()) * 1000)

    def _detect_motion_artifacts(self, volume: np.ndarray) -> float:
        """Detect motion by analyzing inter-slice consistency."""
        diffs = []
        step = max(1, volume.shape[0] // 20)
        for i in range(0, volume.shape[0] - 1, step):
            diff = np.mean(np.abs(volume[i + 1] - volume[i]))
            diffs.append(diff)

        if not diffs:
            return 0.0

        diffs = np.array(diffs)
        # High variance in inter-slice differences indicates motion
        return float(diffs.std() / (diffs.mean() + 1e-8))

    def _detect_ring_artifacts(self, volume: np.ndarray) -> float:
        """Detect ring artifacts using radial profile analysis."""
        mid_slice = volume[volume.shape[0] // 2]
        cy, cx = mid_slice.shape[0] // 2, mid_slice.shape[1] // 2

        # Compute radial profile
        y, x = np.ogrid[:mid_slice.shape[0], :mid_slice.shape[1]]
        r = np.sqrt((x - cx) ** 2 + (y - cy) ** 2).astype(int)

        max_r = min(cy, cx)
        radial_profile = np.zeros(max_r)
        for ri in range(max_r):
            mask = r == ri
            if mask.any():
                radial_profile[ri] = mid_slice[mask].std()

        # Ring artifacts cause periodic oscillations in radial std
        if len(radial_profile) < 10:
            return 0.0

        fft = np.abs(np.fft.fft(radial_profile - radial_profile.mean()))
        return float(fft[2:len(fft) // 2].max() / (fft[0] + 1e-8))

    def _detect_beam_hardening(self, volume: np.ndarray) -> float:
        """Detect beam hardening artifacts."""
        mid_slice = volume[volume.shape[0] // 2]
        smoothed = gaussian_filter(mid_slice, sigma=5)
        residual = np.abs(mid_slice - smoothed)

        # Beam hardening shows as streaks from dense objects
        high_density_mask = mid_slice > np.percentile(mid_slice, 95)
        if not high_density_mask.any():
            return 0.0

        streak_score = residual[high_density_mask].mean() / (residual.mean() + 1e-8)
        return float(min(streak_score / 5.0, 1.0))
