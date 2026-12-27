from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user
from ..services import audit_log, notify

router = APIRouter(prefix="/api/messages", tags=["messages"])


def _serialize(m: models.Message, db: Session) -> dict:
    sender = db.query(models.User).filter(models.User.id == m.sender_id).first()
    recipient = db.query(models.User).filter(models.User.id == m.recipient_id).first()
    return {
        "id": m.id,
        "sender_id": m.sender_id,
        "sender_name": sender.name if sender else "",
        "sender_email": sender.email if sender else "",
        "recipient_id": m.recipient_id,
        "recipient_name": recipient.name if recipient else "",
        "recipient_email": recipient.email if recipient else "",
        "subject": m.subject,
        "body": m.body,
        "is_read": m.is_read,
        "created_at": m.created_at,
    }


@router.get("/inbox", response_model=List[schemas.MessageOut])
def inbox(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    msgs = db.query(models.Message).filter(models.Message.recipient_id == current_user.id).order_by(models.Message.created_at.desc()).limit(200).all()
    return [_serialize(m, db) for m in msgs]


@router.get("/sent", response_model=List[schemas.MessageOut])
def sent(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    msgs = db.query(models.Message).filter(models.Message.sender_id == current_user.id).order_by(models.Message.created_at.desc()).limit(200).all()
    return [_serialize(m, db) for m in msgs]


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    count = db.query(models.Message).filter(models.Message.recipient_id == current_user.id, models.Message.is_read == False).count()  # noqa: E712
    return {"count": count}


@router.post("", response_model=schemas.MessageOut)
def send_message(payload: schemas.MessageCreate, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    recipient = db.query(models.User).filter(models.User.email == payload.recipient_email.lower().strip()).first()
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")
    if recipient.id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot message yourself")
    msg = models.Message(
        sender_id=current_user.id,
        recipient_id=recipient.id,
        subject=(payload.subject or "").strip() or "(no subject)",
        body=payload.body.strip(),
    )
    db.add(msg)
    db.flush()
    notify(db, user_id=recipient.id, title=f"New message from {current_user.name}", message=msg.subject, type="message", link="messages")
    audit_log(db, user_id=current_user.id, action="message.sent", entity_type="message", entity_id=msg.id, detail=f"to={recipient.email}")
    db.commit()
    db.refresh(msg)
    return _serialize(msg, db)


@router.post("/{message_id}/read", response_model=schemas.MessageOut)
def mark_read(message_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    msg = db.query(models.Message).filter(models.Message.id == message_id, models.Message.recipient_id == current_user.id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    msg.is_read = True
    db.commit()
    db.refresh(msg)
    return _serialize(msg, db)


@router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    db.query(models.Message).filter(models.Message.recipient_id == current_user.id, models.Message.is_read == False).update({"is_read": True}, synchronize_session=False)  # noqa: E712
    db.commit()
    return {"ok": True}
