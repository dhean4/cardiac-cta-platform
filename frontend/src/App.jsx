import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import Studies from './pages/Studies';
import StudyDetail from './pages/StudyDetail';
import Upload from './pages/Upload';
import Viewer from './pages/Viewer';
import './App.css';

function App() {
  return (
    <Router>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/studies" element={<Studies />} />
          <Route path="/studies/:studyId" element={<StudyDetail />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/viewer/:studyId" element={<Viewer />} />
        </Routes>
      </Layout>
    </Router>
  );
}

export default App;
