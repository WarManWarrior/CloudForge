import { QueryClientProvider } from "@tanstack/react-query";
import { Suspense, lazy, type ReactNode } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { queryClient } from "./query";
import { LoginPage } from "../pages/LoginPage";
import { ProjectsPage } from "../pages/ProjectsPage";
import { AppShell } from "../components/AppShell";
import { LoadingState } from "../components/ui";

const AdminPage = lazy(() =>
  import("../pages/AdminPage").then((module) => ({ default: module.AdminPage })),
);
const ArtifactsPage = lazy(() =>
  import("../pages/ArtifactsPage").then((module) => ({ default: module.ArtifactsPage })),
);
const EvidencePage = lazy(() =>
  import("../pages/EvidencePage").then((module) => ({ default: module.EvidencePage })),
);
const RoutesPage = lazy(() =>
  import("../pages/RoutesPage").then((module) => ({ default: module.RoutesPage })),
);

function AuthGate() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <LoadingState label="Restoring secure session" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <AppShell><Outlet /></AppShell>;
}

function AdminGate() {
  const { user } = useAuth();
  return user?.role === "admin" ? <Outlet /> : <Navigate to="/projects" replace />;
}

function ResearchGate({ children }: { children: ReactNode }) {
  const { researchUi } = useAuth();
  return researchUi ? <>{children}</> : <Navigate to="/projects" replace />;
}

function RouterView() {
  const { user, loading } = useAuth();
  if (loading) return <LoadingState label="Loading CloudForge" />;
  return (
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to="/projects" replace /> : <LoginPage />}
      />
      <Route element={<AuthGate />}>
        <Route index element={<Navigate to="/projects" replace />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route
          path="/projects/:projectId/routes"
          element={<Suspense fallback={<LoadingState />}><RoutesPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/artifacts"
          element={<Suspense fallback={<LoadingState />}><ArtifactsPage /></Suspense>}
        />
        <Route
          path="/evidence"
          element={
            <ResearchGate>
              <Suspense fallback={<LoadingState />}><EvidencePage /></Suspense>
            </ResearchGate>
          }
        />
        <Route element={<AdminGate />}>
          <Route
            path="/admin"
            element={<Suspense fallback={<LoadingState />}><AdminPage /></Suspense>}
          />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to={user ? "/projects" : "/login"} replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <RouterView />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
