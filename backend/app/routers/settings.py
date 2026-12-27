from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..auth import get_current_user, require_roles
from ..services import get_settings_map, set_setting, audit_log

router = APIRouter(prefix="/api/settings", tags=["settings"])

DEFAULTS = {
    "site_name": "Campus Edge",
    "allow_registration": "true",
    "support_email": "",
    "default_language": "en",
    "timezone": "UTC",
    "certificate_footer": "Campus Edge Learning Management System",
}


@router.get("/public")
def public_settings(db: Session = Depends(get_db)):
    m = get_settings_map(db)
    out = {**DEFAULTS, **{k: v for k, v in m.items() if k in DEFAULTS or k.startswith("public_")}}
    # never expose smtp secrets
    return {k: v for k, v in out.items() if not k.startswith("smtp_")}


@router.get("", response_model=List[schemas.PlatformSettingOut])
def list_settings(db: Session = Depends(get_db), _: models.User = Depends(require_roles("admin"))):
    m = get_settings_map(db)
    merged = {**DEFAULTS, **m}
    return [schemas.PlatformSettingOut(key=k, value=v, updated_at=None) for k, v in sorted(merged.items())]


@router.put("")
def update_settings(payload: schemas.PlatformSettingsUpdate, db: Session = Depends(get_db), current_user: models.User = Depends(require_roles("admin"))):
    for k, v in payload.settings.items():
        if not k or len(k) > 100:
            continue
        set_setting(db, k, str(v))
    audit_log(db, user_id=current_user.id, action="settings.updated", detail=",".join(list(payload.settings.keys())[:20]))
    db.commit()
    return {"ok": True, "settings": get_settings_map(db)}
