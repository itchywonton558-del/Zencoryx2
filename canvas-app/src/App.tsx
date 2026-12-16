import { useEffect, useState } from 'react';
import { Layout, type PageId } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { CanvasPage } from './pages/CanvasPage';
import { ProjectionsPage } from './pages/ProjectionsPage';
import { BetsPage } from './pages/BetsPage';
import { InjuriesPage } from './pages/InjuriesPage';
import { StrategiesPage } from './pages/StrategiesPage';
import { LedgerPage } from './pages/LedgerPage';
import { DataExplorerPage } from './pages/DataExplorerPage';
import { QuestionsPage } from './pages/QuestionsPage';
import { SuggestionsPage } from './pages/SuggestionsPage';
import { ToolsPage } from './pages/ToolsPage';
import { ReviewPage } from './pages/ReviewPage';

const VALID_PAGES: PageId[] = [
  'overview',
  'canvas',
  'projections',
  'bets',
  'injuries',
  'strategies',
  'ledger',
  'data',
  'questions',
  'suggestions',
  'tools',
  'review',
];

function readHashPage(): PageId {
  const raw = window.location.hash.replace(/^#\/?/, '').toLowerCase();
  return VALID_PAGES.includes(raw as PageId) ? (raw as PageId) : 'overview';
}

export function App() {
  const [page, setPage] = useState<PageId>(() => readHashPage());
  const [dark, setDark] = useState<boolean>(() => localStorage.getItem('z2_theme') === 'dark');

  useEffect(() => {
    const onHash = () => setPage(readHashPage());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add('dark');
    else root.classList.remove('dark');
    localStorage.setItem('z2_theme', dark ? 'dark' : 'light');
  }, [dark]);

  const navigate = (p: PageId) => {
    setPage(p);
    window.location.hash = `#/${p}`;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <Layout active={page} onSelect={navigate} dark={dark} onToggleDark={() => setDark((d) => !d)}>
      {page === 'overview' && <OverviewPage onNavigate={navigate} />}
      {page === 'canvas' && <CanvasPage />}
      {page === 'projections' && <ProjectionsPage />}
      {page === 'bets' && <BetsPage />}
      {page === 'injuries' && <InjuriesPage />}
      {page === 'strategies' && <StrategiesPage />}
      {page === 'ledger' && <LedgerPage />}
      {page === 'data' && <DataExplorerPage />}
      {page === 'questions' && <QuestionsPage />}
      {page === 'suggestions' && <SuggestionsPage />}
      {page === 'tools' && <ToolsPage />}
      {page === 'review' && <ReviewPage />}
    </Layout>
  );
}

export default App;
