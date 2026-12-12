"""Keep the sample bundled before desktop v0.1.1 out of project lists."""

from sqlalchemy import and_, not_

from app.db.demo_seed import DEMO_NAME
from app.db.models import DesignScenario, Project


def visible_desktop_project():
    seeded_scenario = (
        DesignScenario.__table__.select()
        .where(
            DesignScenario.project_id == Project.id,
            DesignScenario.name == "Demo Scenario",
            DesignScenario.design_output_json["ai_provider"].as_string() == "mock-seed",
        )
        .exists()
    )
    return not_(and_(Project.name == DEMO_NAME, Project.project_type == "flyover", seeded_scenario))
