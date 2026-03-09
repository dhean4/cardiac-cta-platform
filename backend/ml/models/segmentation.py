"""
AI/ML Models for Coronary Artery Segmentation, Lumen Extraction,
and Vessel Delineation in Cardiac CTA.
"""

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

logger = logging.getLogger(__name__)


# ─── 3D U-Net for Coronary Artery Segmentation ─────────────────────────

if HAS_TORCH:

    class ConvBlock3D(nn.Module):
        """Double convolution block with batch norm and ReLU."""

        def __init__(self, in_channels: int, out_channels: int):
            super().__init__()
            self.block = nn.Sequential(
                nn.Conv3d(in_channels, out_channels, kernel_size=3, padding=1),
                nn.BatchNorm3d(out_channels),
                nn.ReLU(inplace=True),
                nn.Conv3d(out_channels, out_channels, kernel_size=3, padding=1),
                nn.BatchNorm3d(out_channels),
                nn.ReLU(inplace=True),
            )

        def forward(self, x):
            return self.block(x)

    class AttentionGate3D(nn.Module):
        """Attention gate for focusing on relevant vessel regions."""

        def __init__(self, gate_channels: int, skip_channels: int, inter_channels: int):
            super().__init__()
            self.W_gate = nn.Conv3d(gate_channels, inter_channels, kernel_size=1)
            self.W_skip = nn.Conv3d(skip_channels, inter_channels, kernel_size=1)
            self.psi = nn.Sequential(
                nn.Conv3d(inter_channels, 1, kernel_size=1),
                nn.Sigmoid()
            )
            self.relu = nn.ReLU(inplace=True)

        def forward(self, gate: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
            g = self.W_gate(gate)
            s = self.W_skip(skip)
            # Handle shape mismatch
            if g.shape[2:] != s.shape[2:]:
                g = F.interpolate(g, size=s.shape[2:], mode='trilinear', align_corners=False)
            attention = self.psi(self.relu(g + s))
            return skip * attention

    class UNet3D(nn.Module):
        """3D U-Net with attention gates for coronary artery segmentation.

        Multi-class output:
        - 0: Background
        - 1: Left Main (LM)
        - 2: Left Anterior Descending (LAD)
        - 3: Left Circumflex (LCx)
        - 4: Right Coronary Artery (RCA)
        - 5: Other vessels / branches
        """

        def __init__(self, in_channels: int = 1, num_classes: int = 6, base_features: int = 32):
            super().__init__()
            f = base_features

            # Encoder
            self.enc1 = ConvBlock3D(in_channels, f)
            self.enc2 = ConvBlock3D(f, f * 2)
            self.enc3 = ConvBlock3D(f * 2, f * 4)
            self.enc4 = ConvBlock3D(f * 4, f * 8)

            # Bottleneck
            self.bottleneck = ConvBlock3D(f * 8, f * 16)

            # Decoder with attention
            self.up4 = nn.ConvTranspose3d(f * 16, f * 8, kernel_size=2, stride=2)
            self.att4 = AttentionGate3D(f * 8, f * 8, f * 4)
            self.dec4 = ConvBlock3D(f * 16, f * 8)

            self.up3 = nn.ConvTranspose3d(f * 8, f * 4, kernel_size=2, stride=2)
            self.att3 = AttentionGate3D(f * 4, f * 4, f * 2)
            self.dec3 = ConvBlock3D(f * 8, f * 4)

            self.up2 = nn.ConvTranspose3d(f * 4, f * 2, kernel_size=2, stride=2)
            self.att2 = AttentionGate3D(f * 2, f * 2, f)
            self.dec2 = ConvBlock3D(f * 4, f * 2)

            self.up1 = nn.ConvTranspose3d(f * 2, f, kernel_size=2, stride=2)
            self.att1 = AttentionGate3D(f, f, f // 2)
            self.dec1 = ConvBlock3D(f * 2, f)

            # Output
            self.output_conv = nn.Conv3d(f, num_classes, kernel_size=1)

            # Pooling
            self.pool = nn.MaxPool3d(kernel_size=2, stride=2)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            # Encoder
            e1 = self.enc1(x)
            e2 = self.enc2(self.pool(e1))
            e3 = self.enc3(self.pool(e2))
            e4 = self.enc4(self.pool(e3))

            # Bottleneck
            b = self.bottleneck(self.pool(e4))

            # Decoder with attention gates
            d4 = self.up4(b)
            d4 = self._match_and_cat(d4, self.att4(d4, e4))
            d4 = self.dec4(d4)

            d3 = self.up3(d4)
            d3 = self._match_and_cat(d3, self.att3(d3, e3))
            d3 = self.dec3(d3)

            d2 = self.up2(d3)
            d2 = self._match_and_cat(d2, self.att2(d2, e2))
            d2 = self.dec2(d2)

            d1 = self.up1(d2)
            d1 = self._match_and_cat(d1, self.att1(d1, e1))
            d1 = self.dec1(d1)

            return self.output_conv(d1)

        def _match_and_cat(self, upsampled: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
            """Match spatial dimensions and concatenate."""
            if upsampled.shape[2:] != skip.shape[2:]:
                upsampled = F.interpolate(upsampled, size=skip.shape[2:],
                                          mode='trilinear', align_corners=False)
            return torch.cat([upsampled, skip], dim=1)

    class VesselSegmentationModel:
        """High-level interface for coronary artery segmentation."""

        VESSEL_LABELS = {
            0: "Background",
            1: "Left Main (LM)",
            2: "Left Anterior Descending (LAD)",
            3: "Left Circumflex (LCx)",
            4: "Right Coronary Artery (RCA)",
            5: "Other Vessels",
        }

        def __init__(self, model_path: Optional[str] = None, device: str = "cpu"):
            self.device = torch.device(device)
            self.model = UNet3D(in_channels=1, num_classes=6).to(self.device)

            if model_path:
                state_dict = torch.load(model_path, map_location=self.device)
                self.model.load_state_dict(state_dict)
                logger.info(f"Loaded model from {model_path}")

            self.model.eval()

        def predict(self, volume: np.ndarray, threshold: float = 0.5,
                    patch_size: Tuple[int, ...] = (64, 128, 128),
                    overlap: float = 0.25) -> np.ndarray:
            """Run sliding window inference on a 3D volume.

            Args:
                volume: 3D numpy array (D, H, W), normalized to [0, 1]
                threshold: Probability threshold for binary segmentation
                patch_size: Size of 3D patches for inference
                overlap: Overlap fraction between patches

            Returns:
                Segmentation mask (D, H, W) with vessel labels
            """
            volume = self._pad_volume(volume, patch_size)
            output = np.zeros((6,) + volume.shape, dtype=np.float32)
            count = np.zeros(volume.shape, dtype=np.float32)

            stride = [int(p * (1 - overlap)) for p in patch_size]

            with torch.no_grad():
                for z in range(0, volume.shape[0] - patch_size[0] + 1, stride[0]):
                    for y in range(0, volume.shape[1] - patch_size[1] + 1, stride[1]):
                        for x in range(0, volume.shape[2] - patch_size[2] + 1, stride[2]):
                            patch = volume[
                                z:z + patch_size[0],
                                y:y + patch_size[1],
                                x:x + patch_size[2],
                            ]
                            tensor = torch.from_numpy(patch).float().unsqueeze(0).unsqueeze(0)
                            tensor = tensor.to(self.device)

                            pred = self.model(tensor)
                            pred = torch.softmax(pred, dim=1)
                            pred = pred.squeeze(0).cpu().numpy()

                            output[
                                :,
                                z:z + patch_size[0],
                                y:y + patch_size[1],
                                x:x + patch_size[2],
                            ] += pred
                            count[
                                z:z + patch_size[0],
                                y:y + patch_size[1],
                                x:x + patch_size[2],
                            ] += 1

            count = np.maximum(count, 1)
            output /= count[np.newaxis, ...]

            # Argmax for multi-class
            segmentation = np.argmax(output, axis=0)
            return segmentation.astype(np.uint8)

        def _pad_volume(self, volume: np.ndarray, patch_size: Tuple[int, ...]) -> np.ndarray:
            """Pad volume to be divisible by patch size."""
            pad_widths = []
            for i, ps in enumerate(patch_size):
                remainder = volume.shape[i] % ps
                if remainder != 0:
                    pad_widths.append((0, ps - remainder))
                else:
                    pad_widths.append((0, 0))
            return np.pad(volume, pad_widths, mode='constant', constant_values=0)

        def extract_vessel_metrics(self, segmentation: np.ndarray,
                                   spacing: Tuple[float, ...] = (0.5, 0.5, 0.5)) -> List[Dict]:
            """Extract per-vessel measurements from segmentation mask."""
            from scipy.ndimage import label as ndimage_label
            from skimage.measure import regionprops

            voxel_volume = np.prod(spacing)
            vessels = []

            for label_id in range(1, 6):
                mask = (segmentation == label_id).astype(np.uint8)
                if mask.sum() == 0:
                    continue

                labeled, n_components = ndimage_label(mask)
                for region in regionprops(labeled):
                    if region.area < 50:  # Skip tiny fragments
                        continue

                    bbox = region.bbox
                    extent = [
                        (bbox[i + 3] - bbox[i]) * spacing[i]
                        for i in range(3)
                    ]
                    length = max(extent)

                    vessels.append({
                        "vessel_id": f"v{label_id}_{region.label}",
                        "vessel_name": self.VESSEL_LABELS.get(label_id, "Unknown"),
                        "label": label_id,
                        "volume_mm3": round(region.area * voxel_volume, 2),
                        "length_mm": round(length, 2),
                        "mean_diameter_mm": round(2 * np.sqrt(region.area * voxel_volume / (np.pi * max(length, 1))), 2),
                        "min_diameter_mm": round(min(extent), 2),
                        "max_diameter_mm": round(max(extent), 2),
                    })

            return vessels

else:
    # Fallback when PyTorch is not available
    class VesselSegmentationModel:
        VESSEL_LABELS = {
            0: "Background",
            1: "Left Main (LM)",
            2: "Left Anterior Descending (LAD)",
            3: "Left Circumflex (LCx)",
            4: "Right Coronary Artery (RCA)",
            5: "Other Vessels",
        }

        def __init__(self, model_path=None, device="cpu"):
            logger.warning("PyTorch not available. Using dummy segmentation.")

        def predict(self, volume, threshold=0.5, **kwargs):
            # Return a dummy segmentation based on intensity thresholding
            seg = np.zeros_like(volume, dtype=np.uint8)
            high = volume > np.percentile(volume, 85)
            seg[high] = 1
            return seg

        def extract_vessel_metrics(self, segmentation, spacing=(0.5, 0.5, 0.5)):
            return []
