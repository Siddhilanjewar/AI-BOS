import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AuthProvider } from "./store/auth";
import { ProjectProvider } from "./store/project";
import AppLayout from "./layouts/AppLayout";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import UploadProposalPage from "./pages/UploadProposalPage";
import RequirementAnalysisPage from "./pages/RequirementAnalysisPage";
import EmployeeDatabasePage from "./pages/EmployeeDatabasePage";
import SkillMatchingPage from "./pages/SkillMatchingPage";
import EmployeeRankingPage from "./pages/EmployeeRankingPage";
import RaciMatrixPage from "./pages/RaciMatrixPage";
import AgentActivityPage from "./pages/AgentActivityPage";
import RecommendationExplanationPage from "./pages/RecommendationExplanationPage";
import EvidencePage from "./pages/EvidencePage";
import AvailabilityPage from "./pages/AvailabilityPage";
import WorkloadPage from "./pages/WorkloadPage";
import ValidationPage from "./pages/ValidationPage";
import AuditHistoryPage from "./pages/AuditHistoryPage";
import AssistantPage from "./pages/AssistantPage";

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ProjectProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route element={<AppLayout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/upload" element={<UploadProposalPage />} />
              <Route path="/requirements" element={<RequirementAnalysisPage />} />
              <Route path="/employees" element={<EmployeeDatabasePage />} />
              <Route path="/skill-matching" element={<SkillMatchingPage />} />
              <Route path="/ranking" element={<EmployeeRankingPage />} />
              <Route path="/raci-matrix" element={<RaciMatrixPage />} />
              <Route path="/agent-activity" element={<AgentActivityPage />} />
              <Route path="/recommendations" element={<RecommendationExplanationPage />} />
              <Route path="/evidence" element={<EvidencePage />} />
              <Route path="/availability" element={<AvailabilityPage />} />
              <Route path="/workload" element={<WorkloadPage />} />
              <Route path="/validation" element={<ValidationPage />} />
              <Route path="/audit" element={<AuditHistoryPage />} />
              <Route path="/assistant" element={<AssistantPage />} />
            </Route>
          </Routes>
        </ProjectProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
