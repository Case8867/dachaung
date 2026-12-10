from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.schemas.agent import AgentRequest
from app.services.agent import agent_reply
from app.services.ai import get_ai_provider

router = APIRouter(tags=["agent"])


@router.post("/agent/reply")
def post_agent_reply(
    payload: AgentRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider=Depends(get_ai_provider),
) -> dict:
    return ok(agent_reply(db, user, payload, provider))
