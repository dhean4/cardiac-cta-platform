import { NavLink } from 'react-router-dom';
import { LayoutDashboard, FolderOpen, Upload, Activity, Heart } from 'lucide-react';

const navItems = [
  { to: '/', icon: LayoutDashboard, label: 'Dashboard' },
  { to: '/studies', icon: FolderOpen, label: 'Studies' },
  { to: '/upload', icon: Upload, label: 'Upload' },
];

export default function Layout({ children }) {
  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="sidebar-header">
          <h1><Heart size={16} style={{ display: 'inline', marginRight: 6 }} />CardiacCTA</h1>
          <p>AI Processing Platform</p>
        </div>
        <nav className="sidebar-nav">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
            >
              <item.icon size={18} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div style={{ padding: '16px 20px', borderTop: '1px solid var(--border)' }}>
          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            <Activity size={12} style={{ display: 'inline', marginRight: 4 }} />
            System Status: <span style={{ color: 'var(--success)' }}>Online</span>
          </div>
        </div>
      </aside>
      <main className="main-content">
        {children}
      </main>
    </div>
  );
}
