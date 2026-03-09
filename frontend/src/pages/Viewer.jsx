import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  Maximize, ZoomIn, ZoomOut, RotateCcw, Layers, Eye, EyeOff,
  ArrowLeft, Download, Grid3x3
} from 'lucide-react';
import { getVolumeInfo, getVolumeSliceUrl, getSegmentationResult } from '../services/api';

const VESSEL_COLORS = {
  1: { name: 'Left Main (LM)', color: '#ef4444' },
  2: { name: 'LAD', color: '#3b82f6' },
  3: { name: 'LCx', color: '#10b981' },
  4: { name: 'RCA', color: '#f59e0b' },
  5: { name: 'Other', color: '#8b5cf6' },
};

export default function Viewer() {
  const { studyId } = useParams();
  const [volumeInfo, setVolumeInfo] = useState(null);
  const [segResult, setSegResult] = useState(null);
  const [axis, setAxis] = useState('axial');
  const [sliceIndex, setSliceIndex] = useState(0);
  const [volumeType, setVolumeType] = useState('normalized');
  const [showOverlay, setShowOverlay] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadData();
  }, [studyId]);

  useEffect(() => {
    if (volumeInfo?.volumes?.[volumeType]) {
      const shape = volumeInfo.volumes[volumeType].shape;
      const axisIndex = axis === 'axial' ? 0 : axis === 'coronal' ? 1 : 2;
      setSliceIndex(Math.floor(shape[axisIndex] / 2));
    }
  }, [axis, volumeType, volumeInfo]);

  const loadData = async () => {
    try {
      const [volRes, segRes] = await Promise.all([
        getVolumeInfo(studyId).catch(() => ({ data: null })),
        getSegmentationResult(studyId).catch(() => ({ data: null })),
      ]);
      setVolumeInfo(volRes.data);
      setSegResult(segRes.data);
    } catch (err) {
      console.error('Failed to load viewer data:', err);
    }
    setLoading(false);
  };

  if (loading) {
    return <div className="loading-overlay"><div className="spinner" /><p>Loading viewer...</p></div>;
  }

  const currentVolume = volumeInfo?.volumes?.[volumeType];
  const maxSlice = currentVolume
    ? currentVolume.shape[axis === 'axial' ? 0 : axis === 'coronal' ? 1 : 2] - 1
    : 0;

  const imageUrl = currentVolume
    ? getVolumeSliceUrl(studyId, axis, sliceIndex, volumeType)
    : null;

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 24 }}>
        <Link to={`/studies/${studyId}`} className="btn btn-sm btn-secondary">
          <ArrowLeft size={14} /> Back
        </Link>
        <div>
          <h2 style={{ fontSize: 20 }}>Volume Viewer</h2>
          <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>Study: {studyId.slice(0, 8)}...</p>
        </div>
      </div>

      <div className="viewer-container">
        {/* Main Viewer */}
        <div className="viewer-panel">
          <div className="viewer-toolbar">
            <div className="tabs" style={{ marginBottom: 0, flex: 1 }}>
              {['axial', 'coronal', 'sagittal'].map(a => (
                <button key={a} className={`tab ${axis === a ? 'active' : ''}`}
                        onClick={() => setAxis(a)}>
                  {a.charAt(0).toUpperCase() + a.slice(1)}
                </button>
              ))}
            </div>
            <div style={{ display: 'flex', gap: 4 }}>
              <button className="btn btn-sm btn-secondary" onClick={() => setZoom(z => Math.min(z + 0.25, 3))}>
                <ZoomIn size={14} />
              </button>
              <button className="btn btn-sm btn-secondary" onClick={() => setZoom(z => Math.max(z - 0.25, 0.5))}>
                <ZoomOut size={14} />
              </button>
              <button className="btn btn-sm btn-secondary" onClick={() => setZoom(1)}>
                <RotateCcw size={14} />
              </button>
              <button className={`btn btn-sm ${showOverlay ? 'btn-primary' : 'btn-secondary'}`}
                      onClick={() => setShowOverlay(!showOverlay)}>
                {showOverlay ? <Eye size={14} /> : <EyeOff size={14} />}
              </button>
            </div>
          </div>

          <div className="viewer-canvas">
            {imageUrl ? (
              <img
                src={imageUrl}
                alt={`${axis} slice ${sliceIndex}`}
                style={{
                  transform: `scale(${zoom})`,
                  transition: 'transform 0.2s',
                  imageRendering: zoom > 1.5 ? 'pixelated' : 'auto',
                }}
                key={`${axis}-${sliceIndex}-${volumeType}`}
              />
            ) : (
              <div style={{ color: 'var(--text-muted)', textAlign: 'center' }}>
                <Grid3x3 size={48} style={{ opacity: 0.3, marginBottom: 12 }} />
                <p>No volume data available</p>
                <p style={{ fontSize: 12, marginTop: 4 }}>Run the pipeline to generate volumes</p>
              </div>
            )}

            {/* Slice info overlay */}
            <div style={{
              position: 'absolute', top: 12, left: 12,
              background: 'rgba(0,0,0,0.7)', padding: '6px 10px',
              borderRadius: 6, fontSize: 11, color: '#ccc'
            }}>
              {axis.toUpperCase()} &middot; Slice {sliceIndex}/{maxSlice}
              {currentVolume && ` &middot; ${currentVolume.shape.join('x')}`}
            </div>

            <div style={{
              position: 'absolute', bottom: 12, right: 12,
              background: 'rgba(0,0,0,0.7)', padding: '6px 10px',
              borderRadius: 6, fontSize: 11, color: '#ccc'
            }}>
              {volumeType} &middot; {zoom.toFixed(1)}x
            </div>
          </div>

          <div className="slice-slider">
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Slice {sliceIndex}</span>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Max: {maxSlice}</span>
            </div>
            <input
              type="range"
              min={0}
              max={maxSlice}
              value={sliceIndex}
              onChange={(e) => setSliceIndex(parseInt(e.target.value))}
            />
          </div>
        </div>

        {/* Sidebar */}
        <div className="viewer-sidebar">
          {/* Volume Type */}
          <div className="card">
            <div className="card-header">
              <span className="card-title" style={{ fontSize: 14 }}>Volume</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {['normalized', 'raw', 'segmentation'].map(vt => {
                const available = volumeInfo?.volumes?.[vt];
                return (
                  <button
                    key={vt}
                    className={`btn btn-sm ${volumeType === vt ? 'btn-primary' : 'btn-secondary'}`}
                    style={{ justifyContent: 'flex-start' }}
                    onClick={() => setVolumeType(vt)}
                    disabled={!available}
                  >
                    <Layers size={14} />
                    {vt.charAt(0).toUpperCase() + vt.slice(1)}
                    {!available && <span style={{ fontSize: 10, opacity: 0.5 }}>(N/A)</span>}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Volume Info */}
          {currentVolume && (
            <div className="card">
              <div className="card-header">
                <span className="card-title" style={{ fontSize: 14 }}>Volume Info</span>
              </div>
              <div className="qc-metric">
                <span className="qc-metric-name">Dimensions</span>
                <span className="qc-metric-value" style={{ fontSize: 13 }}>
                  {currentVolume.shape.join(' x ')}
                </span>
              </div>
              <div className="qc-metric">
                <span className="qc-metric-name">Data Type</span>
                <span className="qc-metric-value" style={{ fontSize: 13 }}>{currentVolume.dtype}</span>
              </div>
              <div className="qc-metric">
                <span className="qc-metric-name">Range</span>
                <span className="qc-metric-value" style={{ fontSize: 13 }}>
                  [{currentVolume.min.toFixed(2)}, {currentVolume.max.toFixed(2)}]
                </span>
              </div>
            </div>
          )}

          {/* Vessels */}
          {segResult?.vessels?.length > 0 && (
            <div className="card">
              <div className="card-header">
                <span className="card-title" style={{ fontSize: 14 }}>Vessels</span>
              </div>
              {segResult.vessels.map((vessel, i) => (
                <div key={i} className="vessel-item" style={{ padding: 10 }}>
                  <div className="vessel-color" style={{
                    background: VESSEL_COLORS[vessel.label]?.color || '#64748b'
                  }} />
                  <div className="vessel-info">
                    <div className="vessel-name">{vessel.vessel_name}</div>
                    <div className="vessel-stats">
                      {vessel.volume_mm3?.toFixed(1)} mm&sup3;
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Keyboard shortcuts */}
          <div className="card">
            <div className="card-header">
              <span className="card-title" style={{ fontSize: 14 }}>Shortcuts</span>
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0' }}>
                <span>Scroll slices</span><kbd style={{ background: 'var(--bg-secondary)', padding: '2px 6px', borderRadius: 3 }}>Mouse Wheel</kbd>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0' }}>
                <span>Zoom in/out</span><kbd style={{ background: 'var(--bg-secondary)', padding: '2px 6px', borderRadius: 3 }}>+/-</kbd>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0' }}>
                <span>Reset zoom</span><kbd style={{ background: 'var(--bg-secondary)', padding: '2px 6px', borderRadius: 3 }}>R</kbd>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
