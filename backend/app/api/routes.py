"""
FastAPI routes for the Cardiac CTA Processing Platform.
"""

import os
import uuid
import shutil
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks, Query
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.database import get_db, Study, QCResult, SegmentationRun, PipelineRun, CenterlineRun, GeometryRun, ValidationRun
from app.schemas.schemas import (
    StudyResponse, StudyListResponse, DICOMUploadResponse, QCReport,
    SegmentationRequest, SegmentationResult, PipelineRunRequest,
    PipelineRunResponse, PipelineStatus, GeometryRequest, DashboardStats,
    ValidationReport,
)
from app.services.pipeline_orchestrator import PipelineOrchestrator

logger = logging.getLogger(__name__)
router = APIRouter()

orchestrator = PipelineOrchestrator()


# ─── Studies ────────────────────────────────────────────────────────────

@router.get("/studies", response_model=StudyListResponse)
async def list_studies(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List all studies with optional status filter."""
    query = db.query(Study)
    if status:
        query = query.filter(Study.pipeline_status == status)

    total = query.count()
    studies = query.order_by(Study.created_at.desc()).offset(skip).limit(limit).all()

    return StudyListResponse(
        studies=[
            StudyResponse(
                id=s.id,
                patient_id=s.patient_id,
                study_date=s.study_date,
                study_description=s.study_description,
                modality=s.modality,
                num_slices=s.num_slices,
                pipeline_status=s.pipeline_status,
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
            for s in studies
        ],
        total=total,
    )


@router.get("/studies/{study_id}")
async def get_study(study_id: str, db: Session = Depends(get_db)):
    """Get study details."""
    study = db.query(Study).filter(Study.id == study_id).first()
    if not study:
        raise HTTPException(status_code=404, detail="Study not found")
    return StudyResponse(
        id=study.id,
        patient_id=study.patient_id,
        study_date=study.study_date,
        study_description=study.study_description,
        modality=study.modality,
        num_slices=study.num_slices,
        pipeline_status=study.pipeline_status,
        created_at=study.created_at,
        updated_at=study.updated_at,
    )


# ─── DICOM Upload ──────────────────────────────────────────────────────

@router.post("/upload/dicom")
async def upload_dicom(
    files: List[UploadFile] = File(...),
    patient_id: str = Query(...),
    db: Session = Depends(get_db),
):
    """Upload DICOM files for a new study."""
    study_id = str(uuid.uuid4())
    upload_dir = settings.UPLOAD_DIR / study_id / "dicom"
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Save uploaded files
    saved_count = 0
    for file in files:
        file_path = upload_dir / file.filename
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
        saved_count += 1

    # Create study record
    study = Study(
        id=study_id,
        patient_id=patient_id,
        pipeline_status="pending",
        dicom_path=str(upload_dir),
        num_slices=saved_count,
    )
    db.add(study)
    db.commit()

    return {
        "study_id": study_id,
        "files_uploaded": saved_count,
        "message": f"Successfully uploaded {saved_count} DICOM files",
    }


@router.post("/upload/volume")
async def upload_volume(
    file: UploadFile = File(...),
    patient_id: str = Query(...),
    db: Session = Depends(get_db),
):
    """Upload a preprocessed volume (NIfTI or numpy)."""
    study_id = str(uuid.uuid4())
    upload_dir = settings.UPLOAD_DIR / study_id
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_path = upload_dir / file.filename
    with open(file_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # If numpy, also save as raw_volume.npy
    if file.filename.endswith(".npy"):
        shutil.copy(str(file_path), str(upload_dir / "raw_volume.npy"))

    study = Study(
        id=study_id,
        patient_id=patient_id,
        pipeline_status="pending",
        dicom_path=str(upload_dir),
    )
    db.add(study)
    db.commit()

    return {
        "study_id": study_id,
        "filename": file.filename,
        "message": "Volume uploaded successfully",
    }


# ─── Pipeline Execution ────────────────────────────────────────────────

@router.post("/pipeline/run")
async def run_pipeline(
    request: PipelineRunRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Start the full processing pipeline for a study."""
    study = db.query(Study).filter(Study.id == request.study_id).first()
    if not study:
        raise HTTPException(status_code=404, detail="Study not found")

    pipeline_id = str(uuid.uuid4())
    pipeline_run = PipelineRun(
        id=pipeline_id,
        study_id=request.study_id,
        status="running",
        config={"steps": request.steps},
    )
    db.add(pipeline_run)

    study.pipeline_status = "ingesting"
    db.commit()

    # Run pipeline in background
    background_tasks.add_task(
        _execute_pipeline, request.study_id, pipeline_id, request.steps, db
    )

    return {
        "pipeline_id": pipeline_id,
        "study_id": request.study_id,
        "status": "started",
        "steps": request.steps,
        "message": "Pipeline started. Use /pipeline/status to track progress.",
    }


@router.get("/pipeline/status/{pipeline_id}")
async def get_pipeline_status(pipeline_id: str, db: Session = Depends(get_db)):
    """Get pipeline execution status."""
    pipeline = db.query(PipelineRun).filter(PipelineRun.id == pipeline_id).first()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline run not found")

    return {
        "pipeline_id": pipeline.id,
        "study_id": pipeline.study_id,
        "status": pipeline.status,
        "current_step": pipeline.current_step,
        "progress_percent": pipeline.progress_percent,
        "steps_completed": pipeline.steps_completed,
        "started_at": pipeline.started_at,
        "completed_at": pipeline.completed_at,
    }


# ─── Individual Pipeline Steps ─────────────────────────────────────────

@router.post("/pipeline/{study_id}/normalize")
async def run_normalization(study_id: str, db: Session = Depends(get_db)):
    """Run normalization on an ingested study."""
    result = orchestrator.run_single_step(study_id, "normalize")
    return result


@router.get("/pipeline/{study_id}/qc")
async def get_qc_report(study_id: str, db: Session = Depends(get_db)):
    """Get or run QC report for a study."""
    # Check for existing QC result
    qc = db.query(QCResult).filter(QCResult.study_id == study_id).order_by(QCResult.created_at.desc()).first()
    if qc:
        return {
            "study_id": study_id,
            "overall_status": qc.overall_status,
            "snr": qc.snr,
            "contrast_enhancement": qc.contrast_enhancement,
            "motion_score": qc.motion_score,
            "coverage_complete": qc.coverage_complete,
            "artifacts_detected": qc.artifacts,
            "recommendations": qc.recommendations,
            "metrics": qc.metrics,
        }

    # Run QC
    result = orchestrator.run_single_step(study_id, "qc")

    # Save to DB
    qc_result = QCResult(
        study_id=study_id,
        overall_status=result.get("details", result).get("overall_status", "unknown"),
        snr=result.get("details", result).get("snr"),
        contrast_enhancement=result.get("details", result).get("contrast_enhancement"),
        motion_score=result.get("details", result).get("motion_score"),
        coverage_complete=result.get("details", result).get("coverage_complete", False),
        artifacts=result.get("details", result).get("artifacts_detected", []),
        recommendations=result.get("details", result).get("recommendations", []),
        metrics=result.get("details", result).get("metrics", []),
    )
    db.add(qc_result)
    db.commit()

    return result


@router.post("/pipeline/{study_id}/segment")
async def run_segmentation(
    study_id: str,
    request: Optional[SegmentationRequest] = None,
    db: Session = Depends(get_db),
):
    """Run segmentation on a study."""
    result = orchestrator.run_single_step(study_id, "segment")

    seg_run = SegmentationRun(
        study_id=study_id,
        model_name="unet3d_coronary",
        mask_path=result.get("mask_path", ""),
        vessels=result.get("vessels", []),
        status="completed",
    )
    db.add(seg_run)
    db.commit()

    return result


@router.post("/pipeline/{study_id}/centerline")
async def run_centerline(study_id: str, db: Session = Depends(get_db)):
    """Extract centerlines for a study."""
    result = orchestrator.run_single_step(study_id, "centerline")
    return result


@router.post("/pipeline/{study_id}/geometry")
async def generate_geometry(
    study_id: str,
    request: Optional[GeometryRequest] = None,
    db: Session = Depends(get_db),
):
    """Generate CFD-ready geometry."""
    result = orchestrator.run_single_step(study_id, "geometry")
    return result


# ─── Results & Visualization ───────────────────────────────────────────

@router.get("/results/{study_id}/segmentation")
async def get_segmentation_result(study_id: str, db: Session = Depends(get_db)):
    """Get segmentation results for a study."""
    seg = db.query(SegmentationRun).filter(
        SegmentationRun.study_id == study_id
    ).order_by(SegmentationRun.created_at.desc()).first()

    if not seg:
        raise HTTPException(status_code=404, detail="No segmentation found for this study")

    return {
        "study_id": study_id,
        "model_name": seg.model_name,
        "vessels": seg.vessels,
        "total_vessel_volume": seg.total_vessel_volume,
        "processing_time": seg.processing_time,
        "dice_score": seg.dice_score,
        "mask_path": seg.mask_path,
    }


@router.get("/results/{study_id}/volume-slice/{axis}/{index}")
async def get_volume_slice(
    study_id: str,
    axis: str,
    index: int,
    volume_type: str = Query("normalized", enum=["raw", "normalized", "segmentation"]),
):
    """Get a 2D slice from a 3D volume for visualization."""
    if volume_type == "raw":
        vol_path = settings.UPLOAD_DIR / study_id / "raw_volume.npy"
    elif volume_type == "normalized":
        vol_path = settings.PROCESSED_DIR / study_id / "normalized_volume.npy"
    elif volume_type == "segmentation":
        vol_path = settings.RESULTS_DIR / study_id / "segmentation.npy"
    else:
        raise HTTPException(status_code=400, detail="Invalid volume type")

    if not vol_path.exists():
        raise HTTPException(status_code=404, detail=f"Volume not found: {volume_type}")

    import numpy as np
    volume = np.load(str(vol_path))

    if axis == "axial":
        idx = min(index, volume.shape[0] - 1)
        slice_data = volume[idx, :, :]
    elif axis == "coronal":
        idx = min(index, volume.shape[1] - 1)
        slice_data = volume[:, idx, :]
    elif axis == "sagittal":
        idx = min(index, volume.shape[2] - 1)
        slice_data = volume[:, :, idx]
    else:
        raise HTTPException(status_code=400, detail="Invalid axis. Use axial, coronal, or sagittal")

    # Normalize to 0-255 for display
    if slice_data.max() > slice_data.min():
        slice_normalized = ((slice_data - slice_data.min()) / (slice_data.max() - slice_data.min()) * 255).astype(np.uint8)
    else:
        slice_normalized = np.zeros_like(slice_data, dtype=np.uint8)

    # Convert to PNG
    from PIL import Image
    import io
    from fastapi.responses import StreamingResponse

    img = Image.fromarray(slice_normalized)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    return StreamingResponse(buf, media_type="image/png")


@router.get("/results/{study_id}/volume-info")
async def get_volume_info(study_id: str):
    """Get volume dimensions for the viewer."""
    import numpy as np

    info = {}
    for vol_type, subdir in [("raw", settings.UPLOAD_DIR), ("normalized", settings.PROCESSED_DIR), ("segmentation", settings.RESULTS_DIR)]:
        if vol_type == "segmentation":
            path = subdir / study_id / "segmentation.npy"
        elif vol_type == "raw":
            path = subdir / study_id / "raw_volume.npy"
        else:
            path = subdir / study_id / "normalized_volume.npy"

        if path.exists():
            vol = np.load(str(path))
            info[vol_type] = {
                "shape": list(vol.shape),
                "min": float(vol.min()),
                "max": float(vol.max()),
                "dtype": str(vol.dtype),
            }

    if not info:
        raise HTTPException(status_code=404, detail="No volumes found for this study")

    return {"study_id": study_id, "volumes": info}


@router.get("/results/{study_id}/geometry/{vessel_name}")
async def download_geometry(study_id: str, vessel_name: str, format: str = Query("stl")):
    """Download vessel geometry file."""
    geom_dir = settings.RESULTS_DIR / study_id / "geometry"
    file_path = geom_dir / f"{vessel_name}.{format}"

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Geometry file not found")

    return FileResponse(str(file_path), filename=f"{vessel_name}.{format}")


# ─── Validation ────────────────────────────────────────────────────────

@router.get("/results/{study_id}/validation")
async def get_validation_report(study_id: str, db: Session = Depends(get_db)):
    """Get validation report for a study."""
    val = db.query(ValidationRun).filter(
        ValidationRun.study_id == study_id
    ).order_by(ValidationRun.created_at.desc()).first()

    if not val:
        raise HTTPException(status_code=404, detail="No validation found")

    return {
        "study_id": study_id,
        "dice_coefficient": val.dice_coefficient,
        "hausdorff_distance": val.hausdorff_distance,
        "avg_surface_distance": val.avg_surface_distance,
        "sensitivity": val.sensitivity,
        "specificity": val.specificity,
        "centerline_overlap": val.centerline_overlap,
        "clinical_consistency": val.clinical_consistency,
        "vessel_metrics": val.vessel_metrics,
    }


# ─── Dashboard ─────────────────────────────────────────────────────────

@router.get("/dashboard/stats")
async def get_dashboard_stats(db: Session = Depends(get_db)):
    """Get dashboard statistics."""
    total = db.query(Study).count()
    completed = db.query(Study).filter(Study.pipeline_status == "completed").count()
    in_progress = db.query(Study).filter(
        Study.pipeline_status.notin_(["completed", "failed", "pending"])
    ).count()
    failed = db.query(Study).filter(Study.pipeline_status == "failed").count()

    # Compute average metrics
    validations = db.query(ValidationRun).filter(ValidationRun.dice_coefficient.isnot(None)).all()
    avg_dice = sum(v.dice_coefficient for v in validations) / max(len(validations), 1)

    return DashboardStats(
        total_studies=total,
        studies_completed=completed,
        studies_in_progress=in_progress,
        studies_failed=failed,
        avg_processing_time_minutes=0.0,
        avg_dice_score=round(avg_dice, 4),
        model_accuracy=round(avg_dice * 100, 2),
    )


# ─── Background task ───────────────────────────────────────────────────

def _execute_pipeline(study_id: str, pipeline_id: str, steps: List[str], db: Session):
    """Execute pipeline in background."""
    try:
        dicom_path = str(settings.UPLOAD_DIR / study_id / "dicom")
        if not Path(dicom_path).exists():
            dicom_path = str(settings.UPLOAD_DIR / study_id)

        results = orchestrator.run_full_pipeline(dicom_path, steps)

        # Update DB
        pipeline = db.query(PipelineRun).filter(PipelineRun.id == pipeline_id).first()
        if pipeline:
            pipeline.status = results.get("status", "completed")
            pipeline.steps_completed = results.get("steps_completed", [])
            pipeline.progress_percent = results.get("progress_percent", 100)
            pipeline.completed_at = datetime.utcnow()

        study = db.query(Study).filter(Study.id == study_id).first()
        if study:
            study.pipeline_status = results.get("status", "completed")
            study.updated_at = datetime.utcnow()

        db.commit()

    except Exception as e:
        logger.error(f"Background pipeline failed: {e}", exc_info=True)
        pipeline = db.query(PipelineRun).filter(PipelineRun.id == pipeline_id).first()
        if pipeline:
            pipeline.status = "failed"
            pipeline.completed_at = datetime.utcnow()
        study = db.query(Study).filter(Study.id == study_id).first()
        if study:
            study.pipeline_status = "failed"
        db.commit()
