import { QueryClientProvider } from "@tanstack/react-query";
import { Suspense, lazy, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "../components/toast";
import { AuthProvider, useAuth } from "./auth";
import { queryClient } from "./query";
import { AdminLayout } from "../components/AdminLayout";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { LoadingState } from "../components/ui";
import { LandingPage } from "../pages/LandingPage";
import { LoginPage } from "../pages/LoginPage";
import { SignupPage } from "../pages/SignupPage";
import { AdminLoginPage } from "../pages/AdminLoginPage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { ProjectsPage } from "../pages/ProjectsPage";
import { ProjectWorkspacePage } from "../pages/ProjectWorkspacePage";
import { AppShell } from "../components/AppShell";

const NewProjectPage = lazy(() => import("../pages/NewProjectPage").then((module) => ({ default: module.NewProjectPage })));
const AdminPage = lazy(() => import("../pages/AdminPage").then((module) => ({ default: module.AdminPage })));
const AwsPage = lazy(() => import("../pages/AwsPage").then((module) => ({ default: module.AwsPage })));
const DeployPage = lazy(() => import("../pages/DeployPage").then((module) => ({ default: module.DeployPage })));
const NewDeploymentPage = lazy(() => import("../pages/NewDeploymentPage").then((module) => ({ default: module.NewDeploymentPage })));
const DeploymentPage = lazy(() => import("../pages/DeploymentPage").then((module) => ({ default: module.DeploymentPage })));
const ProjectSettingsPage = lazy(() => import("../pages/ProjectSettingsPage").then((module) => ({ default: module.ProjectSettingsPage })));
const AccountPage = lazy(() => import("../pages/AccountPage").then((module) => ({ default: module.AccountPage })));
const ArtifactsPage = lazy(() => import("../pages/ArtifactsPage").then((module) => ({ default: module.ArtifactsPage })));
const EvidencePage = lazy(() => import("../pages/EvidencePage").then((module) => ({ default: module.EvidencePage })));
const RoutesPage = lazy(() => import("../pages/RoutesPage").then((module) => ({ default: module.RoutesPage })));

function PageLoading({ label = "Loading workspace" }: { label?: string }) {
  return <LoadingState label={label} />;
}

function SessionUnavailable() {
  const { reload } = useAuth();
  const [retrying, setRetrying] = useState(false);
  async function retry() {
    setRetrying(true);
    await reload();
    setRetrying(false);
  }
  return (
    <main className="empty-state" role="alert">
      <h2>We couldn&apos;t check your session</h2>
      <p>CloudForge is busy or unreachable right now. You haven&apos;t been signed out.</p>
      <button className="button button-primary" type="button" onClick={() => void retry()} disabled={retrying}>
        {retrying ? "Checking…" : "Try again"}
      </button>
    </main>
  );
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <PageLoading label="Checking session" />;
  return user ? <Navigate to="/projects" replace /> : <>{children}</>;
}

function AuthGate() {
  const { user, loading, sessionUnavailable } = useAuth();
  const location = useLocation();
  if (loading) return <PageLoading label="Restoring secure session" />;
  if (!user && sessionUnavailable) return <SessionUnavailable />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return (
    <AppShell>
      <ErrorBoundary key={location.pathname}><Outlet /></ErrorBoundary>
    </AppShell>
  );
}

function AdminGate() {
  const { user, loading, sessionUnavailable } = useAuth();
  if (loading) return <PageLoading label="Checking operator session" />;
  if (!user && sessionUnavailable) return <SessionUnavailable />;
  if (!user || user.role !== "admin") return <Navigate to="/admin/login" replace />;
  return <AdminLayout><ErrorBoundary><Outlet /></ErrorBoundary></AdminLayout>;
}

export function ResearchGate({ children }: { children: ReactNode }) {
  const { user, loading, researchUi, capabilitiesLoading } = useAuth();
  if (loading) return <PageLoading label="Restoring secure session" />;
  if (!user) return <Navigate to="/login" replace />;
  if (capabilitiesLoading) return <PageLoading label="Checking research access" />;
  return researchUi ? <>{children}</> : <Navigate to="/projects" replace />;
}

function RouterView() {
  const { user, loading } = useAuth();
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route
        path="/signup"
        element={<PublicOnly><SignupPage /></PublicOnly>}
      />
      <Route
        path="/login"
        element={<PublicOnly><LoginPage /></PublicOnly>}
      />
      <Route
        path="/admin/login"
        element={
          loading ? (
            <PageLoading label="Checking operator session" />
          ) : user?.role === "admin" ? (
            <Navigate to="/admin" replace />
          ) : (
            <AdminLoginPage />
          )
        }
      />
      <Route element={<AuthGate />}>
        <Route path="/projects" element={<ProjectsPage />} />
        <Route
          path="/projects/new"
          element={<Suspense fallback={<PageLoading />}><NewProjectPage /></Suspense>}
        />
        <Route path="/projects/:projectId" element={<ProjectWorkspacePage />} />
        <Route
          path="/projects/:projectId/deploy"
          element={<Suspense fallback={<PageLoading label="Loading deployments" />}><DeployPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/deploy/new"
          element={<Suspense fallback={<PageLoading />}><NewDeploymentPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/deploy/:deploymentId"
          element={<Suspense fallback={<PageLoading />}><DeploymentPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/settings"
          element={<Suspense fallback={<PageLoading />}><ProjectSettingsPage /></Suspense>}
        />
        <Route
          path="/account"
          element={<Suspense fallback={<PageLoading />}><AccountPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/routes"
          element={<Suspense fallback={<PageLoading />}><RoutesPage /></Suspense>}
        />
        <Route
          path="/projects/:projectId/artifacts"
          element={<Suspense fallback={<PageLoading />}><ArtifactsPage /></Suspense>}
        />
        <Route
          path="/aws"
          element={<Suspense fallback={<PageLoading label="Loading AWS connection studio" />}><AwsPage /></Suspense>}
        />
        <Route
          path="/evidence"
          element={<ResearchGate><Suspense fallback={<PageLoading />}><EvidencePage /></Suspense></ResearchGate>}
        />
      </Route>
      <Route element={<AdminGate />}>
        <Route
          path="/admin"
          element={<Suspense fallback={<PageLoading label="Loading operator console" />}><AdminPage /></Suspense>}
        />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <ErrorBoundary><RouterView /></ErrorBoundary>
          <Toaster />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
