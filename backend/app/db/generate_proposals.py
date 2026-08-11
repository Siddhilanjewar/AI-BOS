"""Generates realistic sample project proposal PDFs used to demo/test the
Project Analyzer Agent's PDF parsing + LLM extraction. Run standalone or via
seed.py. Uses reportlab so the files are real PDFs, not fixtures."""
import os

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

from app.core.config import get_settings

settings = get_settings()

styles = getSampleStyleSheet()
h1 = ParagraphStyle("h1", parent=styles["Heading1"], spaceAfter=10)
h2 = ParagraphStyle("h2", parent=styles["Heading2"], spaceBefore=14, spaceAfter=6)
body = ParagraphStyle("body", parent=styles["BodyText"], spaceAfter=8, leading=15)


def _build_pdf(path: str, title: str, sections: list[tuple[str, object]]) -> None:
    doc = SimpleDocTemplate(path, pagesize=LETTER, topMargin=0.8 * inch, bottomMargin=0.8 * inch)
    flow = [Paragraph(title, h1), Spacer(1, 6)]
    for heading, content in sections:
        flow.append(Paragraph(heading, h2))
        if isinstance(content, str):
            flow.append(Paragraph(content, body))
        elif isinstance(content, list):
            for item in content:
                flow.append(Paragraph(f"- {item}", body))
    doc.build(flow)


def generate_loyalty_platform_proposal(out_dir: str) -> str:
    path = os.path.join(out_dir, "customer_loyalty_platform_proposal.pdf")
    sections = [
        ("Business Objective", (
            "Acme Retail Group wants to increase repeat purchase rate by 18% within two quarters by "
            "launching a unified Customer Loyalty Rewards platform spanning a web dashboard, a REST API "
            "backend, and a companion mobile application. Customers should be able to earn and redeem "
            "loyalty points, view tier status, and receive personalized offers."
        )),
        ("Project Timeline", (
            "The project is scheduled to run from 15 August 2026 to 15 November 2026, across three phases: "
            "Discovery & Design (15 Aug - 31 Aug 2026), Build (1 Sep - 31 Oct 2026), and Stabilization & "
            "Launch (1 Nov - 15 Nov 2026)."
        )),
        ("Required Roles", [
            "Backend Developer -- REST API and points-engine implementation",
            "Frontend Developer -- customer web dashboard",
            "Mobile Developer -- React Native loyalty app",
            "DevOps Engineer -- cloud infrastructure and CI/CD",
            "QA Engineer -- test automation and UAT coordination",
            "UI/UX Designer -- customer experience and design system",
            "Project Manager -- delivery ownership and stakeholder reporting",
        ]),
        ("Required Skills & Technologies", [
            "REST API Development (Python/Flask preferred)",
            "React for the web dashboard",
            "React Native for the mobile application",
            "AWS cloud infrastructure",
            "Docker and CI/CD pipelines",
            "Test Automation / Selenium",
            "Figma-based UX design and design systems",
            "Agile/Scrum delivery management",
            "SQL for the points ledger and reporting",
        ]),
        ("Experience Requirements", (
            "Backend and mobile engineers should have at least 3 years of relevant experience and prior "
            "exposure to consumer-facing loyalty, e-commerce, or payments systems. The DevOps engineer "
            "should have production AWS and Kubernetes/Docker experience. The QA engineer should have "
            "hands-on API and UI test automation experience."
        )),
        ("Key Activities", [
            "Requirements Analysis and stakeholder workshops",
            "Points-Engine REST API Development",
            "Customer Web Dashboard Development",
            "Loyalty Mobile App Development",
            "Cloud Infrastructure Setup and CI/CD Pipeline",
            "QA Test Automation and User Acceptance Testing",
            "Production Deployment and Launch",
        ]),
        ("Deliverables", [
            "Points-engine REST API with documentation",
            "Customer-facing web dashboard",
            "iOS/Android loyalty mobile app",
            "Automated CI/CD pipeline and infrastructure-as-code",
            "Automated regression test suite",
            "Go-live runbook and launch report",
        ]),
        ("Responsibilities", (
            "The Backend Developer owns the points-engine API and data model. The Frontend Developer owns "
            "the web dashboard UI. The Mobile Developer owns the React Native application. The DevOps "
            "Engineer owns environment provisioning, CI/CD, and production readiness. The QA Engineer owns "
            "the automated test suite and coordinates UAT. The Project Manager is accountable for overall "
            "delivery against the timeline and budget."
        )),
    ]
    _build_pdf(path, "Project Proposal: Customer Loyalty Rewards Platform", sections)
    return path


