import { BrowserRouter, Route, Routes } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import Assistant from "./pages/Assistant";
import Dashboard from "./pages/Dashboard";
import History from "./pages/History";
import KnowledgeBase from "./pages/KnowledgeBase";
import Reports from "./pages/Reports";
import Research from "./pages/Research";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="assistant" element={<Assistant />} />
          <Route path="assistant/:conversationId" element={<Assistant />} />
          <Route path="knowledge-base" element={<KnowledgeBase />} />
          <Route path="research" element={<Research />} />
          <Route path="research/:sessionId" element={<Research />} />
          <Route path="reports" element={<Reports />} />
          <Route path="reports/:reportId" element={<Reports />} />
          <Route path="history" element={<History />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Dashboard />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
