from sqlalchemy import create_engine, Column, String, Integer, Float, DateTime, Boolean, JSON, Text, Enum as SAEnum
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import uuid

from app.core.config import settings

engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def generate_uuid():
    return str(uuid.uuid4())


class Study(Base):
    __tablename__ = "studies"

    id = Column(String, primary_key=True, default=generate_uuid)
    patient_id = Column(String, nullable=False, index=True)
    patient_name = Column(String, nullable=True)
    study_date = Column(String, nullable=True)
    study_description = Column(String, nullable=True)
    series_description = Column(String, nullable=True)
    modality = Column(String, default="CT")
    manufacturer = Column(String, nullable=True)
    num_slices = Column(Integer, default=0)
    pixel_spacing = Column(JSON, nullable=True)
    slice_thickness = Column(Float, nullable=True)
    dicom_path = Column(String, nullable=True)
    normalized_path = Column(String, nullable=True)
    pipeline_status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)


class QCResult(Base):
    __tablename__ = "qc_results"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    overall_status = Column(String, default="pending")
    snr = Column(Float, nullable=True)
    contrast_enhancement = Column(Float, nullable=True)
    motion_score = Column(Float, nullable=True)
    coverage_complete = Column(Boolean, default=False)
    artifacts = Column(JSON, default=list)
    recommendations = Column(JSON, default=list)
    metrics = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)


class SegmentationRun(Base):
    __tablename__ = "segmentation_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    model_name = Column(String, nullable=False)
    mask_path = Column(String, nullable=True)
    vessels = Column(JSON, default=list)
    total_vessel_volume = Column(Float, nullable=True)
    processing_time = Column(Float, nullable=True)
    dice_score = Column(Float, nullable=True)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class CenterlineRun(Base):
    __tablename__ = "centerline_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    centerlines = Column(JSON, default=list)
    vessel_labels = Column(JSON, default=dict)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class GeometryRun(Base):
    __tablename__ = "geometry_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    meshes = Column(JSON, default=list)
    output_format = Column(String, default="stl")
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class ValidationRun(Base):
    __tablename__ = "validation_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    dice_coefficient = Column(Float, nullable=True)
    hausdorff_distance = Column(Float, nullable=True)
    avg_surface_distance = Column(Float, nullable=True)
    sensitivity = Column(Float, nullable=True)
    specificity = Column(Float, nullable=True)
    centerline_overlap = Column(Float, nullable=True)
    clinical_consistency = Column(Float, nullable=True)
    vessel_metrics = Column(JSON, default=list)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    study_id = Column(String, nullable=False, index=True)
    status = Column(String, default="pending")
    current_step = Column(String, nullable=True)
    progress_percent = Column(Float, default=0.0)
    steps_completed = Column(JSON, default=list)
    config = Column(JSON, default=dict)
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)


# Create all tables
Base.metadata.create_all(bind=engine)
