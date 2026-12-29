"""
Help requests.

    open ──offer──> in_progress ──confirm──> completed
     │  <─withdraw──     │
     └──────cancel───────┴──> cancelled

The helper offers and may withdraw. Only the requester confirms, which is what
credits the helper, so nobody can raise their own helped_count.
"""
from typing import Any, List
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.ratelimit import per_user
from app.deps import get_current_user, get_db
from app.db.models import HelpRequest as HelpRequestModel, User
from app.db.session import get_or_create_skill, get_skill_by_id, get_user_by_id
from app.notify import DASHBOARD, notify
from app.schemas.help_request import HelpRequest, HelpRequestCreate

router = APIRouter()


def _serialize_request(r: HelpRequestModel) -> dict:
    return {
        "id": r.id,
        "skill_id": r.skill_id,
        "requester_id": r.requester_id,
        "addressed_to_id": r.addressed_to_id,
        "helper_id": r.helper_id,
        "description": r.description,
        "created_at": r.created_at,
        "status": r.status,
        "requester_name": r.requester.name if r.requester else "",
        "addressed_to_name": r.addressed_to.name if r.addressed_to else "",
        "helper_name": r.helper.name if r.helper else "",
        "skill_name": r.skill.name if r.skill else "",
    }


def _is_visible_to(r: HelpRequestModel, user: User) -> bool:
    return r.addressed_to_id is None or user.id in (r.addressed_to_id, r.requester_id, r.helper_id)


def _get_for_change(db: Session, request_id: UUID, user: User) -> HelpRequestModel:
    """The request, locked so that two people can't change it at once."""
    help_request = db.query(HelpRequestModel).filter(
        HelpRequestModel.id == request_id).with_for_update().first()
    if not help_request or not _is_visible_to(help_request, user):
        raise HTTPException(status_code=404, detail="Help request not found")
    return help_request


def _require_status(help_request: HelpRequestModel, *allowed: str) -> None:
    if help_request.status not in allowed:
        raise HTTPException(
            status_code=409, detail=f"This request is {help_request.status.replace('_', ' ')}")


def _require_requester(help_request: HelpRequestModel, user: User) -> None:
    if help_request.requester_id != user.id:
        raise HTTPException(status_code=403, detail="Only the person who asked can do this")


def _save(db: Session, help_request: HelpRequestModel) -> dict:
    db.commit()
    db.refresh(help_request)
    return _serialize_request(help_request)


@router.post("", response_model=HelpRequest, dependencies=[per_user("help-request", 20, 3600)])
def create_help_request(
    help_request_in: HelpRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Ask for help, from one colleague (addressed_to_id) or from anyone
    """
    addressed_to_id = help_request_in.addressed_to_id
    if addressed_to_id == current_user.id:
        raise HTTPException(status_code=400, detail="You can't ask yourself for help")
    addressee = get_user_by_id(db, addressed_to_id) if addressed_to_id else None
    if addressed_to_id and not (addressee and addressee.is_active):
        raise HTTPException(status_code=404, detail="Colleague not found")
    if help_request_in.skill_id:
        skill = get_skill_by_id(db, help_request_in.skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
    else:
        skill = get_or_create_skill(db, help_request_in.skill_name)

    help_request = HelpRequestModel(
        id=uuid4(),
        requester_id=current_user.id,
        addressed_to_id=addressed_to_id,
        skill_id=skill.id,
        description=help_request_in.description,
        status="open",
    )
    db.add(help_request)
    if addressed_to_id:
        notify(db, [addressed_to_id], current_user, f"{current_user.name} asked for your help", DASHBOARD)
    return _save(db, help_request)


@router.get("", response_model=List[HelpRequest])
def read_help_requests(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Open requests the current user could help with: those for anyone, and
    those addressed to them, which come first
    """
    help_requests = db.query(HelpRequestModel).filter(
        HelpRequestModel.status == "open",
        HelpRequestModel.requester_id != current_user.id,
        or_(HelpRequestModel.addressed_to_id.is_(None),
            HelpRequestModel.addressed_to_id == current_user.id),
    ).order_by(HelpRequestModel.addressed_to_id.is_(None), HelpRequestModel.created_at.desc(),
               HelpRequestModel.id).offset(offset).limit(limit).all()

    return [_serialize_request(r) for r in help_requests]


@router.get("/mine", response_model=List[HelpRequest])
def read_my_help_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Unfinished requests the current user made or is helping with
    """
    help_requests = db.query(HelpRequestModel).filter(
        HelpRequestModel.status.in_(("open", "in_progress")),
        or_(HelpRequestModel.requester_id == current_user.id,
            HelpRequestModel.helper_id == current_user.id),
    ).order_by(HelpRequestModel.created_at.desc()).all()

    return [_serialize_request(r) for r in help_requests]


@router.post("/{request_id}/offer", response_model=HelpRequest)
def offer_help(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Take on an open request
    """
    help_request = _get_for_change(db, request_id, current_user)
    if help_request.requester_id == current_user.id:
        raise HTTPException(status_code=403, detail="You can't help with your own request")
    _require_status(help_request, "open")
    help_request.helper_id = current_user.id
    help_request.status = "in_progress"
    notify(db, [help_request.requester_id], current_user, f"{current_user.name} offered to help you with {help_request.skill.name}", DASHBOARD)
    return _save(db, help_request)


@router.post("/{request_id}/withdraw", response_model=HelpRequest)
def withdraw_offer(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Stop helping, which reopens the request
    """
    help_request = _get_for_change(db, request_id, current_user)
    if help_request.helper_id != current_user.id:
        raise HTTPException(status_code=403, detail="You aren't helping with this request")
    _require_status(help_request, "in_progress")
    help_request.helper_id = None
    help_request.status = "open"
    notify(db, [help_request.requester_id], current_user, f"{current_user.name} can't help you after all. Your request is open again.", DASHBOARD)
    return _save(db, help_request)


@router.post("/{request_id}/cancel", response_model=HelpRequest)
def cancel_help_request(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Take back a request that is no longer needed
    """
    help_request = _get_for_change(db, request_id, current_user)
    _require_requester(help_request, current_user)
    _require_status(help_request, "open", "in_progress")
    help_request.status = "cancelled"
    notify(db, [help_request.helper_id], current_user, f"{current_user.name} cancelled the request you were helping with", DASHBOARD)
    return _save(db, help_request)


@router.post("/{request_id}/confirm", response_model=HelpRequest)
def confirm_help(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Confirm that the helper helped, and credit them
    """
    help_request = _get_for_change(db, request_id, current_user)
    _require_requester(help_request, current_user)
    _require_status(help_request, "in_progress")
    help_request.status = "completed"
    notify(db, [help_request.helper_id], current_user, f"{current_user.name} confirmed that you helped. Thank you!", DASHBOARD)
    db.query(User).filter(User.id == help_request.helper_id).update(
        {User.helped_count: User.helped_count + 1})
    return _save(db, help_request)
