import { useEffect } from 'react';
import { CommandPalette } from './components/CommandPalette';
import { DriftPanel } from './components/canvas/DriftPanel';
import { GraphCanvas } from './components/canvas/GraphCanvas';
import { TourPlayerBar } from './components/canvas/TourPlayerBar';
import { ChatPanel } from './components/drawers/ChatPanel';
import { CodePeekDrawer } from './components/drawers/CodePeekDrawer';
import { HowToGuideView } from './components/enduser/HowToGuideView';
import { ConnectionModal } from './components/layout/ConnectionModal';
import { OnboardingModal } from './components/layout/OnboardingModal';
import { SubViewTabs } from './components/layout/SubViewTabs';
import { TopBar } from './components/layout/TopBar';
import { useWorkspaceStore } from './store/useWorkspaceStore';

export default function App() {
  const {
    bootstrap,
    viewMode,
    subView,
    commandPaletteOpen,
    setCommandPaletteOpen,
    setConnectionModalOpen,
    setOnboardingModalOpen,
    openCodePeek,
    toastMessage,
  } = useWorkspaceStore();

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandPaletteOpen(!commandPaletteOpen);
      } else if (e.key === 'Escape') {
        setCommandPaletteOpen(false);
        setConnectionModalOpen(false);
        setOnboardingModalOpen(false);
        openCodePeek(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    commandPaletteOpen,
    setCommandPaletteOpen,
    setConnectionModalOpen,
    setOnboardingModalOpen,
    openCodePeek,
  ]);

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-canvas text-slate-100">
      <TopBar />
      <SubViewTabs />

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <DriftPanel />
        <main className="relative min-w-0 flex-1 overflow-hidden">
          {viewMode === 'end_user' && subView === 'guide' ? (
            <HowToGuideView />
          ) : (
            <GraphCanvas />
          )}
          <TourPlayerBar />
        </main>
        <ChatPanel />
      </div>

      <CodePeekDrawer />
      <CommandPalette />
      <ConnectionModal />
      <OnboardingModal />

      {toastMessage && (
        <div className="fixed bottom-4 right-4 z-50 rounded-xl border border-sky-500/40 bg-panel/95 px-4 py-2 text-xs font-medium text-sky-100 shadow-xl backdrop-blur">
          {toastMessage}
        </div>
      )}
    </div>
  );
}
