from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from app.auth import CurrentUser
from app.db import SessionDep
from app.models import Profile, WatchlistItem
from app.schemas import ProfileIn, UserPublic, WatchlistIn, WatchlistOut, WatchlistQueued
from app.jobs import enqueue_board
from app.matches import refresh_matches

router = APIRouter(tags=["me"])


@router.get("/me", response_model=UserPublic)
def me(user: CurrentUser):
    return user


@router.get("/me/profile", response_model=ProfileIn)
def get_profile(user: CurrentUser, session: SessionDep):
    return session.get(Profile, user.id)


@router.put("/me/profile", response_model=ProfileIn)
def put_profile(data: ProfileIn, user: CurrentUser, session: SessionDep):
    profile = session.get(Profile, user.id)
    profile.sqlmodel_update(data.model_dump())
    session.add(profile)
    session.commit()
    refresh_matches(session, user_id=user.id)  # new profile means new verdicts for every open posting
    session.refresh(profile)
    return profile

@router.get("/watchlist", response_model=list[WatchlistOut])
def list_watchlist(user: CurrentUser, session: SessionDep):
    query = select(WatchlistItem).where(WatchlistItem.user_id == user.id).order_by(col(WatchlistItem.id))
    return session.exec(query).all()

@router.post("/watchlist", response_model=WatchlistQueued, status_code=202)
def add_to_watchlist(data: WatchlistIn, user: CurrentUser, session: SessionDep):
    board = data.board.lower()
    duplicate = select(WatchlistItem).where(WatchlistItem.user_id == user.id, WatchlistItem.ats == data.ats, WatchlistItem.board == board)
    if session.exec(duplicate).first():
        raise HTTPException(status_code=409, detail=f"{data.ats}:{board} is already on your watchlist")
    item = WatchlistItem(user_id=user.id, ats=data.ats, board=board)
    session.add(item)
    session.commit()
    session.refresh(item)
    job = enqueue_board(session, data.ats, board)
    return WatchlistQueued(id=item.id, ats=item.ats, board=item.board, job_id=job.id)

@router.delete("/watchlist/{item_id}", status_code=204)
def delete_watchlist(item_id: int, user: CurrentUser, session: SessionDep):
    item = session.get(WatchlistItem, item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    session.delete(item)
    session.commit()

