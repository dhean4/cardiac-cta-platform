from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class PipelineStatus(str, Enum):
    PENDING = "pending"
    INGESTING = "ingesting"
    NORMALIZING = "normalizing"
    QC_RUNNING = "qc_running"
    SEGMENTING = "segmenting"
    EXTRACTING_CENTERLINES = "extracting_centerlines"
    LABELING_VESSELS = "labeling_vessels"
    GENERATING_GEOMETRY = "generating_geometry"
    VALIDATING = "validating"
    COMPLETED = "completed"
    FAILED = "failed"


class QCStatus(str, Enum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


# --- Study ---
class StudyCreate(BaseModel):
    patient_id: str
    study_description: Optional[str] = None


class StudyResponse(BaseModel):
    id: str
    patient_id: str
    study_date: Optional[str] = None
    study_description: Optional[str] = None
    modality: Optional[str] = None
    num_slices: int = 0
    pipeline_status: PipelineStatus = PipelineStatus.PENDING
    created_at: datetime
    updated_at: Optional[datetime] = None


class StudyListResponse(BaseModel):
    studies: List[StudyResponse]
    total: int


# --- DICOM ---
class DICOMMetadata(BaseModel):
    patient_id: str
    patient_name: Optional[str] = None
    study_date: Optional[str] = None
    study_description: Optional[str] = None
    series_description: Optional[str] = None
    modality: str = "CT"
    manufacturer: Optional[str] = None
    slice_thickness: Optional[float] = None
    pixel_spacing: Optional[List[float]] = None
    image_orientation: Optional[List[float]] = None
    rows: int = 0
    columns: int = 0
    num_slices: int = 0
    kvp: Optional[float] = None
    exposure: Optional[float] = None


class DICOMUploadResponse(BaseModel):
    study_id: str
    metadata: DICOMMetadata
    message: str


# --- Quality Control ---
class QCMetric(BaseModel):
    name: str
    value: float
    threshold: float
    status: QCStatus
    description: str


class QCReport(BaseModel):
    study_id: str
    overall_status: QCStatus
    metrics: List[QCMetric]
    snr: float
    contrast_enhancement: float
    motion_score: float
    coverage_complete: bool
    artifacts_detected: List[str]
    recommendations: List[str]
    timestamp: datetime


# --- Segmentation ---
class SegmentationRequest(BaseModel):
    study_id: str
    model_name: str = "unet3d_coronary"
    threshold: float = 0.5
    post_processing: bool = True


class VesselSegment(BaseModel):
    vessel_id: str
    vessel_name: str
    label: int
    volume_mm3: float
    length_mm: float
    mean_diameter_mm: float
    min_diameter_mm: float
    max_diameter_mm: float
    stenosis_percent: Optional[float] = None


class SegmentationResult(BaseModel):
    study_id: str
    model_name: str
    vessels: List[VesselSegment]
    total_vessel_volume_mm3: float
    processing_time_seconds: float
    dice_score: Optional[float] = None
    mask_path: str


# --- Centerline ---
class CenterlinePoint(BaseModel):
    x: float
    y: float
    z: float
    radius: float
    vessel_label: int


class CenterlineResult(BaseModel):
    study_id: str
    vessel_name: str
    points: List[CenterlinePoint]
    length_mm: float
    tortuosity: float
    curvature_stats: Dict[str, float]


# --- Geometry / CFD ---
class GeometryRequest(BaseModel):
    study_id: str
    output_format: str = "stl"  # stl, vtk, vtp
    smooth_iterations: int = 50
    decimation_ratio: float = 0.5


class GeometryResult(BaseModel):
    study_id: str
    vessel_name: str
    mesh_path: str
    num_vertices: int
    num_faces: int
    surface_area_mm2: float
    volume_mm3: float
    format: str


class HemodynamicParams(BaseModel):
    study_id: str
    inlet_velocity: float = 0.3  # m/s
    outlet_pressure: float = 80.0  # mmHg
    blood_viscosity: float = 0.0035  # Pa.s
    blood_density: float = 1060.0  # kg/m3


# --- Validation ---
class ValidationMetric(BaseModel):
    metric_name: str
    value: float
    reference_value: Optional[float] = None


class ValidationReport(BaseModel):
    study_id: str
    dice_coefficient: float
    hausdorff_distance_mm: float
    average_surface_distance_mm: float
    sensitivity: float
    specificity: float
    centerline_overlap: float
    vessel_metrics: List[Dict[str, Any]]
    clinical_consistency_score: float
    timestamp: datetime


# --- Pipeline ---
class PipelineRunRequest(BaseModel):
    study_id: str
    steps: List[str] = ["ingest", "normalize", "qc", "segment", "centerline", "label", "geometry", "validate"]
    config_overrides: Optional[Dict[str, Any]] = None


class PipelineStepResult(BaseModel):
    step_name: str
    status: str
    duration_seconds: float
    details: Optional[Dict[str, Any]] = None


class PipelineRunResponse(BaseModel):
    study_id: str
    pipeline_id: str
    status: PipelineStatus
    steps_completed: List[PipelineStepResult]
    current_step: Optional[str] = None
    progress_percent: float = 0.0
    started_at: datetime
    completed_at: Optional[datetime] = None


# --- Dashboard ---
class DashboardStats(BaseModel):
    total_studies: int
    studies_completed: int
    studies_in_progress: int
    studies_failed: int
    avg_processing_time_minutes: float
    avg_dice_score: float
    model_accuracy: float
