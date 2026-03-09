import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Search, Filter, Eye, Play, Trash2 } from 'lucide-react';
import { getStudies } from '../services/api';

export default function Studies() {
  const [studies, setStudies] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const limit = 20;

  useEffect(() => {
    loadStudies();
  }, [filter, page]);

  const loadStudies = async () => {
    setLoading(true);
    try {
      const params = { skip: page * limit, limit };
      if (filter !== 'all') params.status = filter;
      const res = await getStudies(params);
      setStudies(res.data.studies || []);
      setTotal(res.data.total || 0);
    } catch (err) {
      console.error('Failed to load studies:', err);
    }
    setLoading(false);
  };

  const filtered = search
    ? studies.filter(s =>
        s.patient_id.toLowerCase().includes(search.toLowerCase()) ||
        (s.study_description || '').toLowerCase().includes(search.toLowerCase())
      )
    : studies;

  return (
    <div>
      <div className="page-header">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <h2>Studies</h2>
            <p>{total} total studies</p>
          </div>
          <Link to="/upload" className="btn btn-primary">
            + New Study
          </Link>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 12, marginBottom: 24 }}>
        <div style={{ flex: 1, position: 'relative' }}>
          <Search size={16} style={{ position: 'absolute', left: 14, top: 12, color: 'var(--text-muted)' }} />
          <input
            type="text"
            placeholder="Search by patient ID or description..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ paddingLeft: 40 }}
          />
        </div>
        <div className="tabs" style={{ marginBottom: 0 }}>
          {['all', 'pending', 'completed', 'failed'].map(f => (
            <button
              key={f}
              className={`tab ${filter === f ? 'active' : ''}`}
              onClick={() => { setFilter(f); setPage(0); }}
            >
              {f.charAt(0).toUpperCase() + f.slice(1)}
            </button>
          ))}
        </div>
      </div>

      <div className="card">
        {loading ? (
          <div className="loading-overlay">
            <div className="spinner" />
            <p>Loading studies...</p>
          </div>
        ) : filtered.length === 0 ? (
          <div className="loading-overlay">
            <p>No studies found.</p>
            <Link to="/upload" className="btn btn-primary btn-sm">Upload Study</Link>
          </div>
        ) : (
          <>
            <div className="table-container">
              <table>
                <thead>
                  <tr>
                    <th>Patient ID</th>
                    <th>Description</th>
                    <th>Modality</th>
                    <th>Slices</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((study) => (
                    <tr key={study.id}>
                      <td style={{ fontWeight: 600 }}>{study.patient_id}</td>
                      <td>{study.study_description || '-'}</td>
                      <td>{study.modality || 'CT'}</td>
                      <td>{study.num_slices}</td>
                      <td><StatusBadge status={study.pipeline_status} /></td>
                      <td style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                        {new Date(study.created_at).toLocaleString()}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: 6 }}>
                          <Link to={`/studies/${study.id}`} className="btn btn-sm btn-secondary" title="View Details">
                            <Eye size={14} />
                          </Link>
                          {study.pipeline_status !== 'completed' && (
                            <Link to={`/studies/${study.id}`} className="btn btn-sm btn-primary" title="Run Pipeline">
                              <Play size={14} />
                            </Link>
                          )}
                          {study.pipeline_status === 'completed' && (
                            <Link to={`/viewer/${study.id}`} className="btn btn-sm btn-success" title="Open Viewer">
                              <Eye size={14} />
                            </Link>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {total > limit && (
              <div style={{ display: 'flex', justifyContent: 'center', gap: 8, marginTop: 20 }}>
                <button className="btn btn-sm btn-secondary" disabled={page === 0}
                        onClick={() => setPage(p => p - 1)}>Previous</button>
                <span style={{ padding: '6px 14px', fontSize: 13, color: 'var(--text-secondary)' }}>
                  Page {page + 1} of {Math.ceil(total / limit)}
                </span>
                <button className="btn btn-sm btn-secondary" disabled={(page + 1) * limit >= total}
                        onClick={() => setPage(p => p + 1)}>Next</button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function StatusBadge({ status }) {
  const map = {
    completed: { cls: 'badge-success', label: 'Completed' },
    failed: { cls: 'badge-danger', label: 'Failed' },
    pending: { cls: 'badge-info', label: 'Pending' },
  };
  const info = map[status] || { cls: 'badge-warning', label: status };
  return <span className={`badge ${info.cls}`}>{info.label}</span>;
}
