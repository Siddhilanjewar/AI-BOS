"""JSON schemas passed to LLMClient.structured() for each reasoning node's
tool-forced structured output."""

REQUIREMENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "project_name": {"type": "string"},
        "business_objective": {"type": "string"},
        "roles": {"type": "array", "items": {"type": "string"}},
        "skills": {"type": "array", "items": {"type": "string"}},
        "technologies": {"type": "array", "items": {"type": "string"}},
        "responsibilities": {"type": "array", "items": {"type": "string"}},
        "experience_requirements": {"type": "array", "items": {"type": "string"}},
        "deliverables": {"type": "array", "items": {"type": "string"}},
        "timeline": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "ISO date YYYY-MM-DD, empty string if unknown"},
                "end_date": {"type": "string", "description": "ISO date YYYY-MM-DD, empty string if unknown"},
                "phases": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["start_date", "end_date", "phases"],
        },
        "activities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "phase": {"type": "string"},
                    "required_skills": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["name", "description", "phase", "required_skills"],
            },
        },
    },
    "required": ["project_name", "business_objective", "roles", "skills", "technologies",
                 "responsibilities", "experience_requirements", "deliverables", "timeline", "activities"],
}

SKILL_EVIDENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "employees": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string"},
                    "semantic_matches": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "required_skill": {"type": "string"},
                                "employee_skill": {"type": "string"},
                                "evidence": {"type": "string", "description": "One sentence grounded ONLY in the given skill names, explaining the semantic relationship."},
                            },
                            "required": ["required_skill", "employee_skill", "evidence"],
                        },
                    },
                },
                "required": ["employee_id", "semantic_matches"],
            },
        },
    },
    "required": ["employees"],
}

EXPERIENCE_REASON_SCHEMA = {
    "type": "object",
    "properties": {
        "employees": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string"},
                    "reason": {"type": "string", "description": "One-two sentences grounded only in the given years/projects, explaining relevance."},
                },
                "required": ["employee_id", "reason"],
            },
        },
    },
    "required": ["employees"],
}

PERFORMANCE_REASON_SCHEMA = EXPERIENCE_REASON_SCHEMA

PROJECT_RANKING_EXPLANATION_SCHEMA = {
    "type": "object",
    "properties": {
        "why_primary_selected": {"type": "array", "items": {"type": "string"}},
        "why_backup_selected": {"type": "string"},
        "why_alternative_selected": {"type": "string"},
        "why_others_rejected": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["employee_id", "reason"],
            },
        },
    },
    "required": ["why_primary_selected", "why_backup_selected", "why_alternative_selected", "why_others_rejected"],
}

RECOMMENDATION_EXPLANATION_SCHEMA = {
    "type": "object",
    "properties": {
        "activities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "activity_name": {"type": "string"},
                    "why_primary_selected": {"type": "array", "items": {"type": "string"}},
                    "why_backup_selected": {"type": "string"},
                    "why_others_rejected": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "employee_id": {"type": "string"},
                                "reason": {"type": "string"},
                            },
                            "required": ["employee_id", "reason"],
                        },
                    },
                },
                "required": ["activity_name", "why_primary_selected", "why_backup_selected", "why_others_rejected"],
            },
        },
    },
    "required": ["activities"],
}

VALIDATION_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "employee_id": {"type": "string"},
                    "activity_name": {"type": "string"},
                    "validation": {"type": "string", "enum": ["PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "CONFLICT"]},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string", "description": "Grounded ONLY in the checklist facts given; do not invent facts."},
                },
                "required": ["employee_id", "activity_name", "validation", "confidence", "reason"],
            },
        },
    },
    "required": ["results"],
}
