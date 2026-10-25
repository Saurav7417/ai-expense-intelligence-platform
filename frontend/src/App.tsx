import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useApp } from "./ctx";
import { Loading } from "./ui";
import Auth from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import Expenses from "./pages/Expenses";
import ImportPage from "./pages/Import";
import Insights from "./pages/Insights";
import Budgets from "./pages/Budgets";

export default function App() {
  const { user, ready, logout } = useApp();
  if (!ready) return <main><Loading /></main>;
  if (!user) return <Auth />;
  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand">Ledgerlight<small>AI expense intelligence</small></div>
        <nav aria-label="Main">
          <NavLink to="/" end>Dashboard</NavLink>
          <NavLink to="/expenses">Expenses</NavLink>
          <NavLink to="/import">Import CSV</NavLink>
          <NavLink to="/insights">Insights</NavLink>
          <NavLink to="/budgets">Budgets</NavLink>
        </nav>
        <div className="who">{user.email}<br /><button className="link" onClick={logout}>Sign out</button></div>
      </aside>
      <main>
        {user.is_demo && <div className="banner" role="note"><b>Demo account.</b> All transactions are synthetic sample data created by the seed script. Categories shown as “Demo data” are not AI results.</div>}
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/expenses" element={<Expenses />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/insights" element={<Insights />} />
          <Route path="/budgets" element={<Budgets />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
