"""API routes for journey orchestration: create, advance, review, compute, summarize."""

from __future__ import annotations

import uuid
from io import BytesIO
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import get_journey_repo
from app.domain.models import Taxpayer
from app.ingestion.documents import save_document
from app.storage.database import Database, get_database
from app.storage.repositories import DocumentRepository, JourneyRepository

router = APIRouter(tags=["journey"])


class CreateJourneyRequest(BaseModel):
    taxpayer: Taxpayer


class JourneyResponse(BaseModel):
    id: str
    state: str
    taxpayer_name: str | None = None
    masked_pan: str | None = None
    assessment_year: str


@router.post("/", response_model=JourneyResponse)
async def create_journey(
    payload: CreateJourneyRequest,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> JourneyResponse:
    """Create a new ITR filing journey."""
    journey_id = uuid.uuid4().hex
    journey = Journey(journey_id=journey_id)
    await journey.set_profile(payload.taxpayer)
    journey_repo.create(journey)
    return JourneyResponse(
        id=journey_id,
        state=journey.current_state.value,
        taxpayer_name=payload.taxpayer.name,
        masked_pan=payload.taxpayer.masked_pan(),
        assessment_year="2026-27",
    )


@router.get("/{journey_id}", response_model=JourneyResponse)
async def get_journey(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> JourneyResponse:
    """Retrieve a journey by ID."""
    try:
        journey = journey_repo.get(journey_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Journey not found: {journey_id}") from None

    ctx = journey.context
    return JourneyResponse(
        id=journey_id,
        state=ctx.current_state.value,
        taxpayer_name=ctx.taxpayer.name if ctx.taxpayer else None,
        masked_pan=ctx.taxpayer.masked_pan() if ctx.taxpayer else None,
        assessment_year=ctx.assessment_year,
    )


@router.get("/", response_model=list[JourneyResponse])
async def list_journeys(
    journey_repo: JourneyRepository = Depends(get_journey_repo),
    limit: int = 100,
) -> list[JourneyResponse]:
    """List all journeys (most recent first)."""
    rows = journey_repo.list_journeys(limit=limit)
    results: list[JourneyResponse] = []
    for jid, state in rows:
        try:
            journey = journey_repo.get(jid)
            ctx = journey.context
            results.append(
                JourneyResponse(
                    id=jid,
                    state=state,
                    taxpayer_name=ctx.taxpayer.name if ctx.taxpayer else None,
                    masked_pan=ctx.taxpayer.masked_pan() if ctx.taxpayer else None,
                    assessment_year=ctx.assessment_year,
                )
            )
        except Exception:
            results.append(JourneyResponse(id=jid, state=state, assessment_year=""))
    return results


@router.get("/{journey_id}/allowed-next", response_model=list[str])
async def get_allowed_next_states(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> list[str]:
    """Return the list of states the journey can transition to next."""
    journey = journey_repo.get(journey_id)
    return journey.allowed_next_states()


@router.post("/{journey_id}/upload-document")
async def upload_document(
    journey_id: str,
    file: UploadFile = File(...),
    journey_repo: JourneyRepository = Depends(get_journey_repo),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    """Upload a document to a journey. Returns the DocumentRecord."""
    file_data = await file.read()

    journey = journey_repo.get(journey_id)

    doc = save_document(
        BytesIO(file_data),
        file.filename or "upload.pdf",
        file.content_type,
        journey_id=journey_id,
    )
    journey.context.documents.append(doc)

    doc_repo = DocumentRepository(db)
    doc_repo.create(doc)

    journey_repo.update_journey(journey)

    return {
        "document_id": doc.id,
        "document_type": doc.document_type.value,
        "status": doc.status.value,
        "file_hash": doc.file_hash,
    }


class TaxComputeRequest(BaseModel):
    regime: str = Field(default="old", description="Tax regime: 'old' or 'new'")


class TaxComputeResponse(BaseModel):
    regime: str
    gross_total_income: int
    total_deductions: int
    taxable_income: int
    income_tax: int
    rebate_87a: int
    surcharge: int
    cess: int
    net_tax: int
    steps_count: int


@router.post("/{journey_id}/tax/compute", response_model=TaxComputeResponse)
async def compute_taxes(
    journey_id: str,
    payload: TaxComputeRequest,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> TaxComputeResponse:
    """Compute tax for the journey's income + deductions under a given regime."""
    journey = journey_repo.get(journey_id)
    computation = await journey.compute_taxes(regime=payload.regime)
    journey_repo.update_journey(journey)

    return TaxComputeResponse(
        regime=computation.regime,
        gross_total_income=computation.gross_total_income,
        total_deductions=computation.total_deductions,
        taxable_income=computation.taxable_income,
        income_tax=computation.income_tax,
        rebate_87a=computation.rebate_87a,
        surcharge=computation.surcharge,
        cess=computation.cess,
        net_tax=computation.net_tax,
        steps_count=len(computation.steps),
    )


@router.post("/{journey_id}/regime/compare")
async def compare_regimes(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> dict[str, Any]:
    """Compare old vs new regime for the journey."""
    journey = journey_repo.get(journey_id)
    await journey.compare_regimes()
    journey_repo.update_journey(journey)
    comp = journey.context.regime_comparison
    if comp is None:
        raise HTTPException(status_code=500, detail="Regime comparison failed")
    return {
        "recommended": comp.recommended,
        "old_net_tax": comp.old.net_tax,
        "new_net_tax": comp.new.net_tax,
        "savings": comp.savings,
        "reasons": [r.explanation for r in comp.reasons],
    }


@router.post("/{journey_id}/form/select")
async def select_form(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> dict[str, Any]:
    """Select the appropriate ITR form for the journey."""
    journey = journey_repo.get(journey_id)
    choice = journey.select_form()
    journey_repo.update_journey(journey)
    return {
        "form": choice.form.value,
        "reason": choice.reason.explanation,
        "alternatives": [{"form": f.value, "reason": r} for f, r in choice.alternatives],
    }


@router.post("/{journey_id}/validate")
async def run_validation(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> dict[str, Any]:
    """Run completeness and consistency validation."""
    journey = journey_repo.get(journey_id)
    report = journey.validate_all()
    journey_repo.update_journey(journey)
    return {
        "passed": report.passed,
        "errors": [{"field": e.field, "message": e.message} for e in report.errors],
        "warnings": [{"field": w.field, "message": w.message} for w in report.warnings],
        "missing_documents": [
            {"type": d.document_type, "description": d.description, "reason": d.reason}
            for d in report.missing_documents
        ],
    }


@router.post("/{journey_id}/summary")
async def generate_filing_summary(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> dict[str, Any]:
    """Generate the complete filing-ready summary."""
    journey = journey_repo.get(journey_id)
    summary = await journey.generate_summary()
    journey_repo.update_journey(journey)
    return summary.model_dump()


@router.get("/{journey_id}/audit", response_model=list[dict[str, Any]])
async def get_audit_trail(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> list[dict[str, Any]]:
    """Retrieve the audit trail for a journey."""
    events = journey_repo.get_events(journey_id)
    return [e.model_dump(mode="json") for e in events]


@router.post("/{journey_id}/complete")
async def complete_journey(
    journey_id: str,
    journey_repo: JourneyRepository = Depends(get_journey_repo),
) -> dict[str, str]:
    """Mark the journey as complete."""
    journey = journey_repo.get(journey_id)
    await journey.complete()
    journey_repo.update_journey(journey)
    return {"journey_id": journey_id, "status": "complete"}


# Late import to avoid circular dependency
from app.orchestration.journey import Journey  # noqa: E402
