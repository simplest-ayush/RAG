"""Evaluation routes."""

import json
from typing import Literal

from fastapi import APIRouter, Response, status

from app.api.deps import ServicesDep
from app.core.errors import NotFoundError
from app.schemas.api import EvaluationRequest, EvaluationResults, EvaluationStarted
from app.services.evaluation.runner import to_csv

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


@router.post("/run", response_model=EvaluationStarted, status_code=status.HTTP_202_ACCEPTED)
def run(services: ServicesDep, body: EvaluationRequest | None = None):
    mode = body.mode if body else "full"
    return EvaluationStarted(run_id=services.evaluation.start_background(mode))


@router.get("/results", response_model=EvaluationResults)
def results(services: ServicesDep, run_id: str | None = None):
    runner = services.evaluation
    try:
        selected = runner.load(run_id)
    except NotFoundError:
        if run_id:
            raise
        selected = None
    return EvaluationResults(
        questions=[
            {"id": q.id, "type": q.type, "question": q.question, "reference": q.reference}
            for q in runner.questions()
        ],
        progress=runner.progress(),
        history=runner.history(),
        run=selected,
    )


@router.get("/results/export")
def export(
    services: ServicesDep, format: Literal["json", "csv"] = "json", run_id: str | None = None
):
    result = services.evaluation.load(run_id)
    if format == "csv":
        content, media_type = to_csv(result).encode("utf-8-sig"), "text/csv; charset=utf-8"
    else:
        content = json.dumps(result, ensure_ascii=False, indent=2).encode()
        media_type = "application/json"
    filename = f"evaluation-{result['run_id']}.{format}"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
