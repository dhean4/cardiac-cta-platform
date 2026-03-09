import { useState, useEffect, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Play, CheckCircle, XCircle, Clock, AlertTriangle, Eye,
  Download, RefreshCw, Activity, Heart, Layers, Box
} from 'lucide-react';
import {
  getStudy, runPipeline, getPipelineStatus, getQCReport,
  getSegmentationResult, getValidationReport
} from '../services/api';

const PIPELINE_STEPS = [
  { key: 'ingest', name: 'DICOM Ingestion', desc: 'Parse and load DICOM files', icon: Layers },
  { key: 'normalize', name: 'Normalization', desc: 'Resample, window, crop cardiac region', icon: RefreshCw },
  { key: 'qc', name: 'Quality Control', desc: 'SNR, contrast, motion, artifact checks', icon: AlertTriangle },
  { key: 'segment', name: 'Vessel Segmentation', desc: '3D U-Net coronary artery segmentation', icon: Heart },
  { key: 'centerline', name: 'Centerline Extraction', desc: 'Skeletonization and spline fitting', icon: Activity },
  { key: 'label', name: 'Vessel Labeling', desc: 'LM, LAD, LCx, RCA identification', icon: Layers },
  { key: 'geometry', name: 'CFD Geometry', desc: 'STL/VTK mesh generation', icon: Box },
  { key: 'validate', name: 'Validation', desc: 'Dice, Hausdorff, clinical consistency', icon: CheckCircle },
];