def generate_hr_analytics_proposal(out_dir: str) -> str:
    path = os.path.join(out_dir, "hr_analytics_platform_proposal.pdf")
    sections = [
        ("Business Objective", (
            "The People Operations team needs a centralized HR Analytics & Reporting Platform to "
            "consolidate headcount, attrition, and performance data from three legacy systems into a "
            "single warehouse with self-service dashboards for leadership, replacing manual monthly "
            "spreadsheet reporting."
        )),
        ("Project Timeline", (
            "The project runs from 1 September 2026 to 1 December 2026: Data Discovery & Modeling "
            "(1 Sep - 20 Sep 2026), ETL & Warehouse Build (21 Sep - 5 Nov 2026), and Reporting Layer & "
            "Rollout (6 Nov - 1 Dec 2026)."
        )),
        ("Required Roles", [
            "Data Engineer -- ETL pipelines and warehouse modeling",
            "Backend Developer -- internal reporting API",
            "Business Analyst -- requirements gathering and data validation",
            "QA Engineer -- data quality and regression testing",
            "Security Engineer -- access control and PII review",
            "Project Manager -- delivery and stakeholder management",
        ]),
        ("Required Skills & Technologies", [
            "SQL and data warehousing",
            "ETL pipeline development (Spark preferred)",
            "Python for data processing",
            "REST API development for the reporting layer",
            "Data quality / automated testing",
            "Application and cloud security review (PII handling)",
            "Business process modeling and requirements gathering",
        ]),
        ("Experience Requirements", (
            "The Data Engineer should have at least 3 years building production ETL pipelines and data "
            "warehouses. The Security Engineer must have experience with PII/compliance review for HR "
            "data. The Business Analyst should have prior experience gathering requirements for internal "
            "reporting or analytics platforms."
        )),
        ("Key Activities", [
            "Requirements Gathering and Data Source Discovery",
            "Data Warehouse Schema Design",
            "ETL Pipeline Development",
            "Reporting API Development",
            "Data Quality Testing",
            "Security and PII Access Review",
            "Dashboard Rollout and Training",
        ]),
        ("Deliverables", [
            "Consolidated HR data warehouse",
            "ETL pipelines with monitoring",
            "Reporting REST API",
            "Data quality test suite",
            "Security/PII review sign-off",
            "Leadership self-service dashboards",
        ]),
        ("Responsibilities", (
            "The Data Engineer owns the warehouse schema and ETL pipelines. The Backend Developer owns the "
            "reporting API. The Business Analyst owns requirements traceability and data validation. The "
            "Security Engineer is accountable for the PII access review sign-off. The Project Manager is "
            "accountable for overall delivery."
        )),
    ]
    _build_pdf(path, "Project Proposal: Internal HR Analytics & Reporting Platform", sections)
    return path


def generate_all(out_dir: str | None = None) -> list[str]:
    out_dir = out_dir or "../sample_data/proposals"
    os.makedirs(out_dir, exist_ok=True)
    return [
        generate_loyalty_platform_proposal(out_dir),
        generate_hr_analytics_proposal(out_dir),
    ]


if __name__ == "__main__":
    paths = generate_all()
    for p in paths:
        print("generated", p)
