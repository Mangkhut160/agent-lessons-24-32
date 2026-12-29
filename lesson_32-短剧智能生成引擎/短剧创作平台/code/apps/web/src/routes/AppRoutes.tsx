import { Navigate, Route, Routes } from 'react-router-dom';

import { CanvasPage } from '@/features/canvas/CanvasPage';
import { CharacterLibraryPage } from '@/features/character';
import { ProjectListPage } from '@/features/project/ProjectListPage';
import { ScriptWorkspace } from '@/features/script/ScriptWorkspace';
import { StoryboardPage } from '@/features/storyboard';
import { VideoPage } from '@/features/video/VideoPage';
import { AppShell } from '@/shared/components/AppShell';
import { ProjectLayout } from '@/routes/ProjectLayout';

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/projects" replace />} />
        <Route path="/projects" element={<ProjectListPage />} />

        <Route path="/p/:projectId" element={<ProjectLayout />}>
          <Route index element={<Navigate to="script" replace />} />
          <Route path="script" element={<ScriptWorkspace />} />
          <Route path="characters" element={<CharacterLibraryPage />} />
          <Route path="storyboard" element={<StoryboardPage />} />
          <Route path="video" element={<VideoPage />} />
          <Route path="canvas" element={<CanvasPage />} />
        </Route>

        <Route path="*" element={<Navigate to="/projects" replace />} />
      </Route>
    </Routes>
  );
}
