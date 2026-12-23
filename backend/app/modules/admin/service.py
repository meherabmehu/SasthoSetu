from fastapi import HTTPException

from sqlalchemy.orm import Session

from app.models.base import Base
from app.models.user import User


def get_all_users_service(
    db: Session
):
    users = db.query(User).all()

    return [
        {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "role": user.role,
            "is_active": user.is_active,
            "is_verified": user.is_verified
        }
        for user in users
    ]


def get_user_by_id_service(
    user_id: str,
    db: Session
):
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "is_active": user.is_active,
        "is_verified": user.is_verified
    }


def _refuse_self(user_id: str, acting_user_id: str | None, action: str):
    # An admin who locks themselves out may leave nobody able to undo it.
    if acting_user_id is not None and user_id == acting_user_id:
        raise HTTPException(status_code=400, detail=f"You cannot {action} your own account")


# Sign-in tokens and inbox messages belong to the account and go with it.
_ACCOUNT_ONLY_TABLES = {"account_tokens", "notifications"}


def _has_linked_records(user_id: str, db: Session) -> bool:
    for table in Base.metadata.sorted_tables:
        if table.name in _ACCOUNT_ONLY_TABLES:
            continue
        for column in table.columns:
            if any(fk.column.table.name == User.__tablename__ for fk in column.foreign_keys):
                if db.query(table).filter(column == user_id).first() is not None:
                    return True
    return False


def disable_user_service(
    user_id: str,
    db: Session,
    acting_user_id: str | None = None,
):
    _refuse_self(user_id, acting_user_id, "disable")

    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    user.is_active = False

    db.commit()

    return {
        "message": "User disabled successfully"
    }


def enable_user_service(
    user_id: str,
    db: Session
):

    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    user.is_active = True

    db.commit()

    return {
        "message": "User enabled successfully"
    }


def delete_user_service(
    user_id: str,
    db: Session,
    acting_user_id: str | None = None,
):
    _refuse_self(user_id, acting_user_id, "delete")

    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    # Health, prescription and payment records must keep their owner.
    if _has_linked_records(user_id, db):
        raise HTTPException(
            status_code=409,
            detail="This account has health or payment records. Disable it instead of deleting it.",
        )

    for name in _ACCOUNT_ONLY_TABLES:
        table = Base.metadata.tables[name]
        db.execute(table.delete().where(table.c.user_id == user_id))
    db.delete(user)
    db.commit()

    return {
        "message": "User deleted successfully"
    }