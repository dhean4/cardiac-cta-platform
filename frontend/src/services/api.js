import axios from 'axios';

const API_BASE = 'http://localhost:8000/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  timeout: 300000, // 5 min for long pipeline operations
});

// Studies
export const getStudies = (params = {}) => api.get('/studies', { params });
export const getStudy = (studyId) => api.get(`/studies/${studyId}`);

// Upload
export const uploadDicom = (files, patientId) => {
  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));
  return api.post(`/upload/dicom?patient_id=${encodeURIComponent(patientId)}`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

export const uploadVolume = (file, patientId) => {
  const formData = new FormData();
  formData.append('file', file);
  return api.post(`/upload/volume?patient_id=${encodeURIComponent(patientId)}`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

// Pipeline
export const runPipeline = (studyId, steps) =>
  api.post('/pipeline/run', { study_id: studyId, steps });
export const getPipelineStatus = (pipelineId) =>
  api.get(`/pipeline/status/${pipelineId}`);

// Individual steps
export const runNormalization = (studyId) => api.post(`/pipeline/${studyId}/normalize`);
export const getQCReport = (studyId) => api.get(`/pipeline/${studyId}/qc`);
export const runSegmentation = (studyId) => api.post(`/pipeline/${studyId}/segment`);
export const runCenterline = (studyId) => api.post(`/pipeline/${studyId}/centerline`);
export const generateGeometry = (studyId) => api.post(`/pipeline/${studyId}/geometry`);

// Results
export const getSegmentationResult = (studyId) => api.get(`/results/${studyId}/segmentation`);
export const getVolumeInfo = (studyId) => api.get(`/results/${studyId}/volume-info`);
export const getVolumeSliceUrl = (studyId, axis, index, volumeType = 'normalized') =>
  `${API_BASE}/results/${studyId}/volume-slice/${axis}/${index}?volume_type=${volumeType}`;
export const getValidationReport = (studyId) => api.get(`/results/${studyId}/validation`);
export const getGeometryDownloadUrl = (studyId, vesselName, format = 'stl') =>
  `${API_BASE}/results/${studyId}/geometry/${vesselName}?format=${format}`;

// Dashboard
export const getDashboardStats = () => api.get('/dashboard/stats');

export default api;
