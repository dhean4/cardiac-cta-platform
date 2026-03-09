import { useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { Upload as UploadIcon, FileUp, X, CheckCircle, AlertCircle } from 'lucide-react';
import { uploadDicom, uploadVolume } from '../services/api';

export default function Upload() {
  const navigate = useNavigate();
  const [files, setFiles] = useState([]);
  const [patientId, setPatientId] = useState('');
  const [uploadType, setUploadType] = useState('dicom');
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [dragActive, setDragActive] = useState(false);

  const handleDrag = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') setDragActive(true);
    else if (e.type === 'dragleave') setDragActive(false);
  }, []);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const dropped = Array.from(e.dataTransfer.files);
    setFiles(prev => [...prev, ...dropped]);
  }, []);

  const handleFileSelect = (e) => {
    const selected = Array.from(e.target.files);
    setFiles(prev => [...prev, ...selected]);
  };

  const removeFile = (index) => {
    setFiles(prev => prev.filter((_, i) => i !== index));
  };

  const handleUpload = async () => {
    if (!patientId.trim()) {
      setError('Patient ID is required');
      return;
    }
    if (files.length === 0) {
      setError('Please select files to upload');
      return;
    }

    setUploading(true);
    setError(null);
    setResult(null);

    try {
      let res;
      if (uploadType === 'dicom') {
        res = await uploadDicom(files, patientId);
      } else {
        res = await uploadVolume(files[0], patientId);
      }
      setResult(res.data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Upload failed');
    }
    setUploading(false);
  };

  return (
    <div>
      <div className="page-header">
        <h2>Upload Study</h2>
        <p>Upload DICOM files or preprocessed volumes for processing</p>
      </div>

      <div className="grid-2">
        <div>
          <div className="card" style={{ marginBottom: 24 }}>
            <div className="card-header">
              <span className="card-title">Study Information</span>
            </div>
            <div className="form-group">
              <label>Patient ID *</label>
              <input
                type="text"
                placeholder="Enter patient identifier"
                value={patientId}
                onChange={(e) => setPatientId(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label>Upload Type</label>
              <div className="tabs" style={{ marginBottom: 0 }}>
                <button className={`tab ${uploadType === 'dicom' ? 'active' : ''}`}
                        onClick={() => setUploadType('dicom')}>
                  DICOM Series
                </button>
                <button className={`tab ${uploadType === 'volume' ? 'active' : ''}`}
                        onClick={() => setUploadType('volume')}>
                  Volume (NIfTI/NPY)
                </button>
              </div>
            </div>
          </div>

          <div
            className={`upload-zone ${dragActive ? 'active' : ''}`}
            onDragEnter={handleDrag}
            onDragLeave={handleDrag}
            onDragOver={handleDrag}
            onDrop={handleDrop}
            onClick={() => document.getElementById('file-input').click()}
          >
            <UploadIcon size={40} style={{ color: 'var(--accent)', opacity: 0.7 }} />
            <h3>
              {uploadType === 'dicom'
                ? 'Drop DICOM files here'
                : 'Drop volume file here'}
            </h3>
            <p>
              {uploadType === 'dicom'
                ? 'Supports .dcm files. Drop an entire series folder.'
                : 'Supports .npy and .nii.gz files.'}
            </p>
            <input
              id="file-input"
              type="file"
              multiple={uploadType === 'dicom'}
              accept={uploadType === 'dicom' ? '.dcm,.dicom' : '.npy,.nii,.nii.gz'}
              onChange={handleFileSelect}
              style={{ display: 'none' }}
            />
          </div>
        </div>

        <div>
          <div className="card" style={{ marginBottom: 24 }}>
            <div className="card-header">
              <span className="card-title">Selected Files ({files.length})</span>
              {files.length > 0 && (
                <button className="btn btn-sm btn-secondary" onClick={() => setFiles([])}>
                  Clear All
                </button>
              )}
            </div>
            <div style={{ maxHeight: 300, overflow: 'auto' }}>
              {files.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', fontSize: 13, padding: '20px 0' }}>
                  No files selected yet
                </p>
              ) : (
                files.map((file, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 10,
                    padding: '8px 0', borderBottom: '1px solid var(--border)'
                  }}>
                    <FileUp size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                    <span style={{ flex: 1, fontSize: 13, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {file.name}
                    </span>
                    <span style={{ fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>
                      {(file.size / 1024).toFixed(0)} KB
                    </span>
                    <button onClick={() => removeFile(i)} style={{
                      background: 'none', border: 'none', cursor: 'pointer',
                      color: 'var(--text-muted)', padding: 2
                    }}>
                      <X size={14} />
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>

          <button
            className="btn btn-primary"
            style={{ width: '100%', justifyContent: 'center', padding: '14px 20px' }}
            onClick={handleUpload}
            disabled={uploading || files.length === 0 || !patientId.trim()}
          >
            {uploading ? (
              <>
                <div className="spinner" />
                Uploading...
              </>
            ) : (
              <>
                <UploadIcon size={16} />
                Upload & Process
              </>
            )}
          </button>

          {error && (
            <div style={{
              marginTop: 16, padding: '12px 16px', borderRadius: 8,
              background: 'rgba(239, 68, 68, 0.1)', border: '1px solid var(--danger)',
              display: 'flex', alignItems: 'center', gap: 10
            }}>
              <AlertCircle size={16} style={{ color: 'var(--danger)' }} />
              <span style={{ fontSize: 13, color: 'var(--danger)' }}>{error}</span>
            </div>
          )}

          {result && (
            <div style={{
              marginTop: 16, padding: '16px', borderRadius: 8,
              background: 'rgba(16, 185, 129, 0.1)', border: '1px solid var(--success)'
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                <CheckCircle size={16} style={{ color: 'var(--success)' }} />
                <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--success)' }}>
                  Upload Successful
                </span>
              </div>
              <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 8 }}>
                {result.message}
              </p>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 16 }}>
                Study ID: {result.study_id}
              </p>
              <button className="btn btn-sm btn-success"
                      onClick={() => navigate(`/studies/${result.study_id}`)}>
                View Study & Run Pipeline
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
