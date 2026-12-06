import { lazy, Suspense, type ReactNode } from 'react'
import {
  Activity,
  Bot,
  Camera,
  ChartNoAxesCombined,
  History,
  LayoutDashboard,
  Search,
  Settings,
  ShieldAlert,
} from 'lucide-react'
import { NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'

const DashboardPage = lazy(() =>
  import('../features/dashboard/DashboardPage').then((module) => ({
    default: module.DashboardPage,
  })),
)
const CapturePage = lazy(() =>
  import('../features/capture/CapturePage').then((module) => ({
    default: module.CapturePage,
  })),
)
const HistoryPage = lazy(() =>
  import('../features/history/HistoryPage').then((module) => ({
    default: module.HistoryPage,
  })),
)
const EvaluationDetailPage = lazy(() =>
  import('../features/history/HistoryPage').then((module) => ({
    default: module.EvaluationDetailPage,
  })),
)
const ViewerPage = lazy(() =>
  import('../features/viewer/ViewerPage').then((module) => ({
    default: module.ViewerPage,
  })),
)
const ComparisonPage = lazy(() =>
  import('../features/comparison/ComparisonPage').then((module) => ({
    default: module.ComparisonPage,
  })),
)
const SearchPage = lazy(() =>
  import('../features/search/SearchPage').then((module) => ({
    default: module.SearchPage,
  })),
)
const AssistantPage = lazy(() =>
  import('../features/assistant/AssistantPage').then((module) => ({
    default: module.AssistantPage,
  })),
)
const SettingsPage = lazy(() =>
  import('../features/settings/SettingsPage').then((module) => ({
    default: module.SettingsPage,
  })),
)

function PageSuspense({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="empty-state">Cargando módulo…</div>}>{children}</Suspense>
}

const navigation = [
  { to: '/', label: 'Resumen', icon: LayoutDashboard, end: true },
  { to: '/capture', label: 'Nueva evaluación', icon: Camera },
  { to: '/history', label: 'Historial', icon: History },
  { to: '/comparison', label: 'Comparar', icon: ChartNoAxesCombined },
  { to: '/search', label: 'Búsqueda semántica', icon: Search },
  { to: '/assistant', label: 'Asistente IA', icon: Bot },
]

function AppShell() {
  const location = useLocation()
  const title =
    location.pathname.startsWith('/evaluations/')
      ? 'Detalle histórico'
      : location.pathname.startsWith('/viewer/')
        ? 'Visor de fotografías'
        : navigation.find((item) => item.to === location.pathname)?.label ?? 'Configuración'

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink className="brand" to="/" aria-label="Posture AI, inicio">
          <span className="brand-mark"><Activity size={21} strokeWidth={2.2} /></span>
          <span className="brand-copy">
            <strong>posture<span>ai</span></strong>
            <small>LOCAL STUDIO</small>
          </span>
        </NavLink>

        <div className="nav-section-label">ESPACIO DE TRABAJO</div>
        <nav className="main-nav" aria-label="Navegación principal">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              <Icon size={18} strokeWidth={1.8} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-spacer" />
        <div className="local-card">
          <span className="local-dot" />
          <div>
            <strong>Entorno local</strong>
            <span>Datos en este dispositivo</span>
          </div>
        </div>
        <NavLink
          to="/settings"
          className={({ isActive }) => `nav-link settings-link${isActive ? ' active' : ''}`}
        >
          <Settings size={18} strokeWidth={1.8} />
          <span>Configuración</span>
        </NavLink>
        <div className="sidebar-version">Posture AI <span>·</span> Prototipo experimental</div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb"><span>Posture AI</span><span className="breadcrumb-separator">/</span><strong>{title}</strong></div>
          <div className="topbar-actions">
            <span className="privacy-chip"><ShieldAlert size={14} /> Sin autenticación</span>
            <span className="avatar">PA</span>
          </div>
        </header>
        <main className="main-content">
          <div className="privacy-banner" role="note">
            <ShieldAlert size={17} />
            <p><strong>Prototipo local sin autenticación.</strong> Usa solo códigos pseudónimos y no expongas esta aplicación a una red.</p>
          </div>
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<PageSuspense><DashboardPage /></PageSuspense>} />
        <Route path="capture" element={<PageSuspense><CapturePage /></PageSuspense>} />
        <Route path="history" element={<PageSuspense><HistoryPage /></PageSuspense>} />
        <Route path="evaluations/:sessionId" element={<PageSuspense><EvaluationDetailPage /></PageSuspense>} />
        <Route path="viewer/:evaluationId" element={<PageSuspense><ViewerPage /></PageSuspense>} />
        <Route path="comparison" element={<PageSuspense><ComparisonPage /></PageSuspense>} />
        <Route path="search" element={<PageSuspense><SearchPage /></PageSuspense>} />
        <Route path="assistant" element={<PageSuspense><AssistantPage /></PageSuspense>} />
        <Route path="settings" element={<PageSuspense><SettingsPage /></PageSuspense>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
