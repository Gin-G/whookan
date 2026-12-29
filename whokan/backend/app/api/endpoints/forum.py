"""Forum endpoints — one forum per skill, Reddit-style posts + comments + upvotes."""
from typing import Any, List
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.ratelimit import per_user
from app.deps import get_current_user, get_db, require_author, require_author_or_admin
from app.db.models import Skill, ForumPost, PostComment, PostVote
from app.db.models import User as UserModel
from app.notify import mentioned, notify, skill_page
from app.schemas.forum import (
    ForumPostCreate, ForumPostSummary, ForumPostDetail,
    PostCommentCreate, PostCommentResponse,
)

router = APIRouter()


def _serialize_comment(c: PostComment) -> dict:
    return {
        "id": c.id,
        "post_id": c.post_id,
        "author_id": c.author_id,
        "author_name": c.author.name,
        "body": c.body,
        "created_at": c.created_at,
        "edited_at": c.edited_at,
    }


def _serialize_post(post: ForumPost, current_user_id: UUID, detail: bool = False) -> dict:
    voted = any(str(v.user_id) == str(current_user_id) for v in post.votes)
    base = {
        "id": post.id,
        "skill_id": post.skill_id,
        "author_id": post.author_id,
        "author_name": post.author.name,
        "title": post.title,
        "body": post.body,
        "vote_count": len(post.votes),
        "comment_count": len(post.comments),
        "created_at": post.created_at,
        "edited_at": post.edited_at,
    }
    if detail:
        base["user_voted"] = voted
        base["comments"] = [
            _serialize_comment(c)
            for c in sorted(post.comments, key=lambda c: c.created_at)
        ]
    return base


def _get_skill_or_404(skill_id: UUID, db: Session) -> Skill:
    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


def _get_post_or_404(skill_id: UUID, post_id: UUID, db: Session) -> ForumPost:
    post = db.query(ForumPost).filter(
        ForumPost.id == post_id, ForumPost.skill_id == skill_id
    ).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


def _get_comment_or_404(skill_id: UUID, post_id: UUID, comment_id: UUID, db: Session) -> PostComment:
    _get_post_or_404(skill_id, post_id, db)
    comment = db.query(PostComment).filter(
        PostComment.id == comment_id, PostComment.post_id == post_id
    ).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    return comment


# ---------------------------------------------------------------------------
# GET /api/v1/skills/{skill_id}/forum/info  – skill metadata for the forum page
# ---------------------------------------------------------------------------

