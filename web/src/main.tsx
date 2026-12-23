import '@fontsource/ibm-plex-mono/latin-400.css';
import '@fontsource/ibm-plex-mono/latin-500.css';
import '@fontsource/ibm-plex-sans/latin-400.css';
import '@fontsource/ibm-plex-sans/latin-500.css';
import '@fontsource/ibm-plex-sans/latin-600.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { setBend, useLoad } from './lib';
import { Home } from './pages/Home';
import { MarketPage } from './pages/MarketPage';
import { ProjectPage } from './pages/Project';
import { RegistryPage } from './pages/Registry';
import { SettingsPage } from './pages/SettingsPage';
import { Link, Router, useNav } from './router';
import { Shell } from './Shell';
import './styles.css';
import type { Meta } from './types';
import { Bone, Fault, Toaster } from './ui';

function App() {
  const { path } = useNav();
  const { data: meta, error, reload } = useLoad<Meta>('/api/meta');
  const [, root, id, tab] = path.split('/');
  let page;
  if (error && !meta) page = <div className="canvas"><h1>Proto Maker</h1><Fault text={error} retry={reload} /></div>;
  else if (!meta) page = <div className="canvas"><Bone w={180} h={26} /><Bone h={160} /></div>;
  else if (!root) page = <Home />;
  else if (root === 'proyek' && id) page = <ProjectPage key={id} id={id} tab={tab} meta={meta} />;
  else if (root === 'komponen') page = <RegistryPage meta={meta} />;
  else if (root === 'toko') page = <MarketPage meta={meta} />;
  else if (root === 'pengaturan') page = <SettingsPage changed={reload} />;
  else page = <div className="canvas"><h1>Halaman tidak ditemukan</h1><p className="sub">Alamat ini tidak ada. Kembali ke <Link to="/" className="link">daftar proyek</Link>.</p></div>;
  return <Shell>{page}</Shell>;
}

if (import.meta.env.DEV) { const uji = await import('./dev/uji'); setBend(uji.bend); uji.toggle(); }
createRoot(document.getElementById('root')!).render(<StrictMode><Router><Toaster><App /></Toaster></Router></StrictMode>);
