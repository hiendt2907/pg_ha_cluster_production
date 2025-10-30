from fastapi import FastAPI
import models
from database import engine
from routers import users, account_api

app = FastAPI(title="Loyalty API")

# create tables if not exist (for dev). In prod use alembic.
models.Base.metadata.create_all(bind=engine)

app.include_router(users.router)
app.include_router(account_api.router)