@router.get("/info")
def get_skill_info(
    skill_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    skill = _get_skill_or_404(skill_id, db)
    return {"id": str(skill.id), "name": skill.name}


# ---------------------------------------------------------------------------
# GET  /api/v1/skills/{skill_id}/forum   – list posts (newest first)
# POST /api/v1/skills/{skill_id}/forum   – create a post
# ---------------------------------------------------------------------------

@router.get("", response_model=List[ForumPostSummary])
def list_posts(
    skill_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Any:
    _get_skill_or_404(skill_id, db)
    posts = (
        db.query(ForumPost)
        .filter(ForumPost.skill_id == skill_id)
        .order_by(ForumPost.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_serialize_post(p, current_user.id) for p in posts]


@router.post("", response_model=ForumPostSummary, dependencies=[per_user("post", 20, 3600)])
def create_post(
    skill_id: UUID,
    post_in: ForumPostCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    skill = _get_skill_or_404(skill_id, db)
    post = ForumPost(
        id=uuid4(),
        skill_id=skill_id,
        author_id=current_user.id,
        title=post_in.title,
        body=post_in.body,
    )
    db.add(post)
    notify(db, mentioned(db, f"{post.title}\n{post.body}"), current_user,
           f"{current_user.name} mentioned you in “{post.title}”", skill_page("forum", skill, post=post.id))
    db.commit()
    db.refresh(post)
    return _serialize_post(post, current_user.id)


# ---------------------------------------------------------------------------
# GET  /api/v1/skills/{skill_id}/forum/{post_id}  – post detail + comments
# ---------------------------------------------------------------------------

@router.get("/{post_id}", response_model=ForumPostDetail)
def get_post(
    skill_id: UUID,
    post_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    post = _get_post_or_404(skill_id, post_id, db)
    return _serialize_post(post, current_user.id, detail=True)


# ---------------------------------------------------------------------------
# POST /api/v1/skills/{skill_id}/forum/{post_id}/comments  – add comment
# ---------------------------------------------------------------------------

@router.post("/{post_id}/comments", response_model=PostCommentResponse,
             dependencies=[per_user("comment", 60, 3600)])
def add_comment(
    skill_id: UUID,
    post_id: UUID,
    comment_in: PostCommentCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    post = _get_post_or_404(skill_id, post_id, db)

    comment = PostComment(
        id=uuid4(),
        post_id=post_id,
        author_id=current_user.id,
        body=comment_in.body,
    )
    db.add(comment)
    link = skill_page("forum", post.skill, post=post.id)
    mentions = mentioned(db, comment.body)
    notify(db, mentions, current_user, f"{current_user.name} mentioned you in “{post.title}”", link)
    notify(db, {post.author_id} - mentions, current_user, f"{current_user.name} replied to “{post.title}”", link)
    db.commit()
    db.refresh(comment)
    return _serialize_comment(comment)


# ---------------------------------------------------------------------------
# PUT, DELETE /api/v1/skills/{skill_id}/forum/{post_id}[/comments/{comment_id}]
# Authors edit their own; authors and admins delete.
# ---------------------------------------------------------------------------

@router.put("/{post_id}", response_model=ForumPostDetail)
def edit_post(
    skill_id: UUID,
    post_id: UUID,
    post_in: ForumPostCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    post = _get_post_or_404(skill_id, post_id, db)
    require_author(post, current_user)
    post.title, post.body, post.edited_at = post_in.title, post_in.body, func.now()
    db.commit()
    db.refresh(post)
    return _serialize_post(post, current_user.id, detail=True)


@router.delete("/{post_id}", status_code=204, response_class=Response)
def delete_post(
    skill_id: UUID,
    post_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    post = _get_post_or_404(skill_id, post_id, db)
    require_author_or_admin(post, current_user)
    db.delete(post)
    db.commit()


@router.put("/{post_id}/comments/{comment_id}", response_model=PostCommentResponse)
def edit_comment(
    skill_id: UUID,
    post_id: UUID,
    comment_id: UUID,
    comment_in: PostCommentCreate,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    comment = _get_comment_or_404(skill_id, post_id, comment_id, db)
    require_author(comment, current_user)
    comment.body, comment.edited_at = comment_in.body, func.now()
    db.commit()
    db.refresh(comment)
    return _serialize_comment(comment)


@router.delete("/{post_id}/comments/{comment_id}", status_code=204, response_class=Response)
def delete_comment(
    skill_id: UUID,
    post_id: UUID,
    comment_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    comment = _get_comment_or_404(skill_id, post_id, comment_id, db)
    require_author_or_admin(comment, current_user)
    db.delete(comment)
    db.commit()


# ---------------------------------------------------------------------------
# POST /api/v1/skills/{skill_id}/forum/{post_id}/vote  – toggle upvote
# ---------------------------------------------------------------------------

@router.post("/{post_id}/vote")
def toggle_vote(
    skill_id: UUID,
    post_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    post = _get_post_or_404(skill_id, post_id, db)

    existing = db.query(PostVote).filter(
        PostVote.user_id == current_user.id,
        PostVote.post_id == post_id,
    ).first()

    if existing:
        db.delete(existing)
        voted = False
    else:
        db.add(PostVote(user_id=current_user.id, post_id=post_id))
        voted = True

    db.commit()
    db.refresh(post)
    return {"voted": voted, "vote_count": len(post.votes)}
