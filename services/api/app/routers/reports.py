import uuid
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import current_user
from ..models import Analysis, User
from ..services import reports

router = APIRouter(prefix="/api/reports", tags=["reports"])
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/{analysis_id}")
def report(analysis_id: str, format: str = "docx", user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        a = db.get(Analysis, uuid.UUID(analysis_id))
    except ValueError:
        a = None
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Report not found.")
    if format == "json":
        result = reports.public_contract_result(a.result) if a.kind == "contract" else a.result
        return {"id": str(a.id), "kind": a.kind, "result": result}
    if a.kind not in ("contract", "fraud"):
        raise HTTPException(400, "No report is available for this analysis.")
    data = reports.contract_docx(a.result) if a.kind == "contract" else reports.fraud_docx(a.result)
    return Response(data, media_type=DOCX, headers={"Content-Disposition": f'attachment; filename="justicelens-{a.kind}-report.docx"'})