export default function StudyDetail() {
  const { studyId } = useParams();
  const [study, setStudy] = useState(null);
  const [pipelineId, setPipelineId] = useState(null);
  const [pipelineStatus, setPipelineStatus] = useState(null);
  const [qcReport, setQcReport] = useState(null);
  const [segResult, setSegResult] = useState(null);
  const [validation, setValidation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [activeTab, setActiveTab] = useState('pipeline');
  const pollRef = useRef(null);

  useEffect(() => {
    loadStudy();
    return () => { if (pollRef.current) clearInterval(pollRef.current); };
  }, [studyId]);

  const loadStudy = async () => {
    try {
      const res = await getStudy(studyId);
      setStudy(res.data);

      // Load existing results
      try { const qc = await getQCReport(studyId); setQcReport(qc.data); } catch {}
      try { const seg = await getSegmentationResult(studyId); setSegResult(seg.data); } catch {}
      try { const val = await getValidationReport(studyId); setValidation(val.data); } catch {}
    } catch (err) {
      console.error('Failed to load study:', err);
    }
    setLoading(false);
  };

  const startPipeline = async () => {
    setRunning(true);
    try {
      const res = await runPipeline(studyId, PIPELINE_STEPS.map(s => s.key));
      setPipelineId(res.data.pipeline_id);

      // Poll for status
      pollRef.current = setInterval(async () => {
        try {
          const status = await getPipelineStatus(res.data.pipeline_id);
          setPipelineStatus(status.data);

          if (status.data.status === 'completed' || status.data.status === 'failed') {
            clearInterval(pollRef.current);
            setRunning(false);
            loadStudy(); // Refresh
          }
        } catch {}
      }, 2000);
    } catch (err) {
      setRunning(false);
      console.error('Failed to start pipeline:', err);
    }
  };

  if (loading) {
    return <div className="loading-overlay"><div className="spinner" /><p>Loading study...</p></div>;
  }

  if (!study) {
    return <div className="loading-overlay"><p>Study not found</p></div>;
  }

  const completedSteps = pipelineStatus?.steps_completed?.map(s => s.step_name) || [];
  const currentStep = pipelineStatus?.current_step;
  const progress = pipelineStatus?.progress_percent || 0;

  return (
    <div>
      <div className="page-header">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h2>Study: {study.patient_id}</h2>
            <p>{study.study_description || 'Cardiac CT Angiography'} &middot; {study.num_slices} slices</p>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            {study.pipeline_status === 'completed' && (
              <Link to={`/viewer/${studyId}`} className="btn btn-success">
                <Eye size={16} /> Open Viewer
              </Link>
            )}
            <button className="btn btn-primary" onClick={startPipeline} disabled={running}>
              {running ? (
                <><div className="spinner" /> Processing...</>
              ) : (
                <><Play size={16} /> Run Pipeline</>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Study Info Cards */}
      <div className="stats-grid" style={{ marginBottom: 24 }}>
        <div className="stat-card">
          <div className="stat-label">Status</div>
          <div style={{ marginTop: 4 }}><StatusBadge status={study.pipeline_status} /></div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Modality</div>
          <div className="stat-value" style={{ fontSize: 24 }}>{study.modality || 'CT'}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Slices</div>
          <div className="stat-value" style={{ fontSize: 24 }}>{study.num_slices}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Created</div>
          <div style={{ fontSize: 14, marginTop: 8 }}>{new Date(study.created_at).toLocaleString()}</div>
        </div>
      </div>

      {/* Progress bar */}
      {running && (
        <div className="card" style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
            <span style={{ fontSize: 13, fontWeight: 600 }}>Pipeline Progress</span>
            <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>{progress.toFixed(0)}%</span>
          </div>
          <div className="progress-bar">
            <div className="progress-fill" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="tabs">
        {['pipeline', 'qc', 'segmentation', 'validation'].map(tab => (
          <button key={tab} className={`tab ${activeTab === tab ? 'active' : ''}`}
                  onClick={() => setActiveTab(tab)}>
            {tab.charAt(0).toUpperCase() + tab.slice(1)}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {activeTab === 'pipeline' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Processing Pipeline</span>
          </div>
          <div className="pipeline-steps">
            {PIPELINE_STEPS.map((step) => {
              const isCompleted = completedSteps.includes(step.key);
              const isActive = currentStep === step.key;
              const isFailed = pipelineStatus?.status === 'failed' && isActive;
              const Icon = step.icon;

              let stepClass = '';
              if (isCompleted) stepClass = 'completed';
              else if (isActive) stepClass = 'active';
              else if (isFailed) stepClass = 'failed';

              return (
                <div key={step.key} className={`pipeline-step ${stepClass}`}>
                  <div className="step-icon" style={{
                    background: isCompleted ? 'rgba(16,185,129,0.15)' :
                                isActive ? 'rgba(59,130,246,0.15)' :
                                'rgba(100,116,139,0.1)',
                    color: isCompleted ? 'var(--success)' :
                           isActive ? 'var(--accent)' :
                           'var(--text-muted)',
                  }}>
                    {isCompleted ? <CheckCircle size={18} /> :
                     isActive ? <div className="spinner" /> :
                     isFailed ? <XCircle size={18} /> :
                     <Icon size={18} />}
                  </div>
                  <div className="step-info">
                    <div className="step-name">{step.name}</div>
                    <div className="step-desc">{step.desc}</div>
                  </div>
                  {isCompleted && (
                    <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                      {pipelineStatus?.steps_completed?.find(s => s.step_name === step.key)?.duration_seconds?.toFixed(1)}s
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {activeTab === 'qc' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Quality Control Report</span>
            {qcReport && <StatusBadge status={qcReport.overall_status} />}
          </div>
          {qcReport ? (
            <div>
              {qcReport.metrics?.map((metric, i) => (
                <div key={i} className="qc-metric">
                  <div>
                    <div className="qc-metric-name">{metric.name}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{metric.description}</div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span className="qc-metric-value">{metric.value}</span>
                    <StatusBadge status={metric.status} />
                  </div>
                </div>
              ))}

              {qcReport.artifacts_detected?.length > 0 && (
                <div style={{ marginTop: 20 }}>
                  <h4 style={{ fontSize: 14, marginBottom: 8 }}>Artifacts Detected</h4>
                  {qcReport.artifacts_detected.map((a, i) => (
                    <div key={i} className="badge badge-danger" style={{ marginRight: 8, marginBottom: 4 }}>{a}</div>
                  ))}
                </div>
              )}

              {qcReport.recommendations?.length > 0 && (
                <div style={{ marginTop: 20 }}>
                  <h4 style={{ fontSize: 14, marginBottom: 8 }}>Recommendations</h4>
                  {qcReport.recommendations.map((r, i) => (
                    <div key={i} style={{
                      padding: '8px 12px', background: 'rgba(245,158,11,0.1)', borderRadius: 6,
                      fontSize: 13, color: 'var(--warning)', marginBottom: 6
                    }}>
                      <AlertTriangle size={12} style={{ display: 'inline', marginRight: 6 }} />{r}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p style={{ color: 'var(--text-muted)', padding: '20px 0' }}>
              QC report not yet available. Run the pipeline first.
            </p>
          )}
        </div>
      )}

      {activeTab === 'segmentation' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Segmentation Results</span>
          </div>
          {segResult?.vessels?.length > 0 ? (
            <div>
              <div className="stats-grid" style={{ marginBottom: 20 }}>
                <div className="stat-card">
                  <div className="stat-label">Total Vessel Volume</div>
                  <div className="stat-value" style={{ fontSize: 20 }}>
                    {segResult.total_vessel_volume?.toFixed(1)} mm&sup3;
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Vessels Detected</div>
                  <div className="stat-value" style={{ fontSize: 20 }}>
                    {segResult.vessels.length}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Model</div>
                  <div style={{ fontSize: 14, marginTop: 8 }}>{segResult.model_name}</div>
                </div>
              </div>

              {segResult.vessels.map((vessel, i) => (
                <div key={i} className="vessel-item">
                  <div className="vessel-color" style={{
                    background: ['#ef4444', '#3b82f6', '#10b981', '#f59e0b', '#8b5cf6'][vessel.label - 1] || '#64748b'
                  }} />
                  <div className="vessel-info">
                    <div className="vessel-name">{vessel.vessel_name}</div>
                    <div className="vessel-stats">
                      Vol: {vessel.volume_mm3?.toFixed(1)} mm&sup3; &middot;
                      Len: {vessel.length_mm?.toFixed(1)} mm &middot;
                      Dia: {vessel.mean_diameter_mm?.toFixed(2)} mm
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: 'var(--text-muted)', padding: '20px 0' }}>
              Segmentation not yet available. Run the pipeline first.
            </p>
          )}
        </div>
      )}

      {activeTab === 'validation' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Validation Report</span>
          </div>
          {validation ? (
            <div className="validation-chart">
              {[
                { label: 'Dice Coefficient', value: validation.dice_coefficient, color: 'var(--accent)' },
                { label: 'Sensitivity', value: validation.sensitivity, color: 'var(--success)' },
                { label: 'Specificity', value: validation.specificity, color: 'var(--cyan)' },
                { label: 'Centerline Overlap', value: validation.centerline_overlap, color: 'var(--purple)' },
                { label: 'Clinical Consistency', value: validation.clinical_consistency, color: 'var(--warning)' },
              ].map((m, i) => (
                <div key={i} className="metric-bar">
                  <div className="metric-bar-label">{m.label}</div>
                  <div className="metric-bar-track">
                    <div className="metric-bar-fill" style={{
                      width: `${(m.value || 0) * 100}%`,
                      background: m.color,
                    }}>
                      {((m.value || 0) * 100).toFixed(1)}%
                    </div>
                  </div>
                </div>
              ))}

              <div style={{ marginTop: 20 }}>
                <div className="qc-metric">
                  <span className="qc-metric-name">Hausdorff Distance (95%)</span>
                  <span className="qc-metric-value">{validation.hausdorff_distance?.toFixed(2)} mm</span>
                </div>
                <div className="qc-metric">
                  <span className="qc-metric-name">Avg Surface Distance</span>
                  <span className="qc-metric-value">{validation.avg_surface_distance?.toFixed(2)} mm</span>
                </div>
              </div>
            </div>
          ) : (
            <p style={{ color: 'var(--text-muted)', padding: '20px 0' }}>
              Validation not yet available. Run the pipeline first.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status }) {
  const map = {
    completed: { cls: 'badge-success', label: 'Completed' },
    passed: { cls: 'badge-success', label: 'Passed' },
    failed: { cls: 'badge-danger', label: 'Failed' },
    pending: { cls: 'badge-info', label: 'Pending' },
    warning: { cls: 'badge-warning', label: 'Warning' },
  };
  const info = map[status] || { cls: 'badge-warning', label: status };
  return <span className={`badge ${info.cls}`}>{info.label}</span>;
}
