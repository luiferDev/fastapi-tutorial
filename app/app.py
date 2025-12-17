from fastapi import FastAPI, HTTPException, File, UploadFile, Form, Depends
from .schema import PostCreate, PostResponse, UserRead, UserCreate, UserUpdate
from .db import Post, create_db_and_tables, get_async_session, User
from sqlalchemy.ext.asyncio import AsyncSession
from contextlib import asynccontextmanager
from sqlalchemy import select
from .images import imagekit
import shutil
import uuid
import os
import tempfile
from .users import auth_backend, current_active_user, fastapi_users


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_db_and_tables()
    yield

app = FastAPI(lifespan=lifespan)

app.include_router(
    fastapi_users.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["auth"]
)
app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate), prefix="/auth", tags=["auth"]
)
app.include_router(
    fastapi_users.get_reset_password_router(),
    prefix="/auth",
    tags=["auth"],
)
app.include_router(
    fastapi_users.get_verify_router(UserRead),
    prefix="/auth",
    tags=["auth"],
)
app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    user: User = Depends(current_active_user),
    caption: str = Form(""),
    session: AsyncSession = Depends(get_async_session)
):
    temp_file_path = None

    try:
        suffix = os.path.splitext(file.filename or "")[1] or ".tmp"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file_path = temp_file.name
            shutil.copyfileobj(file.file, temp_file)

        upload_result = imagekit.files.upload(
            file=open(temp_file_path, "rb"),
            file_name=file.filename or "upload",
            tags=["backend-upload"]
        )
        
        post = Post(
            user_id=user.id,
            caption=caption,
            url=upload_result.url,
            file_type="video" if file.content_type and file.content_type.startswith("video/") else "image",
            file_name=upload_result.name
        )
        session.add(post)
        await session.commit()
        await session.refresh(post)
        return post #{"message": "File uploaded successfully"}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
        file.file.close()

@app.get("/feed")
async def get_feed(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user)
):
    result = await session.execute(select(Post).order_by(Post.created_at.desc()))
    posts = [row[0] for row in result.all()]

    result = await session.execute(select(User))
    users = [row[0] for row in result.all()]
    user_dict = {user.id: user for user in users}

    posts_data = []
    for post in posts:
        posts_data.append({
            "id": post.id,
            "user_id": str(post.user_id),
            "caption": post.caption,
            "url": post.url,
            "file_type": post.file_type,
            "file_name": post.file_name,
            "created_at": post.created_at.isoformat(),
            "owner": post.user_id == user.id,
            "email": user_dict.get(post.user_id, "Unknown").email
        })
    return {"posts": posts_data}

@app.delete("/posts/{post_id}")
async def delete_post(
    post_id: str,
    session: AsyncSession = Depends(get_async_session), 
    user: User = Depends(current_active_user)
):
    try:
        post_uuid = uuid.UUID(post_id)
        result = await session.execute(select(Post).where(Post.id == post_uuid))
        post = result.scalars().first()

        if not post:
            raise HTTPException(status_code=404, detail="Post not found")
        
        if str(post.user_id) != str(user.id):
            raise HTTPException(status_code=403, detail="Not authorized to delete this post")
        
        await session.delete(post)
        await session.commit()
        return {"success": True, "message": "Post deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
#test

# @app.get("/posts")
# def get_all_posts(limit: int = None): # pyright: ignore[reportArgumentType]
#     if limit:
#         return list(text_post.values())[:limit]
#     return text_post

# @app.get("/posts/{id}")
# def get_post(id: int) -> PostResponse:
#     if id not in text_post:
#         raise HTTPException(status_code=404, detail="Post not found")
#     post_data = text_post.get(id)
#     if post_data is None:
#         raise HTTPException(status_code=404, detail="Post not found")
#     return PostResponse(**post_data)

# @app.post("/posts")
# def create_post(post: PostCreate) -> PostResponse:
#     new_post = {
#         "title": post.title,
#         "content": post.content
#     }
#     if not new_post["title"] or not new_post["content"]:
#         raise HTTPException(status_code=400, detail="Title and content are required")
#     text_post[max(text_post.keys()) + 1] = new_post
#     return PostResponse(**new_post)

